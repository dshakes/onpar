//! llm-d backend — multi-node disaggregated serving with KV-cache-aware routing.
//!
//! Emits a Gateway API Inference Extension (GAIE) `InferencePool` and nothing else.
//! The model-server pods, the endpoint picker and the route are the user's to
//! supply, and the generated file says so. Disaggregation only pays off at scale,
//! so [`Runtime::supports`] refuses single-device hosts rather than producing a
//! config that is strictly worse than plain vLLM there.
//!
//! Fields verified 2026-12-23 against the CRD at GAIE v1.6.2:
//! <https://github.com/kubernetes-sigs/gateway-api-inference-extension/blob/v1.6.2/config/crd/bases/inference.networking.k8s.io_inferencepools.yaml>.
//! `inference.networking.k8s.io/v1` is the only `InferencePool` version it ships.
//! `InferenceModel` has had no CRD since v1.0.0, so none is emitted.

use crate::error::{Error, Result};
use crate::runtime::{Artifact, Feasibility, Runtime, RuntimePlan, Target, provenance, vllm::Vllm};
use crate::spec::{Accelerator, Hardware, ModelSpec, Workload};

/// Devices below which disaggregation costs more than it saves.
pub const MIN_DEVICES: u32 = 2;

/// Port vLLM listens on in the pods the pool selects.
const MODEL_SERVER_PORT: u16 = 8000;

/// Endpoint picker Service port: the default (`extProcPort`) in the llm-d router
/// chart v1.1.0, and the port in GAIE v1.6.2's own `InferencePool` example.
const ENDPOINT_PICKER_PORT: u16 = 9002;

/// The llm-d runtime.
#[derive(Debug, Default, Clone, Copy)]
pub struct LlmD;

impl LlmD {
    /// Construct.
    pub fn new() -> Self {
        Self
    }
}

impl Runtime for LlmD {
    fn name(&self) -> &'static str {
        "llm-d"
    }

    fn supports(&self, hw: &Hardware, model: &ModelSpec) -> Feasibility {
        if !matches!(hw.accelerator, Accelerator::Nvidia | Accelerator::Amd) {
            return Feasibility::No {
                reason: "llm-d requires CUDA or ROCm devices".into(),
            };
        }
        if hw.devices < MIN_DEVICES {
            return Feasibility::No {
                reason: format!(
                    "disaggregated prefill/decode needs at least {MIN_DEVICES} devices; \
                     on {} device(s) plain vLLM is faster and simpler",
                    hw.devices
                ),
            };
        }
        // Sizing is vLLM's: llm-d runs vLLM workers underneath.
        Vllm::new().supports(hw, model)
    }

    fn plan(&self, hw: &Hardware, model: &ModelSpec, wl: &Workload) -> Result<RuntimePlan> {
        if let Feasibility::No { reason } = self.supports(hw, model) {
            return Err(Error::RuntimePlan {
                runtime: "llm-d",
                reason,
            });
        }
        let mut plan = Vllm::new().plan(hw, model, wl)?;
        plan.rationale.push(format!(
            "llm-d across {} devices: prefill and decode scale independently, and the \
             endpoint picker routes on KV-cache locality rather than round-robin",
            hw.devices
        ));
        // Prefix sharing is what KV-aware routing exploits, so it is always on here.
        if !plan.prefix_caching {
            plan.prefix_caching = true;
            plan.rationale.push(
                "prefix caching forced on — KV-cache-aware routing has nothing to route on \
                 without it"
                    .into(),
            );
        }
        Ok(plan)
    }

    fn render(&self, plan: &RuntimePlan, target: Target) -> Result<Vec<Artifact>> {
        let span = tracing::info_span!("llmd_render", model = %plan.model.id, ?target);
        let _e = span.enter();
        if target != Target::Kubernetes {
            return Err(Error::RuntimePlan {
                runtime: "llm-d",
                reason: format!("llm-d is Kubernetes-only; {target:?} is not a valid target"),
            });
        }
        let name = super::vllm::k8s_name_for(&plan.model.id);
        Ok(vec![Artifact {
            path: "inferencepool.yaml".into(),
            contents: format!(
                "{}\
                 # Not in this file, and needed before the pool serves traffic:\n\
                 #   · the InferencePool CRD, from Gateway API Inference Extension v1.0.0 or later\n\
                 #   · model-server pods in this namespace labelled app: {name}, on port \
                 {MODEL_SERVER_PORT}\n\
                 #   · an endpoint picker behind a Service named {name}-epp, port \
                 {ENDPOINT_PICKER_PORT}. Until it\n\
                 #     answers, requests fail: failureMode defaults to FailClose\n\
                 #   · a Gateway, and an HTTPRoute whose backendRef is this InferencePool\n\
                 apiVersion: inference.networking.k8s.io/v1\n\
                 kind: InferencePool\nmetadata:\n  name: {name}\nspec:\n  \
                 selector:\n    matchLabels:\n      app: {name}\n  \
                 targetPorts:\n    - number: {MODEL_SERVER_PORT}\n  \
                 endpointPickerRef:\n    name: {name}-epp\n    \
                 port:\n      number: {ENDPOINT_PICKER_PORT}\n",
                provenance("llm-d", plan, "#"),
            ),
        }])
    }
}

