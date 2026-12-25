"""Numbers recorded on 2026-12-25 (docs/guide/_runs/aws-l40s-*, aws-second-run-*)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from onpar import catalog, fit
from onpar.fit import GB
from onpar.hardware_catalog import get
from onpar.k8s.nodes import from_json
from onpar.k8s.reconcile import deployment_for, select_node
from onpar.plan import Requirements, Workload, plan


def test_the_l40s_speed_estimate_is_within_10_percent_of_and_below_the_measurement() -> None:
    hw = get("l40s").to_hardware()
    f = fit.size(catalog.get("qwen3.5-9b"), hw, 32768, 8)
    assert 0.9 * 44.5 <= f.tokens_per_sec <= 44.5
    assert "at 100% of peak" in f.explain() and "roofline estimate" in f.explain()


def test_only_nvidia_moved_off_the_shared_efficiency() -> None:
    assert fit.bandwidth_efficiency("nvidia") == 1.0
    for kind in ("apple", "cpu", "amd", "intel", "tpu"):
        assert fit.bandwidth_efficiency(kind) == 0.72


def test_gpt_oss_weights_are_the_published_checkpoint_on_vllm() -> None:
    hw = get("l4").to_hardware()
    m = catalog.get("gpt-oss-20b")
    f = fit.size(m, hw, 4096, 2, "vllm")
    # vLLM reported 13.8 GiB loaded on an L4 (recorded 2026-12-25); bits per
    # weight gave 10.9, and the Hub's file total (13.76e9 bytes) 12.8.
    assert f.weight_bytes / GB == pytest.approx(13.8, rel=0.03)
    assert f.feasible
    assert "published checkpoint" in f.explain()


def test_ceilings_agree_with_solve_on_the_checkpoint_size() -> None:
    hw = get("l4").to_hardware()
    m = catalog.get("gpt-oss-20b")
    ctx = fit.max_context(m, "q4", hw, 2, "vllm")
    assert fit.solve(m, "q4", hw, ctx, 2, "vllm").feasible
    batch = fit.max_concurrency(m, "q4", hw, 4096, "vllm")
    assert fit.solve(m, "q4", hw, 4096, batch, "vllm").feasible
    assert not fit.solve(m, "q4", hw, 4096, batch + 1, "vllm").feasible


def test_gguf_engines_and_bare_arithmetic_keep_bits_per_weight() -> None:
    hw = get("l4").to_hardware()
    m = catalog.get("gpt-oss-20b")
    assert fit.solve(m, "q4", hw, 4096, 1, "llama.cpp").weight_bytes == m.weight_bytes("q4")
    assert fit.solve(m, "q4", hw, 4096, 1).weight_bytes == m.weight_bytes("q4")
    # The floor never lowers the arithmetic (gpt-oss-120b: 65.2e9 < 116.8B x 4.5).
    big = replace(m, checkpoint_gb=1.0)
    assert fit.solve(big, "q4", hw, 4096, 1, "vllm").weight_bytes == m.weight_bytes("q4")


def _node(name: str, **spec: object) -> dict:
    ready = spec.pop("ready", "True")
    return {
        "metadata": {"name": name, "labels": {"nvidia.com/gpu.memory": "23034"}},
        "spec": spec,
        "status": {
            "conditions": [{"type": "Ready", "status": ready}],
            "allocatable": {"nvidia.com/gpu": "1", "memory": "64Gi", "cpu": "16"},
        },
    }


def _taint(key: str, effect: str) -> dict:
    return {"taints": [{"key": key, "effect": effect}]}


@pytest.mark.parametrize(
    ("spec", "why"),
    [
        # The recorded one: `NotReady,SchedulingDisabled`.
        (
            {
                "ready": "Unknown",
                "unschedulable": True,
                **_taint("node.kubernetes.io/unreachable", "NoExecute"),
            },
            "not schedulable: cordoned, NotReady",
        ),
        ({"unschedulable": True}, "not schedulable: cordoned"),
        ({"ready": "False"}, "not schedulable: NotReady"),
        (_taint("team", "NoSchedule"), "not schedulable: taint team:NoSchedule"),
        (_taint("team", "NoExecute"), "not schedulable: taint team:NoExecute"),
        (
            _taint("node.kubernetes.io/disk-pressure", "NoSchedule"),
            "not schedulable: taint node.kubernetes.io/disk-pressure:NoSchedule",
        ),
        (_taint("nvidia.com/gpu", "NoSchedule"), ""),
        (_taint("team", "PreferNoSchedule"), ""),
    ],
)
def test_only_a_node_the_pod_can_land_on_is_a_candidate(spec: dict, why: str) -> None:
    nodes = from_json({"items": [_node("good"), _node("z-other", **spec)]})
    assert len(nodes) == 2, "blocked nodes are still listed"
    assert nodes[1].blocked == why
    _, reason = select_node(nodes)
    assert f"among {1 if why else 2} candidate" in reason


def test_a_cluster_of_blocked_nodes_says_which_and_why() -> None:
    node, reason = select_node(from_json({"items": [_node("a", unschedulable=True)]}))
    assert node is None
    assert "not schedulable: cordoned (a)" in reason


def test_the_generated_pod_tolerates_the_gpu_taint_it_is_sized_past() -> None:
    hw = get("l4").to_hardware()
    model = catalog.get("qwen3.5-4b")
    p = plan(hw, Requirements(Workload.INTERACTIVE, 1, 4096), model)
    dep, _ = deployment_for("m", "default", model.repo, p, gpu_resource="nvidia.com/mig-1g.5gb")
    assert dep["spec"]["template"]["spec"]["tolerations"] == [
        {"key": "nvidia.com/gpu", "operator": "Exists"}
    ]
