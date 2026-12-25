//! The control surface — the only thing that moves production traffic.
//!
//! M9's gate decides *what* should happen. This is *how* it happens, and it is
//! the single most consequential endpoint in the product: a request here changes
//! which model answers real users.
//!
//! ## The asymmetry, enforced a second time
//!
//! The Python gate already knows that a rollback may be automatic and an advance
//! may not. This module does not trust it. It re-derives the same rule from the
//! only thing it can verify — the numbers:
//!
//! - **De-escalation** (candidate share goes down, or stays) is accepted. It is
//!   the safe direction, and the one that must work at 3am with nobody watching.
//! - **Escalation** (candidate share goes up) is **refused unless the request
//!   says a human confirmed it.** Not because the gate is untrustworthy, but
//!   because "the automation had a bug" must not be a way for traffic to end up
//!   somewhere nobody chose.
//!
//! Two independent implementations of one rule is not duplication here. It is
//! the difference between a policy and a guarantee: the Python side can be
//! wrong, rewritten, or bypassed entirely, and traffic still cannot escalate
//! without something explicitly claiming a human said so.
//!
//! ## Who may call it (ADR-0023)
//!
//! Loopback binding is not authentication: any local process can connect, and
//! a web page whose hostname rebinds to 127.0.0.1 becomes same-origin with the
//! gateway. So, in front of every route, [`guard`]:
//!
//! - refuses a `Host` that is not `127.0.0.1`, `localhost` or `[::1]` on the
//!   bound port (421) — a rebound page sends its own hostname;
//! - refuses a state-changing `/control` request whose `Origin` is present and
//!   is not that same host (403);
//! - requires the admin token on every state-changing `/control` request (401).
//!   There is no open mode: with `ONPAR_ADMIN_TOKEN` unset the binary generates
//!   a token and writes it to an owner-only file, and an [`AppState`] with no
//!   token refuses every such request.
//!
//! Reads (`GET /control/phase`, `/control/history`) need no token; they move
//! nothing, and the `Host` check keeps them away from other origins.

use std::path::Path;
use std::sync::Arc;

use axum::Json;
use axum::extract::{Request, State};
use axum::http::{HeaderMap, Method, StatusCode, header};
use axum::middleware::Next;
use axum::response::{IntoResponse, Response};

use crate::proxy::AppState;
use crate::router::Phase;

/// Environment variable holding the shared secret, when one is in use.
pub const TOKEN_ENV: &str = "ONPAR_ADMIN_TOKEN";

/// A requested phase change.
#[derive(Debug, Clone, serde::Deserialize)]
pub struct PhaseChange {
    /// Cluster to change, or `None` for the default route.
    #[serde(default)]
    pub cluster: Option<String>,
    /// Phase to move to.
    pub phase: Phase,
    /// Why. Required, and stored — a traffic change with no recorded reason is
    /// an incident with no explanation waiting to happen.
    pub reason: String,
    /// Whether a human confirmed this. Only consulted when the change would
    /// escalate; ignored otherwise, so a rollback never needs it.
    #[serde(default)]
    pub confirmed: bool,
}

/// One applied change, kept so "who moved traffic, and why" has an answer.
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct Transition {
    /// Cluster affected, or `None` for the default route.
    pub cluster: Option<String>,
    /// Phase before.
    pub from: Phase,
    /// Phase after.
    pub to: Phase,
    /// Candidate traffic share before and after, which is what actually matters.
    pub from_percent: u8,
    /// See `from_percent`.
    pub to_percent: u8,
    /// Reason given by the caller.
    pub reason: String,
    /// Whether the caller claimed human confirmation.
    pub confirmed: bool,
    /// Whether this transition was applied automatically by the gateway's own
    /// health gate, as opposed to a human posting to `/control/phase`.
    #[serde(default)]
    pub automatic: bool,
    /// Unix seconds. Wall clock, because this is read alongside external logs.
    pub at: u64,
}

