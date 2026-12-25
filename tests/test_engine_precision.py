"""ADR-0031: weights are sized at the precision the serving engine loads."""

from __future__ import annotations

import dataclasses

import pytest

from onpar import box, catalog, cli, fit, host, launch
from onpar.engines import _ADAPTERS, AS_PUBLISHED, ENGINE_PRECISIONS
from onpar.hardware_catalog import PROFILES
from onpar.hardware_catalog import get as profile
from onpar.plan import Engine, Requirements, Setting, Workload, plan

GB = 1024**3
PUBLISHED = (Engine.VLLM, Engine.SGLANG, Engine.LLMD, Engine.VLLM_TPU)
CHAT = Requirements(Workload.INTERACTIVE, concurrency=8, context=32_768)


def _launch(tmp_path, model="qwen3.5-9b", on="l40s", **kw):
    return launch.plan(
        model,
        hw=profile(on).to_hardware(),
        context=32_768,
        concurrency=8,
        exists=lambda repo: True,
        cache=tmp_path / "w.json",
        **kw,
    )


def test_the_recorded_l40s_case_sizes_what_vllm_loaded(tmp_path):
    """docs/guide/_runs/aws-l40s-2026-12-25/07-vllm-memory.txt: 17.57 GiB."""
    p = _launch(tmp_path)
    assert isinstance(p, launch.LaunchPlan)
    assert (p.engine, p.quant) == ("vllm", "fp16")
    assert p.fit.weight_bytes / GB == pytest.approx(17.57, rel=0.03)
    # The memory fraction follows: it was 0.56 there and left KV for 4.92 of 8.
    util = float(p.argv[p.argv.index("--gpu-memory-utilization") + 1])
    assert util == pytest.approx(p.fit.total_bytes / p.fit.usable_bytes + 0.08, abs=0.006)
    assert "16 bits: vllm loads the checkpoint as published" in p.fit.explain()
    # Nothing was asked of the engine, so nothing is reported as unexpressed.
    assert not any("quantization" in g for g in p.gaps)


@pytest.mark.parametrize("engine", PUBLISHED)
def test_no_plan_for_a_checkpoint_engine_carries_a_converted_precision(engine):
    kind = "tpu-v6e-8" if engine is Engine.VLLM_TPU else "h100"
    hw = profile(kind).to_hardware()
    for m in catalog.load():
        p = plan(hw, CHAT, m, force_engine=engine)
        assert p.fit.engine == engine.value
        # A repo published quantised (gpt-oss, MXFP4 only) is the one exception.
        own = set(fit.loadable(m, engine.value))
        assert p.fit.quant in own and (own <= set(AS_PUBLISHED) or len(m.quants) == 1), m.id
        for q in {"q3", "q4", "q5", "q6", "q8"} - own:
            with pytest.raises(fit.UnloadablePrecision, match=engine.value):
                plan(hw, CHAT, m, q, force_engine=engine)


def test_every_sizing_surface_agrees_with_the_engine_it_names():
    for p in PROFILES:
        hw = p.to_hardware()
        engine = fit.recommend_runtime(hw, 32_768, 8)[0]
        for f in fit.rank(hw, 32_768, 8)[0]:
            assert f.engine == engine and f.quant in fit.loadable(f.model, engine)
    qwen = catalog.get("qwen3-30b-a3b")
    for row in [x.fit for x in fit.where(qwen, 32_768, 8) if x.fit] + [
        o.fit for o in host.survey(qwen, concurrency=8).options
    ]:
        assert row.quant in fit.loadable(qwen, row.engine)


def test_the_table_covers_every_engine_and_agrees_with_the_file_spellings():
    assert set(ENGINE_PRECISIONS) == set(_ADAPTERS) == {e.value for e in Engine}
    assert set(launch.MLX_SUFFIX) == set(ENGINE_PRECISIONS["mlx"])
    assert set(launch.GGUF_SUFFIX) <= set(ENGINE_PRECISIONS["llama.cpp"])
    for ps in ENGINE_PRECISIONS.values():
        assert set(ps) <= set(catalog.QUANT_BITS)


