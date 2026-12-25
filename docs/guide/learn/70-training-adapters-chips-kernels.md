# Training, adapters, other chips and kernels

Four topics that sit beside running a model. Each has a lesson you can operate.

## Should you train one?

**[Try it: collect enough examples](https://dshakes.github.io/onpar/learn/#training)**

A model is made in two steps. **Pre-training** teaches it language. **Post-training**
teaches it to answer. Then the numbers are frozen, and running it is called
**inference**. onpar only does the last part. It never trains a model.

It can say when training might be worth trying. `src/onpar/posttrain.py` reads a
receipt and compares each task with the bar:

| How far below the bar | What it suggests |
|---|---|
| up to 5 points | change the prompt |
| up to 35 points, with 200 or more captured answers | a LoRA adapter |
| more, or too few answers | stay on the model you pay for |

Those cut-offs are judgements, not measurements. This is a Python API, with no
command yet ([example output](../_runs/learn-posttrain.txt), on made-up scores).

## What does an adapter cost?

**[Try it: serve eight teams](https://dshakes.github.io/onpar/learn/#adapters)**

A **LoRA adapter** is a small add-on that adjusts a model. One copy of the model
stays in memory, with many adapters beside it. For a layer of `d` by `d` numbers,
rank `r` adds `2 x d x r`. At `d` = 4,096 and `r` = 16 that is 0.8% of the layer.

The setting to watch is adapters **per batch**. vLLM starts at 1, so requests for
different adapters take turns. onpar sets it to the smaller of your adapters and
your requests at once ([example flags](../_runs/learn-lora.txt)).

## What about TPUs and other chips?

**[Try it: find a TPU that holds a 70B model](https://dshakes.github.io/onpar/learn/#accelerators)**

The memory arithmetic is the same on every chip. What changes is how much memory you
can reach and which engines run there. onpar sizes a TPU by its host: 8 chips for
v5e and v6e, 4 for v5p. A model too big for one host is refused.

`onpar where llama-3.3-70b --context 32k` lists the hardware that holds a model
([recording](../_runs/where-70b.txt)). onpar has never run on a TPU. Those rows come
from published specifications.

## Can you swap a kernel?

**[Try it: prove a kernel](https://dshakes.github.io/onpar/learn/#kernels)**

A **kernel** is the small program that does the sums on the chip. A new one can be
quicker. It can also change the answers.

`onpar kernel NAME` writes a vLLM plugin package and a `PROVING.md` with the steps to
check it ([recording](../_runs/kernel.txt)). If the author says the output is
identical, one differing token fails it. If not, it must pass the same test as a new
model.

Back to [the curriculum](10-curriculum.md).