impl Transition {
    /// Whether this moved more traffic onto the candidate.
    pub fn escalation(&self) -> bool {
        self.to_percent > self.from_percent
    }
}

/// Why a change was refused.
#[derive(Debug, thiserror::Error)]
pub enum ControlError {
    /// The shared secret was missing or wrong.
    #[error("missing or invalid admin token")]
    Unauthorised,
    /// The change would escalate without a human having confirmed it.
    #[error(
        "this raises candidate traffic from {from}% to {to}% — an escalation \
         needs `confirmed: true`, which only a human may set. De-escalations \
         and rollbacks do not."
    )]
    UnconfirmedEscalation {
        /// Candidate share now.
        from: u8,
        /// Candidate share requested.
        to: u8,
    },
    /// The reason was blank.
    #[error("a phase change must carry a reason")]
    NoReason,
}

impl IntoResponse for ControlError {
    fn into_response(self) -> Response {
        let status = match self {
            Self::Unauthorised => StatusCode::UNAUTHORIZED,
            Self::UnconfirmedEscalation { .. } => StatusCode::FORBIDDEN,
            Self::NoReason => StatusCode::BAD_REQUEST,
        };
        let body = serde_json::json!({
            "error": { "message": self.to_string(), "type": "control_error" }
        });
        (status, Json(body)).into_response()
    }
}

/// Read the configured token once, at startup.
///
/// Deliberately not read per-request: a security decision that depends on
/// mutable process state can change under a running server, and the operator
/// would have no way to know which requests saw which value.
pub fn token_from_env() -> Option<String> {
    std::env::var(TOKEN_ENV).ok().filter(|t| !t.is_empty())
}

/// Generate a fresh admin token and write it to `path`, owner-only.
///
/// For when `ONPAR_ADMIN_TOKEN` is unset: the control surface has no open mode,
/// so something has to hold a token, and a file only the operator can read is
/// the local-first answer. Rotated on every start — a stale file from an old
/// run is removed first (the link itself, if it is one) and the new one created
/// with `create_new` at mode 0600, so it is never readable by anyone else, even
/// briefly. The caller logs the path; the token itself is never logged.
///
/// # Errors
/// Any filesystem failure removing the old file or creating the new one.
pub fn create_token_file(path: &Path) -> std::io::Result<String> {
    use chacha20poly1305::aead::{OsRng, rand_core::RngCore};
    use std::fmt::Write as _;

    let _span = tracing::info_span!("admin_token", path = %path.display()).entered();
    let mut raw = [0u8; 32];
    OsRng.fill_bytes(&mut raw);
    let token = raw.iter().fold(String::with_capacity(64), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    });
    match std::fs::remove_file(path) {
        Ok(()) => {}
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
        Err(e) => return Err(e),
    }
    crate::capture::store::create_private(path, token.as_bytes())?;
    Ok(token)
}

/// Whether `authority` (a `Host` value) names this gateway on loopback.
///
/// The hostname must be `127.0.0.1`, `localhost` or `[::1]`. When the bound
/// port is known the port must match it too (absent means 80); an embedder
/// that never said which port it bound gets the hostname check alone.
fn loopback_authority(authority: &str, port: Option<u16>) -> bool {
    let (host, rest) = match authority.strip_prefix('[') {
        Some(v6) => match v6.split_once(']') {
            Some(("::1", rest)) => ("::1", rest),
            _ => return false,
        },
        None => match authority.find(':') {
            Some(i) => authority.split_at(i),
            None => (authority, ""),
        },
    };
    if !(host == "127.0.0.1" || host.eq_ignore_ascii_case("localhost") || host == "::1") {
        return false;
    }
    let got = match rest {
        "" => None,
        r => match r.strip_prefix(':').and_then(|p| p.parse::<u16>().ok()) {
            Some(p) => Some(p),
            None => return false,
        },
    };
    port.is_none_or(|want| got.unwrap_or(80) == want)
}

