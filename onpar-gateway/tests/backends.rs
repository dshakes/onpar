//! What the gateway sends to each backend, and what a bad backend can cost it.
//!
//! Two audit findings, each proved over real TCP against recording upstreams:
//! the client's credential went to the candidate (H2, ADR-0023), and a hung
//! candidate held one task and one socket per production request forever (M3).

#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use std::net::SocketAddr;
use std::sync::Arc;
use std::time::Duration;

use axum::http::HeaderMap;
use axum::response::IntoResponse;
use axum::{Router as AxumRouter, http::StatusCode};
use onpar_gateway::proxy::{AppState, app};
use onpar_gateway::router::{Backend, Phase, Route, Router};
use parking_lot::Mutex;

const CLIENT_KEY: &str = "Bearer sk-client-0000000000000000";
const CLIENT_X_API_KEY: &str = "sk-ant-client-000000000000";

/// The credential headers one upstream received, per request.
type Seen = Arc<Mutex<Vec<[Option<String>; 3]>>>;

/// An upstream on every path that records the credential headers it was sent.
async fn recording() -> (SocketAddr, Seen) {
    let seen: Seen = Arc::default();
    let s = Arc::clone(&seen);
    let router = AxumRouter::new().fallback(move |h: HeaderMap| {
        let s = Arc::clone(&s);
        async move {
            let get = |n: &str| h.get(n).map(|v| v.to_str().unwrap().to_owned());
            s.lock().push([
                get("authorization"),
                get("x-api-key"),
                get("anthropic-version"),
            ]);
            (
                StatusCode::OK,
                [(axum::http::header::CONTENT_TYPE, "application/json")],
                r#"{"choices":[{"message":{"content":"ok"}}]}"#,
            )
                .into_response()
        }
    });
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = l.local_addr().unwrap();
    tokio::spawn(async move {
        let _ = axum::serve(l, router).await;
    });
    (addr, seen)
}

/// Accepts connections and never answers — the M3 candidate.
async fn black_hole() -> SocketAddr {
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = l.local_addr().unwrap();
    tokio::spawn(async move {
        let mut held = Vec::new();
        while let Ok((sock, _)) = l.accept().await {
            held.push(sock);
        }
    });
    addr
}

fn backend(name: &str, at: SocketAddr) -> Backend {
    Backend {
        name: name.into(),
        base_url: format!("http://{at}"),
        model: None,
    }
}

async fn serve(state: AppState) -> (SocketAddr, Arc<AppState>) {
    let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = l.local_addr().unwrap();
    let state = Arc::new(state);
    let router = app(Arc::clone(&state));
    tokio::spawn(async move {
        let _ = axum::serve(l, router).await;
    });
    (addr, state)
}

fn route(phase: Phase, inc: SocketAddr, cand: SocketAddr, failover: bool) -> Router {
    Router::new(Route {
        incumbent: backend("incumbent", inc),
        candidate: backend("candidate", cand),
        phase,
        failover,
    })
}

/// One request on `path` carrying every kind of client credential.
async fn ask(gw: SocketAddr, path: &str) -> StatusCode {
    reqwest::Client::new()
        .post(format!("http://{gw}{path}"))
        .header("authorization", CLIENT_KEY)
        .header("x-api-key", CLIENT_X_API_KEY)
        .header("anthropic-version", "2023-06-01")
        .json(&serde_json::json!({"model": "m", "messages": []}))
        .send()
        .await
        .unwrap()
        .status()
}

