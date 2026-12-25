//! Health window and automatic rollback gate (ADR-0030, decisions 1 and 2).
//!
//! Constants mirror `src/onpar/prove/gate.py` exactly — a cross-language test
//! compares them and fails if they drift.
//!
//! ## Cost per request on the hot path
//!
//! Each `record()` call that touches the candidate: O(1) amortised — a counter
//! increment and a bounded `Vec<u64>` push (no alloc after `DURATION_CAP` fills).
//! The `should_rollback` check sorts a clone of the duration vec: O(B log B) where
//! B ≤ `DURATION_CAP` (2 048). That is about 22 000 integer comparisons — well under
//! a microsecond — and only fires on candidate requests after the first 20 samples.
//! The latency test runs in `Phase::Off`, so the served-mode branch is never reached.

// ponytail: bounded Vec<u64>, sort at p95 query time. Add a Fenwick tree or
// streaming approximate if the sort ever shows up in a flame graph.

/// Minimum candidate requests before the error or latency rule may trip.
pub const MIN_HEALTH_SAMPLES: u64 = 20;
/// Excess error rate above the incumbent's that trips the error rule (2 percentage points).
pub const ERROR_RATE_MARGIN: f64 = 0.02;
/// Candidate-p95 / incumbent-p95 ratio that trips the latency rule.
pub const LATENCY_REGRESSION_RATIO: f64 = 2.0;

/// Maximum duration samples kept per side. After this the p95 is stable.
/// Requests kept per side. Health is judged on the most recent `WINDOW`
/// requests since the last phase change, not on every request since then: a
/// candidate that fails after a million good answers must trip as fast as one
/// that fails at once.
///
/// Calibration knob. At 512 the error rule needs about eleven failures over
/// the incumbent's rate; smaller trips sooner on less evidence.
pub const WINDOW: usize = 512;

/// One side's recent requests: `(duration_ms, is_error)`, oldest first.
#[derive(Debug, Default)]
pub struct SideStats {
    recent: std::collections::VecDeque<(u64, bool)>,
    /// Errors among `recent`, kept in step so the hot path does not rescan.
    errors: u64,
}

impl SideStats {
    /// Record one request, dropping the oldest once the window is full.
    pub fn add(&mut self, duration_ms: u64, is_error: bool) {
        if self.recent.len() >= WINDOW
            && let Some((_, was_error)) = self.recent.pop_front()
            && was_error
        {
            self.errors = self.errors.saturating_sub(1);
        }
        self.recent.push_back((duration_ms, is_error));
        if is_error {
            self.errors = self.errors.saturating_add(1);
        }
    }

    /// Requests in the window.
    pub fn requests(&self) -> u64 {
        self.recent.len() as u64
    }

    /// Errors in the window.
    pub fn errors(&self) -> u64 {
        self.errors
    }

    /// Nearest-rank p95 of the window's durations, or `None` when it is empty.
    /// Whole milliseconds: the Python reader refuses a fractional count.
    pub fn p95_ms(&self) -> Option<u64> {
        let mut sorted: Vec<u64> = self.recent.iter().map(|(d, _)| *d).collect();
        sorted.sort_unstable();
        let n = sorted.len();
        let rank = n.saturating_mul(95).div_ceil(100);
        sorted.get(rank.saturating_sub(1)).copied()
    }

    /// Error rate over the window; zero when it is empty.
    pub fn error_rate(&self) -> f64 {
        if self.recent.is_empty() {
            return 0.0;
        }
        #[allow(clippy::cast_precision_loss)]
        {
            self.errors as f64 / self.recent.len() as f64
        }
    }
}

/// A rolling health window that starts at the last phase change (or process start).
///
/// Reset on every phase change so stale errors from before a phase change cannot
/// re-trip the rollback after a human advances again.
pub struct HealthWindow {
    /// Unix-second wall clock when this window started.
    pub since_unix: u64,
    /// `"served"` when any route has candidate share > 0; `"mirrored"` otherwise.
    pub source: &'static str,
    /// Candidate-side stats for this window.
    pub candidate: SideStats,
    /// Incumbent-side stats for this window.
    pub incumbent: SideStats,
    /// Mirrors the gateway shed (over the in-flight cap).
    /// Not counted as requests or errors.
    pub shed: u64,
    /// Name of the candidate backend, used to identify candidate records.
    pub candidate_name: String,
}

