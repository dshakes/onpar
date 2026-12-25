"""Defects found on the first real GPU cluster run (EKS, L40S, 2026-12-25)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import pathlib
import subprocess
from unittest import mock

import pytest
import yaml

from onpar import box, hardware
from onpar.k8s import controller
from onpar.k8s.nodes import GPU_MEMORY_LABEL, from_json
from onpar.k8s.reconcile import reconcile

ROOT = pathlib.Path(__file__).resolve().parent.parent

NODES = from_json(
    {
        "items": [
            {
                "metadata": {"name": "l40s", "labels": {GPU_MEMORY_LABEL: "46068"}},
                "status": {"allocatable": {"nvidia.com/gpu": "1", "memory": "128Gi", "cpu": "16"}},
            }
        ]
    }
)


def _workload(**spec) -> dict:
    return {
        "metadata": {"name": "triage", "namespace": "default"},
        "spec": {"model": "Qwen/Qwen3.5-9B", "workload": "interactive", **spec},
    }


def _plugin():
    loader = importlib.machinery.SourceFileLoader("kubectl_onpar", str(ROOT / "kubectl-onpar"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


# --- 1. the YAML reader ---------------------------------------------------------

FLOW = """\
apiVersion: onpar.dev/v1alpha1
kind: InferenceWorkload
metadata: {name: triage, namespace: ml}
spec:
  model: Qwen/Qwen3-32B
  workload: interactive       # or batch / realtime
  prefixSharing: 0.9          # agent fleets
  nodeSelector: {pool: "gpu, #1", nested: {a: 'b''c'}}
