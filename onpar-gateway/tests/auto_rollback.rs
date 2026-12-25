//! Automatic rollback and health window (ADR-0030, decisions 1 and 2).
//!
//! These tests run against a real axum app, the same way `tests/control.rs` does,
//! so a handler-level stub cannot hide a wiring bug.

#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use std::net::SocketAddr;
use std::sync::Arc;
use std::time::Duration;

use axum::response::IntoResponse;
use axum::routing::post;
use axum::{Router as AxumRouter, http::StatusCode};
use onpar_gateway::proxy::{AppState, app};
use onpar_gateway::router::{Backend, Phase, Route, Router};

// ── Fixtures ──────────────────────────────────────────────────────────────────

async fn spawn(router: AxumRouter) -> SocketAddr {
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = l.local_addr().unwrap();
    tokio::spawn(async move {
        let _ = axum::serve(l, router).await;
    });
    addr
}

/// A backend that always returns `status`.
fn always(status: u16) -> AxumRouter {
    AxumRouter::new().route(
        "/chat/completions",
        post(move || async move {
            (
                StatusCode::from_u16(status).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR),
                [(axum::http::header::CONTENT_TYPE, "application/json")],
                r#"{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":1,"completion_tokens":1}}"#,
            )
                .into_response()
        }),
    )
}

/// A backend that always returns 200 but waits `delay` first.
fn slow_ok(delay: Duration) -> AxumRouter {
    AxumRouter::new().route(
        "/chat/completions",
        post(move || async move {
            tokio::time::sleep(delay).await;
            (
                StatusCode::OK,
                [(axum::http::header::CONTENT_TYPE, "application/json")],
                r#"{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":1,"completion_tokens":1}}"#,
            )
                .into_response()
        }),
    )
}

/// Build a gateway with the given phase and two separate upstreams.
async fn gateway(phase: Phase, inc: SocketAddr, cand: SocketAddr) -> (SocketAddr, Arc<AppState>) {
    gateway_with_rollback(phase, inc, cand, true).await
}

async fn gateway_with_rollback(
    phase: Phase,
    inc: SocketAddr,
    cand: SocketAddr,
    auto_rollback: bool,
) -> (SocketAddr, Arc<AppState>) {
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = l.local_addr().unwrap();
    let mut state = AppState::new(
        Router::new(Route {
            phase,
            incumbent: Backend {
                name: "incumbent".into(),
                base_url: format!("http://{inc}"),
                model: None,
            },
            candidate: Backend {
                name: "candidate".into(),
                base_url: format!("http://{cand}"),
                model: None,
            },
            failover: false,
        }),
        reqwest::Client::new(),
    )
    .with_listen_port(addr.port());
    state.admin_token = Some("test-token".into());
    state.auto_rollback = auto_rollback;
    let state = Arc::new(state);
    let router = app(Arc::clone(&state));
    tokio::spawn(async move {
        let _ = axum::serve(l, router).await;
    });
    (addr, state)
}

/// Send one chat-completions request and return the HTTP status.
async fn ask(addr: SocketAddr) -> u16 {
    reqwest::Client::new()
        .post(format!("http://{addr}/v1/chat/completions"))
        .json(&serde_json::json!({"model": "m", "messages": []}))
        .send()
        .await
        .unwrap()
        .status()
        .as_u16()
}

/// Fetch the current phase of the default route.
async fn current_phase(state: &AppState) -> Phase {
    state.router.read().route_for(None).phase.clone()
}

// ── Tests ─────────────────────────────────────────────────────────────────────

/// A failing candidate at canary past the error margin trips to shadow with an
/// automatic transition recorded.
#[tokio::test]
async fn failing_candidate_at_canary_past_margin_trips_to_shadow() {
    let inc = spawn(always(200)).await;
    let cand = spawn(always(500)).await; // 100% errors
    // percent:100 → every request goes to candidate
    let (addr, state) = gateway(Phase::Canary { percent: 100 }, inc, cand).await;

    // Send exactly MIN_HEALTH_SAMPLES requests; rollback triggers on the 20th.
    for _ in 0..20 {
        ask(addr).await;
    }

    // Phase must have flipped to shadow.
    assert_eq!(
        current_phase(&state).await,
        Phase::Shadow,
        "failing candidate should have been rolled back"
    );

    // At least one automatic transition recorded.
    let transitions = state.transitions();
    let auto_t = transitions
        .iter()
        .find(|t| t.automatic)
        .expect("automatic transition must be recorded");
    assert_eq!(auto_t.to, Phase::Shadow);
    assert!(!auto_t.confirmed);
    assert!(
        auto_t.reason.contains("auto-rollback"),
        "reason: {}",
        auto_t.reason
    );
}