/// The gate in front of every route. See the module docs and ADR-0023.
pub async fn guard(State(st): State<Arc<AppState>>, req: Request, next: Next) -> Response {
    let authority = req
        .headers()
        .get(header::HOST)
        .and_then(|v| v.to_str().ok())
        .or_else(|| req.uri().authority().map(|a| a.as_str()));
    let Some(authority) = authority.filter(|a| loopback_authority(a, st.listen_port)) else {
        tracing::warn!(
            host = authority.unwrap_or(""),
            path = req.uri().path(),
            "refused a request for a host other than this gateway"
        );
        return refuse(StatusCode::MISDIRECTED_REQUEST, "host is not this gateway");
    };

    let changes_state = req.method() != Method::GET && req.method() != Method::HEAD;
    if changes_state && req.uri().path().starts_with("/control") {
        if let Some(origin) = req.headers().get(header::ORIGIN) {
            let same = origin
                .to_str()
                .ok()
                .and_then(|o| o.strip_prefix("http://"))
                .is_some_and(|o| o == authority);
            if !same {
                tracing::warn!(
                    path = req.uri().path(),
                    "refused a cross-origin control request"
                );
                return refuse(StatusCode::FORBIDDEN, "cross-origin control request");
            }
        }
        if !authorised(req.headers(), st.admin_token.as_deref()) {
            tracing::warn!(
                path = req.uri().path(),
                "refused a control request without a valid token"
            );
            return ControlError::Unauthorised.into_response();
        }
    }
    next.run(req).await
}

fn refuse(status: StatusCode, why: &str) -> Response {
    let body = serde_json::json!({ "error": { "message": why, "type": "control_error" } });
    (status, Json(body)).into_response()
}

/// Check the shared secret. `None` means none is configured, which refuses
/// everything: there is no open mode — see the module note.
///
/// Comparison is length-then-bytes rather than `==` on `str`. The timing signal
/// on a short token is small, but "small" is not a reason to hand it over.
fn authorised(headers: &HeaderMap, want: Option<&str>) -> bool {
    let Some(want) = want else {
        return false;
    };
    let got = headers
        .get(header::AUTHORIZATION)
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.strip_prefix("Bearer "))
        .unwrap_or_default();
    got.len() == want.len()
        && got
            .bytes()
            .zip(want.bytes())
            .fold(0u8, |acc, (a, b)| acc | (a ^ b))
            == 0
}

/// Current phase of every route.
pub async fn get_phase(State(st): State<Arc<AppState>>) -> Json<serde_json::Value> {
    let routes: Vec<_> = st
        .router
        .read()
        .phases()
        .into_iter()
        .map(|(cluster, phase)| {
            serde_json::json!({
                "cluster": cluster,
                "phase": phase,
                "candidate_percent": phase.candidate_percent(),
                "transitional": phase.is_transitional(),
            })
        })
        .collect();
    Json(serde_json::json!({ "routes": routes }))
}