def test_which_precision_a_published_repo_is():
    nine = catalog.get("qwen3.5-9b")
    of = lambda **kw: fit.loadable(dataclasses.replace(nine, **kw), "vllm")  # noqa: E731
    assert of() == ("fp16",)
    assert of(quants=("bf16", "q4")) == ("bf16",)
    assert of(quants=("fp8", "q4")) == ("fp8",), "the catalogue names an FP8 repo"
    assert of(quants=("fp8", "q4"), repo=None) == ("fp16",), "no repo, so no FP8 repo"
    assert of(quants=("fp16", "fp8")) == ("fp16",), "one repo cannot be both"
    assert of(quants=("q4",)) == ("q4",), "the repo itself is quantised"
    assumed = dataclasses.replace(nine, quants=("fp8", "q4"), repo=None)
    f = fit.size(assumed, profile("l40s").to_hardware(), 8192, 1, "vllm")
    assert "16 is assumed" in f.explain()


@pytest.mark.parametrize("engine", ["llama.cpp", "ollama"])
def test_a_gguf_engine_on_nvidia_still_sizes_gguf(tmp_path, engine):
    p = _launch(tmp_path, engine=engine, tag="qwen:q8")
    assert isinstance(p, launch.LaunchPlan) and p.quant == "q8"
    p = _launch(tmp_path, engine=engine, tag="qwen:q4", quant="q4")
    assert isinstance(p, launch.LaunchPlan) and p.quant == "q4"


def test_the_refusal_names_both_ways_out(tmp_path):
    r = _launch(tmp_path, "qwen3-30b-a3b")
    assert isinstance(r, launch.Refusal)
    assert "at fp16" in r.reason and "86.9 GB" in r.reason
    assert "--engine llama.cpp" in r.next_step and "at q4" in r.next_step
    assert "pre-quantised repo" in r.next_step and "catalog-add" in r.next_step
    # And the first way out is real, not advice nobody checked.
    out = _launch(tmp_path, "qwen3-30b-a3b", engine="llama.cpp")
    assert isinstance(out, launch.LaunchPlan) and out.quant == "q4"


def test_the_refusal_offers_no_gguf_engine_where_none_runs():
    hw = profile("tpu-v5e-8").to_hardware()
    f = fit.size(catalog.get("kimi-k3"), hw, 8192, 1)
    assert not f.feasible and "no GGUF engine" in fit.ways_out(f, hw)


def test_an_engine_that_tried_every_precision_is_not_told_to_switch():
    hw = profile("m4-pro-48").to_hardware()
    f = fit.size(catalog.get("kimi-k3"), hw, 8192, 8)
    assert f.engine == "mlx" and f.quant == "q4" and fit.ways_out(f, hw) == ""


def test_an_unloadable_quant_is_a_usage_error(monkeypatch, capsys):
    monkeypatch.setattr(launch.hardware, "detect", lambda: profile("l40s").to_hardware())
    for argv in (
        ["run", "qwen3.5-9b", "--quant", "q4", "--dry-run"],
        ["host", "qwen3.5-9b", "--quant", "q4"],
    ):
        assert cli.main(argv) == 2, argv
        err = capsys.readouterr().err
        assert "vllm" in err and "fp16, bf16, fp8" in err


def test_a_box_skips_the_targets_that_cannot_load_the_quant(tmp_path):
    kw = {"exists": lambda r: True, "revision": lambda r: "a" * 40, "cache": tmp_path / "w.json"}
    b = box.build("qwen3.5-9b", quant="q4", today="2026-12-25", **kw)
    assert b.targets and all(t.engine not in {e.value for e in PUBLISHED} for t in b.targets)
    assert any("cannot load" in s.reason for s in b.skipped)
    cuda = tuple(t for t in box.TARGETS if profile(t.profile_id).kind == "nvidia")
    with pytest.raises(fit.UnloadablePrecision):
        box.build("qwen3.5-9b", quant="q4", targets=cuda, today="2026-12-25", **kw)


def test_an_fp8_repo_keeps_its_flag():
    p = plan(profile("h100").to_hardware(), CHAT, catalog.get("devstral-small-2-24b"), "fp8")
    assert p.get(Setting.QUANTIZATION).value == "fp8"


def test_a_repo_published_quantised_is_not_sized_at_sixteen_bits() -> None:
    """gpt-oss ships MXFP4 only; 16 bits would refuse a model that loads."""
    from onpar import catalog, fit

    m = next(m for m in catalog.load() if m.id == "gpt-oss-20b")
    assert fit.loadable(m, "vllm") == ("q4",)