#[cfg(test)]
#[allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
mod tests {
    use super::*;
    use crate::runtime::vllm::tests::{h100, model};
    use crate::spec::GIB;

    fn multi(devices: u32) -> Hardware {
        Hardware {
            devices,
            usable_bytes: 72 * GIB * u64::from(devices),
            ..h100()
        }
    }

    #[test]
    fn refuses_single_device_and_points_at_the_simpler_option() {
        let f = LlmD::new().supports(&multi(1), &model());
        assert!(!f.is_usable());
        assert!(f.reason().unwrap().contains("vLLM"), "{f:?}");
    }

    #[test]
    fn refuses_non_cuda() {
        let hw = Hardware {
            accelerator: Accelerator::Apple,
            ..multi(4)
        };
        assert!(!LlmD::new().supports(&hw, &model()).is_usable());
    }

    #[test]
    fn accepts_multi_device_and_explains_the_topology() {
        let p = LlmD::new()
            .plan(&multi(4), &model(), &Workload::default())
            .unwrap();
        assert!(p.rationale.iter().any(|r| r.contains("KV-cache")));
        assert_eq!(p.tensor_parallel, 4);
    }

    #[test]
    fn prefix_caching_is_forced_on_because_routing_depends_on_it() {
        let wl = Workload {
            prefix_share: 0.0,
            ..Workload::default()
        };
        let p = LlmD::new().plan(&multi(4), &model(), &wl).unwrap();
        assert!(p.prefix_caching);
        assert!(p.rationale.iter().any(|r| r.contains("forced on")));
    }

    fn rendered() -> String {
        let p = LlmD::new()
            .plan(&multi(4), &model(), &Workload::default())
            .unwrap();
        let mut arts = LlmD::new().render(&p, Target::Kubernetes).unwrap();
        assert_eq!(arts.len(), 1);
        arts.remove(0).contents
    }

    #[test]
    fn renders_exactly_the_v1_inferencepool() {
        // The whole object, not substrings: a stray or misplaced field is what
        // the API server rejects, and `contains` cannot see indentation.
        let c = rendered();
        let body: Vec<&str> = c.lines().filter(|l| !l.starts_with('#')).collect();
        assert_eq!(
            body.join("\n"),
            "apiVersion: inference.networking.k8s.io/v1\n\
             kind: InferencePool\n\
             metadata:\n\
             \x20 name: qwen3-32b\n\
             spec:\n\
             \x20 selector:\n\
             \x20   matchLabels:\n\
             \x20     app: qwen3-32b\n\
             \x20 targetPorts:\n\
             \x20   - number: 8000\n\
             \x20 endpointPickerRef:\n\
             \x20   name: qwen3-32b-epp\n\
             \x20   port:\n\
             \x20     number: 9002"
        );
    }

    #[test]
    fn emits_nothing_the_inference_extension_has_removed() {
        let c = rendered();
        for gone in [
            "inference.networking.x-k8s.io",
            "InferenceModel",
            "targetPortNumber",
            "extensionRef",
            "criticality",
        ] {
            assert!(!c.contains(gone), "{gone} no longer exists upstream:\n{c}");
        }
    }

    #[test]
    fn header_carries_provenance_and_names_what_the_user_must_supply() {
        let c = rendered();
        for want in [
            "Generated by onpar",
            "runs without onpar installed",
            "InferencePool CRD",
            "labelled app: qwen3-32b, on port 8000",
            "Service named qwen3-32b-epp, port 9002",
            "HTTPRoute",
        ] {
            assert!(c.contains(want), "missing {want:?}:\n{c}");
        }
    }

    #[test]
    fn refuses_non_kubernetes_targets_rather_than_emitting_nonsense() {
        let p = LlmD::new()
            .plan(&multi(4), &model(), &Workload::default())
            .unwrap();
        // Every non-Kubernetes target, from the canonical list — so a new
        // target added to the enum is covered here without anyone remembering.
        for t in Target::ALL.into_iter().filter(|t| *t != Target::Kubernetes) {
            assert!(
                LlmD::new().render(&p, t).is_err(),
                "{t:?} should be refused: llm-d is a Kubernetes-native stack"
            );
        }
    }
}
