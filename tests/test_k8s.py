"""Cluster-aware sizing, the CRD reconcile, and the controller loop.

Each module's `demo()` walks a worked example. These pin the things that are
easy to get quietly wrong: unit ambiguity in node labels, node selection
determinism, and the rule that the controller may lower a phase but never
raise it.
"""

from __future__ import annotations

import contextlib
import json
import pathlib
import subprocess
from unittest import mock

import pytest

from onpar.k8s.controller import Kubectl, reconcile_once
from onpar.k8s.nodes import (
    BYTES_THRESHOLD_MIB,
    GPU_MEMORY_LABEL,
    GPU_PRODUCT_LABEL,
    TPU_ACCELERATOR_LABEL,
    TPU_TOPOLOGY_LABEL,
    from_json,
)
from onpar.k8s.reconcile import PHASE_ORDER, _requirements, reconcile, select_node


def node_json(name, **kw):
    labels = kw.pop("labels", {})
    alloc = kw.pop("alloc", {})
    return {"metadata": {"name": name, "labels": labels}, "status": {"allocatable": alloc}}


def gpu(name="h100", mem="81559", count="8", **labels):
    return node_json(
        name,
        labels={GPU_MEMORY_LABEL: mem, GPU_PRODUCT_LABEL: "NVIDIA-H100-80GB-HBM3", **labels},
        alloc={"nvidia.com/gpu": count, "memory": "2Ti", "cpu": "192"},
    )


CLUSTER = from_json({"items": [gpu()]})


def workload(**over):
    return {
        "metadata": {"name": "triage", "namespace": "ml"},
        "spec": {"model": "Qwen/Qwen3-32B", "workload": "interactive", **over},
    }


# --- the unit ambiguity that would ruin every estimate -------------------------


def test_gpu_memory_in_mib_is_read_as_mib():
    n = from_json({"items": [gpu(mem="81559")]})[0]
    assert n.device_bytes == 81559 * 1024**2
    assert 79 < n.device_bytes / 1024**3 < 80
    assert not n.note


def test_gpu_memory_in_bytes_is_detected_not_multiplied_again():
    # The known GFD bug. Read as MiB this would be 42 petabytes and every model
    # would "fit" — the most dangerous possible failure for a sizing tool.
    n = from_json({"items": [gpu(mem="42505273344")]})[0]
    assert 39 < n.device_bytes / 1024**3 < 41
    assert "read as bytes" in n.note
    assert n.schedulable, "a reinterpreted unit is a caveat, not a refusal"


@pytest.mark.parametrize("raw", ["", "not-a-number", "0", "-5", "inf", "nan", "1e309"])
def test_an_unusable_memory_label_refuses_rather_than_defaults(raw):
    n = from_json({"items": [gpu(mem=raw)]})[0]
    assert n.device_bytes is None
    assert not n.schedulable and n.to_hardware() is None
    assert n.unknown


def test_the_bytes_threshold_is_where_the_constant_says():
    below = from_json({"items": [gpu(mem=str(BYTES_THRESHOLD_MIB - 1))]})[0]
    above = from_json({"items": [gpu(mem=str(BYTES_THRESHOLD_MIB))]})[0]
    assert not below.note, "just under the threshold is still MiB"
    assert "read as bytes" in above.note


# --- TPU nodes -----------------------------------------------------------------


def test_tpu_chips_come_from_topology_and_memory_from_the_generation():
    n = from_json(
        {
            "items": [
                node_json(
                    "tpu",
                    labels={
                        TPU_ACCELERATOR_LABEL: "tpu-v6e-slice",
                        TPU_TOPOLOGY_LABEL: "2x4",
                    },
                    alloc={"google.com/tpu": "8", "memory": "1500Gi", "cpu": "180"},
                )
            ]
        }
    )[0]
    assert n.kind == "tpu" and n.devices == 8
    assert n.device_bytes == 32 * 1024**3
    assert n.bandwidth_gbps == 1638.0


def test_an_unrecognised_tpu_generation_refuses_rather_than_guessing():
    n = from_json(
        {
            "items": [
                node_json(
                    "tpu",
                    labels={TPU_ACCELERATOR_LABEL: "tpu-v99-slice"},
                    alloc={"google.com/tpu": "4", "memory": "1Ti"},
                )
            ]
        }
    )[0]
    assert n.device_bytes is None and not n.schedulable
    assert "unrecognised" in n.unknown


# --- node selection ------------------------------------------------------------


def test_node_selection_is_deterministic():
    # A controller that picked differently each pass would rewrite the
    # Deployment forever and never converge.
    nodes = from_json({"items": [gpu("a"), gpu("b"), gpu("c", mem="23034", count="1")]})
    first = select_node(nodes)[0].name
    assert all(select_node(list(p))[0].name == first for p in (nodes, reversed(nodes), nodes[::-1]))


def test_the_largest_usable_accelerator_wins():
    nodes = from_json({"items": [gpu("small", mem="23034", count="1"), gpu("big")]})
    assert select_node(nodes)[0].name == "big"


def test_a_selector_miss_names_what_it_missed():
    node, why = select_node(CLUSTER, {"pool": "absent"})
    assert node is None and "nodeSelector" in why


def test_cpu_only_and_unsized_clusters_give_different_reasons():
    cpu = from_json({"items": [node_json("plain", alloc={"memory": "64Gi", "cpu": "16"})]})
    assert "CPU" in select_node(cpu)[1]

    unsized = from_json({"items": [gpu(mem="")]})
    assert "could not be sized" in select_node(unsized)[1]

    assert "no nodes" in select_node([])[1]


# --- reconcile -----------------------------------------------------------------


def test_the_engine_is_derived_and_the_deployment_carries_its_reasoning():
    r = reconcile(workload(), CLUSTER)
    assert r.ready and r.status["engine"] == "vllm"
    ann = r.objects[0]["metadata"]["annotations"]
    assert ann["onpar.dev/engine"] == "vllm"
    assert "standalone" in " ".join(ann)
    # Every knob explains itself — the reason the CRD is worth having.
    assert r.status["knobs"] and all(len(k["why"]) > 30 for k in r.status["knobs"])


def test_prefix_sharing_changes_the_engine_the_image_and_the_flags():
    r = reconcile(workload(prefixSharing=0.9), CLUSTER)
    assert r.status["engine"] == "sglang"
    c = r.objects[0]["spec"]["template"]["spec"]["containers"][0]
    assert c["image"].startswith("lmsysorg/")
    assert "--context-length" in c["command"] and "--max-model-len" not in c["command"]


def test_an_unverifiable_flag_is_reported_as_a_gap_not_emitted():
    # SGLang's speculative-decoding flags are still uncited in engines.py, and
    # an interactive workload at this concurrency plans eagle3. (This used to
    # guard the grammar backend, which has since been cited from source.)
    r = reconcile(workload(prefixSharing=0.9), CLUSTER)
    assert r.status["engine"] == "sglang"
    assert any(g.startswith("speculative:") for g in r.status["gaps"]), r.status["gaps"]
    args = " ".join(r.objects[0]["spec"]["template"]["spec"]["containers"][0]["command"])
    assert "--speculative" not in args