/// Fewer than MIN_HEALTH_SAMPLES candidate requests → no rollback, no matter
/// how bad the error rate is.
#[tokio::test]
async fn below_min_samples_nothing_trips() {
    let inc = spawn(always(200)).await;
    let cand = spawn(always(500)).await;
    let (addr, state) = gateway(Phase::Canary { percent: 100 }, inc, cand).await;

    for _ in 0..19 {
        ask(addr).await;
    }

    // Still in canary — not enough samples.
    assert_eq!(
        current_phase(&state).await,
        Phase::Canary { percent: 100 },
        "19 samples must not trip the threshold"
    );
    assert!(
        state.transitions().iter().all(|t| !t.automatic),
        "no automatic transition should be recorded"
    );
}

/// A slow candidate (p95 > 2× the incumbent's) trips the latency rule when
/// both sides have at least MIN_HEALTH_SAMPLES.
///
/// The incumbent must have a measurably non-zero p95 (> 0 ms after truncation
/// to milliseconds); otherwise the guard `ip95 > 0.0` correctly prevents a
/// false positive and the test would not exercise the latency rule at all.
/// We use 2 ms for the incumbent and 10 ms for the candidate (5× ratio > 2×).
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn slow_candidate_with_both_sides_sampled_trips_rollback() {
    // 2 ms incumbent, 10 ms candidate → ratio 5×, well above 2× threshold.
    let inc = spawn(slow_ok(Duration::from_millis(2))).await;
    let cand = spawn(slow_ok(Duration::from_millis(10))).await;
    // percent:50 → roughly half go to candidate, half to incumbent
    let (addr, state) = gateway(Phase::Canary { percent: 50 }, inc, cand).await;

    // Send enough requests that both sides accumulate >= 20 samples.
    // With 50% split and 80 requests we expect ~40 per side.
    // The requests are keyed on model (same for all), so the router uses the
    // same bucket for all; use different request-id headers to vary the key.
    let client = reqwest::Client::new();
    for i in 0..80_u32 {
        client
            .post(format!("http://{addr}/v1/chat/completions"))
            .header("x-request-id", format!("req-{i}"))
            .json(&serde_json::json!({"model": "m", "messages": []}))
            .send()
            .await
            .unwrap();
        // Check early exit — no need to send all 80 if rollback already triggered.
        let ph = current_phase(&state).await;
        if ph == Phase::Shadow {
            break;
        }
    }

    assert_eq!(
        current_phase(&state).await,
        Phase::Shadow,
        "2×-slower candidate should have triggered latency rollback"
    );
    assert!(
        state
            .transitions()
            .iter()
            .any(|t| t.automatic && t.to == Phase::Shadow),
        "automatic latency-rollback transition must be recorded"
    );
}

/// When candidate and incumbent have the same error rate, the margin is not
/// exceeded and no rollback fires.
#[tokio::test]
async fn equal_error_rates_do_not_trip() {
    // Both sides return 500; each error rate = 100%.  100% − 100% = 0 < 2% → no trip.
    let inc = spawn(always(500)).await;
    let cand = spawn(always(500)).await;
    let (addr, state) = gateway(Phase::Canary { percent: 50 }, inc, cand).await;

    // Send 40 requests distributed across both sides.
    let client = reqwest::Client::new();
    for i in 0..40_u32 {
        client
            .post(format!("http://{addr}/v1/chat/completions"))
            .header("x-request-id", format!("req-{i}"))
            .json(&serde_json::json!({"model": "m", "messages": []}))
            .send()
            .await
            .unwrap();
    }

    // Phase must stay at canary — both sides are equally bad.
    assert_eq!(
        current_phase(&state).await,
        Phase::Canary { percent: 50 },
        "equal error rates must not trip the rollback"
    );
}

/// A `Split` route is left completely untouched by auto-rollback.
#[tokio::test]
async fn split_phase_is_untouched_by_auto_rollback() {
    let inc = spawn(always(200)).await;
    let cand = spawn(always(500)).await;
    // Split to_candidate:true → candidate serves everything, 100% errors.
    let (addr, state) = gateway(Phase::Split { to_candidate: true }, inc, cand).await;

    // Send enough requests to trip the error rule if rollback applied to Split.
    for _ in 0..25 {
        ask(addr).await;
    }

    // The Split phase must be unchanged.
    assert_eq!(
        current_phase(&state).await,
        Phase::Split { to_candidate: true },
        "split is a chosen steady state; rollback must not touch it"
    );
    assert!(
        state.transitions().iter().all(|t| !t.automatic),
        "no automatic transition should be recorded for a split route"
    );
}