/// Apply a phase change.
///
/// # Errors
/// [`ControlError::Unauthorised`], [`ControlError::NoReason`], or
/// [`ControlError::UnconfirmedEscalation`] — see the module docs for the last.
pub async fn set_phase(
    State(st): State<Arc<AppState>>,
    headers: HeaderMap,
    Json(change): Json<PhaseChange>,
) -> Result<Json<Transition>, ControlError> {
    if !authorised(&headers, st.admin_token.as_deref()) {
        return Err(ControlError::Unauthorised);
    }
    if change.reason.trim().is_empty() {
        return Err(ControlError::NoReason);
    }

    // Held across the read-compare-write so two concurrent changes cannot both
    // observe the old percent and both conclude they are de-escalating.
    let mut router = st.router.write();
    let from = router.route_for(change.cluster.as_deref()).phase.clone();
    let (from_pct, to_pct) = (from.candidate_percent(), change.phase.candidate_percent());

    if to_pct > from_pct && !change.confirmed {
        tracing::warn!(
            cluster = change.cluster.as_deref().unwrap_or("default"),
            from = from_pct,
            to = to_pct,
            reason = %change.reason,
            "refused an unconfirmed escalation"
        );
        return Err(ControlError::UnconfirmedEscalation {
            from: from_pct,
            to: to_pct,
        });
    }

    router.set_phase(change.cluster.as_deref(), change.phase.clone());
    drop(router);

    // Reset the health window so errors from before this phase change cannot
    // re-trip the rollback after a human advances again (ADR-0030).
    st.reset_health_window();

    let t = Transition {
        cluster: change.cluster,
        from,
        to: change.phase,
        from_percent: from_pct,
        to_percent: to_pct,
        reason: change.reason,
        confirmed: change.confirmed,
        automatic: false,
        at: std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0),
    };
    // At `warn` deliberately. This is rare, consequential, and the line an
    // operator greps for first when asking why the model changed.
    tracing::warn!(
        cluster = t.cluster.as_deref().unwrap_or("default"),
        from = t.from_percent,
        to = t.to_percent,
        confirmed = t.confirmed,
        reason = %t.reason,
        "phase changed"
    );
    st.record_transition(t.clone());
    Ok(Json(t))
}

/// Every phase change this process has applied.
pub async fn history(State(st): State<Arc<AppState>>) -> Json<Vec<Transition>> {
    Json(st.transitions())
}

/// Health of the candidate (and incumbent) since the last phase change.
///
/// No token required — same access level as `GET /control/phase`.
/// The JSON contract is specified in ADR-0030 and must not change without
/// updating the Python client in `src/onpar/migrate.py`.
pub async fn get_health(State(st): State<Arc<AppState>>) -> Json<serde_json::Value> {
    use crate::health::{ERROR_RATE_MARGIN, LATENCY_REGRESSION_RATIO, MIN_HEALTH_SAMPLES};

    // Determine source from the current router state (not from the window, so
    // the field reflects the live phase even if the window was just reset).
    let source = {
        let r = st.router.read();
        if r.phases().iter().any(|(_, p)| p.candidate_percent() > 0) {
            "served"
        } else {
            "mirrored"
        }
    };

    let (since, cand_req, cand_err, cand_p95, shed, inc_req, inc_err, inc_p95) = {
        let h = st.health.lock();
        (
            h.since_unix,
            h.candidate.requests(),
            h.candidate.errors(),
            h.candidate.p95_ms(),
            h.shed,
            h.incumbent.requests(),
            h.incumbent.errors(),
            h.incumbent.p95_ms(),
        )
    };

    Json(serde_json::json!({
        "since": since,
        "source": source,
        "candidate": {
            "requests": cand_req,
            "errors":   cand_err,
            "p95_ms":   cand_p95,
            "shed":     shed
        },
        "incumbent": {
            "requests": inc_req,
            "errors":   inc_err,
            "p95_ms":   inc_p95
        },
        "auto_rollback": st.auto_rollback,
        "thresholds": {
            "min_samples":               MIN_HEALTH_SAMPLES,
            "error_rate_margin":         ERROR_RATE_MARGIN,
            "latency_regression_ratio":  LATENCY_REGRESSION_RATIO
        }
    }))
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]
mod tests {
    use super::*;