async fn until(n: usize, seen: &Seen) -> Vec<[Option<String>; 3]> {
    for _ in 0..200 {
        if seen.lock().len() >= n {
            break;
        }
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    seen.lock().clone()
}

#[tokio::test]
async fn client_credentials_reach_the_incumbent_and_never_the_candidate() {
    let (inc, inc_seen) = recording().await;
    let (cand, cand_seen) = recording().await;
    let (gw, _) = serve(AppState::new(
        route(Phase::Shadow, inc, cand, false),
        reqwest::Client::new(),
    ))
    .await;

    for path in ["/v1/chat/completions", "/v1/messages"] {
        assert_eq!(ask(gw, path).await, 200, "{path}");
    }
    let client = [
        Some(CLIENT_KEY.to_owned()),
        Some(CLIENT_X_API_KEY.to_owned()),
        Some("2023-06-01".to_owned()),
    ];
    // The incumbent gets all three on both routes: x-api-key and
    // anthropic-version are how /v1/messages authenticates upstream.
    assert_eq!(until(2, &inc_seen).await, vec![client.clone(), client]);
    // The shadowed candidate gets none of them, and no credential at all
    // because it has none of its own.
    assert_eq!(until(2, &cand_seen).await, vec![[None, None, None]; 2]);
}

#[tokio::test]
async fn a_candidate_gets_only_its_own_key_whether_mirrored_or_served() {
    let (inc, inc_seen) = recording().await;
    let (cand, cand_seen) = recording().await;
    let (gw, st) = serve(
        AppState::new(
            route(Phase::Shadow, inc, cand, false),
            reqwest::Client::new(),
        )
        .with_candidate_key("cand-key-1")
        .unwrap(),
    )
    .await;
    let own = [Some("Bearer cand-key-1".to_owned()), None, None];

    // Mirrored.
    ask(gw, "/v1/chat/completions").await;
    assert_eq!(until(1, &cand_seen).await, vec![own.clone()]);

    // Served (cut over): still the candidate's key, never the client's.
    st.router.write().set_phase(None, Phase::Cut);
    ask(gw, "/v1/messages").await;
    assert_eq!(until(2, &cand_seen).await, vec![own.clone(), own]);
    assert_eq!(
        inc_seen.lock().len(),
        1,
        "cut over: the incumbent was not asked"
    );
}

#[tokio::test]
async fn a_fallback_to_the_incumbent_carries_the_clients_credentials() {
    // Failover only ever lands on the incumbent, which is the client's own
    // trust domain — the one backend that should see its key.
    let (inc, inc_seen) = recording().await;
    let dead: SocketAddr = "127.0.0.1:1".parse().unwrap();
    let r = route(Phase::Cut, inc, dead, true);
    let (gw, st) = serve(AppState::new(r, reqwest::Client::new())).await;
    assert_eq!(ask(gw, "/v1/chat/completions").await, 200);
    assert!(st.records()[0].failed_over);
    assert_eq!(until(1, &inc_seen).await[0][0].as_deref(), Some(CLIENT_KEY));
}

#[tokio::test]
async fn a_hung_candidate_is_timed_out_and_excess_mirrors_are_shed() {
    // The audit's proof: 50 requests against a black-holed candidate left 50
    // ESTABLISHED sockets and zero mirror records 45 s later. Now each mirror
    // is cut off by a total timeout, and past the in-flight cap new mirrors are
    // dropped and recorded as shed instead of queueing.
    let (inc, _) = recording().await;
    let hole = black_hole().await;
    let (gw, st) = serve(
        AppState::new(
            route(Phase::Shadow, inc, hole, false),
            reqwest::Client::new(),
        )
        .with_mirror_limits(2, Duration::from_millis(1500)),
    )
    .await;

    for _ in 0..5 {
        // The incumbent path is unaffected: every client request is answered.
        assert_eq!(ask(gw, "/v1/chat/completions").await, 200);
    }
    // Shedding is immediate; the two in flight are still waiting.
    let errors = |st: &AppState| {
        let mut e: Vec<String> = st
            .mirrors()
            .into_iter()
            .map(|m| m.error.unwrap_or_default())
            .collect();
        e.sort();
        e
    };
    assert_eq!(errors(&st), vec!["shed"; 3]);

    for _ in 0..100 {
        if st.mirrors().len() == 5 {
            break;
        }
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
    let e = errors(&st);
    assert_eq!(e.len(), 5, "the hung mirrors never finished: {e:?}");
    assert_eq!(&e[..3], ["shed"; 3]);
    assert!(
        e[3..].iter().all(|x| x.starts_with("timeout after 1500ms")),
        "{e:?}"
    );

    // Their slots are free again: the next mirror is attempted, not shed.
    ask(gw, "/v1/chat/completions").await;
    assert_eq!(
        st.mirrors().len(),
        5,
        "a sixth mirror was recorded at once, so it was shed"
    );
}
