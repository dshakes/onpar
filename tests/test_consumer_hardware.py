"""Consumer and prosumer hardware: catalogue, engine choice, detection."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from onpar import catalog, cli, fit, hardware, hardware_catalog, launch
from onpar.plan import Engine, Requirements, Workload, _pick_engine

GB = 1024**3

#: The profiles that predate the `source` field.
UNSOURCED = {
    "cpu-64",
    "tpu-v5e-8",
    "tpu-v6e-8",
    "tpu-v5p-4",
    "m4-pro-48",
    "rtx-4090",
    "l4",
    "rtx-5090",
    "a100-40",
    "l40s",
    "a100-80",
    "h100",
    "m4-max-128",
    "h200",
    "mi300x",
    "b200",
    "h100-x2",
    "m3-ultra-512",
    "h100-x4",
    "h200-x8",
}
ADDED = [p for p in hardware_catalog.PROFILES if p.id not in UNSOURCED]


def test_no_new_profile_carries_an_unsourced_bandwidth() -> None:
    assert ADDED
    assert not [p.id for p in ADDED if not p.source]


@pytest.mark.parametrize("profile", ADDED, ids=lambda p: p.id)
def test_every_added_profile_sizes_a_small_model(profile: hardware_catalog.Profile) -> None:
    # llama.cpp: a 12 GB card cannot hold even the 4B at vLLM's 16 bits.
    engine = "mlx" if profile.kind == "apple" else "llama.cpp"
    f = fit.size(catalog.get("qwen3.5-4b"), profile.to_hardware(), 4096, 1, engine)
    assert f.feasible, f.explain()
    assert f.tokens_per_sec
    assert profile.hourly_usd is None, "owned hardware has no rental price"


@pytest.mark.parametrize(
    ("profile_id", "engine"),
    [
        ("cpu-64", Engine.LLAMA_CPP),
        ("snapdragon-x-elite", Engine.LLAMA_CPP),
        ("arc-a770", Engine.LLAMA_CPP),
        ("rx-7900-xtx", Engine.LLAMA_CPP),
        ("ryzen-ai-max-395", Engine.LLAMA_CPP),
        ("mi300x", Engine.VLLM),
        ("rtx-3060", Engine.VLLM),
        ("dgx-spark", Engine.VLLM),
    ],
)
def test_engine_choice(profile_id: str, engine: Engine) -> None:
    hw = hardware_catalog.get(profile_id).to_hardware()
    for workload, concurrency in ((Workload.INTERACTIVE, 1), (Workload.BATCH, 64)):
        picked = _pick_engine(hw, Requirements(workload, concurrency))[0]
        if profile_id in ("rtx-3060", "dgx-spark") and workload is Workload.BATCH:
            continue  # NVIDIA batch at 64 is llm-d, unchanged
        assert picked is engine


def test_a_rocm_smi_radeon_name_is_consumer_and_instinct_is_not() -> None:
    base = hardware_catalog.get("mi300x").to_hardware()
    req = Requirements(Workload.INTERACTIVE)
    from dataclasses import replace

    named = replace(base, name="Navi 31 [Radeon RX 7900 XT/7900 XTX]")
    assert _pick_engine(named, req)[0] is Engine.LLAMA_CPP
    assert _pick_engine(replace(base, name="AMD Instinct MI300X OAM"), req)[0] is Engine.VLLM


def test_intel_may_be_forced_to_llama_cpp_but_not_vllm() -> None:
    assert "intel" in launch.ENGINE_HARDWARE[Engine.LLAMA_CPP]
    assert "intel" not in launch.ENGINE_HARDWARE[Engine.VLLM]


def test_fit_on_a_12gb_card_shows_the_gguf_list(monkeypatch, capsys) -> None:
    hw = hardware_catalog.get("rtx-3060").to_hardware()
    monkeypatch.setattr(cli.hardware, "detect", lambda: hw)
    assert cli.main(["fit"]) == 0
    out = capsys.readouterr().out
    assert "nothing in the catalog fits" in out
    assert "These fit with llama.cpp instead" in out
    assert "runtime -> vllm" in out, "offered, not switched"


# --- detection --------------------------------------------------------------

MEM64 = "MemTotal:       65000000 kB\n"


def _jetson(monkeypatch, tmp_path, model: str | None, meminfo: str = MEM64) -> None:
    model_path, mem_path = tmp_path / "model", tmp_path / "meminfo"
    if model is not None:
        model_path.write_text(model)
    mem_path.write_text(meminfo)
    monkeypatch.setattr(hardware, "_DEVICE_TREE_MODEL", str(model_path))
    monkeypatch.setattr(hardware, "_MEMINFO", str(mem_path))


def test_jetson_agx_orin_is_detected(monkeypatch, tmp_path) -> None:
    _jetson(monkeypatch, tmp_path, "NVIDIA Jetson AGX Orin Developer Kit\x00")
    hw = hardware._detect_jetson()
    assert hw and hw.kind == "nvidia" and hw.name == "Jetson AGX Orin"
    assert hw.bandwidth_gbps == 204.8
    assert hw.usable_bytes == int(65000000 * 1024 * 0.75)


def test_another_jetson_has_unknown_bandwidth(monkeypatch, tmp_path) -> None:
    _jetson(monkeypatch, tmp_path, "NVIDIA Jetson Orin Nano\x00", "MemTotal: 7800000 kB\n")
    hw = hardware._detect_jetson()
    assert hw and hw.bandwidth_gbps is None


@pytest.mark.parametrize(
    ("model", "meminfo"),
    [
        (None, MEM64),
        ("Raspberry Pi 5\x00", MEM64),
        ("NVIDIA Jetson AGX Orin\x00", "MemTotal: many kB\n"),
    ],
)
def test_jetson_fails_closed(monkeypatch, tmp_path, model, meminfo) -> None:
    _jetson(monkeypatch, tmp_path, model, meminfo)
    assert hardware._detect_jetson() is None


def _xpu(monkeypatch, outputs: dict[tuple[str, ...], str] | Exception) -> None:
    monkeypatch.setattr(hardware.shutil, "which", lambda name: f"/usr/bin/{name}")

    def run(argv, **_):
        if isinstance(outputs, Exception):
            raise outputs
        return SimpleNamespace(stdout=outputs[tuple(argv[2:-1])])

    monkeypatch.setattr(hardware.subprocess, "run", run)


def _listing(*names: str) -> str:
    return json.dumps(
        {"device_list": [{"device_id": i, "device_name": n} for i, n in enumerate(names)]}
    )


def test_arc_is_detected_and_the_integrated_gpu_is_not_counted(monkeypatch) -> None:
    _xpu(
        monkeypatch,
        {
            (): _listing("Intel(R) Arc(TM) B580 Graphics", "Intel(R) Arc(TM) Graphics"),
            ("-d", "0"): json.dumps({"memory_physical_size_byte": str(12 * GB)}),
        },
    )
    hw = hardware._detect_intel()
    assert hw and hw.kind == "intel" and hw.devices == 1
    assert hw.total_bytes == 12 * GB and hw.bandwidth_gbps == 456


@pytest.mark.parametrize(
    "outputs",
    [
        OSError("gone"),
        subprocess.TimeoutExpired("xpu-smi", 10),
        {(): "not json"},
        {(): "[]"},
        {(): json.dumps({"device_list": [None]})},
        {(): _listing("Intel(R) Arc(TM) A770 Graphics"), ("-d", "0"): "{}"},
    ],
)
def test_intel_fails_closed(monkeypatch, outputs) -> None:
    _xpu(monkeypatch, outputs)
    assert hardware._detect_intel() is None


def test_intel_without_the_tool(monkeypatch) -> None:
    monkeypatch.setattr(hardware.shutil, "which", lambda _: None)
    assert hardware._detect_intel() is None


def _windows_smi(monkeypatch, stdout: str) -> None:
    monkeypatch.setattr(hardware.platform, "system", lambda: "Windows")
    monkeypatch.setattr(hardware.shutil, "which", lambda n: n if n == "nvidia-smi" else None)
    monkeypatch.setattr(hardware.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=stdout))
    monkeypatch.setattr(hardware, "_DEVICE_TREE_MODEL", "/nonexistent")
    monkeypatch.setattr(hardware, "_MEMINFO", "/nonexistent")


def test_nvidia_on_windows(monkeypatch) -> None:
    _windows_smi(monkeypatch, "NVIDIA GeForce RTX 4070 Ti SUPER, 16376\r\n")
    hw = hardware.detect()
    assert hw.kind == "nvidia" and hw.bandwidth_gbps == 672


def test_nvidia_without_a_memory_figure_falls_back_to_cpu(monkeypatch) -> None:
    _windows_smi(monkeypatch, "NVIDIA GB10, [N/A]\n")
    assert hardware.detect().kind == "cpu"
