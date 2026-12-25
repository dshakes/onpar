# NVIDIA L40S on EKS, 2026-12-25

The first run of onpar on a datacenter GPU and a real cluster. One `g6e.xlarge`
node (L40S, 46 GB), Kubernetes 1.31, onpar 1.6.0 from PyPI, model
`Qwen/Qwen3.5-9B` at 32k context.

| File | What it records |
|---|---|
| `00`, `02` | `nvidia-smi` and `onpar fit` on the node: detection is right, the speed column is blank |
| `04` to `07` | the command `onpar run --dry-run` printed, and vLLM 0.35.0 starting on it: 17.57 GiB of weights against 9.0 GB planned, 4.92 full-length requests against 8 |
| `09`, `10` | `onpar measure` against vLLM: 44.7 tok/s on one stream; 44.5 / 161.9 / 588.0 / 1005.9 tok/s at 1 / 4 / 16 / 32 streams, no request outside the latency targets |
| `41` to `45` | the same on SGLang 1.0.1: 42.5 / 588.5 / 1003.7 tok/s at 1 / 16 / 32; KV is 32,742 bytes per token against 32,768 planned |
| `20` to `27` | `kubectl onpar nodes`, `fit`, `plan`; the operator's status; one chat request answered by the pod it created |
| `30`, `31` | the node with the GPU time-sliced four ways, and the plan's warning that memory is not isolated |

Found here and fixed in the same change: weights sized at 8 bits for engines
that load 16 ([ADR-0031](../../../adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md));
no speed estimate on a detected GPU; `kubectl onpar plan` crashing on flow-style
YAML; the controller hiding its errors; no probes, weights cache or Service on
the operator's Deployment.

Not recorded: any run of the fixed code on a GPU, more than one node, llm-d,
MIG or HAMi.