def test_a_cited_flag_is_emitted_not_reported_as_a_gap():
    r = reconcile(workload(prefixSharing=0.9, structuredOutput=True), CLUSTER)
    assert not any(g.startswith("structured_output") for g in r.status["gaps"])
    args = r.objects[0]["spec"]["template"]["spec"]["containers"][0]["command"]
    assert args[args.index("--grammar-backend") + 1] == "xgrammar"


def test_gpu_count_follows_the_tensor_parallel_decision_not_the_node():
    # Claiming all 8 cards for a model that fits on one is how a cluster runs
    # out of GPUs it actually had.
    r = reconcile(workload(concurrency=4, context=4096), CLUSTER)
    limits = r.objects[0]["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]
    assert int(limits["nvidia.com/gpu"]) <= 8


def test_a_missing_model_is_a_condition_not_a_crash():
    r = reconcile({"metadata": {"name": "x"}, "spec": {"workload": "batch"}}, CLUSTER)
    assert not r.ready and r.status["conditions"][0]["reason"] == "NoModel"


def test_an_unsizable_cluster_still_produces_a_status_that_explains_itself():
    r = reconcile(workload(), from_json({"items": [gpu(mem="")]}))
    assert not r.ready
    msg = r.status["conditions"][0]["message"]
    assert "GPU Feature Discovery" in msg


def test_a_node_caveat_reaches_the_status_warnings():
    r = reconcile(workload(), from_json({"items": [gpu(mem="42505273344")]}))
    assert any("read as bytes" in w for w in r.status["warnings"])


# --- the asymmetry -------------------------------------------------------------


@pytest.mark.parametrize(
    ("phase", "expect"),
    [("cut", "canary"), ("canary", "shadow"), ("shadow", "off"), ("off", None)],
)
def test_a_regression_lowers_the_phase_exactly_one_step(phase, expect):
    r = reconcile(workload(phase=phase), CLUSTER, regressed=True, regression_reason="r")
    assert r.demote_to == expect


def test_the_controller_never_raises_a_phase():
    # Walk every phase, healthy and regressed. Nothing may ever propose a phase
    # further along the ladder than the one in spec.
    for phase in PHASE_ORDER:
        for regressed in (False, True):
            r = reconcile(workload(phase=phase), CLUSTER, regressed=regressed)
            if r.demote_to is None:
                continue
            assert PHASE_ORDER.index(r.demote_to) < PHASE_ORDER.index(phase), (
                f"{phase} → {r.demote_to} is an escalation"
            )


def test_a_rollback_says_that_raising_it_again_is_a_human_decision():
    r = reconcile(workload(phase="canary"), CLUSTER, regressed=True, regression_reason="x")
    assert any("human decision" in c["message"] for c in r.status["conditions"])


def test_a_rollback_of_an_infeasible_plan_is_not_applied():
    """The apply gate must hold on the rollback path too.

    The regression branch used to set Ready=True unconditionally and hand back
    `obj_dep` regardless of `p.fit.feasible` — so a workload rescheduled onto
    smaller hardware between passes, and then caught by the quality gate, would
    have its infeasible Deployment applied on exactly the path that runs
    unattended (ADR-0013). The phase must still lower; the Deployment must not
    go out.
    """
    r = reconcile(
        workload(phase="canary", context=1_000_000),
        CLUSTER,
        regressed=True,
        regression_reason="extract regressed to 61% [54-68]",
    )
    assert r.demote_to == "shadow", "a regression must still lower the phase"
    assert not r.objects, "an infeasible plan must never be applied, rollback or not"
    cond = r.status["conditions"][0]
    assert cond["type"] == "Ready" and cond["status"] == "False"
    assert cond["reason"] == "DoesNotFit", cond
    assert "GiB" in cond["message"], "the refusal must carry the arithmetic"


# --- the controller loop -------------------------------------------------------


class Recorder(Kubectl):
    """Records kubectl calls instead of making them."""

    CALLS: list = []
    ITEMS: list = []

    def run(self, args, stdin=None):  # type: ignore[override]
        Recorder.CALLS.append((list(args), stdin))
        if args[0] == "get":
            return json.dumps({"items": Recorder.ITEMS})
        return ""


def run_loop(items, nodes=CLUSTER):
    Recorder.CALLS, Recorder.ITEMS = [], items
    return dict(reconcile_once(Recorder(), nodes=nodes)), Recorder.CALLS


def test_one_broken_workload_does_not_stop_the_others():
    got, _ = run_loop([workload(), {"metadata": {"name": "bad", "namespace": "ml"}, "spec": {}}])
    assert got["ml/triage"].ready
    assert not got["ml/bad"].ready


def _patch_bodies(calls) -> list[str]:
    """Bodies of every `kubectl patch`.

    They arrive in argv as `-p <json>`, not on stdin. An earlier version of
    these tests looked at stdin, where patch bodies never appear — so the
    "never writes spec" assertion below passed vacuously and would not have
    caught a controller that rewrote spec on every pass.
    """
    out = []
    for args, _stdin in calls:
        if args and args[0] == "patch" and "-p" in args:
            out.append(args[args.index("-p") + 1])
    return out


def test_a_healthy_pass_never_writes_spec():
    _, calls = run_loop([workload()])
    bodies = _patch_bodies(calls)
    assert bodies, "the pass should have written status at least"
    assert not [b for b in bodies if '"spec"' in b], bodies
    assert any(a[0] == "apply" for a, _ in calls)
    assert any("--subresource=status" in a for a, _ in calls)


def test_a_failure_is_reported_on_the_resource_not_only_logged():
    class Failing(Recorder):
        def run(self, args, stdin=None):
            if args[0] == "apply":
                raise RuntimeError("admission webhook denied the request")
            return super().run(args, stdin)

    Recorder.CALLS, Recorder.ITEMS = [], [workload()]
    got = dict(reconcile_once(Failing(), nodes=CLUSTER))
    cond = got["ml/triage"].status["conditions"][0]
    assert cond["reason"] == "ReconcileFailed"
    assert "admission webhook" in cond["message"]


def test_the_deployment_is_pinned_to_the_node_it_was_sized_against():
    r = reconcile(workload(), CLUSTER)
    sel = r.objects[0]["spec"]["template"]["spec"]["nodeSelector"]
    assert sel == {"kubernetes.io/hostname": CLUSTER[0].name}


def test_planned_is_true_but_ready_is_pending_until_a_replica_is_available():
    got, calls = run_loop([workload()])
    conds = {c["type"]: c for c in got["ml/triage"].status["conditions"]}
    assert conds["Planned"]["status"] == "True" and conds["Planned"]["reason"] == "Planned"
    assert conds["Ready"]["status"] == "False" and conds["Ready"]["reason"] == "Pending"
    assert any(a[0] == "apply" for a, _ in calls), "Planned must still gate the apply"


def test_ready_follows_the_deployments_available_replicas():
    class Serving(Recorder):
        def run(self, args, stdin=None):
            if args[:2] == ["get", "deployment"]:
                return json.dumps({"status": {"availableReplicas": 1}})
            return super().run(args, stdin)

    Recorder.CALLS, Recorder.ITEMS = [], [workload()]
    got = dict(reconcile_once(Serving(), nodes=CLUSTER))
    conds = {c["type"]: c for c in got["ml/triage"].status["conditions"]}
    assert conds["Ready"]["status"] == "True" and conds["Ready"]["reason"] == "Available"
    assert conds["Planned"]["status"] == "True"


def test_an_unfit_plan_is_not_ready_and_not_applied():
    got, calls = run_loop([workload(context=1_000_000)])
    conds = {c["type"]: c for c in got["ml/triage"].status["conditions"]}
    assert conds["Ready"]["status"] == "False" and "Planned" not in conds
    assert not any(a[0] == "apply" for a, _ in calls)


def test_the_kv_note_names_the_engine_that_emits_it():
    from types import SimpleNamespace

    from onpar.plan import Engine, Requirements, Workload, _kv_cache_dtype

    fit = SimpleNamespace(weight_bytes=10, kv_bytes=90, overhead_bytes=0)  # kv-bound
    kw = {"req": Requirements(workload=Workload.INTERACTIVE), "fit": fit}
    sg = _kv_cache_dtype(engine=Engine.SGLANG, **kw).why
    assert "sglang documents no accuracy figure" in sg and "vLLM publishes" not in sg
    assert "vLLM publishes no quantitative claim" in _kv_cache_dtype(engine=Engine.VLLM, **kw).why


# --- the shipped CRD -----------------------------------------------------------


def test_the_crd_manifest_declares_what_the_reconciler_reads_and_writes():
    text = (pathlib.Path(__file__).resolve().parents[1] / "deploy" / "crd.yaml").read_text()
    # Spec fields the reconciler actually consumes.
    for field in (
        "model",
        "workload",
        "concurrency",
        "context",
        "prefixSharing",
        "structuredOutput",
        "phase",
        "nodeSelector",
    ):
        assert f"{field}:" in text, f"CRD does not declare spec.{field}"
    # Status fields it writes.
    for field in ("engine", "engineReason", "knobs", "gaps", "warnings", "conditions"):
        assert f"{field}:" in text, f"CRD does not declare status.{field}"
    assert "subresources" in text and "status: {}" in text
    # Every phase the reconciler can produce must be a legal enum value.
    for phase in PHASE_ORDER:
        assert phase in text


# --- the four defects the PR reviewers caught ----------------------------------
# Each of these was shipped and blocked at review. They are pinned here because
# every one of them is invisible until production.


def test_the_rollback_path_is_actually_consulted_by_the_loop():
    """The worst of the four: documented at length, never wired.

    `reconcile_once` called `reconcile(wl, nodes)` with no regression input, so
    `regressed` was always False and the automatic rollback could not once have
    fired. Three paragraphs of documentation describing behaviour that did not
    exist.
    """
    wl = workload(phase="canary")
    got, calls = run_loop([wl])
    assert got["ml/triage"].demote_to is None, "no regression, no demotion"

    Recorder.CALLS, Recorder.ITEMS = [], [wl]
    got = dict(
        reconcile_once(
            Recorder(), nodes=CLUSTER, regression_check=lambda _: (True, "extract fell to 61%")
        )
    )
    r = got["ml/triage"]
    assert r.demote_to == "shadow", "a regression must lower the phase"
    # ...and it must reach the cluster, not just the return value.
    spec_patches = [b for b in _patch_bodies(Recorder.CALLS) if '"spec"' in b]
    assert spec_patches, "the demotion was computed but never applied"
    assert '"phase": "shadow"' in spec_patches[0]


def test_the_default_regression_check_reads_the_gates_verdict():
    from onpar.k8s.controller import REGRESSION_ANNOTATION, gate_from_annotation

    assert gate_from_annotation({"metadata": {"annotations": {REGRESSION_ANNOTATION: "true"}}})[0]
    assert gate_from_annotation({})[0] is False


@pytest.mark.parametrize("value", ["", "false", "unknown", "TRUE-ish", "1", "yes", None])
def test_only_a_literal_true_triggers_a_rollback(value):
    # Rolling back on a value we do not understand would make a stray annotation
    # a production incident.
    from onpar.k8s.controller import REGRESSION_ANNOTATION, gate_from_annotation

    ann = {} if value is None else {REGRESSION_ANNOTATION: value}
    assert gate_from_annotation({"metadata": {"annotations": ann}})[0] is False


def test_a_tpu_workload_produces_a_runnable_deployment():
    """Two bugs made this impossible: no adapter registered for vllm-tpu, and an
    argv slice that dropped the model name for anything not exactly VLLM."""
    tpu = from_json(
        {
            "items": [
                node_json(
                    "tpu-a",
                    labels={
                        TPU_ACCELERATOR_LABEL: "tpu-v6e-slice",
                        TPU_TOPOLOGY_LABEL: "2x4",
                    },
                    alloc={"google.com/tpu": "8", "memory": "1500Gi", "cpu": "180"},
                )
            ]
        }
    )
    r = reconcile(workload(), tpu)
    assert r.ready, r.status.get("conditions")
    assert r.status["engine"] == "vllm-tpu"
    c = r.objects[0]["spec"]["template"]["spec"]["containers"][0]
    # The model name must survive the argv slice — without it the container
    # boots with no model and crashes immediately.
    assert "Qwen/Qwen3-32B" in c["command"], c["command"]
    # The binary, not `serve`: vllm/vllm-openai's ENTRYPOINT is already
    # ["vllm", "serve"], so emitting the flags alone produced
    # `vllm serve serve MODEL` and the container never reached the engine.
    assert c["command"][:2] == ["vllm", "serve"], c["command"][:3]
    assert "args" not in c, "args would be appended to the image entrypoint, not replace it"
    assert "google.com/tpu" in c["resources"]["limits"]


@pytest.mark.parametrize(
    "bad",
    [
        {"concurrency": None},
        {"context": None},
        {"prefixSharing": None},
        {"context": "not-a-number"},
        {"workload": "nonsense"},
        {"workload": None},
        {"structuredOutput": None},
        {"prefixSharing": 7},
    ],
)
def test_a_malformed_field_cannot_crash_the_shared_controller(bad):
    """`concurrency: null` is valid YAML and reached `int(None)`, raising
    TypeError — uncaught, so anyone able to write an InferenceWorkload could
    crash-loop the cluster-wide daemon for everybody."""
    got, _ = run_loop([workload(**bad)])
    r = got["ml/triage"]
    assert r.status, "a malformed field must still produce a status"
    assert r.status["conditions"][0]["reason"] != "ReconcileFailed", r.status


def test_one_workload_raising_an_unexpected_error_does_not_stop_the_pass():
    class Exploding(Recorder):
        def run(self, args, stdin=None):
            if args[0] == "apply" and stdin and "triage" in stdin:
                raise TypeError("something nobody anticipated")
            return super().run(args, stdin)

    Recorder.CALLS, Recorder.ITEMS = [], [workload(), workload() | {}]
    Recorder.ITEMS = [
        workload(),
        {"metadata": {"name": "other", "namespace": "ml"}, "spec": dict(workload()["spec"])},
    ]
    got = dict(reconcile_once(Exploding(), nodes=CLUSTER))
    assert got["ml/triage"].status["conditions"][0]["reason"] == "ReconcileFailed"
    assert got["ml/other"].ready, "the other workload must still reconcile"


def test_the_module_entrypoint_runs_the_loop_not_the_self_check():
    # `deploy/README.md` tells operators to run `python -m onpar.k8s.controller`.
    # It used to run demo() and exit.
    import inspect

    from onpar.k8s import controller as mod

    assert hasattr(mod, "main")
    src = inspect.getsource(mod)
    tail = src[src.index('if __name__ == "__main__":') :]
    assert "main()" in tail and "demo()" not in tail
    # The self-check is still reachable, just not the default.
    assert "--self-check" in inspect.getsource(mod.main)


def test_every_engine_is_pointed_at_an_image_that_runs_its_own_argv():
    """The image has to be one where the argv we emit has a binary to be.

    llm-d is the case that got this wrong: it inherits vLLM's dialect, so its
    Deployment says `vllm serve …`, but the image was `ghcr.io/llm-d/llm-d`
    — a reference that issues no anonymous pull token, so the user got
    ImagePullBackOff. Tying the image to the dialect means the next person to
    change one has to look at the other.
    """
    from onpar.engines import adapter_for
    from onpar.k8s.reconcile import IMAGES
    from onpar.plan import Engine

    assert IMAGES[Engine.LLMD] == IMAGES[Engine.VLLM], (
        "llm-d's data plane is vLLM, so it must run vLLM's image; "
        "if that stops being true, its dialect has to change too"
    )
    # And the dialect that justifies it is still vLLM's.
    assert adapter_for("llm-d").help_argv[0] == "vllm"


def test_every_catalogue_model_yields_a_name_a_service_will_accept():
    """A Deployment and its Service are named from the same string under two
    different rules, and only the Service refuses.

    Deployment names are DNS-1123 subdomains (dots legal); Service names are
    DNS-1035 labels (dots illegal). `Llama-3.1-8B-Instruct` therefore applied as
    a Deployment with a warning and was rejected as a Service — the pod ran and
    nothing could reach it. Four of the catalogue's models had a dot in their
    version. Checked here for all of them, offline, because the server-side
    dry-run that found it needs a cluster and this does not.
    """
    import re

    from onpar import catalog
    from onpar.k8s.reconcile import dns_label

    dns1035 = re.compile(r"^[a-z]([-a-z0-9]*[a-z0-9])?$")
    for model in catalog.load():
        raw = (model.repo or model.id).split("/")[-1].lower()
        name = dns_label(raw)
        assert dns1035.match(name), f"{model.id}: {raw!r} -> {name!r} is not a DNS-1035 label"
        assert len(name) <= 63, f"{model.id}: {name!r} exceeds the 63-char limit"


def test_the_generated_service_and_deployment_agree_on_the_name():
    """The Service selects on the Deployment's labels and shares its name. If the
    sanitiser reached one object and not the other, the Service would resolve to
    no pods — which looks healthy and serves nothing."""
    from onpar import catalog
    from onpar.hardware import Hardware
    from onpar.k8s.reconcile import deployment_for
    from onpar.plan import Requirements, Workload, plan

    hw = Hardware(
        kind="nvidia",
        name="H100 80GB",
        total_bytes=80 * 2**30,
        usable_bytes=76 * 2**30,
        bandwidth_gbps=3350.0,
        cores=132,
    )
    model = catalog.get("llama-3.1-8b")
    p = plan(hw, Requirements(Workload.INTERACTIVE, 8), model, "fp16")
    dep, _ = deployment_for("llama-3.1-8b-instruct", "default", model.repo or model.id, p)
    assert dep["metadata"]["name"] == "llama-3-1-8b-instruct"
    assert dep["spec"]["selector"]["matchLabels"] == dep["spec"]["template"]["metadata"]["labels"]


@pytest.mark.parametrize("verb", ["apply", "patch", "delete", "replace", "annotate", "label"])
def test_dry_run_suppresses_every_mutating_verb_not_just_apply(verb):
    """`--dry-run` is documented as "applies nothing" and patched for real.

    The guard was `args[0] == "apply"`, so `patch` slipped through — and both
    `patch_status()` and `demote()` issue `patch`. An operator running
    `--dry-run --once` to preview a pass against a live cluster really wrote
    `status.conditions`, and really demoted `spec.phase` (canary -> shadow) when
    the gate saw a regression: a flag whose whole contract is "changes nothing"
    performing the one action in this system that moves production traffic.

    Parametrised over verbs the code does not currently issue, because the
    defect was an UNLISTED mutation. The guard now allow-lists reads, so a verb
    added later is suppressed until someone says otherwise.
    """
    from onpar.k8s.controller import Kubectl

    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")

    kc = Kubectl(dry_run=True)
    with mock.patch.object(subprocess, "run", fake_run), contextlib.suppress(Exception):
        kc.run([verb, "inferenceworkload/x", "-p", "{}"])
    assert "--dry-run=server" in seen.get("cmd", []), (
        f"{verb} ran without the dry-run flag: {seen.get('cmd')}"
    )


def test_dry_run_does_not_cripple_reads():
    """The control: suppressing writes must not suppress the reads a pass needs.

    A `get` that silently became a server-side dry run would make the loop see
    nothing and report a clean pass over a cluster it never looked at.
    """
    from onpar.k8s.controller import Kubectl

    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")

    with mock.patch.object(subprocess, "run", fake_run):
        Kubectl(dry_run=True).run(["get", "inferenceworkloads", "-A", "-o", "json"])
    assert "--dry-run=server" not in seen.get("cmd", []), seen.get("cmd")


def test_the_operator_sizes_the_model_against_the_node_it_picked():
    """`reconcile` called `plan(hw, req)` with NO model, so `Plan.fit` was always
    None and no sizing happened at all.

    `select_node` read every node's accelerator memory, picked the largest, and
    that capacity was used for nothing — a Deployment for a 70B and one for an
    8B were planned identically on the same hardware, in the module whose
    docstring calls reconciling against real node capacity "the feature".
    See ADR-0013.
    """
    from onpar.k8s.reconcile import reconcile

    def cond(wl):
        return (reconcile(wl, CLUSTER).status.get("conditions") or [{}])[0]

    # A request that cannot fit is now SAID to not fit, with the arithmetic.
    big = cond(workload(model="Qwen/Qwen3-32B", context=1000000))
    assert big["status"] == "False" and big["reason"] == "DoesNotFit", big
    assert "GiB" in big["message"], "the refusal must carry the arithmetic"

    # Control: an ordinary request still plans.
    ok = cond(workload(model="meta-llama/Llama-3.1-8B-Instruct"))
    assert ok["status"] == "True" and ok["reason"] == "Planned", ok


def test_a_repo_outside_the_catalogue_is_refused_with_the_remedy():
    """Sizing needs a `ModelSpec`; the CRD names a Hugging Face repo. A repo we
    do not carry is a stated unknown, never a pass (ADR-0012), because the
    alternative is applying a Deployment whose flags came from no hardware."""
    from onpar.k8s.reconcile import reconcile

    r = reconcile(workload(model="acme/not-a-real-model"), CLUSTER)
    c = (r.status.get("conditions") or [{}])[0]
    assert not r.objects, "nothing may be applied for a model that was never sized"
    assert c["reason"] == "ModelNotInCatalogue"
    assert "catalog-add" in c["message"], "a refusal should name the way out"


def test_a_workload_declared_unfit_is_reported_but_not_applied():
    """The apply gate, live at last.

    Two earlier attempts at it were discarded as unreachable: nothing ever
    reported Ready=False while returning objects, because nothing was ever
    sized. Now that ADR-0013 sizes the model, this fires — and it is driven
    through `reconcile_once`, not through the predicate, because the first
    version of this test passed with the gate removed.
    """
    got, calls = run_loop([workload(model="Qwen/Qwen3-32B", context=1000000)])
    verbs = [c[0][0] for c in calls]
    assert "apply" not in verbs, f"applied a workload it declared unfit: {verbs}"
    assert "patch" in verbs, "the status explaining why must still be written"

    # Control: a workload that does fit is still applied.
    _, ok_calls = run_loop([workload(model="meta-llama/Llama-3.1-8B-Instruct")])
    assert "apply" in [c[0][0] for c in ok_calls]


def test_a_rollback_lowers_the_phase_and_applies_nothing():
    """The rollback branch reported Ready=True and returned the Deployment, so
    the ADR-0013 fit gate never fired on it — an infeasible Deployment shipped
    on the ONE path that runs without a human watching.

    The two effects are separated rather than sharing a gate:

      lowering `spec.phase`   reduces exposure, must work unattended, always
                              proceeds
      applying a Deployment   reshapes the workload, which is not what a
                              rollback is for

    A rollback is "reduce exposure now". Re-planning is the next ordinary pass's
    job, by which point the workload sits at a lower phase where getting it
    wrong costs less.
    """
    wl = workload(model="meta-llama/Llama-3.1-8B-Instruct", phase="canary")
    wl["metadata"]["annotations"] = {"onpar.dev/regressed": "true"}

    got, calls = run_loop([wl])
    r = got["ml/triage"]
    verbs = [c[0][0] for c in calls]

    assert r.demote_to == "shadow", "the phase must still be lowered, unattended"
    assert not r.objects, "a rollback must not reshape the Deployment"
    assert "apply" not in verbs, f"applied during a rollback: {verbs}"
    assert verbs.count("patch") >= 2, "status and the demote patch must both land"

    # Control: an ordinary pass on the same workload still applies.
    plain = dict(workload(model="meta-llama/Llama-3.1-8B-Instruct", phase="canary"))
    _, ok_calls = run_loop([plain])
    assert "apply" in [c[0][0] for c in ok_calls]


# --- quantities the API server actually sends ----------------------------------


def test_a_millicpu_allocatable_reads_rather_than_killing_the_whole_cluster_read():
    # "15910m" is the ordinary shape of allocatable.cpu once kube-reserved is
    # subtracted from capacity. int(float("15910m")) raised out of from_json,
    # out of read_cluster, and past reconcile_once's per-workload try — so one
    # node's formatting stopped every workload in the cluster reconciling.
    nodes = from_json({"items": [gpu(), node_json("m", alloc={"cpu": "15910m", "memory": "64Gi"})]})
    assert len(nodes) == 2
    assert nodes[1].cpus == 15  # truncated: 15.91 cores are 15 whole ones
    assert nodes[1].schedulable


def test_a_fractional_accelerator_count_refuses_rather_than_truncating():
    # Extended resources are integer-only — the API server rejects "7500m"
    # outright — so there is no fractional form here to truncate the way cpu
    # has. Truncating one to 7 invents a count no cluster reported.
    n = from_json({"items": [gpu(count="7500m")]})[0]
    assert not n.schedulable and "fractional" in n.unknown


def test_a_whole_count_in_milli_notation_still_reads():
    assert from_json({"items": [gpu(count="3000m")]})[0].devices == 3


def test_a_suffixed_accelerator_count_is_not_read_as_zero():
    # "3Ki" is a legal whole quantity. Read as 0 the node fell through to the
    # CPU branch, hiding eight cards behind a host-RAM sizing.
    n = from_json({"items": [gpu(count="3Ki")]})[0]
    assert n.kind == "nvidia" and n.devices == 3072


def test_an_unreadable_accelerator_count_is_unsizable_not_a_cpu_node():
    n = from_json({"items": [gpu(count="junk")]})[0]
    assert n.kind == "nvidia", "a node we cannot count is still a GPU node"
    assert not n.schedulable and "unreadable" in n.unknown
    assert n.to_hardware() is None


def test_an_unreadable_count_is_none_not_an_exception():
    n = from_json({"items": [node_json("junk", alloc={"cpu": "not-a-number", "memory": "8Gi"})]})[0]
    assert n.cpus == 0 and n.kind == "cpu"


def test_a_tpu_generation_with_no_published_bandwidth_says_so_on_the_node():
    # v4 sizes fine — it is in TPU_HBM_GIB — but has no entry in TPU_BANDWIDTH.
    # _tpu computed that caveat and nothing carried it, so the CRD status
    # showed a blank bandwidth with no reason next to it.
    n = from_json(
        {
            "items": [
                node_json(
                    "tpu-v4",
                    labels={TPU_ACCELERATOR_LABEL: "tpu-v4-podslice", TPU_TOPOLOGY_LABEL: "2x2x1"},
                    alloc={"google.com/tpu": "4", "memory": "300Gi", "cpu": "24"},
                )
            ]
        }
    )[0]
    assert n.schedulable and n.bandwidth_gbps is None
    assert "no published bandwidth for TPU v4" in n.note
    assert not n.unknown, "a sized node is not an unknown one"


def test_a_generation_that_has_a_bandwidth_carries_no_such_caveat():
    n = from_json(
        {
            "items": [
                node_json(
                    "tpu-v6e",
                    labels={TPU_ACCELERATOR_LABEL: "tpu-v6e-slice", TPU_TOPOLOGY_LABEL: "2x4"},
                    alloc={"google.com/tpu": "8", "memory": "1500Gi", "cpu": "180"},
                )
            ]
        }
    )[0]
    assert n.bandwidth_gbps and not n.note


@pytest.mark.parametrize("raw", ["nan", "inf", "-inf", "1e309", "junk", "8x"])
def test_a_hostile_accelerator_count_refuses_rather_than_raising(raw):
    # "nan", "inf" and "1e309" all pass float() and then explode at int() —
    # ValueError for NaN, OverflowError for infinity — from a line outside the
    # try that caught the parse. Same crash out of read_cluster as the millicpu
    # one this PR started with, one input class over.
    n = from_json({"items": [gpu(count=raw)]})[0]
    assert n.kind == "nvidia" and not n.schedulable and n.unknown


def test_a_negative_accelerator_count_refuses():
    n = from_json({"items": [gpu(count="-2")]})[0]
    assert not n.schedulable and "negative" in n.unknown


@pytest.mark.parametrize("raw", ["inf", "nan", "1e309", "infGi", "nanGi"])
def test_a_hostile_memory_quantity_reads_as_none_rather_than_raising(raw):
    n = from_json({"items": [node_json("m", alloc={"cpu": "8", "memory": raw})]})[0]
    assert n.host_bytes == 0


@pytest.mark.parametrize("raw", ["inf", "nan", "1e309"])
def test_a_hostile_cpu_quantity_reads_as_zero_rather_than_raising(raw):
    n = from_json({"items": [node_json("c", alloc={"cpu": raw, "memory": "8Gi"})]})[0]
    assert n.cpus == 0


def test_zero_gpus_spelled_with_a_suffix_is_zero_not_a_refusal():
    # "0Ki" is a legal way to say none. Reading it through _quantity conflated
    # zero with unreadable — both come back 0 — so the node was refused
    # outright, which stops even CPU work being scheduled on it.
    n = from_json({"items": [node_json("z", alloc={"nvidia.com/gpu": "0Ki", "memory": "64Gi"})]})[0]
    assert n.kind == "cpu" and n.schedulable and not n.unknown


def test_every_float_parse_in_this_file_goes_through_the_finiteness_check():
    # The defect was in four parsers and I fixed the three that had crashed;
    # the fourth was found by a reviewer, and would otherwise have been found
    # by a node label. Parsed rather than grepped, so a docstring quoting the
    # old code does not count as the old code.
    import ast

    src = pathlib.Path(__file__).resolve().parents[1] / "src/onpar/k8s/nodes.py"
    tree = ast.parse(src.read_text())

    def float_calls(node):
        return {
            n.lineno
            for n in ast.walk(node)
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "float"
        }

    inside = {
        line
        for f in ast.walk(tree)
        if isinstance(f, ast.FunctionDef) and f.name == "_finite"
        for line in float_calls(f)
    }
    stray = sorted(float_calls(tree) - inside)
    assert not stray, f"float() outside _finite at nodes.py:{stray}"


# --- the manifest records what the engine could not express ----------------------


def _plan_with_gaps():
    """A plan whose engine cannot express everything the planner asked for."""
    from onpar import catalog
    from onpar.hardware import Hardware
    from onpar.plan import Engine, Requirements, Workload, plan

    hw = Hardware(
        kind="nvidia",
        name="H100",
        total_bytes=80 * 2**30,
        usable_bytes=76 * 2**30,
        bandwidth_gbps=3350.0,
        cores=132,
        devices=4,
    )
    p = plan(
        hw,
        Requirements(Workload.REALTIME),
        model=catalog.get("llama-3.1-8b"),
        force_engine=Engine.OLLAMA,
    )
    return p


def test_the_deployment_records_settings_the_engine_could_not_express():
    # `gaps` was computed inside `deployment_for` and handed back to the
    # caller, and every other artifact surfaces it — launch.json's
    # `not_expressed`, the box README, the JSON manifest. This file is the one
    # a GitOps pipeline applies directly, without ever reading a README, and it
    # was the only one carrying no record that anything had been dropped.
    from onpar.k8s.reconcile import deployment_for

    dep, gaps = deployment_for("demo", "default", "meta-llama/Llama-3.1-8B", _plan_with_gaps())
    assert gaps, "fixture must actually produce gaps or this proves nothing"
    ann = dep["metadata"]["annotations"]
    assert "onpar.dev/not-expressed" in ann
    for g in gaps:
        assert g in ann["onpar.dev/not-expressed"]


def test_a_plan_with_nothing_dropped_carries_no_such_annotation():
    # An annotation reading "nothing was dropped" on every manifest is noise,
    # and an empty one would read as a value nobody set.
    from onpar import catalog
    from onpar.hardware import Hardware
    from onpar.k8s.reconcile import deployment_for
    from onpar.plan import Requirements, Workload, plan

    hw = Hardware(
        kind="nvidia",
        name="H100",
        total_bytes=80 * 2**30,
        usable_bytes=76 * 2**30,
        bandwidth_gbps=3350.0,
        cores=132,
    )
    p = plan(hw, Requirements(Workload.BATCH), model=catalog.get("llama-3.1-8b"))
    dep, gaps = deployment_for("demo", "default", "meta-llama/Llama-3.1-8B", p)
    assert not gaps, "fixture must be gap-free or this proves nothing"
    assert "onpar.dev/not-expressed" not in dep["metadata"]["annotations"]


def test_the_provenance_annotations_are_all_still_there():
    from onpar.k8s.reconcile import deployment_for

    dep, _ = deployment_for("demo", "default", "meta-llama/Llama-3.1-8B", _plan_with_gaps())
    ann = dep["metadata"]["annotations"]
    for key in ("onpar.dev/engine", "onpar.dev/engine-reason", "onpar.dev/standalone"):
        assert key in ann


# --- a count of GPUs is not a count of cards -------------------------------------
# Label keys and values are what GPU Feature Discovery writes at v0.20.2
# (NVIDIA/k8s-device-plugin, internal/lm/resource.go and mig-strategy.go).

MIB = 1024**2
H100 = 81559 * MIB


def nvidia_labels(base="nvidia.com/gpu", **kv):
    """`count=8` becomes `nvidia.com/gpu.count: "8"`; `_` becomes `-` in the key."""
    return {f"{base}.{k.replace('_', '-')}": str(v) for k, v in kv.items()}


def read(labels, **alloc):
    alloc = {k: str(v) for k, v in alloc.pop("alloc").items()} | {"memory": "2Ti"}
    return from_json({"items": [node_json("n", labels=labels, alloc=alloc)]})


@pytest.mark.parametrize("resource", ["nvidia.com/gpu", "nvidia.com/gpu.shared"])
def test_a_time_sliced_node_is_its_physical_cards_and_says_memory_is_not_isolated(resource):
    labels = nvidia_labels(count=8, replicas=10, sharing_strategy="time-slicing", memory=81559)
    (n,) = read(labels, alloc={resource: 80})
    assert n.schedulable and n.devices == 8 and n.resource == resource
    assert "NOT isolated" in n.note and "8 physical" in n.note
    # One card per pod: two replicas can be the same card.
    hw = n.to_hardware()
    assert (hw.devices, hw.total_bytes) == (1, H100)


def test_cards_behind_mig_are_not_counted_as_time_sliced_cards():
    # Under `mixed`, gpu.count covers MIG-enabled cards of the same model too.
    labels = nvidia_labels(count=8, replicas=10, sharing_strategy="time-slicing", memory=81559)
    (n,) = read(labels, alloc={"nvidia.com/gpu": 20})
    assert n.devices == 2


def test_mps_counts_physical_cards_but_refuses_to_size_them():
    labels = nvidia_labels(count=8, replicas=10, sharing_strategy="mps", memory=81559)
    (n,) = read(labels, alloc={"nvidia.com/gpu": 80})
    assert n.devices == 8 and n.to_hardware() is None
    assert "MPS caps each pod at 1/10" in n.unknown and "8.0 GiB" in n.unknown


def test_mig_single_is_sized_to_one_slice():
    labels = nvidia_labels(
        count=56, replicas=1, sharing_strategy="none", memory=4864, product="A100-MIG-1g.5gb"
    ) | {"nvidia.com/mig.strategy": "single"}
    (n,) = read(labels, alloc={"nvidia.com/gpu": 56})
    hw = n.to_hardware()
    assert n.devices == 56
    assert (hw.devices, hw.total_bytes) == (1, 4864 * MIB)
    assert "slice" in n.note


def test_mig_strategy_single_with_mig_switched_off_is_still_whole_cards():
    labels = nvidia_labels(count=8, replicas=1, sharing_strategy="none", memory=81559)
    (n,) = read(labels | {"nvidia.com/mig.strategy": "single"}, alloc={"nvidia.com/gpu": 8})
    assert n.to_hardware().devices == 8 and not n.note


def test_mig_mixed_yields_one_candidate_per_resource():
    labels = (
        nvidia_labels(count=8, replicas=1, sharing_strategy="none", memory=81559)
        | nvidia_labels("nvidia.com/mig-1g.10gb", count=7, memory=9728)
        | nvidia_labels("nvidia.com/mig-3g.40gb", count=2, memory=40448)
    )
    alloc = {"nvidia.com/gpu": 0, "nvidia.com/mig-1g.10gb": 7, "nvidia.com/mig-3g.40gb": 2}
    nodes = {n.resource: n for n in read(labels, alloc=alloc)}
    assert set(nodes) == {"nvidia.com/mig-1g.10gb", "nvidia.com/mig-3g.40gb"}
    assert nodes["nvidia.com/mig-3g.40gb"].to_hardware().total_bytes == 40448 * MIB
    # 7 small slices add up to more than one big one, and must not win for it.
    assert select_node(list(nodes.values()))[0].resource == "nvidia.com/mig-3g.40gb"


def test_a_time_sliced_mig_slice_carries_both_facts():
    base = "nvidia.com/mig-3g.40gb"
    labels = nvidia_labels(base, count=2, replicas=4, sharing_strategy="time-slicing", memory=40448)
    (n,) = read(labels, alloc={f"{base}.shared": 8})
    assert n.devices == 2 and n.to_hardware().total_bytes == 40448 * MIB
    assert "slice" in n.note and "NOT isolated" in n.note


SHARED = {"count": 8, "replicas": 10, "memory": 81559}


@pytest.mark.parametrize(
    ("labels", "alloc", "why"),
    [
        # e.g. a third-party plugin that inflates the count and labels nothing.
        (
            nvidia_labels(count=8, replicas=1, sharing_strategy="none", memory=81559),
            {"nvidia.com/gpu": 80},
            "no sharing scheme we recognise",
        ),
        (nvidia_labels(count=8, memory=81559), {"nvidia.com/gpu": 9}, "gpu.count=8"),
        # Shared by name, with no label saying how.
        (nvidia_labels(**SHARED), {"nvidia.com/gpu.shared": 80}, "do not identify"),
        (nvidia_labels(**SHARED, product="H100-SHARED"), {"nvidia.com/gpu": 80}, "do not identify"),
        (nvidia_labels(**SHARED, sharing_strategy="new"), {"nvidia.com/gpu": 80}, "'new'"),
        # A known scheme whose arithmetic does not add up.
        (
            nvidia_labels(**SHARED, sharing_strategy="time-slicing"),
            {"nvidia.com/gpu": 81},
            "do not account for",
        ),
        (
            nvidia_labels(memory=81559, replicas=10, sharing_strategy="time-slicing"),
            {"nvidia.com/gpu": 80},
            "do not account for",
        ),
        (nvidia_labels(count="junk", memory=81559), {"nvidia.com/gpu": 8}, "unreadable"),
        # MIG with no slice size: the profile name is not a substitute.
        ({GPU_MEMORY_LABEL: "81559"}, {"nvidia.com/mig-1g.10gb": 7}, "mig-1g.10gb.memory"),
        (nvidia_labels(memory=81559), {"nvidia.com/gpu": "1500m"}, "fractional"),
    ],
)
def test_a_count_the_labels_do_not_explain_is_refused_with_the_reason(labels, alloc, why):
    (n,) = read(labels, alloc=alloc)
    assert n.kind == "nvidia" and not n.schedulable and n.to_hardware() is None
    assert why in n.unknown, n.unknown


@pytest.mark.parametrize(
    ("resource", "labels", "count"),
    [
        (
            "nvidia.com/gpu.shared",
            nvidia_labels(count=8, replicas=2, sharing_strategy="time-slicing", memory=81559),
            16,
        ),
        ("nvidia.com/mig-3g.40gb", nvidia_labels("nvidia.com/mig-3g.40gb", memory=40448), 2),
    ],
)
def test_the_deployment_requests_one_of_the_resource_the_node_advertises(resource, labels, count):
    # `nvidia.com/gpu` does not exist on these nodes; asking for it pends forever.
    nodes = read(labels, alloc={resource: count})
    r = reconcile(workload(model="meta-llama/Llama-3.1-8B-Instruct"), nodes)
    pod = r.objects[0]["spec"]["template"]["spec"]
    assert pod["containers"][0]["resources"]["limits"] == {resource: "1"}
    assert nodes[0].note in r.status["warnings"]


# --- planner inputs the CRD carries ----------------------------------------------


@pytest.mark.parametrize(
    ("spec", "tool_calling", "thinking"),
    [
        ({}, False, False),
        ({"toolCalling": True}, True, False),
        ({"thinking": True}, False, True),
        ({"toolCalling": None, "thinking": None}, False, False),
    ],
)
def test_tool_calling_and_thinking_reach_the_planner(spec, tool_calling, thinking):
    req = _requirements(spec)
    assert (req.tool_calling, req.thinking) == (tool_calling, thinking)


def test_tool_calling_and_thinking_change_the_plan():
    def knobs(**over):
        r = reconcile(workload(**over), CLUSTER)
        return {k["setting"]: k["value"] for k in r.status["knobs"]}

    off, on = knobs(), knobs(toolCalling=True, thinking=True)
    assert "tool_calling" not in off and "tool_calling" in on
    assert (off["thinking"], on["thinking"]) == ("False", "True")


def test_the_crd_types_the_new_fields_as_booleans_defaulting_off():
    import yaml

    text = (pathlib.Path(__file__).resolve().parents[1] / "deploy" / "crd.yaml").read_text()
    version = yaml.safe_load(text)["spec"]["versions"][0]
    props = version["schema"]["openAPIV3Schema"]["properties"]["spec"]["properties"]
    for field in ("toolCalling", "thinking"):
        assert (props[field]["type"], props[field]["default"]) == ("boolean", False)


# --- HAMi, DRA and KAI / Run:ai fractions (ADR-0027) ---------------------------


def hami_node(*cards, alloc="80", mem="81559", annotation=None, **labels):
    cards = cards or [hami_card()] * 8
    node = node_json(
        "hami",
        labels=({GPU_MEMORY_LABEL: mem} if mem else {}) | labels,
        alloc={"nvidia.com/gpu": alloc, "memory": "2Ti", "cpu": "192"},
    )
    node["metadata"]["annotations"] = {
        "hami.io/node-nvidia-register": json.dumps(cards) if annotation is None else annotation
    }
    return node


def hami_card(**over):
    card = {"devmem": 81559, "count": 10, "mode": "hami-core", "health": True, "type": "H100"}
    return card | over


def test_a_hami_node_is_its_cards_and_the_pod_requests_its_share():
    (n,) = from_json({"items": [hami_node()]})
    assert (n.devices, n.pod_devices, n.device_bytes) == (8, 8, 81559 * 1024**2)
    assert n.product == "H100"
    assert "memory isolation: soft" in n.note and "hami.io/node-nvidia-register" in n.note
    r = reconcile(workload(), [n])
    limits = r.objects[0]["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]
    assert limits["nvidia.com/gpumem-percentage"] == "100"
    assert int(limits["nvidia.com/gpu"]) <= 8


def test_overcommitted_hami_memory_is_not_sized_as_real():
    (n,) = from_json({"items": [hami_node(*[hami_card(devmem=163118)] * 8)]})
    assert n.limits == {"nvidia.com/gpumem-percentage": "50"}
    assert n.device_bytes == 81559 * 1024**2


def test_hami_memory_scaled_down_is_what_a_pod_gets():
    (n,) = from_json({"items": [hami_node(*[hami_card(devmem=40000)] * 8)]})
    assert n.device_bytes == 40000 * 1024**2


def test_an_unhealthy_or_remote_hami_card_is_not_counted():
    cards = [hami_card(), hami_card(health=False), hami_card(mode="remote")]
    (n,) = from_json({"items": [hami_node(*cards, alloc="10")]})
    assert n.devices == 1 and n.schedulable


@pytest.mark.parametrize(
    ("node", "why"),
    [
        (hami_node(annotation="GPU-a,10,81559,100,H100,0,true:"), "not a JSON list"),
        (hami_node(annotation="[1]"), "not a JSON list"),
        (hami_node(annotation="null"), "not a JSON list"),
        (hami_node(annotation="[]"), "no healthy"),
        (hami_node(hami_card(mode="mig")), "mode"),
        (hami_node(hami_card(mode="mps")), "mode"),
        (hami_node(hami_card(), hami_card(devmem=23034)), "different"),
        (hami_node(hami_card(devmem=0)), "devmem"),
        (hami_node(hami_card(devmem="lots")), "devmem"),
        (hami_node(hami_card(devmem=81559 * 101), alloc="10"), "100x"),
        (hami_node(alloc="81"), "account for"),
        (hami_node(mem=""), "overcommitted"),
        (hami_node(**{"nvidia.com/gpu.sharing-strategy": "time-slicing"}), "unclear"),
    ],
)
def test_a_hami_node_that_cannot_be_read_is_refused(node, why):
    (n,) = from_json({"items": [node]})
    assert not n.schedulable and why in n.unknown, n.unknown


def test_a_node_without_hami_carries_no_extra_limits():
    limits = reconcile(workload(), CLUSTER).objects[0]["spec"]["template"]["spec"]["containers"][0]
    assert set(limits["resources"]["limits"]) == {"nvidia.com/gpu"}


@pytest.mark.parametrize("alloc", [{}, {"nvidia.com/gpu": "0"}])
def test_labelled_gpus_missing_from_allocatable_are_refused_not_called_cpu(alloc):
    labels = nvidia_labels(count=8, memory=81559)
    (n,) = read(labels, alloc=alloc)
    assert n.kind == "nvidia" and not n.schedulable
    assert "DRA" in n.unknown and "resourceslices" in n.unknown


def test_a_node_labelled_with_zero_gpus_is_still_a_cpu_node():
    (n,) = read(nvidia_labels(count=0), alloc={})
    assert n.kind == "cpu"


@pytest.mark.parametrize(
    "key",
    [
        "gpu-fraction",
        "gpu-memory",
        "nvidia.com/container.app.gpu-memory.request",
        "nvidia.com/container.app.gpu-memory.limit",
    ],
)
def test_a_kai_or_runai_fraction_is_refused_rather_than_sized_as_whole_cards(key):
    wl = workload()
    wl["metadata"]["annotations"] = {key: "0.5"}
    r = reconcile(wl, CLUSTER)
    assert not r.objects
    condition = r.status["conditions"][0]
    assert condition["reason"] == "UnsizedGpuFraction" and key in condition["message"]


def test_a_workload_with_other_annotations_is_sized_for_whole_cards():
    wl = workload()
    wl["metadata"]["annotations"] = {"kubectl.kubernetes.io/last-applied-configuration": "{}"}
    assert reconcile(wl, CLUSTER).objects


def test_a_fraction_annotation_does_not_block_a_rollback():
    wl = workload(phase="canary")
    wl["metadata"]["annotations"] = {"gpu-fraction": "0.5"}
    r = reconcile(wl, CLUSTER, regressed=True)
    assert r.demote_to == "shadow" and not r.objects
