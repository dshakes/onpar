# Learn inference on your own numbers

There are two ways in, and they teach the same things.

- **[The interactive course](https://dshakes.github.io/onpar/learn/)**: sixteen short lessons in a browser. Each is a
  machine you operate. No technical background needed.
- **`onpar learn`**: the same ideas in your terminal, worked out for the machine you
  are sitting at.

## The run

<!-- run: learn-1 -->

The weight arithmetic is for a real catalogue model, and the memory is this
machine's. Run it on another machine and the lesson changes. No number is
hard-coded, and a roofline figure is labelled an estimate.

## The course, and the page that goes with each lesson

| Lesson | Written version |
|---|---|
| [1. What a model is](https://dshakes.github.io/onpar/learn/#model) | [memory](20-memory.md) |
| [2. Reading, then writing](https://dshakes.github.io/onpar/learn/#tokens) | [speed](25-speed.md) |
| [3. Where the memory goes](https://dshakes.github.io/onpar/learn/#memory) | [memory](20-memory.md) |
| [4. Smaller notes](https://dshakes.github.io/onpar/learn/#attention) | [memory](20-memory.md#four-ways-to-size-it-wrong) |
| [5. Fewer bits](https://dshakes.github.io/onpar/learn/#quantisation) | [quantisation](30-quantisation.md) |
| [6. What sets the speed](https://dshakes.github.io/onpar/learn/#speed) | [speed](25-speed.md) |
| [7. Serving a crowd](https://dshakes.github.io/onpar/learn/#batching) | [batching and caching](40-batching-and-caching.md) |
| [8. Three things called "the cache"](https://dshakes.github.io/onpar/learn/#caching) | [batching and caching](40-batching-and-caching.md) |
| [9. Guessing ahead](https://dshakes.github.io/onpar/learn/#drafting) | [speculative decoding](35-speculative-decoding.md) |
| [10. Engines, and sharing a GPU](https://dshakes.github.io/onpar/learn/#engines) | [engines](50-engines.md), [GPU sharing](55-gpu-sharing.md) |
| [11. Proving it, then moving](https://dshakes.github.io/onpar/learn/#proof) | [proving on par](60-proving-on-par.md) |
| [12. Agents that can't make things up](https://dshakes.github.io/onpar/learn/#agents) | [agents](65-agents.md) |
| [13. Before the model reached you](https://dshakes.github.io/onpar/learn/#training) | [training, adapters, chips and kernels](70-training-adapters-chips-kernels.md#should-you-train-one) |
| [14. One model, many adapters](https://dshakes.github.io/onpar/learn/#adapters) | [training, adapters, chips and kernels](70-training-adapters-chips-kernels.md#what-does-an-adapter-cost) |
| [15. TPUs and other chips](https://dshakes.github.io/onpar/learn/#accelerators) | [training, adapters, chips and kernels](70-training-adapters-chips-kernels.md#what-about-tpus-and-other-chips) |
| [16. Swapping the engine's inner parts](https://dshakes.github.io/onpar/learn/#kernels) | [training, adapters, chips and kernels](70-training-adapters-chips-kernels.md#can-you-swap-a-kernel) |

One more page has no lesson: [which optimisation applies to your kind of
work](45-use-cases.md).

## Five tracks, 36 lessons

`onpar learn` with no track prints this list.

**basics**, for anyone: how a model fits and what limits it.

1. What a model is in bytes (weights)
2. What context costs (KV cache)
3. Weights + KV + overhead vs usable memory
4. Why tok/s is memory bandwidth (roofline estimate)
5. What quantisation buys and costs
6. Why MoE is sized on total params (the dangerous error)
7. What 'proven on par' means (Wilson interval)

**intermediate**, for engineers: GQA, MLA, concurrency, speculative decoding.

1. GQA vs MHA and kv_heads
2. MLA and kv_lora_rank (the 64× overestimate)
3. Concurrency and the KV budget
4. Prefix caching and agent loops
5. Speculative decoding and high-batch limits
6. Chunked prefill / TTFT vs ITL budgets
7. Tool calling as a server problem
8. Teacher-forced step replay and judge intervals

**hardware**, for anyone choosing a machine: memory, bandwidth, what each box
runs.

1. Unified memory and VRAM are different budgets
2. Bandwidth is the ceiling on tokens per second
3. Usable memory is less than installed memory
4. What a 24 GB to 1 TB box can run
5. A TPU is sized per host, not per chip
6. A bigger model at q4 or a smaller one at q8?
7. What CPU-only really gets you

**serving**, for engineers choosing a stack: engines, settings, forks, native
config.

1. The engines onpar can configure, and what each is for
2. What onpar picks on this machine, and why
3. The settings, and the forks between engines
4. The config onpar writes runs without onpar
5. Tool calling is decided by the server
6. Continuous batching spends KV, not weights
7. What an engine cannot express

**hosting**, for teams deciding where it runs: rented, box, Kubernetes, cost,
cutover.

1. Run it here, rented, or managed
2. One box, tuned per host class, re-solved on arrival
3. On Kubernetes the operator sizes before it applies
4. The saving is a range, never a point
5. The gateway is in your path only while you migrate
6. Nothing leaves your machine, and nothing raw hits disk
7. The cutover ladder, and who may climb it

## The knobs that matter

- `onpar learn basics` walks one track. `onpar learn basics 3` opens one lesson.
- `--model MODEL_ID` uses another catalogue model as the worked example.
- `--no-quiz` shows each answer without asking the question first.
- `--json` returns lessons, figures, questions and answers for a program.
- Over MCP, `onpar_learn` returns the same lessons to an agent, read-only.

Next: [ten seconds to a fit](../start/20-ten-seconds.md), the same arithmetic as
a single command.