impl HealthWindow {
    /// New window starting now.
    pub fn new(candidate_name: String, source: &'static str) -> Self {
        use std::time::{SystemTime, UNIX_EPOCH};
        Self {
            since_unix: SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|d| d.as_secs())
                .unwrap_or(0),
            source,
            candidate: SideStats::default(),
            incumbent: SideStats::default(),
            shed: 0,
            candidate_name,
        }
    }

    /// Whether the rollback threshold is tripped.
    ///
    /// Returns `false` when fewer than `MIN_HEALTH_SAMPLES` candidate requests
    /// are in the window. Only meaningful in served mode; callers skip it in
    /// mirrored mode since `record_mirror` does not trigger rollback.
    pub fn should_rollback(&self) -> bool {
        if self.candidate.requests() < MIN_HEALTH_SAMPLES {
            return false;
        }
        // Error rule: candidate rate exceeds incumbent rate by more than the margin.
        // Incumbent baseline is 0 when it has served nothing in this window.
        let inc_rate = self.incumbent.error_rate();
        if self.candidate.error_rate() > inc_rate + ERROR_RATE_MARGIN {
            return true;
        }
        // Latency rule: both sides must have MIN_HEALTH_SAMPLES and a positive incumbent p95.
        if self.incumbent.requests() >= MIN_HEALTH_SAMPLES
            && let (Some(cp95), Some(ip95)) = (self.candidate.p95_ms(), self.incumbent.p95_ms())
            && ip95 > 0
            && cp95 as f64 > LATENCY_REGRESSION_RATIO * ip95 as f64
        {
            return true;
        }
        false
    }

    /// A human-readable reason string for a rollback transition, capturing the
    /// stats at the moment of the decision.
    #[allow(clippy::cast_precision_loss)]
    pub fn rollback_reason(&self) -> String {
        let fmt = |p: Option<u64>| p.map_or_else(|| "none".to_owned(), |v| v.to_string());
        format!(
            "auto-rollback: candidate {}/{} errors ({:.1}%), p95={}ms; \
             incumbent {}/{} errors ({:.1}%), p95={}ms",
            self.candidate.errors(),
            self.candidate.requests(),
            self.candidate.error_rate() * 100.0,
            fmt(self.candidate.p95_ms()),
            self.incumbent.errors(),
            self.incumbent.requests(),
            self.incumbent.error_rate() * 100.0,
            fmt(self.incumbent.p95_ms()),
        )
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]
mod tests {
    use super::*;

    #[test]
    fn a_late_failure_trips_as_fast_as_an_early_one() {
        let mut w = window();
        for _ in 0..100_000 {
            w.candidate.add(1, false);
        }
        assert!(!w.should_rollback());
        let mut failures = 0;
        while !w.should_rollback() {
            w.candidate.add(1, true);
            failures += 1;
            assert!(
                failures < 20,
                "took {failures} failures after a long healthy run"
            );
        }
    }

    #[test]
    fn p95_is_whole_milliseconds_and_follows_recent_requests() {
        let mut w = window();
        for _ in 0..WINDOW {
            w.candidate.add(10, false);
        }
        assert_eq!(w.candidate.p95_ms(), Some(10));
        for _ in 0..WINDOW {
            w.candidate.add(900, false);
        }
        assert_eq!(
            w.candidate.p95_ms(),
            Some(900),
            "old fast samples must age out"
        );
        assert_eq!(w.candidate.requests(), WINDOW as u64);
    }

    fn window() -> HealthWindow {
        HealthWindow::new("cand".into(), "served")
    }

    #[test]
    fn below_min_samples_never_trips() {
        let mut w = window();
        for _ in 0..19 {
            w.candidate.add(1, true); // 100% errors, but < 20 samples
        }
        assert!(!w.should_rollback());
    }

    #[test]
    fn error_rule_trips_at_exactly_min_samples() {
        let mut w = window();
        for _ in 0..MIN_HEALTH_SAMPLES {
            w.candidate.add(1, true); // all errors
        }
        assert!(
            w.should_rollback(),
            "20 samples, 100% error rate should trip"
        );
    }

    #[test]
    fn equal_error_rates_do_not_trip() {
        let mut w = window();
        // Both sides: 10% error rate
        for _ in 0..MIN_HEALTH_SAMPLES {
            w.candidate.add(1, true);
        }
        for _ in 0..MIN_HEALTH_SAMPLES * 9 {
            w.candidate.add(1, false);
        }
        for _ in 0..MIN_HEALTH_SAMPLES {
            w.incumbent.add(1, true);
        }
        for _ in 0..MIN_HEALTH_SAMPLES * 9 {
            w.incumbent.add(1, false);
        }
        // cand_rate == inc_rate, not strictly greater by margin
        assert!(!w.should_rollback());
    }

    #[test]
    fn latency_rule_trips_when_ratio_exceeded_with_both_sides_sampled() {
        let mut w = window();
        for _ in 0..MIN_HEALTH_SAMPLES {
            w.candidate.add(100, false); // slow candidate
        }
        for _ in 0..MIN_HEALTH_SAMPLES {
            w.incumbent.add(10, false); // fast incumbent
        }
        // 100ms / 10ms = 10× > 2× threshold
        assert!(w.should_rollback());
    }

    #[test]
    fn latency_rule_needs_both_sides_sampled() {
        let mut w = window();
        // Only candidate sampled, not incumbent
        for _ in 0..MIN_HEALTH_SAMPLES {
            w.candidate.add(100, false);
        }
        assert!(
            !w.should_rollback(),
            "incumbent not sampled: latency rule must not fire"
        );
    }

    #[test]
    fn p95_on_sorted_input_gives_correct_rank() {
        let mut s = SideStats::default();
        for i in 1_u64..=100 {
            s.add(i, false);
        }
        // 100 samples: nearest-rank p95 = ceil(0.95 × 100) = 95 → index 94 → value 95
        assert_eq!(s.p95_ms(), Some(95));
    }

    #[test]
    fn p95_is_none_on_empty_side() {
        assert_eq!(SideStats::default().p95_ms(), None);
    }
}
