# How can several workloads share one GPU?

The cluster says it has 80 GPUs. Why are there only 8 cards?

A small model can leave most of a card idle, so clusters divide cards. What
matters to you is **memory isolation**: whether anything stops a neighbour from
taking your memory.

| Scheme | What you get | Memory isolation |
|---|---|---|
| Whole GPU | the card is yours | nothing shares it |
| [MIG](https://docs.nvidia.com/datacenter/tesla/mig-user-guide/introduction.html) | the hardware cuts the card into slices | hard: the GPU enforces it |
| [MPS](https://github.com/NVIDIA/k8s-device-plugin/blob/v0.20.2/README.md) | processes run on the card together, each with a limit | soft: software enforces it |
| [Time-slicing](https://github.com/NVIDIA/k8s-device-plugin/blob/v0.20.2/README.md) | processes take turns | none |

## Why does the advertised count lie?

Kubernetes reports a count, never a size. With 10 time-slicing **replicas**, an
8-card node advertises `nvidia.com/gpu: 80`. Under MIG the count can mean
slices. Multiply 80 by one card's memory and you get capacity that does not
exist.

## One worked example

A node advertises 80 units, has 8 cards and uses 10 replicas. onpar reads the
labels, checks that 80 is no more than 8 times 10, and sizes against one card.
It does not add replicas together, because two of them can land on the same
card. It also writes this note: memory is not isolated, so the size is safe
only if you know what else runs there.

The logic is in `src/onpar/k8s/nodes.py`, which the Kubernetes operator uses. On
2026-12-25 it read a real L40S split into four time slices: it planned against one
card and printed the warning
([recording](../_runs/aws-l40s-2026-12-25/31-plan-timesliced.txt)). No pod was
placed on that node.

## What onpar does with each

| Node | onpar |
|---|---|
| whole GPU | sizes the cards, holding back 8% of memory for the engine |
| MIG | sizes one slice, from the memory label, never from the profile name |
| time-slicing | sizes one card and states that nothing isolates it |
| MPS | refuses. Which total the engine sees under the limit is unconfirmed, so no memory fraction can be derived |
| HAMi | sizes whole cards at the memory HAMi registers for each, and requests it natively; isolation is soft. Refuses a node whose cards differ or whose overcommit cannot be ruled out |
| DRA (Dynamic Resource Allocation) | refuses. A node read does not carry DRA devices, so there is nothing to size from |
| KAI or Run:ai fractions | refuses. The default mode limits no memory, and the mode is not published on nodes |
| labels that do not add up | refuses the node |

The HAMi, DRA and KAI rows are in
[ADR-0027](../../adr/0027-fractional-gpus-are-sized-by-the-request.md). Those
three and MIG have not run on a real cluster.

One more trap: the memory label is documented in MiB, and some versions write
bytes. onpar infers the unit from the size of the number and says so.

## What it does not do

onpar does not create, resize or schedule any of these schemes. It reads what
the cluster publishes. `onpar fit` on your own machine does not look at a
cluster at all. Other sharing systems are not covered on this page.

Next: [proving the model is on par](60-proving-on-par.md).