"""


def test_flow_mappings_and_trailing_comments_parse_as_yaml_does():
    assert _plugin()._tiny_yaml(FLOW) == yaml.safe_load(FLOW)


def test_the_example_in_the_deploy_readme_parses():
    text = (ROOT / "deploy/README.md").read_text().split("```yaml\n")[1].split("```")[0]
    assert _plugin()._tiny_yaml(text) == yaml.safe_load(text)


@pytest.mark.parametrize(
    "document",
    [
        "",
        "[1, 2]",
        "42",
        '"a string"',
        "{name: triage}",
        "- a\n- b\n",
        "metadata: {name: triage\n",
        "metadata: {name:triage}\n",
        "metadata: {a: b} trailing\n",
        "metadata: [a]\n",
        "metadata: triage\n",
        "metadata: {name: 5}\nspec: {model: x}\n",
        "spec: triage\n",
        "spec: {model: 5}\n",
        "spec: {model: {a: b}}\n",
        "spec:\n  model: Qwen/Qwen3-32B\n  nodeSelector: gpu\n",
        "metadata: {annotations: yes}\n",
        "spec: |\n  model: x\n",
        "spec:\n  model: x\n    deeper: y\n",
        "spec:\n\tmodel: x\n",
        "a: 1\n---\nb: 2\n",
        "a: " + "{a: " * 5000 + "}" * 5000,
        '{"spec": ' * 100000,
        '{"metadata": "x"}',
        '{"spec": [1]}',
    ],
)
def test_a_bad_document_is_one_line_and_exit_2(document, tmp_path, capsys):
    plugin = _plugin()
    path = tmp_path / "w.yaml"
    path.write_text(document)
    with mock.patch.object(plugin, "read_cluster", return_value=NODES):
        assert plugin.main(["plan", "-f", str(path)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and err.count("\n") == 1, err


@pytest.mark.parametrize("field", ["metadata", "spec"])
def test_reconcile_names_the_offending_value(field):
    with pytest.raises(ValueError, match=f"{field} must be a mapping, got 'oops'"):
        reconcile({**_workload(), field: "oops"}, NODES)


def test_an_infinite_number_falls_back_instead_of_overflowing():
    assert reconcile(_workload(concurrency=float("inf")), NODES).objects


# --- 2. the controller says why -------------------------------------------------


class Fake(controller.Kubectl):
    """A cluster with one workload, and a kubectl that may predate 1.24."""

    def __init__(self, item: dict, available: int = 0, old: bool = False) -> None:
        super().__init__()
        object.__setattr__(self, "state", (item, available, old))
        object.__setattr__(self, "applied", [])

    def run(self, args, stdin=None):
        item, available, old = self.state
        if args[:2] == ["get", "deployment"]:
            return json.dumps({"status": {"availableReplicas": available}})
        if args[0] == "get":
            return json.dumps({"items": [item]})
        if args[0] == "apply":
            self.applied.append(json.loads(stdin)["kind"])
        if old and "--subresource=status" in args:
            raise RuntimeError("kubectl patch x failed: error: unknown flag: --subresource")
        return ""


def _line(kc, capsys) -> str:
    controller.run(kc, max_passes=1, nodes=NODES)
    return capsys.readouterr().out.strip()


def test_an_old_kubectl_is_named_on_the_line(capsys):
    line = _line(Fake(_workload(), old=True), capsys)
    assert "default/triage: failed: kubectl 1.24 or newer is required" in line


def test_not_ready_yet_is_not_failed_or_blocked(capsys):
    assert "triage: not ready yet: " in _line(Fake(_workload()), capsys)
    assert _line(Fake(_workload(), available=1), capsys).endswith("triage: ok")
    refused = _line(Fake(_workload(model="nobody/nothing")), capsys)
    assert "triage: blocked: ModelNotInCatalogue: " in refused


def test_the_reason_is_printable_and_bounded(capsys):
    line = _line(Fake(_workload(model="x\x1b[2J\n" + "y" * 500)), capsys)
    assert line.isprintable() and len(line) <= len("[onpar] default/triage: ") + 200


def test_non_mapping_metadata_does_not_kill_the_pass(capsys):
    line = _line(Fake({"metadata": "oops", "spec": {}}), capsys)
    assert "failed: metadata must be a mapping" in line


def test_kubectl_failures_lead_with_stderr_not_the_patch_body():
    done = subprocess.CompletedProcess([], 1, "", "forbidden")
    with mock.patch("subprocess.run", return_value=done), pytest.raises(RuntimeError) as e:
        controller.Kubectl().patch_status("n", "ns", {"a": "z" * 500})
    assert str(e.value) == "kubectl patch inferenceworkloads.onpar.dev failed: forbidden"


# --- 3, 4, 5, 7. what gets applied ----------------------------------------------


def _assert_servable(deployment: dict, service: dict, port: int) -> None:
    pod = deployment["spec"]["template"]["spec"]
    (c,) = pod["containers"]
    for probe in (c["startupProbe"], c["readinessProbe"]):
        assert probe["httpGet"] == {"path": "/health", "port": port}
    startup = c["startupProbe"]
    assert startup["periodSeconds"] * startup["failureThreshold"] == 30 * 60
    assert "livenessProbe" not in c
    assert c["command"][-2:] == ["--host", "0.0.0.0"] and c["command"].count("--host") == 1

    mounts = {m["name"]: m["mountPath"] for m in c["volumeMounts"]}
    volumes = {v["name"]: v for v in pod["volumes"]}
    assert mounts == {"hf-cache": "/root/.cache/huggingface", "dshm": "/dev/shm"}
    assert volumes["hf-cache"]["emptyDir"] == {}
    assert volumes["dshm"]["emptyDir"]["medium"] == "Memory"
    assert {"name": "HF_HOME", "value": mounts["hf-cache"]} in c["env"]
    assert not any("persistentVolumeClaim" in v for v in pod["volumes"])

    assert service["kind"] == "Service" and service["spec"]["type"] == "ClusterIP"
    assert service["metadata"]["name"] == deployment["metadata"]["name"]
    assert service["metadata"]["namespace"] == deployment["metadata"]["namespace"]
    assert service["metadata"]["labels"] == deployment["metadata"]["labels"]
    assert service["spec"]["selector"] == deployment["spec"]["selector"]["matchLabels"]
    assert service["spec"]["ports"] == [{"name": "http", "port": port, "targetPort": port}]


@pytest.mark.parametrize(
    ("spec", "port", "version"),
    [({}, 8000, "vLLM 0.35.0"), ({"prefixSharing": 0.9}, 30000, "SGLang 1.0.1")],
)
def test_the_operator_applies_a_probed_deployment_and_a_service(spec, port, version):
    deployment, service = reconcile(_workload(**spec), NODES).objects
    assert deployment["kind"] == "Deployment"
    _assert_servable(*yaml.safe_load_all(yaml.safe_dump_all([deployment, service])), port)
    notes = deployment["metadata"]["annotations"]
    assert "unpinned" in notes["onpar.dev/image"] and version in notes["onpar.dev/image"]
    assert "PersistentVolumeClaim" in notes["onpar.dev/weights-cache"]


def test_the_controller_applies_the_service():
    kc = Fake(_workload())
    controller.reconcile_once(kc, nodes=NODES)
    assert kc.applied == ["Deployment", "Service"]


@pytest.fixture(scope="module")
def manifests(tmp_path_factory):
    built = box.build(
        "qwen3-30b-a3b",
        today="2026-12-25",
        exists=lambda r: True,
        revision=lambda r: None,
        cache=tmp_path_factory.mktemp("c") / "w.json",
    )
    return {n: text for n, text in built.files if n.endswith("kubernetes.yaml")}


def test_every_box_manifest_is_probed_cached_and_served(manifests):
    assert manifests
    for name, text in manifests.items():
        deployment, service = yaml.safe_load_all(text)
        port = deployment["spec"]["template"]["spec"]["containers"][0]["ports"][0]["containerPort"]
        _assert_servable(deployment, service, port)
        header = " ".join(ln.lstrip("# ") for ln in text.splitlines() if ln.startswith("#"))
        assert "PersistentVolumeClaim" in header and "unpinned" in header, name
    rocm = manifests["targets/linux-rocm/kubernetes.yaml"]
    assert "vLLM 0.35.0" not in rocm, "that run did not use AMD's image"


# --- 6. bandwidth for a detected card -------------------------------------------


def _detect(*cards: str):
    done = subprocess.CompletedProcess([], 0, "\n".join(cards), "")
    with mock.patch("shutil.which", return_value="/x"), mock.patch("subprocess.run") as run:
        run.return_value = done
        return hardware._detect_nvidia()


@pytest.mark.parametrize(
    ("card", "bandwidth"),
    [
        ("NVIDIA L40S, 46068", 864),
        ("NVIDIA GeForce RTX 4090, 24564", 1008),
        ("NVIDIA A100-SXM4-80GB, 81920", 2039),
        ("NVIDIA H100 80GB HBM3, 81559", 3350),
    ],
)
def test_a_catalogued_card_gets_the_catalogue_bandwidth_and_says_so(card, bandwidth):
    hw = _detect(card)
    assert hw.bandwidth_gbps == bandwidth
    assert "hardware catalogue" in hw.note and "not a measurement" in hw.note


@pytest.mark.parametrize(
    "cards",
    [
        ["NVIDIA GeForce RTX 4090 Laptop GPU, 16376"],
        ["NVIDIA H100 PCIe, 81559"],
        ["NVIDIA Quadro Mystery, 24000"],
        ["NVIDIA L40S, 23000"],  # the name matches, the memory does not
        ["NVIDIA L40S, 46068", "NVIDIA L4, 23034"],
    ],
)
def test_an_uncatalogued_card_stays_unknown(cards):
    hw = _detect(*cards)
    assert hw.bandwidth_gbps is None and "catalogue" not in hw.note


def test_two_cards_scale_like_the_catalogue():
    assert _detect(*["NVIDIA L40S, 46068"] * 2).bandwidth_gbps == pytest.approx(864 * 1.85)


def test_an_amd_card_is_matched_too():
    cards = {"card0": {"VRAM Total Memory (B)": str(192 * 1024**3), "Card Series": "AMD MI300X"}}
    done = subprocess.CompletedProcess([], 0, json.dumps(cards), "")
    with mock.patch("shutil.which", return_value="/x"), mock.patch("subprocess.run") as run:
        run.return_value = done
        assert hardware._detect_amd().bandwidth_gbps == 5300


def test_a_rollback_survives_a_failed_status_write_and_updates_recreate() -> None:
    """Demote runs before the status write; a pinned GPU pod cannot surge."""
    import inspect

    from onpar.k8s import controller, reconcile

    src = inspect.getsource(controller.reconcile_once)
    assert src.index("kc.demote(") < src.index("kc.patch_status(name, ns, r.status)")
    assert '"strategy": {"type": "Recreate"}' in inspect.getsource(reconcile)