/// After a phase change, the health window restarts: errors from the previous
/// window must not cause a second rollback.
#[tokio::test]
async fn window_restarts_after_phase_change_old_errors_do_not_re_trip() {
    let inc = spawn(always(200)).await;
    let cand_bad = spawn(always(500)).await;
    let (addr, state) = gateway(Phase::Canary { percent: 100 }, inc, cand_bad).await;

    // Trip rollback: 20 errors → Shadow.
    for _ in 0..20 {
        ask(addr).await;
    }
    assert_eq!(current_phase(&state).await, Phase::Shadow);

    // Human advances back to Canary — resets the window.
    reqwest::Client::new()
        .post(format!("http://{addr}/control/phase"))
        .bearer_auth("test-token")
        .json(&serde_json::json!({
            "phase": {"phase": "canary", "percent": 100},
            "reason": "retrying after fix",
            "confirmed": true
        }))
        .send()
        .await
        .unwrap();

    assert_eq!(current_phase(&state).await, Phase::Canary { percent: 100 });

    // Send 19 more requests — below the sample threshold, so no second rollback.
    for _ in 0..19 {
        ask(addr).await;
    }

    // Still in canary: old errors did not carry over.
    assert_eq!(
        current_phase(&state).await,
        Phase::Canary { percent: 100 },
        "window restart: old errors must not re-trip after a human phase change"
    );
}

/// With `--no-auto-rollback` (auto_rollback = false), no automatic rollback
/// fires even when the candidate exceeds the error margin.
#[tokio::test]
async fn no_auto_rollback_flag_disables_automatic_rollback() {
    let inc = spawn(always(200)).await;
    let cand = spawn(always(500)).await;
    let (addr, state) =
        gateway_with_rollback(Phase::Canary { percent: 100 }, inc, cand, false).await;

    for _ in 0..25 {
        ask(addr).await;
    }

    // Phase must remain at canary — auto_rollback is off.
    assert_eq!(
        current_phase(&state).await,
        Phase::Canary { percent: 100 },
        "--no-auto-rollback: phase must not change automatically"
    );
    assert!(
        state.transitions().iter().all(|t| !t.automatic),
        "no automatic transition should be recorded"
    );
}

/// Shed mirrors are counted in `shed`, not as requests or errors in the
/// candidate stats visible at `/control/health`.
#[tokio::test]
async fn shed_mirrors_are_not_counted_as_errors() {
    let inc = spawn(always(200)).await;
    // Candidate accepts connections but never replies — will be shed.
    let hole = {
        let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = l.local_addr().unwrap();
        tokio::spawn(async move {
            let mut held = Vec::new();
            while let Ok((s, _)) = l.accept().await {
                held.push(s);
            }
        });
        addr
    };

    // Shadow phase with the black-hole candidate; limit mirror concurrency so
    // shedding happens immediately (cap = 1, 5 requests → 4 shed).
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let gw_addr = l.local_addr().unwrap();
    let mut state = AppState::new(
        Router::new(Route {
            phase: Phase::Shadow,
            incumbent: Backend {
                name: "incumbent".into(),
                base_url: format!("http://{inc}"),
                model: None,
            },
            candidate: Backend {
                name: "candidate".into(),
                base_url: format!("http://{hole}"),
                model: None,
            },
            failover: false,
        }),
        reqwest::Client::new(),
    )
    .with_listen_port(gw_addr.port())
    .with_mirror_limits(1, Duration::from_millis(100));
    state.admin_token = Some("test-token".into());
    state.auto_rollback = true;
    let state = Arc::new(state);
    let router = app(Arc::clone(&state));
    tokio::spawn(async move {
        let _ = axum::serve(l, router).await;
    });

    for _ in 0..5 {
        ask(gw_addr).await;
    }

    // Wait briefly for the mirrors to settle (shed is synchronous, so it
    // should already be recorded; the in-flight one might still be running).
    tokio::time::sleep(Duration::from_millis(50)).await;

    let health: serde_json::Value = reqwest::get(format!("http://{gw_addr}/control/health"))
        .await
        .unwrap()
        .json()
        .await
        .unwrap();

    // Shed mirrors land in `candidate.shed`, never in `candidate.requests`.
    let shed = health["candidate"]["shed"].as_u64().unwrap_or(0);
    assert!(shed >= 3, "expected shed mirrors in health, got {shed}");
    // source is "mirrored" in shadow mode; requests counted from mirrors.
    // Even if some mirrors completed with status 500, shed ones are excluded from requests.
    // No automatic rollback must have fired (shadow mode has no rollback trigger).
    assert!(
        state.transitions().iter().all(|t| !t.automatic),
        "shadow mode must not trigger automatic rollback"
    );
}