    #[test]
    fn escalation_is_computed_from_share_not_phase_name() {
        // `Canary { percent: 5 }` → `Canary { percent: 50 }` is an escalation
        // even though the phase name did not change, and `Cut` → `Shadow` is a
        // de-escalation even though both are "a phase". Only the number knows.
        let t = |from: Phase, to: Phase| Transition {
            cluster: None,
            from_percent: from.candidate_percent(),
            to_percent: to.candidate_percent(),
            from,
            to,
            reason: "t".into(),
            confirmed: false,
            automatic: false,
            at: 0,
        };
        assert!(t(Phase::Canary { percent: 5 }, Phase::Canary { percent: 50 }).escalation());
        assert!(!t(Phase::Cut, Phase::Shadow).escalation());
        assert!(
            !t(Phase::Cut, Phase::Cut).escalation(),
            "no move is no escalation"
        );
        assert!(t(Phase::Shadow, Phase::Canary { percent: 1 }).escalation());
        // Shadow serves nothing, so Off → Shadow moves no traffic.
        assert!(!t(Phase::Off, Phase::Shadow).escalation());
    }

    #[test]
    fn a_bearer_token_is_always_required() {
        let mut h = HeaderMap::new();
        assert!(
            !authorised(&h, None),
            "no token configured must refuse, not open the endpoint"
        );

        assert!(!authorised(&h, Some("s3cret")), "must demand the token");
        h.insert(header::AUTHORIZATION, "Bearer wrong".parse().unwrap());
        assert!(!authorised(&h, Some("s3cret")));
        h.insert(header::AUTHORIZATION, "Bearer s3cre".parse().unwrap());
        assert!(!authorised(&h, Some("s3cret")), "a prefix is not a match");
        h.insert(header::AUTHORIZATION, "Bearer s3crett".parse().unwrap());
        assert!(
            !authorised(&h, Some("s3cret")),
            "a superstring is not either"
        );
        h.insert(header::AUTHORIZATION, "Bearer s3cret".parse().unwrap());
        assert!(authorised(&h, Some("s3cret")));
        assert!(
            !authorised(&h, None),
            "a token is not valid against no token"
        );
    }

    #[test]
    fn an_empty_env_token_is_treated_as_unset_rather_than_as_the_password() {
        // `ONPAR_ADMIN_TOKEN=` is what a shell exports when the value it was
        // meant to hold was itself empty. Accepting "" as the secret would make
        // every unauthenticated request valid while looking configured. Unset
        // in turn refuses — it never opens the endpoint.
        assert!(!authorised(&HeaderMap::new(), None));
    }

    #[test]
    fn only_loopback_on_the_bound_port_is_this_gateway() {
        let p = Some(8787);
        for ok in [
            "127.0.0.1:8787",
            "localhost:8787",
            "LOCALHOST:8787",
            "[::1]:8787",
        ] {
            assert!(loopback_authority(ok, p), "{ok}");
        }
        for bad in [
            "attacker.example:8787",
            "attacker.example",
            "127.0.0.1:8788",
            "127.0.0.1",
            "localhost.:8787",
            "127.0.0.1.attacker.example:8787",
            "[::2]:8787",
            "[::1",
            "127.0.0.1:",
            "127.0.0.1:x",
            "0.0.0.0:8787",
            "",
        ] {
            assert!(!loopback_authority(bad, p), "{bad}");
        }
        assert!(
            loopback_authority("localhost", Some(80)),
            "no port means 80"
        );
        assert!(
            loopback_authority("127.0.0.1:1234", None),
            "port unknown: host only"
        );
        assert!(!loopback_authority("evil.example:1234", None));
    }

    #[cfg(unix)]
    #[test]
    fn a_generated_token_file_is_owner_only_and_rotated() {
        use std::os::unix::fs::PermissionsExt;
        let d = tempfile::tempdir().unwrap();
        let p = d.path().join("gw.admin-token");
        let a = create_token_file(&p).unwrap();
        assert_eq!(a.len(), 64);
        assert_eq!(std::fs::read_to_string(&p).unwrap(), a);
        let mode = std::fs::metadata(&p).unwrap().permissions().mode();
        assert_eq!(mode & 0o777, 0o600);
        let b = create_token_file(&p).unwrap();
        assert_ne!(a, b, "each start gets a fresh token");
        assert_eq!(std::fs::read_to_string(&p).unwrap(), b);
    }
}
