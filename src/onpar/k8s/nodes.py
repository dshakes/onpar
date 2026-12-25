"""Turn real cluster nodes into hardware the solver understands.

`onpar fit` sizes against the machine it is running on. In a cluster that is
the wrong machine — you are on a laptop, and the model has to fit on a node you
have never logged into. This reads what the cluster already knows.

## Where the numbers come from

Kubernetes itself reports **counts**, not capacities: `nvidia.com/gpu: 8` says
how many, never how big. GPU memory arrives as a *label*, published by NVIDIA's
GPU Feature Discovery, and TPU topology likewise from GKE's own labels.

That indirection is why this file exists rather than being three lines inline.

## The bug that would silently ruin every estimate

`nvidia.com/gpu.memory` is documented in MiB — an A100-40GB reports `40537`,
matching `nvidia-smi` exactly. **Some versions emit raw bytes instead**
(`42505273344` for the same card), because with MIG strategy `none` the value
comes straight from `nvmlDeviceGetMemoryInfo`.

A tool that assumed MiB would read that node as having 42 *petabytes* of GPU
memory and cheerfully declare that every model fits. So the unit is inferred
from magnitude and the inference is stated: no accelerator has a billion MiB of
memory, so anything above that threshold is bytes.

## A count of GPUs is not a count of cards

Under NVIDIA time-slicing with 10 replicas, an 8-card node advertises
`nvidia.com/gpu: 80`. Under MIG the same resource counts slices. Either way, the
number times the card's memory is capacity that does not exist. The sharing
scheme is published in labels, so [`_nvidia`] reads those, cross-checks the
advertised count against them, and refuses the node when the two disagree.

## Schemes beyond NVIDIA's device plugin (ADR-0027)

- **HAMi** publishes its real cards in a node annotation and enforces what a pod
  asks for, so it is sized, and the request is emitted ([`_hami`]).
- **DRA** devices are in ResourceSlices, which a node read does not carry. A node
  with GPU labels and no GPU resource is refused, not called a CPU node.
- **KAI Scheduler / Run:ai fractions** are pod annotations. The memory limit
  depends on a cluster setting no node publishes, so a fraction is refused
  ([`fraction_refusal`]).

Sources, checked 2026-07-27:
- <https://github.com/NVIDIA/k8s-device-plugin/blob/main/docs/gpu-feature-discovery/README.md>
- <https://github.com/NVIDIA/gpu-feature-discovery/issues/26> (the bytes bug)
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from dataclasses import dataclass, field

from onpar.hardware import Hardware

__all__ = [
    "BYTES_THRESHOLD_MIB",
    "GPU_MEMORY_LABEL",
    "GPU_PRODUCT_LABEL",
    "HAMI_MEMORY_PERCENTAGE_RESOURCE",
    "HAMI_REGISTER_ANNOTATION",
    "MEMORY_ISOLATION",
    "Node",
    "demo",
    "fraction_refusal",
    "from_json",
    "read_cluster",
]

#: Label carrying per-GPU memory. Units are MiB — usually.
GPU_MEMORY_LABEL = "nvidia.com/gpu.memory"
#: Label carrying the GPU product name, e.g. `A100-SXM4-40GB`.
GPU_PRODUCT_LABEL = "nvidia.com/gpu.product"
#: The resources NVIDIA's device plugin advertises: whole cards (or, under MIG
#: strategy `single`, slices), and one resource per slice type under `mixed`.
#: `.shared` is what `renameByDefault: true` appends.
_NVIDIA_RESOURCE = re.compile(r"(?P<base>nvidia\.com/(?:gpu|mig-.+?))(?P<shared>\.shared)?")

#: Whether anything stops a neighbour on the same card taking this pod's memory.
#: `hard` is enforced by the GPU itself, `soft` by software, `none` by nothing.
#:
#: `mps` and `time-slicing` are values of `nvidia.com/gpu.sharing-strategy`.
#: `hami` is soft because HAMi-core is a user-space CUDA hook that a container
#: can switch off (`CUDA_DISABLE_CONTROL=true`); it is not a security boundary.
#: That label and `.count`, `.memory`, `.product` and `.replicas` are written per
#: resource (`nvidia.com/gpu.*`, `nvidia.com/mig-<profile>.*`). `.count` is
#: physical and `.replicas` is the multiplier per device; the docs table calls it
#: a total, but `getReplicas` in the source does not.
#:
#: Sources, checked 2026-12-23, NVIDIA/k8s-device-plugin at tag v0.20.2:
#: - time-slicing, mps: README.md, "Shared Access to GPUs"
#: - label keys: internal/lm/resource.go, internal/lm/mig-strategy.go
#: - strategy values: api/config/v1/sharing.go
#: - mig: docs.nvidia.com/datacenter/tesla/mig-user-guide/introduction.html
MEMORY_ISOLATION = {"mig": "hard", "mps": "soft", "time-slicing": "none", "hami": "soft"}

#: HAMi's per-node inventory: a JSON list, one object per physical card, with
#: `devmem` in MiB (already multiplied by `deviceMemoryScaling`), `count` (the
#: split), `mode`, `health` and `type`. `nvidia.com/gpu` on such a node counts
#: cards x split.
#:
#: Sources, checked 2026-12-23, Project-HAMi/HAMi at tag v2.11.1:
#: - key and modes: pkg/device/nvidia/device.go
#: - fields: pkg/device/devices.go (`DeviceInfo`)
#: - scaling: pkg/device-plugin/nvidiadevice/nvinternal/plugin/register.go
HAMI_REGISTER_ANNOTATION = "hami.io/node-nvidia-register"
#: A pod's share of each card, 0-100. Used rather than `nvidia.com/gpumem`,
#: whose unit a cluster can rescale with `memoryFactor` without the node saying.
#: A cluster that renamed the resource leaves the pod Pending, not oversized.
#: Sources, checked 2026-12-23, Project-HAMi/HAMi at tag v2.11.1:
#: charts/hami/values.yaml (`resourceMemoryPercentageName`, `memoryFactor`) and
#: pkg/device/nvidia/device.go
HAMI_MEMORY_PERCENTAGE_RESOURCE = "nvidia.com/gpumem-percentage"

#: Pod annotations by which KAI Scheduler and Run:ai hand out part of a card.
#: Sources, checked 2026-12-23: kai-scheduler/KAI-Scheduler at tag v0.22.0,
#: docs/gpu-sharing/README.md. Its default mode, `NonMemoryEnforced`, limits
#: nothing, and the mode is a Helm value that no node publishes.
_FRACTION_ANNOTATION = re.compile(
    r"gpu-fraction|gpu-memory|nvidia\.com/container\..+\.gpu-memory\.(?:request|limit)"
)

#: Labels GPU Feature Discovery writes on a node that physically has GPUs.
#: Source, checked 2026-12-23: NVIDIA/k8s-device-plugin at tag v0.20.2,
#: docs/gpu-feature-discovery/README.md
_GPU_LABELS = ("nvidia.com/gpu.count", GPU_MEMORY_LABEL, GPU_PRODUCT_LABEL)

#: GKE's TPU accelerator label, e.g. `tpu-v6e-slice`.
TPU_ACCELERATOR_LABEL = "cloud.google.com/gke-tpu-accelerator"
#: GKE's TPU topology label, e.g. `2x4` — the chip count is its product.
TPU_TOPOLOGY_LABEL = "cloud.google.com/gke-tpu-topology"

#: The one taint a generated pod tolerates, per node kind: the accelerator's own
#: (`reconcile.deployment_for` emits the toleration). Any other `NoSchedule` or
#: `NoExecute` taint keeps the pod off the node.
TOLERATED_TAINT = {"nvidia": "nvidia.com/gpu", "tpu": "google.com/tpu"}

#: Above this, the memory label is bytes rather than MiB.
#:
#: A billion MiB is a petabyte of GPU memory. Nothing has that, and nothing will
#: before this code is rewritten — so the threshold is safe by many orders of
#: magnitude rather than by a close call.
BYTES_THRESHOLD_MIB = 1_000_000_000

#: Per-chip HBM for TPU generations, GiB. Verified against Google Cloud's
#: per-generation pages (2026-07-27). Absent generations yield no memory figure
#: rather than a guess.
TPU_HBM_GIB = {"v5e": 16, "v6e": 32, "v5p": 95, "v4": 32, "v3": 16}

#: Per-chip HBM bandwidth, GB/s, same sources.
TPU_BANDWIDTH = {"v5e": 859.0, "v6e": 1638.0, "v5p": 2765.0}


@dataclass(frozen=True, slots=True)
class Node:
    """One schedulable node, reduced to what the solver needs."""

    name: str
    kind: str
    #: Accelerators on this node.
    devices: int = 0
    #: Memory per accelerator, bytes. `None` when the cluster does not publish
    #: it — which is common, and must not be filled in with a plausible number.
    device_bytes: int | None = None
    #: Bandwidth per accelerator, GB/s, when the generation is known.
    bandwidth_gbps: float | None = None
    product: str = ""
    #: Host RAM, bytes.
    host_bytes: int = 0
    cpus: int = 0
    #: Why this node cannot be sized, when it cannot.
    unknown: str = ""
    #: Why the scheduler would not place the pod here (cordoned, NotReady,
    #: tainted), whether or not the node can be sized.
    blocked: str = ""
    #: A caveat about a node that *was* sized — chiefly that its memory label
    #: had to be reinterpreted. Distinct from `unknown`: this node is usable,
    #: but somebody should know why the number looks like it does.
    note: str = ""
    labels: dict[str, str] = field(default_factory=dict)
    #: The extended resource a pod requests to get one of `devices`.
    resource: str = "nvidia.com/gpu"
    #: Whether the devices are replicas or slices rather than whole cards. A pod
    #: is then sized to one: asking for two replicas can return the same card
    #: twice, and serving one model across MIG slices is not something we have
    #: confirmed any engine supports.
    divided: bool = False
    #: Further limits a pod must carry, per container, to be given `device_bytes`.
    limits: dict[str, str] = field(default_factory=dict)

    @property
    def pod_devices(self) -> int:
        """How many of `devices` a single pod may be sized across."""
        return 1 if self.divided else max(self.devices, 1)

    @property
    def schedulable(self) -> bool:
        """Whether a pod can be scheduled here and the solver can size for it."""
        return (
            not self.unknown
            and not self.blocked
            and (self.device_bytes is not None or self.kind == "cpu")
        )

    def to_hardware(self) -> Hardware | None:
        """As a `Hardware` the solver accepts, or None when unsizable.

        `None` rather than a best guess: a node whose GPU memory the cluster
        never published is a node we cannot size, and inventing 80 GB because
        it is called an H100 is exactly the kind of confident wrongness this
        codebase refuses elsewhere.
        """
        if not self.schedulable:
            return None
        if self.kind == "cpu":
            total = self.host_bytes
            usable = int(total * 0.75)
        else:
            assert self.device_bytes is not None  # schedulable implies this
            total = self.device_bytes * self.pod_devices
            # Engines reserve some of the card. 0.92 mirrors vLLM's own default
            # and is a starting point the planner then refines from real sizing.
            usable = int(total * 0.92)
        return Hardware(
            kind=self.kind,
            name=f"{self.name} ({self.product or self.kind})",
            total_bytes=total,
            usable_bytes=usable,
            bandwidth_gbps=self.bandwidth_gbps,
            cores=self.cpus,
            devices=self.pod_devices,
            note=f"from cluster node {self.name}",
        )


#: The suffixes Kubernetes emits on a quantity. Binary ones never collide with
#: decimal ones — they all end in `i` — so iteration order does not matter.
_UNITS = {
    "Ki": 1024,
    "Mi": 1024**2,
    "Gi": 1024**3,
    "Ti": 1024**4,
    "K": 1000,
    "M": 1000**2,
    "G": 1000**3,
    "T": 1000**4,
}


def _finite(s: str) -> float | None:
    """`float(s)`, but only when the answer is a real number.

    "nan", "inf" and "1e309" all parse without complaint and then explode at
    `int()` — `ValueError` for NaN, `OverflowError` for infinity — from a line
    outside whichever `try` caught the parse. Three functions here had that
    hole, so the check belongs with the parse rather than after it, once.
    """
    try:
        n = float(s)
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def _scaled(v: str | int | None) -> float | None:
    """A quantity's numeric value with its suffix applied, or None if unreadable.

    One parser; the three callers below differ only in what they do about a
    value they cannot use.
    """
    if v is None:
        return None
    s = str(v).strip()
    for suffix, mult in _UNITS.items():
        if s.endswith(suffix):
            n = _finite(s[: -len(suffix)])
            return None if n is None else n * mult
    return _finite(s)


def _quantity(v: str | int | None) -> int:
    """Parse a Kubernetes resource quantity into bytes.

    Handles the binary suffixes Kubernetes actually emits for memory
    (`Ki`/`Mi`/`Gi`) and a bare integer. Decimal suffixes are rare for memory
    but cheap to accept. Unreadable degrades to 0: a node with no usable
    memory figure sizes nothing, which is the safe direction.
    """
    n = _scaled(v)
    return 0 if n is None else int(n)


def _count(v: str | int | None) -> int:
    """A whole-unit count from a Kubernetes quantity, milli suffix included.

    `allocatable.cpu` is routinely `"15910m"` — the standard notation for
    fractional cores, and what a node reports once kube-reserved is subtracted
    from capacity, since that arithmetic rarely lands on a whole core.
    `int(float("15910m"))` raises, and nothing between here and
    `reconcile_once` catches it, so one such node took down the reconcile pass
    for every workload in the cluster — the opposite of that function's stated
    per-workload blast radius.

    Truncates rather than rounds: 15.91 cores are 15 whole ones, and
    over-reporting capacity is the direction that makes something appear to
    fit. Degrades to 0 like `_quantity` rather than raising — an unreadable
    count must read as "none", never as a crash halfway through a cluster.
    """
    if v is None:
        return 0
    s = str(v).strip()
    if s.endswith("m"):
        milli = _finite(s[:-1])
        return 0 if milli is None else int(milli / 1000)
    n = _scaled(s)
    return 0 if n is None else int(n)


def _devices(v: str | int | None) -> tuple[int, str]:
    """A whole accelerator count, or a refusal saying why not.

    Not `_count`. Extended resources like `nvidia.com/gpu` are integer-only in
    Kubernetes — `3000m` is a legal spelling of 3, `1500m` is rejected by the
    API server outright — so there is no fractional form here to truncate the
    way `cpu` has. Truncating one anyway invents a count; reading it as 0 is
    worse, because the node then falls through to the CPU branch and the
    planner sizes a model against host RAM on a box with eight H100s in it.
    Either way an unreadable count must make the node unsizable, which is what
    `unknown` is for.

    Suffixed forms go through `_scaled`, which already knows the Ki/Mi/Gi/K/M
    table — a count is a quantity like any other. Reading them via `_quantity`
    instead conflated "zero" with "unreadable", because that returns 0 for
    both: `"0Ki"` is a legal way to say no GPUs, and it refused the node.
    """
    if v is None:
        return 0, ""
    s = str(v).strip()
    if not s:
        return 0, ""
    if s.endswith("m"):
        milli = _finite(s[:-1])
        n = None if milli is None else milli / 1000
    else:
        n = _scaled(s)
    if n is None:
        return 0, f"unreadable accelerator count {s!r}"
    if n < 0:
        return 0, f"negative accelerator count {s!r}"
    if n != int(n):
        return 0, f"fractional accelerator count {s!r} — these are whole units"
    return int(n), ""


def _gpu_bytes(raw: str, label: str = GPU_MEMORY_LABEL) -> tuple[int | None, str]:
    """Per-GPU memory in bytes, and a note when the units had to be inferred.

    See the module docstring: the label is MiB except when it is bytes.
    """
    if not raw:
        return None, f"the cluster does not publish {label} for this node"
    # Through `_finite`, like the other three parsers. This one kept its own
    # `int(float(...))` and caught only TypeError/ValueError, so a label of
    # "inf" or "1e309" raised OverflowError straight out of the cluster read —
    # the fourth instance of the defect this PR is about, in the file it is
    # about, missed because I fixed the three that had crashed rather than
    # grepping for the pattern.
    value_f = _finite(str(raw))
    if value_f is None:
        return None, f"{label}={raw!r} is not a number"
    value = int(value_f)
    if value <= 0:
        return None, f"{label}={raw!r} is not a usable capacity"
    if value >= BYTES_THRESHOLD_MIB:
        # The known GFD bug. Treating this as MiB would read a 40 GB card as
        # 42 petabytes and declare that everything fits.
        return value, (
            f"{label}={value} is far too large for MiB, so it was read "
            f"as bytes — a known GPU Feature Discovery bug"
        )
    return value * 1024**2, ""


def _nvidia(resource: str, raw: str | int | None, labels: dict[str, str]) -> dict | None:
    """What one advertised NVIDIA resource really is, as `Node` fields.

    None when the node advertises zero of it. Otherwise the advertised count is
    only believed once the labels account for it: see "A count of GPUs is not a
    count of cards" in the module docstring.
    """
    match = _NVIDIA_RESOURCE.fullmatch(resource)
    if match is None:
        return None
    units, refusal = _devices(raw)
    if not units and not refusal:
        return None

    base = match["base"]
    product = labels.get(f"{base}.product", "")
    # Not `nvidia.com/mig.strategy`: it reads `single` on a node where MIG is
    # switched off too, and there the devices are whole cards.
    mig = base != "nvidia.com/gpu" or "-MIG-" in product
    strategy = labels.get(f"{base}.sharing-strategy", "") or "none"
    if strategy == "none" and (match["shared"] or product.endswith("-SHARED")):
        strategy = "unknown"
    out: dict = {
        "resource": resource,
        "product": product,
        "devices": units,
        "divided": mig or strategy != "none",
    }

    def refuse(why: str) -> dict:
        return {**out, "unknown": why}

    if refusal:
        return refuse(refusal)

    count, count_refusal = _devices(labels.get(f"{base}.count"))
    replicas, replicas_refusal = _devices(labels.get(f"{base}.replicas"))
    if count_refusal or replicas_refusal:
        return refuse(f"{base} sharing labels: {count_refusal or replicas_refusal}")

    if strategy != "none":
        # Never leave the advertised figure behind as a device count.
        out["devices"] = count
        if strategy not in MEMORY_ISOLATION:
            return refuse(
                f"{resource} is shared by a scheme the labels do not identify "
                f"({base}.sharing-strategy={labels.get(f'{base}.sharing-strategy', '')!r}), "
                f"so how much memory a pod gets is unknown"
            )
        if not count or replicas < 2 or units > count * replicas:
            return refuse(
                f"{units} {resource} advertised under {strategy}, which "
                f"{base}.count={count} and {base}.replicas={replicas} do not account for"
            )
        # `.count` includes MIG-enabled cards of the same model under strategy
        # `mixed`, and those are not behind this resource. Bound it by what is.
        out["devices"] = min(count, math.ceil(units / replicas))
    elif count and units > count:
        return refuse(
            f"{units} {resource} advertised but {base}.count={count}, and no sharing "
            f"scheme we recognise explains the difference. Not sizing it as {units} "
            f"full devices"
        )

    memory_label = f"{base}.memory"
    device_bytes, note = _gpu_bytes(labels.get(memory_label, ""), memory_label)
    if device_bytes is None:
        # The profile name is not a fallback: `1g.5gb` is a 4.75 GiB slice, so
        # sizing from the name says a model fits when it does not.
        return refuse(f"{note} — install GPU Feature Discovery or size this node manually")

    notes = [note] if note else []
    if mig:
        notes.append(
            f"MIG: sized to one {device_bytes / 1024**3:.1f} GiB slice, not the card "
            f"(memory isolation: {MEMORY_ISOLATION['mig']})"
        )
    if strategy == "mps":
        # The limit is real, so full-card sizing would be killed by it. Sizing to
        # the share is not enough either: engines take a FRACTION of device
        # memory, and whether they see the card or the share as the total under
        # the plugin's MPS mode is unconfirmed. A fraction of the wrong one is
        # an OOM, so no flag is emitted.
        return refuse(
            f"MPS caps each pod at 1/{replicas} of a card, about "
            f"{device_bytes / replicas / 1024**3:.1f} GiB (memory isolation: "
            f"{MEMORY_ISOLATION['mps']}). The engine's memory fraction cannot be "
            f"derived until it is known which total it sees; size this node manually"
        )
    if strategy == "time-slicing":
        notes.append(
            f"time-slicing: {units} {resource} is {out['devices']} physical device(s) "
            f"x {replicas} replicas. Memory is NOT isolated per replica (memory "
            f"isolation: {MEMORY_ISOLATION['time-slicing']}), so this sizing to one "
            f"full device is only safe if you know what else runs on it"
        )
    return {**out, "device_bytes": device_bytes, "note": "; ".join(notes)}


def _hami(raw: str | int | None, labels: dict[str, str], annotation: str) -> dict | None:
    """A HAMi node's `nvidia.com/gpu`, as `Node` fields.

    A HAMi pod gets what it requests, and a request naming no memory gets the
    cluster's `defaultMemory`, which the node does not publish. So the share is
    requested explicitly: the whole card, or less when `devmem` is overcommitted.
    """
    units, refusal = _devices(raw)
    if not units and not refusal:
        return None
    out: dict = {"resource": "nvidia.com/gpu", "product": labels.get(GPU_PRODUCT_LABEL, "")}

    def refuse(why: str) -> dict:
        return {**out, "unknown": f"HAMi: {why}. Size this node manually"}

    if refusal:
        return refuse(refusal)
    try:
        cards = [
            c
            for c in json.loads(annotation)
            # `health` is omitted when false, and a `remote` card is not local.
            if c.get("health") is True and c.get("mode") != "remote"
        ]
        modes = {str(c.get("mode", "")) for c in cards}
        sizes = {_devices(c.get("devmem")) for c in cards}
        splits = [_devices(c.get("count")) for c in cards]
    except (ValueError, TypeError, AttributeError, RecursionError):
        return refuse(f"{HAMI_REGISTER_ANNOTATION} is not a JSON list of cards")
    out["devices"] = len(cards)
    if not cards:
        return refuse(f"{HAMI_REGISTER_ANNOTATION} lists no healthy local card")
    if modes != {"hami-core"}:
        return refuse(f"card mode {sorted(modes)} is not the `hami-core` mode we can size")
    if len(sizes) != 1:
        return refuse("the cards register different `devmem`, and a pod can land on any of them")
    ((devmem, bad),) = sizes
    if bad or not 0 < devmem < BYTES_THRESHOLD_MIB:
        return refuse(f"unusable `devmem` in {HAMI_REGISTER_ANNOTATION}: {bad or devmem}")
    if any(why for _, why in splits) or units > sum(n for n, _ in splits):
        return refuse(
            f"{units} nvidia.com/gpu advertised, which the split `count` of "
            f"{len(cards)} card(s) does not account for"
        )
    strategy = labels.get("nvidia.com/gpu.sharing-strategy", "") or "none"
    if strategy != "none":
        return refuse(f"the node also claims {strategy} sharing, so who limits a pod is unclear")
    physical, why = _gpu_bytes(labels.get(GPU_MEMORY_LABEL, ""))
    if physical is None:
        return refuse(f"{why}, so an overcommitted `devmem` cannot be ruled out")
    # `deviceMemoryScaling` above 1 registers more than the card holds.
    percent = min(100, physical // 1024**2 * 100 // devmem)
    share = devmem * percent // 100 * 1024**2
    if not share:
        return refuse(f"`devmem` {devmem} MiB is over 100x what the card holds")
    note = (
        f"HAMi: {share / 1024**3:.1f} GiB per card, from `devmem` in "
        f"{HAMI_REGISTER_ANNOTATION} (capped at {GPU_MEMORY_LABEL}), requested as "
        f"{HAMI_MEMORY_PERCENTAGE_RESOURCE}={percent} (memory isolation: "
        f"{MEMORY_ISOLATION['hami']})"
    )
    return {
        **out,
        "product": out["product"] or str(cards[0].get("type", "")),
        "device_bytes": share,
        "limits": {HAMI_MEMORY_PERCENTAGE_RESOURCE: str(percent)},
        "note": note,
    }


def fraction_refusal(annotations: dict[str, str]) -> str:
    """Why a KAI Scheduler / Run:ai fraction cannot be sized, or "" if none is asked for."""
    asked = sorted(k for k in annotations if _FRACTION_ANNOTATION.fullmatch(k))
    if not asked:
        return ""
    return (
        f"{', '.join(asked)} asks KAI Scheduler or Run:ai for part of a GPU. Whether "
        f"that limit is enforced, and which total the engine then sees, depends on "
        f"cluster settings the nodes do not publish (memory isolation: unknown). "
        f"Remove the annotation to be sized for whole GPUs, or size this one manually"
    )


def _tpu(labels: dict[str, str], devices: int) -> tuple[int | None, float | None, str, str, int]:
    """TPU memory, bandwidth, product, note and chip count, from GKE's labels.

    One tuple shape on every path. The first draft returned a 4-tuple on the
    failure branch and a nested 2-tuple on the success branch, which typechecks
    as `Any` and blows up only when an unrecognised generation appears — caught
    by a test, not by the demo, because the demo only used a known generation.
    """
    accel = labels.get(TPU_ACCELERATOR_LABEL, "")
    gen = next((g for g in TPU_HBM_GIB if g in accel), "")
    if not gen:
        return None, None, accel, f"unrecognised TPU accelerator {accel!r}", devices
    # Topology like `2x4` is a chip layout; its product is the chip count, which
    # is more reliable than the resource count on multi-host slices.
    topo = labels.get(TPU_TOPOLOGY_LABEL, "")
    chips = devices
    if topo:
        try:
            n = 1
            for part in topo.split("x"):
                n *= int(part)
            chips = n
        except ValueError:
            pass
    return (
        TPU_HBM_GIB[gen] * 1024**3,
        TPU_BANDWIDTH.get(gen),
        accel or f"tpu-{gen}",
        "" if gen in TPU_BANDWIDTH else f"no published bandwidth for TPU {gen}",
        chips,
    )


def _blocked(item: dict, kind: str) -> str:
    """Why a `kind` pod cannot be scheduled on this node, or "" if it can.

    A node that reports no `Ready` condition at all is not judged on it: the API
    server always sends one, so only a hand-written payload lacks it.
    """
    spec = item.get("spec") or {}
    why = ["cordoned"] if spec.get("unschedulable") is True else []
    conditions = (item.get("status") or {}).get("conditions") or []
    if any(c.get("type") == "Ready" and c.get("status") != "True" for c in conditions):
        why.append("NotReady")
    # A cordoned or NotReady node also carries `node.kubernetes.io/*` taints
    # saying so; do not name the same fact twice.
    named = bool(why)
    why += [
        f"taint {t.get('key')}:{t.get('effect')}"
        for t in spec.get("taints") or []
        if t.get("effect") in ("NoSchedule", "NoExecute")
        and t.get("key") != TOLERATED_TAINT.get(kind)
        and not (named and str(t.get("key")).startswith("node.kubernetes.io/"))
    ]
    return f"not schedulable: {', '.join(why)}" if why else ""


def from_json(payload: dict | str) -> list[Node]:
    """Parse `kubectl get nodes -o json` output.

    Split from the `kubectl` call so the parsing is testable against real API
    output without a cluster — which is the only way this gets exercised in CI.
    """
    data = json.loads(payload) if isinstance(payload, str) else payload
    out: list[Node] = []

    for item in data.get("items", []):
        meta = item.get("metadata", {})
        name = meta.get("name", "<unnamed>")
        labels = meta.get("labels", {}) or {}
        hami = (meta.get("annotations") or {}).get(HAMI_REGISTER_ANNOTATION)
        alloc = item.get("status", {}).get("allocatable", {}) or {}
        host_bytes = _quantity(alloc.get("memory"))
        cpus = _count(alloc.get("cpu"))

        # One `Node` per resource, because a MIG `mixed` node advertises several
        # and they differ in the one thing sizing depends on. An unreadable count
        # still yields an entry: falling through to the CPU branch would hide an
        # accelerator node rather than refuse it.
        nvidia = [
            n
            for r in sorted(alloc)
            if (
                n := _hami(alloc[r], labels, hami)
                if hami is not None and r == "nvidia.com/gpu"
                else _nvidia(r, alloc[r], labels)
            )
        ]
        tpus, tpu_refusal = _devices(alloc.get("google.com/tpu"))

        if nvidia:
            out.extend(
                Node(
                    name=name,
                    kind="nvidia",
                    blocked=_blocked(item, "nvidia"),
                    host_bytes=host_bytes,
                    cpus=cpus,
                    labels=labels,
                    **fields,
                )
                for fields in nvidia
            )
        elif tpus or tpu_refusal:
            device_bytes, bw, product, note, chips = _tpu(labels, tpus)
            out.append(
                Node(
                    name=name,
                    kind="tpu",
                    blocked=_blocked(item, "tpu"),
                    resource="google.com/tpu",
                    devices=chips,
                    device_bytes=device_bytes,
                    bandwidth_gbps=bw,
                    product=product,
                    host_bytes=host_bytes,
                    cpus=cpus,
                    unknown=tpu_refusal or (note if device_bytes is None else ""),
                    # Same split as the GPU branch above, and it was missing:
                    # `_tpu` computes "no published bandwidth for TPU v4" for
                    # the generations absent from TPU_BANDWIDTH, and that note
                    # reached nothing. A v4 node sized fine and showed a blank
                    # bandwidth with no reason, in the field reconcile.py puts
                    # on the CRD status.
                    note="" if device_bytes is None else note,
                    labels=labels,
                )
            )
        elif any(labels.get(k) not in (None, "", "0") for k in _GPU_LABELS):
            # Under DRA (driver `gpu.nvidia.com`) the devices are in
            # ResourceSlices, so a GPU node advertises none here.
            out.append(
                Node(
                    name=name,
                    kind="nvidia",
                    blocked=_blocked(item, "nvidia"),
                    host_bytes=host_bytes,
                    cpus=cpus,
                    labels=labels,
                    product=labels.get(GPU_PRODUCT_LABEL, ""),
                    unknown=(
                        "labelled as having NVIDIA GPUs but advertises no nvidia.com "
                        "GPU resource: a DRA driver, a renamed resource or a device "
                        "plugin that is not running. onpar does not read DRA "
                        "ResourceSlices; check `kubectl get resourceslices -o yaml` "
                        "and size this node manually"
                    ),
                )
            )
        else:
            out.append(
                Node(
                    name=name,
                    kind="cpu",
                    blocked=_blocked(item, "cpu"),
                    host_bytes=host_bytes,
                    cpus=cpus,
                    labels=labels,
                )
            )
    return out


def read_cluster(context: str | None = None, timeout: int = 20) -> list[Node]:
    """Read nodes from the current cluster via `kubectl`.

    `kubectl` rather than a Kubernetes client library, deliberately: it is
    already installed wherever this is useful, it already holds the user's
    kubeconfig, contexts and auth — including cloud exec plugins that a library
    would need re-implementing — and it keeps `onpar fit` free of runtime
    dependencies.

    Raises:
        RuntimeError: with the command's own stderr, so a permissions or context
            problem is diagnosable rather than a generic failure.
    """
    cmd = ["kubectl", "get", "nodes", "-o", "json"]
    if context:
        cmd += ["--context", context]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as e:
        raise RuntimeError("kubectl is not installed or not on PATH") from e
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"kubectl did not answer within {timeout}s") from e
    if r.returncode != 0:
        raise RuntimeError(f"kubectl failed: {r.stderr.strip() or r.returncode}")
    return from_json(r.stdout)


def demo() -> None:
    """Self-check. Run with `python -m onpar.k8s.nodes`."""
    payload = {
        "items": [
            {
                "metadata": {
                    "name": "gpu-a",
                    "labels": {
                        GPU_MEMORY_LABEL: "81559",
                        GPU_PRODUCT_LABEL: "NVIDIA-H100-80GB-HBM3",
                    },
                },
                "status": {
                    "allocatable": {"nvidia.com/gpu": "8", "memory": "2000Gi", "cpu": "192"}
                },
            },
            {
                # The bytes bug: same card, 1024² times bigger a number.
                "metadata": {"name": "gpu-buggy", "labels": {GPU_MEMORY_LABEL: "42505273344"}},
                "status": {"allocatable": {"nvidia.com/gpu": "1", "memory": "200Gi", "cpu": "16"}},
            },
            {
                # GPU node with no GFD installed.
                "metadata": {"name": "gpu-unlabelled", "labels": {}},
                "status": {"allocatable": {"nvidia.com/gpu": "4", "memory": "500Gi", "cpu": "64"}},
            },
            {
                "metadata": {
                    "name": "tpu-a",
                    "labels": {
                        TPU_ACCELERATOR_LABEL: "tpu-v6e-slice",
                        TPU_TOPOLOGY_LABEL: "2x4",
                    },
                },
                "status": {
                    "allocatable": {"google.com/tpu": "8", "memory": "1500Gi", "cpu": "180"}
                },
            },
            {
                # 8 cards, 10 replicas each: 80 advertised, 8 real.
                "metadata": {
                    "name": "gpu-sliced",
                    "labels": {
                        GPU_MEMORY_LABEL: "81559",
                        "nvidia.com/gpu.count": "8",
                        "nvidia.com/gpu.replicas": "10",
                        "nvidia.com/gpu.sharing-strategy": "time-slicing",
                    },
                },
                "status": {"allocatable": {"nvidia.com/gpu": "80", "memory": "2000Gi"}},
            },
            {
                "metadata": {"name": "plain", "labels": {}},
                "status": {"allocatable": {"memory": "64Gi", "cpu": "16"}},
            },
        ]
    }
    nodes = {n.name: n for n in from_json(payload)}
    assert len(nodes) == 6

    # A normal GPU node sizes correctly.
    a = nodes["gpu-a"]
    assert a.kind == "nvidia" and a.devices == 8
    assert a.device_bytes == 81559 * 1024**2
    hw = a.to_hardware()
    assert hw is not None and hw.total_bytes == 8 * 81559 * 1024**2

    # The bytes bug is caught, not multiplied by another 1024².
    b = nodes["gpu-buggy"]
    assert b.device_bytes == 42_505_273_344, b.device_bytes
    assert 39 < b.device_bytes / 1024**3 < 41, "should read as a ~40 GB card"
    # The reinterpretation must be reported, not silently applied — a number
    # that quietly changed meaning is worse than one that failed.
    assert "read as bytes" in b.note, b.note
    assert b.schedulable, "a reinterpreted unit is a caveat, not a refusal"
    assert not nodes["gpu-a"].note, "an ordinary node carries no caveat"

    # A GPU node the cluster never labelled is unsizable, and says why.
    u = nodes["gpu-unlabelled"]
    assert not u.schedulable and u.to_hardware() is None
    assert "GPU Feature Discovery" in u.unknown

    # A time-sliced node is its physical cards, sized one card at a time, and the
    # lack of memory isolation is stated.
    ts = nodes["gpu-sliced"]
    assert ts.devices == 8, ts.devices
    assert ts.to_hardware().total_bytes == 81559 * 1024**2
    assert "NOT isolated" in ts.note, ts.note

    # HAMi: 80 advertised is 8 cards, and the pod must ask for its share.
    cards = [{"devmem": 81559, "count": 10, "mode": "hami-core", "health": True}] * 8
    (h,) = from_json(
        {
            "items": [
                {
                    "metadata": {
                        "name": "hami",
                        "labels": {GPU_MEMORY_LABEL: "81559"},
                        "annotations": {HAMI_REGISTER_ANNOTATION: json.dumps(cards)},
                    },
                    "status": {"allocatable": {"nvidia.com/gpu": "80"}},
                }
            ]
        }
    )
    assert h.devices == 8 and h.device_bytes == 81559 * 1024**2, h
    assert h.limits == {HAMI_MEMORY_PERCENTAGE_RESOURCE: "100"}, h.limits

    # Labelled GPUs that are not in `allocatable` are not a CPU node.
    (d,) = from_json({"items": [{"metadata": {"labels": {"nvidia.com/gpu.count": "8"}}}]})
    assert d.kind == "nvidia" and "DRA" in d.unknown, d
    assert fraction_refusal({"gpu-fraction": "0.5"}) and not fraction_refusal({})

    # TPU: chips come from the topology, memory from the generation.
    t = nodes["tpu-a"]
    assert t.kind == "tpu" and t.devices == 8, t.devices
    assert t.device_bytes == 32 * 1024**3
    assert t.bandwidth_gbps == 1638.0
    assert t.to_hardware().total_bytes == 8 * 32 * 1024**3

    # A node with no accelerator is still usable, at 75% of host RAM.
    p = nodes["plain"]
    assert p.kind == "cpu" and p.schedulable
    assert p.to_hardware().usable_bytes == int(64 * 1024**3 * 0.75)

    # Quantities.
    assert _quantity("1Ki") == 1024
    assert _quantity("2Gi") == 2 * 1024**3
    assert _quantity("1000") == 1000
    assert _quantity(None) == 0 and _quantity("garbage") == 0

    print("k8s.nodes: ok")


if __name__ == "__main__":
    demo()