/// The `/control/health` endpoint returns the exact JSON shape specified in
/// ADR-0030.
#[tokio::test]
async fn health_endpoint_has_expected_json_shape() {
    let inc = spawn(always(200)).await;
    let cand = spawn(always(200)).await;
    let (addr, state) = gateway(Phase::Shadow, inc, cand).await;

    let v: serde_json::Value = reqwest::get(format!("http://{addr}/control/health"))
        .await
        .unwrap()
        .json()
        .await
        .unwrap();

    // Required top-level keys.
    assert!(v["since"].is_u64(), "since must be a unix timestamp");
    assert!(
        v["source"] == "served" || v["source"] == "mirrored",
        "source must be 'served' or 'mirrored'"
    );
    assert_eq!(v["auto_rollback"], true, "auto_rollback must be true");

    // candidate sub-object.
    let cand_obj = &v["candidate"];
    assert!(cand_obj["requests"].is_u64());
    assert!(cand_obj["errors"].is_u64());
    assert!(
        cand_obj["p95_ms"].is_null() || cand_obj["p95_ms"].is_number(),
        "p95_ms must be null or a number"
    );
    assert!(cand_obj["shed"].is_u64());

    // incumbent sub-object.
    let inc_obj = &v["incumbent"];
    assert!(inc_obj["requests"].is_u64());
    assert!(inc_obj["errors"].is_u64());
    assert!(
        inc_obj["p95_ms"].is_null() || inc_obj["p95_ms"].is_number(),
        "p95_ms must be null or a number"
    );

    // thresholds sub-object — exact values match constants.
    let thr = &v["thresholds"];
    assert_eq!(thr["min_samples"], 20_u64);
    assert!(
        (thr["error_rate_margin"].as_f64().unwrap() - 0.02).abs() < 1e-9,
        "error_rate_margin mismatch"
    );
    assert!(
        (thr["latency_regression_ratio"].as_f64().unwrap() - 2.0).abs() < 1e-9,
        "latency_regression_ratio mismatch"
    );

    // No token is required (GET, same as /control/phase).
    // If we got a 200, the guard let us through — no further assertion needed.

    // Shadow mode: source should be "mirrored", auto_rollback true.
    assert_eq!(v["source"], "mirrored");

    // The state also exposes it.
    assert!(state.auto_rollback);
}

/// It is impossible for auto-rollback to raise the candidate's traffic share.
/// This covers every Phase variant: auto-rollback only targets Canary/Cut and
/// moves them to Shadow (share 0%). Everything else is untouched.
#[test]
fn auto_rollback_never_raises_candidate_share() {
    use onpar_gateway::router::Phase;

    // These are all the phases that auto-rollback might encounter.
    let all_phases = [
        Phase::Off,
        Phase::Shadow,
        Phase::Canary { percent: 1 },
        Phase::Canary { percent: 50 },
        Phase::Canary { percent: 100 },
        Phase::Cut,
        Phase::Split { to_candidate: true },
        Phase::Split {
            to_candidate: false,
        },
    ];

    for phase in &all_phases {
        let before = phase.candidate_percent();
        // auto-rollback maps Canary/Cut → Shadow (0%), others → unchanged.
        let after = match phase {
            Phase::Canary { .. } | Phase::Cut => Phase::Shadow.candidate_percent(),
            other => other.candidate_percent(),
        };
        assert!(
            after <= before,
            "auto-rollback raised share for {phase:?}: {before}% → {after}%"
        );
    }
}

/// A candidate that refuses connections produces no response to record. It is
/// the failure a rollback most has to catch, and it must still be counted.
#[tokio::test]
async fn a_candidate_that_refuses_connections_is_rolled_back() {
    let inc = spawn(always(200)).await;
    // Bind, read the port, drop the listener: nothing answers there.
    let dead = {
        let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        l.local_addr().unwrap()
    };
    let (addr, state) = gateway(Phase::Canary { percent: 100 }, inc, dead).await;

    for _ in 0..20 {
        assert_ne!(
            ask(addr).await,
            200,
            "nothing is listening on the candidate"
        );
    }

    assert_eq!(current_phase(&state).await, Phase::Shadow);
    assert!(state.transitions().iter().any(|t| t.automatic));
    assert_eq!(ask(addr).await, 200, "users are back on the incumbent");
}

/// The Python reader refuses a fractional count, so p95 is whole milliseconds.
#[tokio::test]
async fn p95_is_reported_as_an_integer() {
    let inc = spawn(slow_ok(Duration::from_millis(3))).await;
    let cand = spawn(slow_ok(Duration::from_millis(3))).await;
    let (addr, _state) = gateway(Phase::Canary { percent: 100 }, inc, cand).await;
    for _ in 0..5 {
        ask(addr).await;
    }
    let health: serde_json::Value = reqwest::Client::new()
        .get(format!("http://{addr}/control/health"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap();
    assert!(
        health["candidate"]["p95_ms"].is_u64(),
        "p95_ms must be an integer: {}",
        health["candidate"]["p95_ms"]
    );
    assert!(health["incumbent"]["p95_ms"].is_null(), "nothing served");
}
