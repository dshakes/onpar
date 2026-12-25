# Second run on EKS, 2026-12-25: the fixed code on three GPU shapes

Run after [ADR-0031](../../../adr/0031-weights-are-sized-at-the-precision-the-engine-loads.md)
and the operator fixes, from the source tree at that commit. Kubernetes 1.37,
vLLM `latest` image of that day. Nodes: one L40S (46 GB), one L4 (23 GB), one
4x L4.

| File | What it records |
|---|---|
| `60` to `64` | L40S, `Qwen/Qwen3.5-9B` at 32k, concurrency 8. Planned 18.0 GB of weights and fraction 0.8; vLLM loaded 17.57 GiB and reported room for **15.02** full-length requests (the first run: 4.92 against 8 promised). 311 tok/s at 8 streams, 1,008 at 32 |
| `51` | The same model on the L4: refused before anything was applied, 22 GiB needed of 21 |
| `53` to `58` | `openai/gpt-oss-20b` on the L4 through the operator. Loaded 13.8 GiB against 10.9 GB planned; room for 2.38 requests against 2 promised. The pod turned Ready 9 seconds after the engine reported its cache. A chat request from another node answered through the Service |
| `59` | A context change rolled out on the single GPU: old pod removed, new one ready (`strategy: Recreate`) |
| `70` to `74` | 4x L4: the operator set `--tensor-parallel-size 4`; 4.45 GiB loaded per device; room for 13.33 requests against 8 promised; 54 / 357 / 881 tok/s at 1 / 8 / 32 streams |

Found here:

- The speed estimate was low on NVIDIA: 30 tok/s planned on the L40S, 44.5
  measured in the first run.
- gpt-oss weights read about 3 GiB under what loads.
- `70`: a cordoned, NotReady node was still counted as a candidate.

Not run: llm-d, MIG, HAMi, two replicas across nodes, SGLang on the fixed
sizing, AMD, TPU. AWS had no 4x L4 capacity in the first zone tried.
