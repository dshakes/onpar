# ADR-0027 — A fractional GPU is sized by what the pod will get, or not at all

**Status:** accepted · 2026-12-23

## Context

The node read understood whole cards, MIG, time-slicing and MPS. Other schemes
share a card too, and a `nvidia.com/gpu` count under them is not a count of
cards. What a pod gets depends on the scheme, and not every scheme says so
anywhere a node read can see.

## Decision

- **HAMi is sized** from the node annotation `hami.io/node-nvidia-register`: one
  entry per real card, with its memory. The generated pod requests its share
  with `nvidia.com/gpumem-percentage`, because without a memory request it gets
  a cluster default the node does not publish. A percentage, not MiB, because
  `memoryFactor` can change what a MiB request means. The share is the whole
  card, capped at `nvidia.com/gpu.memory` when HAMi overcommits. Isolation is
  soft. Anything else (MIG mode, mixed cards, no `gpu.memory` label, a count the
  cards do not explain) is refused.
- **DRA is refused.** Its devices are in ResourceSlices, not in node capacity.
  A node with GPU labels and no GPU resource used to read as a CPU node; it now
  says why it cannot be sized. Without those labels it is still
  indistinguishable from a CPU node.
- **KAI Scheduler and Run:ai fractions are refused** when the workload carries
  their annotations. The default KAI mode enforces no limit, and the mode is not
  published on nodes. Generated pods carry no such annotation and ask for whole
  GPUs.
- **MPS stays refused.** The per-pod limit is `gpu.memory / replicas`, but which
  total the engine sees under the device plugin is unverified, so no
  `--gpu-memory-utilization` value is known to be right.

## What this does not cover

Nothing here ran on a cluster or a GPU. Volcano vGPU, Koordinator, gpushare,
AMD and Intel sharing are not recognised. HAMi clusters that renamed their
resources are not either.

## Consequences

A HAMi pod takes whole cards, so onpar does not pack it beside others. Sizing to
a smaller share needs the workload to say which share, and a new CRD field.
