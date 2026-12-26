"""onpar CLI. Stdlib only — `uv run onpar fit` must work with zero install."""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import pathlib
import shlex
import signal
import sys
import textwrap
from collections.abc import Callable
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from . import catalog, engine, fit, hardware, term
from .events import ENV as EVENTS_ENV

if TYPE_CHECKING:  # imported lazily at the call sites — `onpar fit` must stay cheap
    from .prove.collect import Collection
    from .prove.graders import EvalItem
    from .prove.judge import Agreement, JudgeFn

GB = 1024**3


class UsageError(ValueError):
    """The invocation itself is wrong (exit 2: fix it, do not retry).

    A `ValueError` so every existing `except ValueError` still catches it;
    `main()` maps it, and `KeyError` (an unknown catalogue id), to 2.
    """


def _say(args: argparse.Namespace, prose: str, *, to_err: bool = False, **fields: Any) -> None:
    """Print a notice that is not the command's result.

    Under `--json`, stdout must be JSON and only JSON: an `{"error": ...}`
    object goes there and the prose goes to stderr for a human. Otherwise the
    prose goes to stdout, or to stderr when `to_err` (a diagnostic, not output).
    """
    if getattr(args, "json", False):
        print(json.dumps({"error": " ".join(prose.split()), **fields}))
        to_err = True
    print(prose, file=sys.stderr if to_err else sys.stdout)


def _from_file(path: str | os.PathLike[str], parse: Callable[[str], Any]) -> Any:
    """Read `path` and `parse` its text; any `ValueError` is re-raised naming the file.

    The decoder's own message carries line and column, but not which of the
    several files a command takes it came from.
    """
    p = pathlib.Path(path)
    try:
        return parse(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError(f"{p}: {e}") from e


def _size_arg(s: str) -> str:
    """argparse `type=` for context flags: validate, keep the string.

    A bad value used to surface from inside the command as exit 1 — "the world
    did not cooperate" — when it is the invocation that is wrong. Raising here
    makes argparse say so with exit 2, and the commands keep parsing the string
    themselves exactly as before.
    """
    try:
        n = _parse_size(s)
    except (ValueError, OverflowError) as e:  # `infk` overflows, `nank` is a ValueError
        raise argparse.ArgumentTypeError(f"not a context size: {s!r} ({e})") from e
    if n < 1:
        raise argparse.ArgumentTypeError(f"context must be >= 1, got {s}")
    return s


def _pos_int(s: str) -> int:
    """argparse `type=` for counts that must be at least 1 (`--concurrency`)."""
    try:
        n = int(s)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"invalid int value: {s!r}") from e
    if n < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1, got {n}")
    return n


def _levels_arg(s: str) -> tuple[int, ...]:
    """argparse `type=` for `--load`: distinct positive integers, comma-separated."""
    levels = tuple(_pos_int(part.strip()) for part in s.split(","))
    if len(set(levels)) != len(levels):
        raise argparse.ArgumentTypeError(f"a level is repeated: {s!r}")
    return levels


def _ms_arg(s: str) -> float:
    """argparse `type=` for a latency objective: a finite number above zero."""
    try:
        ms = float(s)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"invalid number: {s!r}") from e
    if not (math.isfinite(ms) and ms > 0):
        raise argparse.ArgumentTypeError(f"must be a positive number of ms, got {s!r}")
    return ms


def _iso_date_arg(s: str) -> str:
    """argparse `type=` for ISO-date flags: validate, keep the string."""
    from datetime import date

    try:
        date.fromisoformat(s)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"not an ISO date (YYYY-MM-DD): {s!r}") from e
    return s


def _cost_arg(s: str) -> float:
    """argparse `type=` for dollar amounts: finite and non-negative, or exit 2."""
    try:
        value = float(s)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"invalid dollar amount: {s!r}") from e
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(f"must be a non-negative number of dollars, got {s}")
    return value


def _bar_arg(s: str) -> float:
    """argparse `type=` for `--bar`: a fraction in (0, 1), or a usage error (exit 2).

    Checked at parse time so a typo costs nothing, rather than after a
    collection has spent every request. `95` is the natural slip, so say so.
    """
    from .prove.equivalence import check_bar

    try:
        value = float(s)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e
    try:
        check_bar(value)
    except ValueError as e:
        msg = str(e)
        if "between 0 and 1" in msg and 10 <= value <= 100:
            msg += f" — the bar is a fraction, did you mean {value / 100:g}?"
        raise argparse.ArgumentTypeError(msg) from e
    return value


#: Mirrored from `prove.noise.DEFAULT_MARGIN` / `learn.TRACKS` so building the
#: parser does not import those packages (~45 ms); tests/test_cli.py pins them equal.
_DEFAULT_MARGIN = 0.05
_LEARN_TRACKS = ("basics", "intermediate", "hardware", "serving", "hosting")


def _add_non_inferior_flags(p: argparse.ArgumentParser, *, changes: str) -> None:
    """`--margin` and `--require-non-inferior`, worded once for both commands."""
    p.add_argument(
        "--margin",
        type=_margin_arg,
        default=_DEFAULT_MARGIN,
        help=(
            "with --incumbent-endpoint: how far below the incumbent's own "
            "repeatability the candidate may fall and still read as non-inferior, "
            "as a fraction (default 0.05, five points). Printed beside the bar; "
            "it changes no verdict unless --require-non-inferior is given"
        ),
    )
    p.add_argument(
        "--require-non-inferior",
        action="store_true",
        dest="require_non_inferior",
        help=(
            "with --incumbent-endpoint: a shape that clears the bar must also "
            "read non-inferior to the incumbent's own re-run at --margin. It can "
            f"only hold traffic back, never move more; it changes {changes}"
        ),
    )


def _margin_arg(s: str) -> float:
    """argparse `type=` for `--margin`: a fraction in (0, 1), or a usage error (exit 2)."""
    from .prove.noise import check_margin

    try:
        value = float(s)
        check_margin(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e
    return value


def _parse_size(s: str) -> int:
    """'32k' -> 32768, '128000' -> 128000."""
    s = s.strip().lower()
    if s.endswith("k"):
        return int(float(s[:-1]) * 1024)
    if s.endswith("m"):
        return int(float(s[:-1]) * 1024 * 1024)
    return int(s)


def _lic(m: catalog.ModelSpec) -> str:
    return f"{m.license} {'OK' if m.license_ok else '!'}"


#: What every throughput figure in this project actually is. Stated once and
#: emitted beside the number on every machine-readable surface, because a
#: disclosure that each surface re-decides is a disclosure one of them will
#: eventually omit — which is exactly what happened here.
ROOFLINE_BASIS = "memory-bandwidth roofline, not measured"


def cmd_fit(args: argparse.Namespace) -> int:
    hw = hardware.detect()
    ctx, conc = _parse_size(args.context), args.concurrency

    if args.explain:
        m = catalog.get(args.explain)
        f = fit.size(m, hw, ctx, conc)
        # `--explain` returned before the `--json` branch below, so
        # `fit --explain X --json` printed the human block and ignored the flag
        # entirely — a flag that silently does nothing is worse than one that
        # errors, because a script consuming it parses prose as JSON.
        if args.json:
            print(
                json.dumps(
                    {
                        "model": m.id,
                        "quant": f.quant,
                        "engine": f.engine,
                        "context": ctx,
                        "concurrency": conc,
                        "weight_bytes": f.weight_bytes,
                        "kv_bytes": f.kv_bytes,
                        "overhead_bytes": f.overhead_bytes,
                        "total_bytes": f.total_bytes,
                        "usable_bytes": f.usable_bytes,
                        "headroom_bytes": f.headroom_bytes,
                        "tokens_per_sec": f.tokens_per_sec,
                        # Invariant 6, and the reason this is here rather than
                        # only in `--explain`: a human sees the `~` in the table
                        # and the pointer to `--explain`; a program reading this
                        # JSON sees a bare integer. `mcp`, `sdk` and `ui` all
                        # carried this basis and only the CLI's machine-readable
                        # surface — the one most likely to be piped into someone
                        # else's capacity planning — did not.
                        "estimate_basis": ROOFLINE_BASIS,
                        "feasible": f.feasible,
                        "explain": f.explain(),
                    },
                    indent=2,
                )
            )
            return 0 if f.feasible else 1
        # Unconditional. `--quiet` is documented as "hide the NOT FEASIBLE
        # section", and `--explain` has no such section — it is one model. The
        # gate here meant `fit --explain X --quiet` printed *nothing* and exited
        # 0, which reads as "no answer" rather than as a suppressed list.
        print(f"\n{f.explain()}\n")
        print(f"  verdict: {'FITS' if f.feasible else 'DOES NOT FIT'}\n")
        return 0 if f.feasible else 1

    # Through the engine — ADR-0016. This called `fit.rank()` and assembled its
    # own shape, which is how the CLI's JSON came to omit the roofline
    # disclosure every other surface carried. The wire format below is
    # unchanged; only the source of the numbers moved.
    report = engine.fit(context=ctx, concurrency=conc, hw=hw)
    feasible, rejected = report.feasible, report.rejected

    if args.json:
        print(
            json.dumps(
                {
                    "hardware": hw.to_dict(),
                    "context": ctx,
                    "concurrency": conc,
                    "feasible": [
                        {
                            "id": c.model_id,
                            "quant": c.quant,
                            "verified": c.architecture_verified,
                            "weights_gb": round(c.weights_gb, 1),
                            "kv_gb": round(c.kv_gb, 1),
                            "total_gb": round(c.total_gb, 1),
                            "headroom_gb": round(c.headroom_gb, 1),
                            # This surface has always rounded to a whole
                            # number here, and rounding is formatting.
                            "tokens_per_sec": (
                                round(c.tokens_per_sec_estimate)
                                if c.tokens_per_sec_estimate
                                else None
                            ),
                            # See the note on the other emission site above.
                            "estimate_basis": ROOFLINE_BASIS,
                            "license": c.license,
                            "license_ok": c.license_clean_commercial,
                        }
                        for c in feasible
                    ],
                    "rejected": [{"id": r.model_id, "reason": r.reason} for r in rejected],
                    "runtime": dict(
                        zip(("name", "why"), fit.recommend_runtime(hw, ctx, conc), strict=True)
                    ),
                },
                indent=2,
            )
        )
        return 0

    bw = f" · {hw.bandwidth_gbps:g} GB/s" if hw.bandwidth_gbps else ""
    dev = f" · {hw.devices}x" if hw.devices > 1 else ""
    print(f"\n  {hw.name} · {hw.cores or '?'} cores · {hw.total_gb:.0f} GB{bw}{dev}")
    print(f"  usable for inference: {hw.usable_gb:.0f} GB")
    if hw.note:
        print(f"  {hw.note}")

    print(f"\n  FEASIBLE at {ctx:,} context, concurrency {conc}\n")
    if not feasible:
        print("  nothing in the catalog fits. try a smaller context or --concurrency 1\n")
        if gguf := fit.gguf_fits(hw, ctx, conc):
            print("  These fit with llama.cpp instead (add --engine llama.cpp to `onpar run`):\n")
            for f in gguf:
                flag = "" if f.model.verified else " ?"
                tps = f"~{f.tokens_per_sec:.0f} tok/s" if f.tokens_per_sec else "?"
                print(
                    f"  {f.model.name[:24] + flag:<26}{f.quant:<7}"
                    f"{f.total_bytes / GB:>7.1f}G  {tps}"
                )
            print()
    else:
        # `term.out.paint` is the identity off a TTY, so a pipe gets these bytes
        # exactly as before; on a TTY the header is bold and verdicts coloured.
        t = term.out
        head = (
            f"{'model':<26}{'quant':<7}{'weights':>8}{'kv':>8}{'total':>8}"
            f"{'free':>8}{'~tok/s':>8}  license"
        )
        print(f"  {t.paint(head, bold=True)}")
        print(f"  {'-' * 88}")
        for c in feasible:
            flag = " ?" if not c.architecture_verified else ""
            tps = f"{c.tokens_per_sec_estimate:.0f}" if c.tokens_per_sec_estimate else "-"
            slow = f" {t.paint('slow', 'incumbent')}" if c.slow else ""
            ok = t.paint("OK", "proof") if c.license_clean_commercial else t.paint("!", "alarm")
            print(
                f"  {c.name[:24] + flag:<26}{c.quant:<7}"
                f"{c.weights_gb:>7.1f}G{c.kv_gb:>7.1f}G"
                f"{c.total_gb:>7.1f}G{c.headroom_gb:>7.1f}G"
                f"{tps:>8}{slow}  {c.license} {ok}"
            )

    if rejected and not args.quiet:
        print("\n  NOT FEASIBLE\n")
        for r in rejected:
            print(f"  {r.name[:24]:<26}{term.out.paint(r.reason, 'ink2')}")

    name, why = fit.recommend_runtime(hw, ctx, conc)
    print(f"\n  runtime -> {name}")
    for line in _wrap(why, 76):
        print(f"             {line}")

    unverified = [c for c in feasible if not c.architecture_verified]
    if unverified:
        print(
            f"\n  ? = architecture unverified; KV figures are estimates ({len(unverified)} shown)"
        )
    # The ~tok/s column is a memory-bandwidth roofline, and this is the surface
    # that says so. `--explain` has carried "(roofline estimate, not measured)"
    # all along and `--json` carries `estimate_basis`, but the default table —
    # the one nearly everyone reads — printed the number bare. The convention in
    # CLAUDE.md is that roofline projections say they are roofline projections,
    # and two surfaces out of three obeyed it.
    #
    # It matters more than a label usually would: the bandwidth efficiency that
    # scales every figure in that column has barely been measured (#222: two
    # NVIDIA recordings, nothing else). A number nobody has validated should not
    # be the one number on the page with no qualifier.
    print(
        "\n  ~tok/s is a memory-bandwidth roofline, not a measurement — `onpar measure` measures."
    )
    print("  onpar fit --explain <model-id>   # show the arithmetic\n")
    return 0


def _wrap(text: str, width: int) -> list[str]:
    out, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out


def cmd_where(args: argparse.Namespace) -> int:
    """Which hardware classes can serve this model."""
    m = catalog.get(args.model)
    ctx, conc = _parse_size(args.context), args.concurrency
    placements = fit.where(m, ctx, conc)

    if args.json:
        print(
            json.dumps(
                {
                    "model": m.id,
                    "context": ctx,
                    "concurrency": conc,
                    "placements": [
                        {
                            "profile": p.profile_id,
                            "name": p.profile_name,
                            "feasible": p.feasible,
                            "quant": p.fit.quant if p.fit else None,
                            "engine": p.fit.engine if p.fit else None,
                            "total_gb": round(p.fit.total_bytes / GB, 1) if p.fit else None,
                            "tokens_per_sec": (
                                round(p.tokens_per_sec) if p.tokens_per_sec else None
                            ),
                            "hourly_usd": p.hourly_usd,
                            "usd_per_mtok": (
                                round(p.cost_per_mtok_usd, 2) if p.cost_per_mtok_usd else None
                            ),
                            # How optimistic the two figures above are for an
                            # MoE at this batch. Absent for dense models and at
                            # batch 1, where they carry no routing risk.
                            "moe_batch_optimism": (
                                round(p.moe_batch_optimism, 1) if p.moe_batch_optimism else None
                            ),
                            "reason": p.reason or None,
                        }
                        for p in placements
                    ],
                },
                indent=2,
            )
        )
        return 0

    ok = [p for p in placements if p.feasible]
    no = [p for p in placements if not p.feasible]

    print(f"\n  {m.name} · {m.params_b:g}B", end="")
    if m.is_moe:
        print(f" ({m.active_b:g}B active, MoE)", end="")
    print(f" · {_lic(m)}")
    print(f"  at {ctx:,} context, concurrency {conc}\n")

    if ok:
        print(
            f"  {'hardware':<26}{'engine':<11}{'quant':<7}"
            f"{'total':>8}{'~tok/s':>8}{'$/hr':>8}{'$/Mtok':>9}"
        )
        print(f"  {'-' * 77}")
        for p in ok:
            f = p.fit
            tps = f"{p.tokens_per_sec:.0f}" if p.tokens_per_sec else "-"
            hr = f"{p.hourly_usd:.2f}" if p.hourly_usd is not None else "-"
            mt = f"{p.cost_per_mtok_usd:.2f}" if p.cost_per_mtok_usd else "-"
            slow = " slow" if f and f.slow else ""
            print(
                f"  {p.profile_name[:24]:<26}{f.engine:<11}{f.quant:<7}"
                f"{f.total_bytes / GB:>7.1f}G{tps:>8}{hr:>8}{mt:>9}{slow}"
            )
    else:
        print("  Nothing in the hardware catalogue can serve this model at that shape.\n")

    if no and not args.quiet:
        print("\n  WILL NOT RUN")
        for p in no:
            print(f"  {p.profile_name[:24]:<26}{p.reason}")

    # "saturated single-stream" was true of an older `cost_per_mtok_usd` that
    # divided by one stream's output. It uses aggregate throughput now, and its
    # own docstring records that "real cost is higher" was wrong by more in the
    # other direction. A stale caveat is worse than none: it tells the reader to
    # correct in a direction that no longer applies.
    notes = [
        "\n  $/Mtok assumes the machine is busy at the requested concurrency;",
        "  a box at 10% utilisation costs about ten times this per token.",
        "  Throughput figures are roofline estimates, not measurements.",
    ]
    spread = max((p.moe_batch_optimism or 1.0) for p in placements) if placements else 1.0
    if spread > 1.0:
        notes.append(
            f"  MoE: the weight read is held at the active-parameter count, exact only at"
            f" batch 1. Throughput and $/Mtok are the optimistic end of a band up to"
            f" {spread:.1f}x wide — see `onpar fit --explain`."
        )
    print("\n".join(notes) + "\n")
    return 0


def cmd_catalog_add(args: argparse.Namespace) -> int:
    """Add a model to the catalogue from its own published config.

    The point is that new models arrive constantly and none of them should need
    a release of this tool. The geometry is read from the model's `config.json`
    — the same ground truth `onpar catalog` verifies against — and written to
    a drop-in file, so the model is available on the very next command.

    Nothing is guessed. A config missing a field we need is an error, because a
    guessed head count produces a confident and wrong memory figure.
    """
    from . import catalog_update as cu

    if not args.network:
        print(
            f"\n  Reading {args.repo}'s config.json needs network access, which is opt-in."
            "\n  Re-run with --network.\n"
        )
        return 0

    url = f"https://huggingface.co/{args.repo}/raw/main/config.json"
    try:
        arch = cu.parse_config(json.loads(cu.http_fetch(url)))
    except cu.ConfigError as e:
        print(f"error: {args.repo}: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 — network and JSON, reported not raised
        print(f"error: could not read {url}: {e}", file=sys.stderr)
        return 1

    model_id = args.id or args.repo.split("/")[-1].lower()
    params = args.params_b
    spec = {
        "id": model_id,
        "name": args.name or args.repo.split("/")[-1],
        "params_b": params,
        "active_b": args.active_b if args.active_b is not None else params,
        "layers": arch.layers,
        "kv_heads": arch.kv_heads,
        "head_dim": arch.head_dim,
        "kv_scheme": arch.kv_scheme,
        "max_context": arch.max_context,
        "license": args.license,
        "license_ok": args.license_ok,
        "quants": list(args.quants.split(",")),
        # False on purpose. The geometry came from the config, but nobody has
        # checked the parameter count or the licence, and the catalogue's `?`
        # marker is how the tool stays honest about that.
        "verified": False,
        "repo": args.repo,
    }
    spec.update(arch.optional_fields())

    dest = pathlib.Path(args.out).expanduser() if args.out else _drop_in_dir() / f"{model_id}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({"models": [spec]}, indent=2) + "\n", encoding="utf-8")

    print(f"\n  wrote {dest}")
    print(f"  {model_id}: {arch.layers} layers · {arch.kv_heads} kv-heads · {arch.kv_scheme}")
    print(f"  marked unverified — the geometry is from {args.repo}'s config, the")
    print("  parameter count and licence are what you passed in.\n")
    print(f"  onpar fit --explain {model_id}\n")
    return 0


def _drop_in_dir() -> pathlib.Path:
    """Where `catalog add` writes, and `catalog.sources()` reads."""
    base = os.environ.get("XDG_CONFIG_HOME", pathlib.Path.home() / ".config")
    return pathlib.Path(base) / "onpar" / "models.d"


def cmd_build(args: argparse.Namespace) -> int:
    """Say what you are building; get a deployment and how to prove it.

    The whole flow in one command: read the sentence, size the machine, choose,
    configure, critique, and hand over. It stops at the door — nothing here runs
    anything.
    """
    from .session import Session

    s = Session()
    if args.resume:
        s = _from_file(args.resume, Session.from_json)
    # `Session.turn()` — one step per external turn, which is where a
    # worth-asking question gets committed to `s.asked`. Committing on an
    # intermediate call whose Turn is then discarded is how the single most
    # valuable question got silently lost before a user ever saw it. That rule
    # used to be written out here and again in `mcp._build`; it now belongs to
    # the method, so a third caller cannot get it subtly wrong.
    fields = {}
    for name in ("concurrency", "context", "ttft_ms", "itl_ms", "prefix_sharing"):
        v = getattr(args, name, None)
        if v is not None:
            fields[name] = _parse_size(v) if name == "context" else v
    # Only when stated. A store_true flag is False by default, and False here
    # would read as "the user said this workload never calls tools".
    if getattr(args, "tool_calling", False):
        fields["tool_calling"] = True
    if getattr(args, "thinking", False):
        fields["thinking"] = True
    if getattr(args, "structured_output", False):
        fields["structured_output"] = True

    turn = s.turn(
        description=" ".join(args.description) if args.description else "",
        machine=args.on or None,
        # Only detect when nothing is known yet: a bare `--resume` must not
        # silently re-detect the local machine and discard a saved `--on`
        # profile (e.g. a remote "h100").
        detect_hardware=s.hw is None,
        **fields,
    )
    if args.json:
        print(
            json.dumps(
                {
                    "stage": turn.stage.value,
                    "said": turn.said,
                    "question": turn.question,
                    "evidence": list(turn.evidence),
                    "assuming": list(turn.assuming),
                    "answer": s.answer(),
                    "state": json.loads(s.to_json()),
                },
                indent=2,
            )
        )
        return 0

    print()
    print(turn.render())
    print()
    print(s.answer())
    print()
    if args.save:
        pathlib.Path(args.save).write_text(s.to_json(), encoding="utf-8")
        print(f"  session saved to {args.save} — resume with --resume {args.save}\n")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """Serve a model on this machine. The only command here that starts anything.

    Still no cutover: this binds loopback and hands you a URL. Moving production
    traffic onto it is a separate, human decision — see `onpar prove`.
    """
    from . import launch

    p = launch.plan(
        args.model,
        quant=args.quant,
        context=_parse_size(args.context),
        concurrency=args.concurrency,
        port=args.port,
        host=args.host,
        engine=args.engine,
        tag=args.tag,
        thinking=args.thinking,
        structured_output=args.structured_output,
        use_case=args.use_case,
    )
    print()
    print(p.render())
    print()
    if isinstance(p, launch.Refusal):
        return 1
    if args.dry_run:
        print("  --dry-run: nothing was started.\n")
        return 0

    # The engine is in its own session: a closing terminal reaches only onpar, so
    # treat it as Ctrl-C, which stops the engine while it is still loading.
    hangup = getattr(signal, "SIGHUP", None)
    previous = None
    if hangup:
        with contextlib.suppress(ValueError, OSError):
            previous = signal.signal(hangup, signal.default_int_handler)
    try:
        ep = launch.serve(p)
    finally:
        if previous is not None:
            signal.signal(hangup, previous)
    print(f"\n  ready in {ep.ready_seconds:.0f}s — {ep.base}/v1  (pid {ep.pid})")
    print(f"  curl {ep.base}/v1/models")
    print("  ctrl-c to stop\n", flush=True)
    return _serve_until_signalled(ep)


def _serve_until_signalled(ep) -> int:
    """Block until the engine exits or we are told to stop — then actually stop it.

    `stop()` was correct and nothing called it. This function exited straight
    into `ep.wait()`, so a signal killed onpar and left the engine serving,
    holding the GPU, with the port still open. Measured against a real run:
    onpar gone, `mlx_lm` alive, endpoint still answering.

    Interactive Ctrl-C hid it for as long as it existed, because the engine then
    shared the terminal's process group and got its own SIGINT. It now has its own
    group, so every signal has to be passed on from here. Every other way of stopping a
    process reaches onpar alone: `kill`, systemd, `docker stop`, a Kubernetes
    pod eviction. Those are also the ways it gets stopped when nobody is
    watching, which is when an engine still holding a GPU costs the most.

    Signal policy lives here rather than in `launch`, because a library that
    installs process-wide handlers surprises whoever imports it.
    """
    import signal as _signal

    stopping = False

    def teardown(signum, _frame):
        nonlocal stopping
        if stopping:  # a second Ctrl-C: let the default handler have it
            raise KeyboardInterrupt
        stopping = True
        name = _signal.Signals(signum).name
        print(f"\n  {name} — stopping {ep.model}...", flush=True)
        survivors = ep.stop()
        if survivors:
            pids = ", ".join(str(x) for x in survivors)
            print(f"  WARNING  {len(survivors)} process(es) would not die: {pids}")
            print("           they may still hold the device.", flush=True)
        else:
            print("  stopped.", flush=True)

    previous = {}
    hangup = getattr(_signal, "SIGHUP", None)
    for sig in (_signal.SIGINT, _signal.SIGTERM, *([hangup] if hangup else [])):
        # Not the main thread → signal() raises; the handler is a nicety, not a
        # requirement, and failing to install it must not stop a server running.
        with contextlib.suppress(ValueError, OSError):
            previous[sig] = _signal.signal(sig, teardown)
    try:
        return ep.wait()
    except KeyboardInterrupt:
        ep.stop()
        return 130
    finally:
        for sig, handler in previous.items():
            with contextlib.suppress(ValueError, OSError):
                _signal.signal(sig, handler)


def cmd_host(args: argparse.Namespace) -> int:
    """Where to run a model this machine cannot, cheapest first.

    The other side of `run`: that one refuses when the model does not fit and
    names this. Nothing here spends money or holds a credential — it ranks the
    options against a dated price registry and, with `--write`, emits a deploy
    artifact you run yourself.
    """
    from . import host

    m = catalog.get(args.model)
    s = host.survey(
        m,
        quant=args.quant,
        context=_parse_size(args.context),
        concurrency=args.concurrency,
        free_only=args.free_only,
    )

    if args.json:
        print(json.dumps(host.to_dict(s), indent=2))
        return 0

    print()
    print(s.render())

    if not s.options:
        return 1

    chosen = host.find(s, args.provider) if args.provider else s.cheapest
    if chosen is None:
        known = ", ".join(sorted({o.provider.id for o in s.options}))
        # Exit 1, not 2: the call is well-formed and the answer is no.
        raise ValueError(f"no option at provider {args.provider!r} fits this model. Fits: {known}")

    print("  PICK")
    print(chosen.render())
    for note in chosen.provider.notes:
        for line in _wrap(note, 72):
            print(f"    {line}")
    print()

    if not args.write:
        print(f"  onpar host {m.id} --write ./deploy   # emit the deploy files")
        print(f"  onpar host {m.id} --free-only        # only what costs nothing")
        print("  Nothing was written, nothing was started, no provider was contacted.\n")
        return 0

    art = host.artifact(chosen, context=_parse_size(args.context), concurrency=args.concurrency)
    written = art.write(args.write)
    print(f"  WROTE  ({len(written)} file(s) to {args.write})")
    for path in written:
        print(f"    {path}")
    print("\n  NEXT")
    for i, step in enumerate(art.how, 1):
        for j, line in enumerate(_wrap(step, 70)):
            print(f"    {f'{i}.' if j == 0 else '  ':<4}{line}")
    print(
        "\n  Run these yourself. onpar never authenticates to a provider, and\n"
        "  these files bill your account, not ours.\n"
    )
    return 0


def cmd_cache(args: argparse.Namespace) -> int:
    """What proving N models left on disk, and — only when asked twice — less of it.

    Reads the engines' cache, never a cache of ours. Deletion needs both an
    explicit `evict` and `--yes`, and a pinned repo is never in the plan: an
    eval sweep that evicts the incumbent destroys the comparison it exists for.
    """
    from . import cache

    state = cache.load_state()
    budget = cache.parse_bytes(args.budget) if args.budget else state.budget_bytes

    if args.action in ("pin", "unpin"):
        if not args.repo:
            raise UsageError(f"{args.action} needs a repo, e.g. mlx-community/Llama-3.1-8B-4bit")
        st = cache.pin(args.repo, None) if args.action == "pin" else cache.unpin(args.repo, None)
        print(f"\n  pinned: {', '.join(st.pinned) or 'nothing'}\n")
        return 0

    root = cache.hub_dir()
    found = cache.entries(root)

    if args.action == "evict":
        if budget is None:
            raise UsageError("evict needs a budget, e.g. --budget 200G")
        plan = cache.plan_eviction(found, budget, state.pinned)
        print(plan.render())
        if not plan.evict:
            return 0
        result = cache.apply_eviction(plan, confirm=args.yes, root=root)
        print(result.render())
        return 0

    remembered = bool(args.budget) and budget != state.budget_bytes
    if remembered:
        cache.save_state(cache.State(pinned=state.pinned, budget_bytes=budget))
    u = cache.usage(root, budget_bytes=budget, pinned=state.pinned)
    if getattr(args, "json", False):
        pins = {p.casefold() for p in u.pinned}
        print(
            json.dumps(
                {
                    "root": str(u.root),
                    "total_bytes": u.total_bytes,
                    "free_bytes": u.free_bytes,
                    "budget_bytes": u.budget_bytes,
                    "over_by": u.over_by,
                    "entries": [
                        {
                            "repo": e.repo,
                            "kind": e.kind,
                            "bytes": e.bytes,
                            "age_days": round(e.age_days, 1),
                            "pinned": e.repo.casefold() in pins,
                        }
                        for e in u.entries
                    ],
                },
                indent=2,
            )
        )
        return 0
    print(u.render())
    if remembered:
        print(f"  budget remembered: {cache.human(budget or 0)} — evict defaults to it now\n")
    if u.entries:
        print("  onpar cache pin <repo>              # never evict this one")
        print("  onpar cache evict --budget 200G     # show what would go\n")
    return 0


def cmd_box(args: argparse.Namespace) -> int:
    """Assemble the OCI artifact of ADR-0005. Writes files; pushes nothing.

    The push commands are printed for you to run. onpar holds no registry
    credential, reads no token, and contacts no registry — the same boundary
    `host` keeps.
    """
    from . import box
    from .prove.receipt import Receipt

    receipt = None
    if args.receipt:
        receipt = _from_file(args.receipt, Receipt.from_json)

    b = box.build(
        args.model,
        quant=args.quant,
        context=_parse_size(args.context),
        concurrency=args.concurrency,
        receipt=receipt,
        ref=args.ref,
    )

    if getattr(args, "json", False) and not args.write:
        print(json.dumps(asdict(b), indent=2, default=str))
        return 0

    print()
    print(b.render())
    print()

    if not args.write:
        print(f"  onpar box {b.model.id} --write ./{b.model.id}-box   # emit the artifact")
        print(f"  onpar box {b.model.id} --receipt receipt.json       # attach the proof")
        print("  Nothing was written, nothing was pushed, no registry was contacted.\n")
        return 0

    written = b.write(args.write)
    print(f"  WROTE  ({len(written)} file(s) to {args.write})")
    for path in written:
        print(f"    {path}")
    print("\n  PUSH")
    for command in b.push_commands(args.write):
        print(f"    {command}")
    print(
        "\n  Run these yourself. onpar holds no registry credential, reads no\n"
        "  token, and has contacted no registry.\n"
    )
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    """Notice new models without being asked. Stages; never publishes."""
    from . import watch

    if args.list:
        rows = watch.pending()
        if not rows:
            print("\n  nothing staged\n")
            return 0
        print(f"\n  {len(rows)} staged, waiting on a parameter count and a licence read:\n")
        for m in rows:
            print(f"  {m.get('id', '?'):<28}{m.get('layers', '?')} layers  {m.get('repo', '')}")
        print("\n  onpar catalog-add <repo> --params-b <N> --network   # promote\n")
        return 0

    if args.install:
        fragment, where = watch.install_schedule(interval_hours=args.every_hours)
        print(f"\n  Save this as {where}\n")
        print(fragment)
        print(
            "  Not installed for you: a recurring job that reaches the network is\n"
            "  your decision, and a tool that scheduled itself would be doing the\n"
            "  opposite of what this project promises.\n"
        )
        return 0

    if not args.network:
        _say(
            args,
            "\n  Discovery reads a public index, which needs network access.\n"
            "  Re-run with --network. Nothing is ever sent — only fetched.\n",
            needs="--network",
        )
        return 0

    from . import catalog_update as cu

    report = watch.run(cu.http_fetch, limit=args.limit, max_add=args.max_add)
    if args.json:
        print(report.to_json())
        return 0
    print()
    print(report.render())
    print()
    return 0


def cmd_observe(args: argparse.Namespace) -> int:
    """Put the gateway in front of a provider and record what goes through it.

    This is the one command that enters the request path, so it says so, names
    where the prompts will land, and never moves traffic — see ADR-0015 and the
    gateway's own refusal of a startup `--percent`.
    """
    from . import core, observe

    try:
        binary = observe.find_gateway()
    except FileNotFoundError as exc:
        print(f"\n  {exc}\n")
        return 1
    if binary is None:
        print(
            "\n  No gateway binary found.\n\n"
            "  Install it:    pip install onpar-gateway\n"
            "  From source:   cargo build --release -p onpar-gateway\n"
            "  Or point at one: ONPAR_GATEWAY_BIN=/path/to/onpar-gateway\n\n"
            "  `onpar fit` needs none of this — the gateway is only for capture.\n"
        )
        return 1

    home = observe.state_dir()
    capture = pathlib.Path(args.capture) if args.capture else home / "captures.log"

    # Say this BEFORE traffic is captured, not after. `observe` writes encrypted
    # captures through the Rust gateway, but reading them back needs the
    # compiled extension — so without it the chain collects happily and fails at
    # `distill`, by which point the traffic has been through the proxy and the
    # user has an unreadable log. Found by running the chain end to end: six
    # real requests captured, 2859 bytes on disk, and distill answered "the
    # compiled extension is not installed".
    #
    # A warning rather than a refusal: the capture itself is real and the file
    # keeps its value the moment onpar-core is installed. Refusing would
    # throw away traffic that is already fine.
    if not args.no_capture and not core.available():
        print(
            f"\n  Heads up: captures will be written but cannot be read back yet.\n"
            f"  {core.why_unavailable()}\n"
            f"  `onpar distill` needs it. Install it before you rely on this run.\n",
            file=sys.stderr,
        )
    argv = observe.gateway_argv(
        binary,
        args.upstream,
        port=args.port,
        candidate=args.candidate,
        capture=capture,
        key=home / "capture.key",
        no_capture=args.no_capture,
    )
    # One line, and only what the binary does not already print — it announces
    # the capture path, the upstream and the bound address itself, and saying
    # them twice reads as two different things happening.
    #
    # Flushed explicitly: Python's stdout is block-buffered when it is not a
    # terminal, and `run_gateway` hands the same fd to a child that writes
    # immediately. Without this the banner arrives after the gateway's, or —
    # when the process is killed rather than exiting — not at all, which is
    # exactly how it behaved the first time it was piped to a file.
    print("\n  In your request path from now until Ctrl-C, and not after (ADR-0015).", flush=True)
    return observe.run_gateway(argv)


def _namer_from(args: argparse.Namespace) -> Callable[[str], str]:
    """An `ask` for the cluster namer, over the endpoint the user named.

    Temperature 0, because a report whose row names change between two runs of
    the same traffic is a report nobody trusts — and the structural description
    underneath is stable regardless.
    """
    from .prove.collect import OPENER, chat_url, endpoint_ask

    model = args.name_model
    if via := getattr(args, "name_via", None):
        # No small output cap here: a closed model that thinks would spend it all.
        converse = endpoint_ask(model=model, timeout=30, retries=1, via=via)
        return lambda prompt: converse([{"role": "user", "content": prompt}], [])[0]
    url = chat_url(args.name_endpoint)

    def ask(prompt: str) -> str:
        import urllib.request

        body = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
                # A name is three words. Capping this is also the cheapest
                # defence against a reply that tries to be a document.
                "max_tokens": 24,
            }
        ).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        # Captured prompts go to the host that was named, and follow no redirect off it.
        with OPENER.open(req, timeout=30) as r:
            reply = json.loads(r.read())
        return str(reply["choices"][0]["message"].get("content") or "")

    return ask


def cmd_distill(args: argparse.Namespace) -> int:
    """Turn a capture log into the eval set `onpar prove` reads."""
    from . import observe

    import_files: list[str] = getattr(args, "import_files", None) or []
    unredacted: bool = getattr(args, "unredacted", False)
    rows: list[dict] = []
    skip_summary: dict[str, int] = {}

    # ── imported traces ───────────────────────────────────────────────────────
    if import_files:
        from . import core as _core
        from .distill.importers import load as _import_load

        if not unredacted and not _core.available():
            print(
                f"\n  Importing traces requires redaction: {_core.why_unavailable()}\n"
                "  Pass --unredacted to skip (eval set will contain unredacted text).\n",
                file=sys.stderr,
            )
            return 1

        for imp_path in import_files:
            imp_rows, imp_skips = _import_load(imp_path, unredacted=unredacted)
            rows.extend(imp_rows)
            for reason, n in imp_skips.items():
                skip_summary[reason] = skip_summary.get(reason, 0) + n

    # ── capture log ───────────────────────────────────────────────────────────
    # Read when explicitly requested via --capture, or when no --import given.
    capture_explicit = bool(getattr(args, "capture", None))
    read_log = capture_explicit or not import_files

    if read_log:
        from . import core

        if not core.available():
            _say(args, f"\n  {core.why_unavailable()}\n", to_err=True)
            return 1

        home = observe.state_dir()
        log = pathlib.Path(args.capture) if args.capture else home / "captures.log"
        key_path = pathlib.Path(args.key) if args.key else home / "capture.key"

        if not log.exists():
            if not import_files:
                print(f"\n  No capture log at {log}. Run `onpar observe` first.\n")
                return 1
            # --import is the only source; a missing default log is fine
        elif not key_path.exists():
            # Never `load_or_create_key` here: a fresh key would decrypt nothing
            # and report an empty log, which reads as "no traffic" rather than
            # "wrong key" — the most misleading answer available.
            print(f"\n  No key at {key_path}. It is written when the gateway first records.\n")
            return 1
        else:
            cap_rows = core.read_captures(str(log), key_path.read_bytes())
            if not cap_rows and not import_files:
                print(f"\n  {log} holds no captures yet.\n")
                return 1
            rows.extend(cap_rows)

    if not rows:
        print("\n  No rows to distill. Run `onpar observe` first, or pass --import.\n")
        return 1

    # ── skip summary ──────────────────────────────────────────────────────────
    if skip_summary:
        print("\n  skipped during import:")
        for reason in sorted(skip_summary):
            print(f"    {skip_summary[reason]:>4}  {reason}")

    # ── distill + write ───────────────────────────────────────────────────────
    # A namer only when an endpoint is given. Naming sends captured prompts to a
    # model, which is the one thing in this pipeline that leaves the machine —
    # so it is opt-in per run, never a default, and never inferred from some
    # other endpoint the user configured for a different purpose (NFR-2).
    _connect_providers(args, ("name", args.name_model))
    namer = _namer_from(args) if getattr(args, "name_endpoint", "") else None
    doc, report = observe.distill(
        rows,
        budget=args.budget,
        min_per_cluster=args.min_per_cluster,
        name_with=namer,
    )
    out = observe.write_eval_set(doc, pathlib.Path(args.out))
    if args.json:
        print(json.dumps(doc, indent=2, sort_keys=True))
        return 0
    print()
    print(report.render())
    print(f"\n  wrote {out}")
    print(
        f"  next: onpar prove {out} "
        "--candidate-endpoint <url> --candidate <model>\n"
        "        (the endpoint is required — without it every candidate answer "
        "in this file is blank)\n"
    )
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    """Walk the chain, record what the evidence permits, and stop at the gate.

    The only command that runs the whole loop, and the one most worth being
    clear about what it does not do: it never moves traffic. `gate.decide`
    returns `ADVANCE` as a proposal, this prints it, and a human applies it
    through the gateway's control surface — which records a reason and refuses
    an unconfirmed increase (invariant 8).
    """
    from datetime import date

    from . import core, migrate, observe

    path = migrate.state_path(args.state)

    if args.status:
        if not path.exists():
            _say(args, f"\n  No migration in progress ({path} does not exist).\n", state=str(path))
            return 1
        st = migrate.load_state(path)
        if getattr(args, "json", False):
            print(json.dumps(asdict(st) | {"stage": asdict(st.stage())}, indent=2, default=str))
            return 0
        print(f"\n  migration to {st.candidate}, started {st.started}")
        print(f"  currently {st.stage().render()}  ·  {len(st.runs)} runs recorded\n")
        for r in st.runs[-5:]:
            # The reason is the decision; cut at 60 characters it read "7 more neede".
            # Wrapped under its own row instead, so a long hold stays legible.
            head = f"  {r.when}  {r.action:<9} {r.items:>4} items  "
            body = textwrap.wrap(r.reason, width=max(40, _term_width() - len(head)))
            print(head + (body[0] if body else ""))
            for more in body[1:]:
                print(" " * len(head) + more)
        print()
        return 0

    if args.install:
        fragment, where = migrate.install_schedule(
            interval_hours=args.every_hours, state=args.state or ""
        )
        print(f"\n  Save this in {where}\n")
        print(f"  {fragment}")
        print(
            "  Not installed for you: a recurring job that reads your captured\n"
            "  traffic is your decision.\n"
        )
        return 0

    if not args.candidate:
        raise UsageError("--candidate is required: name the model being evaluated")
    _connect_sides(args)
    if args.require_non_inferior and not args.incumbent_endpoint:
        raise UsageError(
            "--require-non-inferior needs --incumbent-endpoint: the candidate is "
            "compared against the incumbent's own re-run, and nothing else re-asks it"
        )
    if args.gateway is not None and not args.gateway.startswith(("http://", "https://")):
        raise UsageError(f"--gateway must be an http:// or https:// URL, got {args.gateway!r}")
    if not core.available():
        _say(args, f"\n  {core.why_unavailable()}\n", to_err=True)
        return 1

    home = observe.state_dir()
    log = pathlib.Path(args.capture) if args.capture else home / "captures.log"
    key = pathlib.Path(args.key) if args.key else home / "capture.key"
    if not log.exists() or not key.exists():
        print(f"\n  No captures at {log}. Run `onpar observe` first.\n")
        return 1

    rows = core.read_captures(str(log), key.read_bytes())
    st = migrate.load_state(path, args.candidate)
    health = None
    if args.gateway is not None:
        from .gateway_read import read_gateway

        try:
            seen = read_gateway(args.gateway)
        except ValueError as e:
            _say(args, f"\n  {term.printable(str(e))}\n", to_err=True)
            return 1
        st.stage_phase, st.stage_percent = seen.stage.phase, seen.stage.percent
        health = seen.health
        cand_p95, base_p95 = (
            "unmeasured" if v is None else f"{v}ms"
            for v in (health.candidate_p95_ms, health.baseline_p95_ms)
        )
        print(
            f"\n  From the gateway: {seen.stage.render()}; candidate {health.requests} requests, "
            f"{health.errors} errors, p95 {cand_p95}; incumbent {health.baseline_requests} "
            f"requests, {health.baseline_errors} errors, p95 {base_p95}; automatic rollback "
            f"{'on' if seen.auto_rollback else 'off'}."
        )
    # Filled by `prove_it`, read by the gate. Empty when nothing could be
    # paired, which the gate reads as not proven (ADR-0028).
    gaps: dict[str, object] = {}

    def prove_it(doc: dict) -> object:
        from .prove import EvalItem, suite

        # The one reader every surface shares. A third hand-written copy lived
        # here and never learned about `messages`/`tools`, so `onpar migrate`
        # replayed the bare prompt while `onpar prove` replayed the step.
        items = [EvalItem.from_row(r, i) for i, r in enumerate(doc["items"])]
        _refuse_ungraded(items, endpoint=args.candidate_endpoint, source="the distilled eval set")
        recorded = list(items)
        items, collections = _collect_replies(items, args)
        if args.require_non_inferior:
            from .prove.noise import noise_floor

            fresh = next((c for c in collections if c.side == "baseline"), None)
            if fresh is not None:
                floor = noise_floor(
                    recorded,
                    items,
                    failed=[f.item_id for f in fresh.failures],
                    margin=args.margin,
                    bar=args.bar,
                )
                gaps.update({s.cluster: s.gap for s in floor.shapes})
        if not items:
            raise ValueError(
                "no candidate replies were collected, so there is nothing to "
                "grade. Check --candidate-endpoint."
            )
        return suite(
            items,
            shares=doc["shares"],
            names=doc["names"],
            candidate=args.candidate,
            incumbent=args.incumbent,
            issued=date.today().isoformat(),
            bar=args.bar,
        )

    st, run, decision = migrate.step(
        st,
        rows=rows,
        prove=prove_it,
        budget=args.budget,
        min_per_cluster=args.min_per_cluster,
        floor=(lambda: gaps) if args.require_non_inferior else None,
        margin=args.margin,
        health=health,
    )
    migrate.save_state(st, path)
    print(migrate.render(st, run, decision))
    print(f"  state: {path}\n")
    # Zero when the loop ran, whatever it decided. A scheduled job that exits
    # nonzero because the answer was "hold" would page someone nightly for the
    # normal case.
    return 0


#: Mirrored from `onpar.measure` so building the parser does not import it.
#: A drift here is caught by a test rather than by a user getting a different
#: default from `--help` than the module applies.
M_DEFAULT_SAMPLES = 5
M_DEFAULT_MAX_TOKENS = 128


def cmd_measure(args: argparse.Namespace) -> int:
    """Measure decode throughput against a running endpoint, or refuse to.

    The one command that can turn a roofline estimate into an observation, and
    the one most able to make this product *less* trustworthy if it is careless:
    a measured number carries more authority than an estimate and outlives the
    conditions that produced it. See issue #80 and `onpar.measure`.
    """
    from . import measure as M

    if args.load:
        return _measure_load(args)
    stray = [
        flag
        for flag, value in (
            ("--requests", args.requests),
            ("--slo-ttft-ms", args.slo_ttft_ms),
            ("--slo-itl-ms", args.slo_itl_ms),
        )
        if value is not None
    ]
    if stray:
        raise UsageError(f"{', '.join(stray)} only apply with --load")

    hw = hardware.detect()
    spec = quant = None
    quant_basis = ""
    if args.model:
        try:
            spec = catalog.get(args.model)
        except KeyError:
            spec = None
        # `--quant` when the caller knows what the endpoint serves. It does
        # not depend on measuring, so it is resolved before the call below;
        # the best-fitting-quant fallback does depend on the context the
        # samples reach, so it is guessed after, not here.
        if spec is not None and getattr(args, "quant", None):
            if args.quant not in spec.quants:
                raise ValueError(
                    f"{spec.id} does not publish {args.quant!r}; it has {', '.join(spec.quants)}"
                )
            quant = args.quant
            quant_basis = f"--quant {args.quant}"

    result = M.measure(
        args.endpoint,
        args.served_model or args.model,
        cores=hw.cores,
        samples=args.samples,
        warmup=args.warmup,
        max_tokens=args.max_tokens,
        api_key=os.environ.get("ONPAR_API_KEY", ""),
    )

    if spec is not None and quant is None:
        # The best-fitting quant is only a fallback, disclosed as a guess —
        # and it must be guessed at the context the samples actually reached,
        # not at a 32k default decided before measuring. Guessing at a fixed
        # default was wrong in the same way a declared `--quant` not matching
        # the endpoint is wrong: a model that best-fits q8 at the 300-token
        # context the samples ran at but only q4 at 32k would still be
        # compared against q4's roofline, the "two numbers describing
        # different models" failure this guess exists to avoid, just moved
        # from the quant axis to the context axis. Falls back to the 32k
        # ceiling only when the endpoint reported no usage frame to size the
        # context from.
        guess_ctx = (
            _parse_size(args.context)
            if args.context
            else (result.context_tokens or _parse_size("32k"))
        )
        # The engine the caller named, else the one the planner would start.
        guess = fit.best_quant(spec, hw, guess_ctx, args.concurrency, getattr(args, "engine", None))
        if guess is not None:
            quant = guess.quant
            quant_basis = (
                f"assumed {quant} — the best fit for this machine, not necessarily "
                f"what the endpoint serves; pass --quant to be sure"
            )

    if spec is not None and quant is not None and (args.context or result.context_tokens):
        result = M.against_roofline(
            result,
            spec,
            quant,
            hw,
            basis=quant_basis,
            context=_parse_size(args.context) if args.context else None,
            concurrency=args.concurrency,
        )

    remembered = ""
    if getattr(args, "engine", None) and spec is not None and quant and result.usable:
        # Only a usable measurement, only when the caller named the engine: an
        # endpoint does not say what serves it, and a figure filed under the
        # wrong engine would be recalled as evidence for a stack nobody ran.
        from .crew import remember_measurement

        remember_measurement(
            hw.name, args.engine, spec.id, quant, float(result.median), basis=quant_basis
        )
        remembered = f"  Remembered for the crew: {spec.id} at {quant} on {args.engine}.\n"

    if args.json:
        print(result.to_json())
    else:
        print(result.render())
        if remembered:
            print(remembered, end="")
        if result.roofline_tokens_per_sec is None and args.model:
            print(
                f"  No roofline to compare against: {args.model!r} is not in the\n"
                "  catalogue, this machine's bandwidth is unknown, or the endpoint\n"
                "  reported no usage frame to size the context from.\n"
            )

    if args.out:
        from .atomicio import atomic_write

        atomic_write(pathlib.Path(args.out), result.to_json())
        # In `--json` this goes to stderr so stdout stays parseable — the
        # status line would otherwise trail the JSON object and break a
        # script piping stdout straight into a JSON parser.
        print(f"  wrote {args.out}\n", file=sys.stderr if args.json else sys.stdout)

    # Nonzero when the samples are not usable as a measurement, so a script that
    # wanted a number knows it did not get one. This is not an error — "the
    # machine was too busy" is a legitimate outcome, and the report says so.
    return 0 if result.usable else 1


def _measure_load(args: argparse.Namespace) -> int:
    """`onpar measure --load`: latency and goodput at each concurrency level."""
    from . import measure as M
    from .prove.collect import chat_url

    # Refused rather than ignored: each of these shapes the single-stream
    # roofline comparison, which load mode does not make.
    stray = [
        flag
        for flag, given in (
            ("--samples", args.samples != M_DEFAULT_SAMPLES),
            ("--context", args.context is not None),
            ("--quant", args.quant is not None),
            ("--engine", args.engine is not None),
            ("--concurrency", args.concurrency != 1),
        )
        if given
    ]
    if stray:
        raise UsageError(f"{', '.join(stray)} cannot be used with --load")
    try:
        chat_url(args.endpoint)
        report = M.measure_load(
            args.endpoint,
            args.served_model or args.model,
            args.load,
            requests=args.requests,
            max_tokens=args.max_tokens,
            warmup=args.warmup,
            slo_ttft_ms=args.slo_ttft_ms,
            slo_itl_ms=args.slo_itl_ms,
            api_key=os.environ.get("ONPAR_API_KEY", ""),
        )
    except ValueError as e:
        # Every per-request failure is counted inside `measure_load`, so what
        # reaches here is an argument it would not accept.
        raise UsageError(str(e)) from e

    print(report.to_json() if args.json else report.render())
    if args.out:
        from .atomicio import atomic_write

        atomic_write(pathlib.Path(args.out), report.to_json())
        print(f"  wrote {args.out}\n", file=sys.stderr if args.json else sys.stdout)
    return 0 if report.usable else 1


def cmd_catalog_sources(args: argparse.Namespace) -> int:
    """Where the catalogue's models came from."""
    models = catalog.load()
    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "sources": [
                        {
                            "path": str(p),
                            "built_in": p == catalog.CATALOG_PATH,
                            "exists": p.exists(),
                        }
                        for p in catalog.sources()
                    ],
                    "models": len(models),
                    "drop_in_dir": str(_drop_in_dir()),
                },
                indent=2,
            )
        )
        return 0
    print()
    for p in catalog.sources():
        mark = "built-in" if p == catalog.CATALOG_PATH else "drop-in "
        exists = "" if p.exists() else "  (missing)"
        print(f"  {mark}  {p}{exists}")
    print(f"\n  {len(models)} models · later files override earlier ones by id")
    print(f"  drop new ones into {_drop_in_dir()}/ — no reinstall\n")
    return 0


def cmd_catalog(args: argparse.Namespace) -> int:
    """Verify catalogue entries against each model's published config."""
    from . import catalog_update as cu

    if getattr(args, "model_id", None):
        m = catalog.get(args.model_id)  # KeyError -> one sentence naming `onpar models`
        if getattr(args, "json", False):
            print(json.dumps(asdict(m), indent=2, default=str))
            return 0
        print()
        for k, v in asdict(m).items():
            print(f"  {k:<14}{v}")
        print(f"\n  onpar fit --explain {m.id}      # does it fit here, and the arithmetic")
        print(f"  onpar where {m.id}             # which hardware runs it\n")
        return 0

    specs = [m for m in catalog.load() if m.repo]
    skipped = [m for m in catalog.load() if not m.repo]
    if args.model:
        specs = [m for m in specs if m.id == args.model]
        if not specs:
            print(f"error: {args.model} has no known repo to verify against", file=sys.stderr)
            return 1

    if not args.network:
        _say(
            args,
            "\n  Catalogue verification needs network access, which is opt-in.\n"
            f"  {len(specs)} entries have a known repo; {len(skipped)} do not.\n\n"
            "  Re-run with --network to fetch each model's config.json.\n"
            "  Nothing is written without --apply.\n",
            needs="--network",
        )
        return 0

    print(f"\n  Checking {len(specs)} entries against their published configs…\n")
    proposals = [cu.propose(m, m.repo or "", cu.http_fetch) for m in specs]
    report = cu.UpdateReport(proposals)
    print(report.render())

    if args.apply:
        n = cu.apply_proposals(proposals)
        print(f"\n  Applied {n} update(s) to the catalogue.")
        if any(p.significant for p in report.changed):
            print("  Memory figures changed — re-run `onpar fit` before deploying.")
    print()
    # Every entry unreachable is the world not cooperating, and a green exit
    # over it is the shape of failure this repo keeps finding.
    return 1 if proposals and len(report.failed) == len(proposals) else 0


def cmd_discover(args: argparse.Namespace) -> int:
    """Models trending in the wild that this catalogue does not carry."""
    from . import catalog_update as cu

    if not args.network:
        _say(
            args,
            "\n  Discovery needs network access, which is opt-in.\n  Re-run with --network.\n",
            needs="--network",
        )
        return 0

    known = {m.repo for m in catalog.load() if m.repo}
    found = cu.discover(known, cu.http_fetch, limit=args.limit)
    if getattr(args, "json", False):
        print(json.dumps([asdict(d) for d in found], indent=2))
        return 0
    if not found:
        print("\n  Nothing new, or the index was unreachable.\n")
        return 0

    print(f"\n  {len(found)} trending models not in the catalogue:\n")
    for d in found[:20]:
        print(d.render())
    print(
        "\n  This is a shortlist, not a recommendation. A model trending publicly"
        "\n  says nothing about whether it fits your hardware or your workload —"
        "\n  run `onpar where <model>` and prove it on your traffic first.\n"
    )
    return 0


def cmd_crew(args: argparse.Namespace) -> int:
    """State a goal; role agents size, configure and check it. Proves nothing.

    Exit 0 when the run ends ready to serve, 1 when a requirement cannot be met.
    """
    from . import crew

    brain = None
    if args.brain_endpoint:
        if not args.brain_model:
            raise UsageError("--brain-endpoint needs --brain-model: the server must be told which")
        brain = crew.endpoint_brain(args.brain_endpoint, args.brain_model)

    if not " ".join(args.goal).strip():
        raise UsageError("the goal is empty; say what you are building")
    stream = (lambda e: print(e.to_json(), flush=True)) if args.json else None
    run = crew.conduct(" ".join(args.goal), brain=brain, on_event=stream)
    if not args.json:
        print()
        print(run.render())
        if run.path is not None:
            print(f"\n  run log   {run.path}\n")
    return 0 if run.verdict.startswith("READY") else 1


def cmd_ui(args: argparse.Namespace) -> int:
    """Open the local app: in a browser, or for a native window with `--app`."""
    from . import ui

    if args.host not in ("127.0.0.1", "localhost"):
        raise UsageError(
            f"--host {args.host}: this page can start programs, so it answers only on this "
            f"machine. To use it from another one: ssh -L 7171:127.0.0.1:7171 <this machine>"
        )
    if args.port is not None and not 0 <= args.port <= 65535:
        raise UsageError(f"--port must be between 0 and 65535, got {args.port}")
    port = args.port if args.port is not None else 0 if args.app else ui.DEFAULT_PORT
    return ui.serve(port, app_mode=args.app, open_browser=not args.no_open)


def cmd_api(args: argparse.Namespace) -> int:
    """Serve the authenticated job API, or mint a token for it. See ADR-0026."""
    from . import api

    try:
        if args.action == "token":
            token, entry = api.new_token(args.tenant or "", args.role or "", args.name or "")
            print("token, shown once and stored nowhere by onpar:\n")
            print(f"  {token}\n")
            print("entry for the --tokens file, which is a JSON list of these:\n")
            print(f"  {json.dumps(entry)}\n")
            return 0
        if not args.tokens:
            raise UsageError(
                "onpar api needs --tokens FILE and has no open mode; "
                "`onpar api token --tenant T --role R --name N` makes the first entry"
            )
        tokens = api.load_tokens(pathlib.Path(args.tokens))
    except api.TokenFileError as e:
        raise UsageError(str(e)) from e
    return api.serve(
        tokens=tokens,
        host=args.host,
        port=args.port,
        root=pathlib.Path(args.root) if args.root else None,
        allow_hosts=args.allow_host,
    )


def cmd_models(args: argparse.Namespace) -> int:
    if getattr(args, "json", False):
        # The catalogue is the one thing an agent must enumerate before it can
        # ask about anything, and it was a fixed-width table only — so every
        # caller had to re-parse column offsets that exist for human eyes.
        print(
            json.dumps(
                [
                    {
                        "id": m.id,
                        "name": m.name,
                        "params_b": m.params_b,
                        "active_b": m.active_b,
                        "max_context": m.max_context,
                        "kv_scheme": getattr(m, "kv_scheme", None),
                        "licence": _lic(m),
                        "verified": getattr(m, "verified", None),
                    }
                    for m in sorted(catalog.load(), key=lambda m: m.params_b)
                ],
                indent=2,
            )
        )
        return 0

    print(f"\n  {'id':<22}{'params':>9}{'active':>9}{'ctx':>10}  license")
    print(f"  {'-' * 66}")
    for m in sorted(catalog.load(), key=lambda m: m.params_b):
        act = f"{m.active_b:g}B" if m.is_moe else "-"
        print(f"  {m.id:<22}{m.params_b:>8g}B{act:>9}{m.max_context:>10,}  {_lic(m)}")
    print()
    return 0


def cmd_guard(args: argparse.Namespace) -> int:
    """Check whether a receipt still describes production.

    Heavy imports stay inside the handler so `onpar fit` remains stdlib-only.
    """
    from datetime import date

    from .guard import check
    from .prove.receipt import Receipt

    receipt = _from_file(args.receipt, Receipt.from_json)

    traffic = None
    if args.traffic:
        raw = _from_file(args.traffic, json.loads)
        traffic = {str(k): float(v) for k, v in raw.items()}

    fingerprints = None
    if args.fingerprints:
        raw = _from_file(args.fingerprints, json.loads)
        fingerprints = {str(k): str(v) for k, v in raw.items()}

    today = date.fromisoformat(args.today) if args.today else date.today()
    proposal = check(
        receipt,
        today=today,
        fingerprints=fingerprints,
        traffic=traffic,
        available=frozenset(args.available or ()),
    )

    if args.json:
        print(
            json.dumps(
                {
                    "receipt": proposal.receipt_digest,
                    "valid": proposal.valid,
                    "action": proposal.action,
                    "findings": [
                        {
                            "kind": f.kind.value,
                            "subject": f.subject,
                            "detail": f.detail,
                            "invalidates": f.invalidates,
                        }
                        for f in proposal.findings
                    ],
                },
                indent=2,
            )
        )
    else:
        print()
        print(proposal.render())
        print()

    # Nonzero when the receipt no longer describes production, so this is usable
    # as a cron job or a CI step without parsing the output.
    #
    # `--fail-on any` exists because the default is a *judgement*, not a fact:
    # an aged proof and a newly released model both leave `valid` true, and
    # whether that should stop a deploy is the deploying team's policy rather
    # than ours. Making them pick it is better than picking for them and being
    # quietly wrong for half of them — and the strict mode is the one a release
    # gate usually wants, since "nothing observed has changed, but nobody has
    # checked in eleven months" is not a thing to deploy on silently.
    if args.fail_on == "any" and proposal.findings:
        if not args.json:
            if proposal.valid:
                print(
                    f"  --fail-on any: {len(proposal.findings)} finding(s), none of which "
                    "voids the receipt on its own.\n"
                )
            else:
                print(f"  --fail-on any: failing on {len(proposal.findings)} finding(s).\n")
        return 1
    return 0 if proposal.valid else 1


def cmd_advise(args: argparse.Namespace) -> int:
    """What to change about a deployment, unprompted — and what production says.

    Prints proposals with their evidence. Applies nothing: the whole point is
    that a suggestion you cannot argue with is one you cannot trust.
    """
    from .advise import Observed, reconcile, suggest
    from .plan import Engine, Requirements, Workload, plan

    if args.quant and not args.model:
        raise UsageError("--quant needs --model: a precision belongs to a model")
    hw = hardware.detect()
    req = Requirements(
        workload=Workload(args.workload),
        concurrency=args.concurrency,
        context=_parse_size(args.context),
        ttft_ms=args.ttft_ms,
        itl_ms=args.itl_ms,
        prefix_sharing=args.prefix_sharing,
        structured_output=args.structured_output,
        tool_calling=args.tool_calling,
    )
    assumed: tuple[str, ...] = ()
    techniques = ""
    if args.use_case:
        from .techniques import UseCase, render, requirements_for

        try:
            req, assumed = requirements_for(UseCase(args.use_case), req)
        except ValueError as e:
            # Well-formed, and the answer is no: this use case is not sized.
            print(f"onpar: {e}", file=sys.stderr)
            return 1
        techniques = render(UseCase(args.use_case), hw.kind)
    # With a model, the plan has a memory figure and "you have room for a better
    # precision" becomes sayable. Without one it is about the engine alone.
    p = plan(
        hw,
        req,
        catalog.get(args.model) if args.model else None,
        args.quant,
        Engine(args.engine) if args.engine else None,
    )

    seen = Observed(
        concurrency=args.seen_concurrency,
        prefix_sharing=args.seen_prefix_sharing,
        ttft_ms=args.seen_ttft_ms,
        peak_context=_parse_size(args.seen_peak_context) if args.seen_peak_context else None,
        kv_utilisation=args.seen_kv_utilisation,
    )
    drift = reconcile(req, p, seen)
    ideas = suggest(req, p)

    if args.json:
        print(
            json.dumps(
                {
                    "engine": p.engine.value,
                    "use_case": args.use_case,
                    "assumed": list(assumed),
                    # `asdict`, not `__dict__`: Suggestion is a slots dataclass
                    # and has no `__dict__`, so the only machine-readable path
                    # for this command was a traceback.
                    "suggestions": [asdict(s) | {"impact": s.impact.value} for s in ideas],
                    "drift": [asdict(s) | {"impact": s.impact.value} for s in drift],
                },
                default=str,
                indent=2,
            )
        )
        return 0

    print(f"\n  {hw.name} · {p.engine.value}\n")
    if assumed:
        print(f"  ASSUMED FOR {args.use_case}\n")
        for note in assumed:
            print(f"  · {note}")
        print()
    if drift:
        print("  PRODUCTION DIVERGED FROM THE PLAN\n")
        for s in drift:
            print(f"  {s.render()}\n")
    if ideas:
        print("  WORTH CHANGING\n")
        for s in ideas:
            print(f"  {s.render()}\n")
    if not drift and not ideas:
        print("  Nothing to suggest — the plan matches the requirements as stated.\n")
    if techniques:
        print("  " + techniques.replace("\n", "\n  ") + "\n")

    # Nonzero only when production has diverged, so this is usable as a probe.
    return 1 if drift else 0


def _term_width() -> int:
    """Columns to wrap to: the terminal's when there is one, else a wide default."""
    import shutil

    return shutil.get_terminal_size((120, 24)).columns


def _refuse_ungraded(items: list, *, endpoint: str | None, source: str) -> None:
    """Refuse to grade a set where nothing was ever collected.

    Every candidate answer empty means every grader fails, and the verdict comes
    back 0% — "keep the incumbent", stated with exactly the confidence of a real
    result. It fails closed, so nobody ships a bad model on it; they abandon a
    good one instead, which is the same defect pointing the other way.

    `onpar distill` writes precisely this file, deliberately: the candidate
    column is for `--candidate-endpoint` to fill. So the refusal belongs at the
    solver rather than in the hint distill prints (ADR-0011) — and in *one*
    place, because it was written for `onpar prove` and `onpar migrate`
    then reached the same grader through its own prover without it, scoring a
    verdict over answers nobody gave and recording it as a real run.
    """
    if endpoint or any(i.candidate for i in items):
        return
    raise ValueError(
        f"{source}: every candidate answer is blank and no --candidate-endpoint "
        "was given, so there is nothing to grade. Pass --candidate-endpoint <url> "
        "to collect the candidate's replies, or fill the `candidate` field in the "
        "file yourself. Grading it as-is would report 0% and read as a verdict."
    )


def _add_provider_flag(parser: argparse.ArgumentParser, role: str, what: str) -> None:
    """Declare `--<role>-provider`, which `_connect_providers` turns into a connection."""
    from .providers import providers

    parser.add_argument(
        f"--{role}-provider",
        dest=f"{role}_provider",
        choices=[r["id"] for r in providers()],
        metavar="NAME",
        help=f"ask a named provider for {what}: one of the names in `onpar providers`. Its "
        f"key is read from the environment or the keychain. --{role}-endpoint then "
        "overrides the provider's address",
    )


def _connect_providers(args: argparse.Namespace, *roles: tuple[str, str]) -> None:
    """Turn each `--<role>-provider` into a connection, before anything is sent.

    `roles` pairs a role with the model to ask for. The connection's address also fills
    `<role>_endpoint`, so every check that asks "is there an endpoint" keeps working.

    Raises:
        UsageError: a key, a region or an address is missing or must not be used.
    """
    from .providers import connect

    for role, model in roles:
        if not (name := getattr(args, f"{role}_provider", None)):
            continue
        try:
            via = connect(name, model, getattr(args, f"{role}_endpoint", "") or "")
        except ValueError as e:
            raise UsageError(f"--{role}-provider {name}: {e}") from None
        setattr(args, f"{role}_via", via)
        setattr(args, f"{role}_endpoint", via.base)


def _connect_sides(args: argparse.Namespace) -> None:
    """The two sides `_collect_replies` asks."""
    for side in ("candidate", "incumbent"):
        model = getattr(args, f"{side}_model") or getattr(args, side) or ""
        if getattr(args, f"{side}_provider", None) and model == side:
            raise UsageError(f"--{side}-provider needs --{side}-model: the id it knows it by")
        _connect_providers(args, (side, model))


def _add_collection_flags(parser: argparse.ArgumentParser) -> None:
    """Declare the flags `_collect_replies` reads.

    One definition, every parser that collects. `prove` had them and `migrate`
    did not, so the loop reached `_collect_replies` and died on
    `AttributeError: 'Namespace' object has no attribute 'collect_workers'` —
    a missing flag surfacing as a crash inside the collector rather than as a
    usage error at the boundary. Two copies would have fixed today and drifted
    by the next flag.
    """
    _add_provider_flag(parser, "candidate", "the candidate's replies")
    _add_provider_flag(parser, "incumbent", "the replies of the model being replaced")
    parser.add_argument(
        "--collect-workers",
        dest="collect_workers",
        type=int,
        default=8,
        help="parallel requests while collecting",
    )
    parser.add_argument(
        "--collect-timeout",
        dest="collect_timeout",
        type=float,
        default=120.0,
        help="seconds to wait for one reply",
    )
    # On the shared block, not on `prove` alone. `_collect_replies` reads this
    # for every command that collects, and a flag declared on one parser is an
    # AttributeError on the other — which is the exact failure this block's
    # docstring already records having happened once.
    parser.add_argument(
        "--resume",
        metavar="PREFIX",
        default="",
        help=(
            "record each reply to PREFIX.<side>.jsonl as it lands, and reuse "
            "what is already there. Collection is the only thing here that "
            "spends real money, and a run killed at 380 of 400 otherwise "
            "re-buys all 380. Nothing is written without this flag."
        ),
    )


def _collect_replies(
    items: list[EvalItem], args: argparse.Namespace
) -> tuple[list[EvalItem], list[Collection]]:
    """Fill in whichever side has a live endpoint, and say what did not come back.

    The two sides are collected in sequence rather than independently, so the
    second one is only asked about items the first one answered — the funnel is
    visible in the report and nothing is spent fetching a reply for an item that
    is already unscoreable.
    """
    from .prove.collect import collect

    sides = (
        ("candidate", args.candidate_endpoint, args.candidate_model or args.candidate),
        ("baseline", args.incumbent_endpoint, args.incumbent_model or args.incumbent),
    )
    collections = []
    for side, endpoint, model_id in sides:
        if not endpoint:
            continue
        if not items:
            break
        got = collect(
            items,
            base=endpoint,
            model=model_id,
            side=side,
            workers=args.collect_workers,
            timeout=args.collect_timeout,
            on_progress=_progress_line(side, quiet=getattr(args, "json", False)),
            # One ledger per side. Sharing a file across sides would be safe —
            # the cache key covers `side` — but two files make "delete the
            # baseline's replies and re-collect" a thing a human can do with
            # `rm`, which is the whole interface this feature needs.
            resume=(pathlib.Path(f"{args.resume}.{side}.jsonl") if args.resume else None),
            via=getattr(args, "candidate_via" if side == "candidate" else "incumbent_via", None),
        )
        # Leave the finished count on its own line, so the report that follows
        # does not land on top of a half-drawn progress line.
        if not getattr(args, "json", False):
            print(file=sys.stderr)
        collections.append(got)
        items = list(got.items)
    return items, collections


#: Items asked per shape between looks at the futility test. A knob: the test
#: holds at any look, so this only trades wasted requests against round trips.
STOP_EARLY_BATCH = 8


def _collect_until_settled(
    items: list[EvalItem], args: argparse.Namespace, names: dict[str, str]
) -> tuple[list[EvalItem], list[Collection], list[str]]:
    """`_collect_replies` in rounds, dropping a shape once it is shown off par.

    Each round asks the next few items of every shape still open, grades what
    came back with the deterministic graders, and stops asking about a shape
    when `stats.futile` says it will not clear the bar (ADR-0029). The third
    value is one line per shape stopped, for the report.

    The order within a shape is fixed before anything is asked, by a hash of
    the item id: the test assumes the order did not depend on the answers, and
    a file sorted hardest-first would otherwise stop a shape on its worst items.
    """
    import hashlib
    from dataclasses import replace as _replace

    from .prove.graders import grade
    from .prove.stats import futile, futility_log_wealth

    queues: dict[str, list[EvalItem]] = {}
    for item in sorted(items, key=lambda i: hashlib.sha256(i.item_id.encode()).hexdigest()):
        queues.setdefault(item.cluster, []).append(item)
    sizes = {k: len(v) for k, v in queues.items()}
    outcomes: dict[str, list[bool]] = {k: [] for k in queues}
    seen: set[tuple[str, str]] = set()
    answered: list[EvalItem] = []
    by_side: dict[str, Collection] = {}
    stops: list[str] = []

    while any(queues.values()):
        batch = [i for q in queues.values() for i in q[:STOP_EARLY_BATCH]]
        for key in queues:
            queues[key] = queues[key][STOP_EARLY_BATCH:]
        got, collections = _collect_replies(batch, args)
        for c in collections:
            prior = by_side.get(c.side)
            by_side[c.side] = (
                c
                if prior is None
                else _replace(
                    c,
                    replies=prior.replies + c.replies,
                    items=prior.items + c.items,
                    seconds=prior.seconds + c.seconds,
                    unfaithful=prior.unfaithful + c.unfaithful,
                )
            )
        answered += got
        for item in got:
            # One observation per distinct prompt, as the report counts them.
            if (item.cluster, item.prompt) in seen:
                continue
            seen.add((item.cluster, item.prompt))
            result = grade(item)
            if result.graded:
                outcomes[item.cluster].append(result.passed)
        for key in [k for k, q in queues.items() if q]:
            seq = outcomes[key]
            if futile(sum(seq), len(seq), futility_log_wealth(seq, args.bar), args.bar):
                left = len(queues[key])
                queues[key] = []
                name = term.printable(names.get(key, key))
                stops.append(
                    f"    stopped early: {name} after {sizes[key] - left} of "
                    f"{sizes[key]} items, at {sum(seq)}/{len(seq)} graded. It will not "
                    f"clear the {args.bar:.0%} bar (5% chance of a false stop across "
                    f"the run); {left} request(s) per side were not sent, and its interval "
                    f"below is over the items graded before the stop"
                )
    # File order, so the eval-set digest does not depend on the asking order.
    place = {i.item_id: n for n, i in enumerate(items)}
    answered.sort(key=lambda i: place[i.item_id])
    return answered, list(by_side.values()), stops


def _progress_line(side: str, *, quiet: bool) -> Callable[[object], None] | None:
    """A one-line progress indicator for a collection, or nothing.

    Collection is the longest thing this tool does — `collect`'s own docstring
    says a real eval set takes hours — and it printed nothing until it finished.
    Silence and a hang look identical, and the reasonable response to a tool
    that looks hung is to kill it, which on a paid endpoint discards every reply
    already bought.

    **stderr, not stdout.** `--json` output must stay a parseable document, and
    a progress line on stdout would sit inside it. `--json` suppresses this
    entirely anyway; writing to stderr means even that is belt and braces.
    """
    if quiet:
        return None

    def show(p: Any) -> None:
        # `\r` and no newline: one line that updates in place rather than a
        # thousand lines of scrollback for a thousand-item eval set.
        # Off a TTY `progress` returns the text unchanged; on one it draws a bar.
        line = term.err.progress(p.done, p.total, f"  {side}: {p.render().strip()}   ")
        print(f"\r{line}", end="", file=sys.stderr, flush=True)

    return show


def _judge_from(args: argparse.Namespace) -> tuple[JudgeFn | None, str, Agreement | None]:
    """The judge, its name, and how far it is trusted — or nothing at all.

    Returns `(judge, judge_model, agreement)`. The agreement is *always* built
    when a judge is used, even with nothing sampled: `Agreement(0, 0, model)`
    renders as UNMEASURED and reads as untrustworthy, whereas passing `None`
    would make the receipt state "no judge was used" about a run that used one.

    Raises:
        ValueError: a judge endpoint with no model to disclose, a model with no
            endpoint (which would silently run without a judge), or an agreement
            that claims more agreements than samples.
    """
    from .prove.collect import endpoint_judge
    from .prove.judge import Agreement

    model = (args.judge_model or "").strip()
    _connect_providers(args, ("judge", model))
    if not args.judge_endpoint:
        if model:
            raise UsageError(
                "--judge-model was given without --judge-endpoint; the run would "
                "have used no judge at all while reporting one"
            )
        return None, "", None
    if not model:
        raise UsageError(
            "--judge-model is required with --judge-endpoint: an anonymous judge "
            "makes every score it touched unauditable"
        )
    if args.judge_agreed < 0 or args.judge_samples < 0:
        raise UsageError("judge agreement counts cannot be negative")
    if args.judge_agreed > args.judge_samples:
        raise UsageError(
            f"--judge-agreed {args.judge_agreed} exceeds --judge-samples {args.judge_samples}"
        )

    judge = endpoint_judge(
        base=args.judge_endpoint,
        model=model,
        timeout=args.collect_timeout,
        via=getattr(args, "judge_via", None),
    )
    sample = getattr(args, "judge_sample", None)
    labels = getattr(args, "judge_labels", None)
    if sample:
        # Every comparison the judge sees, appended as it happens, so a human
        # can label the same anonymous A/B afterwards (`onpar label`).
        from .prove.label import recording

        judge = recording(judge, pathlib.Path(sample))
    if labels:
        if args.judge_samples:
            raise UsageError(
                "--judge-labels and --judge-samples are two sources for one number; "
                "give the ledger alone and the rate is measured from it"
            )
        from .prove.label import agreement_from

        return judge, model, agreement_from(pathlib.Path(labels), model)
    return judge, model, Agreement(agreed=args.judge_agreed, total=args.judge_samples, model=model)


def _fingerprints_from(path: str | None) -> dict[str, str]:
    """Read a `{model: fingerprint}` file, or return nothing if none was given.

    Values are stringified rather than trusted: a JSON number here would be
    compared against a string later and always differ, reporting a model change
    that never happened — the one false alarm guaranteed to make someone stop
    believing the alert.
    """
    if not path:
        return {}
    raw = _from_file(path, json.loads)
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected an object mapping model name to fingerprint")
    return {str(k): str(v) for k, v in raw.items()}


def cmd_prove(args: argparse.Namespace) -> int:
    """Run the eval suite over an eval set and print the verdict.

    The kiosk over `onpar.prove`. Deliberately has no flag that moves traffic:
    it prints a proposal, and a human runs the thing that acts on it. That holds
    with `--candidate-endpoint` too — collecting from a live endpoint gathers
    replies, it does not put anything in front of users.
    """
    from datetime import date

    from .mcp import SERVER_INFO
    from .prove import EvalItem, suite

    raw = _from_file(args.evalset, json.loads)
    if isinstance(raw, dict):
        rows, shares, names = raw.get("items", []), raw.get("shares", {}), raw.get("names", {})
    else:  # a bare list of items — shares fall back to equal weight
        rows, shares, names = raw, {}, {}

    if not rows:
        raise ValueError(f"{args.evalset} contains no eval items; `onpar distill` builds one")

    items = [EvalItem.from_row(r, i) for i, r in enumerate(rows)]
    _connect_sides(args)

    # Cheap arguments first, for the same reason as the judge below: an
    # unwritable --out used to cost the whole collection and then lose the
    # receipt, and --replay-sessions was refused only after it.
    if args.out:
        out_dir = pathlib.Path(args.out).resolve().parent
        if not out_dir.is_dir() or not os.access(out_dir, os.W_OK | os.X_OK):
            raise UsageError(f"--out {args.out}: {out_dir} is not a writable directory")
        out_path = pathlib.Path(args.out)
        if out_path.is_dir() or (out_path.exists() and not os.access(out_path, os.W_OK)):
            raise UsageError(f"--out {args.out}: not a writable file")
    if getattr(args, "replay_sessions", False) and not args.candidate_endpoint:
        raise UsageError("--replay-sessions needs --candidate-endpoint to ask the candidate")
    if args.require_non_inferior and not args.incumbent_endpoint:
        raise UsageError(
            "--require-non-inferior needs --incumbent-endpoint: the candidate is "
            "compared against the incumbent's own re-run, and nothing else re-asks it"
        )
    if args.stop_early and not args.candidate_endpoint:
        raise UsageError("--stop-early needs --candidate-endpoint: there is nothing to stop asking")
    if args.stop_early and args.judge_endpoint:
        # The stop is decided on deterministic grades. A judge could overturn
        # one after the shape had already been abandoned.
        raise UsageError(
            "--stop-early cannot be combined with a judge: the stop is decided "
            "on deterministic grades, and a judge could overturn them afterwards"
        )

    # Built before anything is collected: a misspelled judge endpoint should cost
    # nothing, not several hundred round trips followed by a usage error.
    judge, judge_model, agreement = _judge_from(args)
    human_labels = None
    if judge is not None and getattr(args, "judge_labels", None):
        from .prove.label import human_labels as _human_labels

        human_labels = _human_labels(pathlib.Path(args.judge_labels))

    # Parsed here too, for the same reason: a missing or malformed
    # --fingerprints file should fail before collection spends anything, not
    # after `_collect_replies()` has already paid for every round trip.
    fingerprints = _fingerprints_from(args.prove_fingerprints)

    # The second build's recorded replies, read before collection for the same
    # reason: a wrong prefix should cost nothing.
    versus = None
    if args.versus:
        from .prove.flips import load_ledger

        versus = load_ledger(args.versus)

    # A file where nothing was ever collected is not a proof of anything, and
    # it does not read as one: every candidate answer is empty, every grader
    # fails it, and the verdict comes back 0% — "keep the incumbent", stated
    # with the same confidence as a real result. It fails closed, so nobody
    # ships a bad model on it; they abandon a good one instead, which is the
    # same defect pointing the other way.
    #
    # `onpar distill` writes exactly this file, deliberately: the candidate
    # column is for `--candidate-endpoint` to fill. So the refusal belongs here,
    # at the solver, not only in the hint distill prints (ADR-0011).
    _refuse_ungraded(items, endpoint=args.candidate_endpoint, source=args.evalset)

    asked = len(items)
    eval_ids = {i.item_id for i in items}
    # What the file recorded, kept before collection overwrites the baseline side:
    # the noise floor grades the incumbent's fresh reply against it.
    recorded = list(items)
    stops: list[str] = []
    if args.stop_early:
        items, collections, stops = _collect_until_settled(items, args, names)
    else:
        items, collections = _collect_replies(items, args)
    if collections and not items:
        # Take the first failure ACROSS collections, not `collections[0]`'s.
        # When the candidate endpoint answers everything and the incumbent
        # answers nothing, collection zero has no failures at all, and indexing
        # into it raised an IndexError over the top of the message explaining
        # what actually went wrong.
        reason = next(
            (f.reason for c in collections for f in c.failures),
            "no endpoint reported a reason",
        )
        raise ValueError(f"no item in {args.evalset} got a reply — nothing can be scored. {reason}")

    # Before the suite, so a refusal (nothing pairs) costs only the collection,
    # which `--resume` already holds. The primary run does not read this.
    flips = None
    if versus is not None:
        from .prove.flips import compare

        flips = compare(
            items,
            versus,
            a=args.candidate,
            b=args.versus_name or pathlib.Path(args.versus).name,
            eval_ids=eval_ids,
            names=names,
        )

    # No shares given means every cluster weighs the same. Said out loud, because
    # an unweighted verdict on unevenly-distributed traffic is a different claim.
    if not shares:
        keys = sorted({i.cluster for i in items})
        shares = {k: 1 / len(keys) for k in keys}
        print(f"\n  no traffic shares supplied — weighting {len(keys)} clusters equally")

    result = suite(
        items,
        shares=shares,
        names=names,
        issued=args.issued or date.today().isoformat(),
        candidate=args.candidate,
        incumbent=args.incumbent,
        bar=args.bar,
        judge=judge,
        judge_model=judge_model,
        agreement=agreement,
        # What the eval set was drawn from, not what survived collection. The
        # receipt then states 400 alongside claims totalling 388, rather than
        # quietly presenting the smaller number as the whole thing.
        traffic_captures=asked,
        tool_version=SERVER_INFO["version"],
        # What the receipt was issued against, so `onpar guard` can later
        # tell whether the model behind the name is still that model. Absent,
        # that check has nothing to compare and silently does not run.
        fingerprints=fingerprints,
        # The cost the whole product is about. `suite` has accepted these since
        # it was written and `Policy` has computed the blended figure all along;
        # no surface supplied them, so the saving was permanently "unknown".
        incumbent_cost=args.incumbent_cost,
        monthly_cost=args.candidate_cost,
        traffic_window=args.traffic_window,
        human_labels=human_labels,
    )

    # Collection failures are reported apart from eval failures, and never in
    # place of them: "12 items never answered" and "12 items answered badly" are
    # different facts, and only the second one is about the model. In `--json`
    # this goes to stderr so the receipt stays pipeable and the caveat still
    # reaches a human.
    if collections:
        out = sys.stderr if args.json else sys.stdout
        print("\n  COLLECTED", file=out)
        for c in collections:
            print(c.render(), file=out)
        for line in stops:
            print(line, file=out)
        if len(items) < asked:
            print(
                f"    scoring {len(items)} of {asked} items — the intervals below are "
                f"over what answered, and the eval-set digest is over those items too",
                file=out,
            )

    replayed = None
    if getattr(args, "replay_sessions", False):
        from .prove.collect import endpoint_ask
        from .prove.replay import replay_all

        replayed = replay_all(
            items,
            endpoint_ask(
                base=args.candidate_endpoint,
                model=args.candidate_model or args.candidate,
                timeout=args.collect_timeout,
                via=getattr(args, "candidate_via", None),
            ),
        )

    # Disclosure only (ADR-0022): nothing in `result` was computed from this.
    floor = None
    if fresh := next((c for c in collections if c.side == "baseline"), None):
        from .prove.noise import noise_floor

        floor = noise_floor(
            recorded,
            items,
            failed=[f.item_id for f in fresh.failures],
            names=names,
            margin=args.margin,
            bar=args.bar,
        )

    # ADR-0028. The receipt above is untouched: it states what was measured
    # against the bar. This is a second, stricter question about the same run.
    note: list[str] = []
    if args.require_non_inferior:
        gaps = {s.cluster: s.gap for s in floor.shapes} if floor is not None else {}
        scored = next(iter(result.matrix.candidates), None)
        on_par = [
            c for c in (scored.clusters if scored else ()) if c.band(args.bar) == "equivalent"
        ]
        kept = [
            c
            for c in on_par
            if (g := gaps.get(c.cluster)) and g.reading(args.margin) == "non-inferior"
        ]
        held = [term.printable(c.name) for c in on_par if c not in kept]
        note = [
            f"  NON-INFERIORITY REQUIRED  ({args.margin * 100:.0f}-point margin, "
            f"against the incumbent's own re-run)",
            f"    {len(kept)} of {len(on_par)} shape(s) that cleared the "
            f"{args.bar:.0%} bar also read non-inferior",
            *(f"    held back: {name}" for name in held),
            "    the receipt is unchanged: it records the bar, not this requirement",
        ]
        passes = bool(kept)
    else:
        passes = result.policy.moved_share > 0

    if args.json:
        print(result.receipt.to_json())
        if replayed is not None and replayed.sessions:
            print(replayed.render(), file=sys.stderr)
        if flips is not None:
            print(flips.render(), file=sys.stderr)
        if floor is not None:
            print(f"\n{floor.render()}", file=sys.stderr)
        if note:
            print("\n" + "\n".join(note), file=sys.stderr)
        # Unchanged without the flag: --json has always exited 0 here.
        return 0 if passes or not args.require_non_inferior else 1

    print()
    # A TTY narrower than the matrix gets it cluster-per-row; a pipe never does.
    # Keyed on the tty, not on colour: NO_COLOR turns `.on` off but not the width.
    print(result.render(term.out.width if term.is_tty(term.out.stream) else None))
    print()
    if flips is not None:
        print(flips.render())
        print()
    if replayed is not None and (block := replayed.render()):
        print(block)
        print()
    if floor is not None:
        print(floor.render())
        print()
    if note:
        # Last, so the stricter answer is the one a reader leaves with.
        print("\n".join(note))
        print()
    if args.out:
        pathlib.Path(args.out).write_text(result.receipt.to_json(), encoding="utf-8")
        print(f"  receipt written to {args.out}\n")

    # Nonzero when nothing can move, so this is usable as a CI gate.
    return 0 if passes else 1


def cmd_scan(args: argparse.Namespace) -> int:
    """Where a codebase calls a closed model. Reads files; contacts nothing."""
    from .scan import scan

    try:
        got = scan(args.path)
    except ValueError as e:
        raise UsageError(str(e)) from None
    if args.json:
        print(json.dumps(got, indent=2))
        return 0
    closed = {p: c for p, c in got["providers"].items() if p != "local"}
    print(f"\n  {got['files_read']} files read, none sent anywhere")
    for why, n in got["not_opened"].items():
        if n:
            print(f"  {n} not opened: {why}")
    if not closed:
        print("\n  No call to a closed model found.")
    # A name in a config is a hint; a client or a call is the thing to change.
    order = ("call", "client", "address", "model", "dependency")
    for provider, counts in sorted(closed.items(), key=lambda kv: -kv[1].get("call", 0)):
        total = ", ".join(f"{counts[k]} {k}" for k in order if k in counts)
        print(f"\n  {provider}  ({total})")
        rows = [f for f in got["findings"] if f["provider"] == provider]
        rows.sort(key=lambda f: order.index(f["kind"]))
        shown = rows if args.all else rows[:8]
        for f in shown:
            print(term.printable(f"    {f['file']}:{f['line']}  {f['kind']}: {f['match']}"))
        if len(rows) > len(shown):
            print(f"    and {len(rows) - len(shown)} more; --all or --json lists them")
    if got["uses"]:
        print("\n  These calls use " + ", ".join(got["uses"]) + ". The eval set has to cover them.")
    for row in got["to_change"]:
        print(f"\n  {row['sdk']}")
        print(textwrap.fill(row["change"], 78, initial_indent="    ", subsequent_indent="    "))
    print("\n" + textwrap.fill(got["limits"], 78, initial_indent="  ", subsequent_indent="  "))
    if closed:
        print("\n  Prove a model on your own traffic before changing any of them: onpar observe\n")
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    """Add onpar's MCP server to a coding agent, or take it out."""
    from . import clients

    if args.action == "list":
        if args.client or args.allow_local_actions:
            raise UsageError("--client and --allow-local-actions go with install or uninstall")
        home, cwd = clients.Path.home(), clients.Path.cwd()
        found = {c.id for c in clients.detect(home, cwd)}
        rows = [
            {
                "client": c.id,
                "name": c.title,
                "found_here": c.id in found,
                "file": str(c.file(home, cwd)).replace(str(cwd), ".").replace(str(home), "~"),
                "docs": c.source,
            }
            for c in clients.CLIENTS
        ]
        if args.json:
            print(json.dumps({"checked": clients.CHECKED, "clients": rows}, indent=2))
            return 0
        print(f"\n  {'client':<16}{'found':<7}its file")
        for r in rows:
            print(f"  {r['client']:<16}{'yes' if r['found_here'] else '-':<7}{r['file']}")
        for name, why in clients.NOT_SUPPORTED.items():
            print(textwrap.fill(f"{name}: {why}", 78, initial_indent="  ", subsequent_indent="  "))
        print("\n  See the change:  onpar mcp install --client NAME --print")
        print("  Make it:         onpar mcp install --client NAME\n")
        return 0
    if args.json:
        raise UsageError("--json goes with `onpar mcp list`")
    if args.action == "uninstall" and args.allow_local_actions:
        raise UsageError("--allow-local-actions goes with install")
    try:
        if args.client:
            clients.client(args.client)
    except ValueError as e:
        raise UsageError(str(e)) from None
    return clients.run(
        args.action,
        args.client,
        print_only=args.print_only,
        local_actions=args.allow_local_actions,
    )


def cmd_providers(args: argparse.Namespace) -> int:
    """List what onpar can call, or send one short prompt to one of them."""
    from . import providers as pv

    if args.action == "check":
        if not args.provider or not args.model:
            raise UsageError("onpar providers check needs a provider and --model")
        from .prove.collect import check, exit_code_for

        try:
            conn = pv.connect(args.provider, args.model, args.endpoint)
        except ValueError as e:
            raise UsageError(str(e)) from None
        got = check(conn, stream=args.stream, timeout=args.timeout)
        row = pv.price(args.provider, args.model, args.prices)
        read, wrote = got["prompt_tokens"], got["completion_tokens"]
        usd = None
        if row and row["input"] is not None and read is not None and wrote is not None:
            usd = (read * row["input"] + wrote * row["output"]) / 1e6
        got["usd"] = usd
        got["notes"] = sorted(conn.notes)
        if args.json:
            print(json.dumps(got, indent=2))
        else:
            count = "?" if read is None or wrote is None else f"{read} in, {wrote} out"
            spent = "?" if usd is None else f"${usd:.6f}"
            print(f"\n  {conn.name} · {args.model}")
            print(f"    {'answered' if got['ok'] else 'no answer'} in {got['seconds']:.2f}s")
            if got["ok"]:
                print(term.printable(f"    said    {got['text'].strip()[:80]}"))
                if got.get("first_token_seconds") is not None:
                    print(f"    first token after {got['first_token_seconds']:.2f}s")
                print(f"    tokens  {count}")
                print(f"    cost    {spent}")
            else:
                print(term.printable(f"    {got['reason']}"))
            for note in got["notes"]:
                print(f"    note: {note}")
            print()
        return 0 if got["ok"] else exit_code_for(got["reason"])
    if args.provider or args.stream or args.model:
        raise UsageError("a provider, --model and --stream go with `onpar providers check`")

    rows = pv.matrix(args.prices)
    if args.json:
        print(json.dumps({"providers": rows, "prices": pv.prices(args.prices)}, indent=2))
        return 0
    mark = {True: "yes", False: "no", None: "?"}
    print(
        f"\n  {'name':<17}{'chat':<6}{'stream':<8}{'tools':<7}{'vision':<8}{'usage':<7}"
        f"{'prices':<9}key"
    )
    for r in rows:
        print(
            f"  {r['id']:<17}{'yes':<6}{'yes':<8}{mark[r['tools']]:<7}{mark[r['vision']]:<8}"
            f"{mark[r['stream_usage']]:<7}{r['prices_verified']}/{r['prices']:<7}{r['key_env'][0]}"
        )
    print(
        "\n  Every row is tested on stubs only: against local stand-in servers that replay\n"
        "  each provider's documented shapes, never against the paid API.\n"
        "  usage: whether token counts come at the end of a stream. ? is not confirmed.\n"
        "  prices: confirmed on the provider's page, of those listed.\n"
        "\n  Try yours with one short prompt (this one does call it, and may cost a fraction\n"
        "  of a cent): onpar providers check NAME --model MODEL\n"
    )
    return 0


def cmd_cost(args: argparse.Namespace) -> int:
    """A month at the provider you use, beside the same month on a machine."""
    from . import providers as pv

    hw = hardware.detect()
    q = {
        "model": args.model,
        "context": args.context,
        "concurrency": args.concurrency,
        "quant": args.quant,
        "mtok_in": args.mtok_in,
        "mtok_out": args.mtok_out,
        "paid": args.paid,
        "months": args.months,
        "watts": args.watts,
        "kwh": args.kwh,
    }
    got = pv.compare(q, hw, name=args.provider, model=args.provider_model, override=args.prices)
    if args.json:
        print(json.dumps(got, indent=2))
        return 0
    closed = got["closed"]
    unknown = term.out.paint(f"{'?':>12}", "estimate")

    def under(text: str) -> None:
        pad = " " * 16
        text = term.printable(text)
        print(
            textwrap.fill(
                text, 94, initial_indent=pad, subsequent_indent=pad, break_long_words=False
            )
        )

    print(f"\n  A month of {args.mtok_out:g} million output tokens", end="")
    print(f" and {args.mtok_in:g} million input tokens\n" if args.mtok_in else "\n")
    if closed["month_usd"] is None:
        print(f"  {unknown}  {closed['name']} · {term.printable(args.provider_model)}")
        under(f"{closed['missing']} {closed['fix']}")
    else:
        seen = closed["verified"] or ("your figure" if closed["yours"] else "not verified")
        cell = f"${closed['month_usd']:,.2f}"
        print(f"  {cell:>12}  {closed['name']} · {term.printable(args.provider_model)}")
        under(closed["arithmetic"])
        under(f"price: {closed['source']} ({seen})")
        for extra in filter(None, (closed["note"], closed.get("long"))):
            under(extra)
    for row in [got["owned"], *got["rented"][:3]]:
        if "missing" in row:
            print(f"\n  {unknown}  this machine")
            under(row["missing"])
            continue
        cell = f"~${row['month_usd']:,.2f}"
        print(f"\n  {cell:>12}  {row['where']}")
        under(row["arithmetic"])
        if row["note"]:
            under(row["note"])
    print()
    print(textwrap.fill(got["basis"], 78, initial_indent="  ", subsequent_indent="  "))
    print()
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    """Every install and state check at once, ending with the next command.

    Exit 1 when something a stage needs is broken (a log with no key), 0 when
    the only gaps are optional — a machine with nothing but `onpar fit` is a
    healthy machine that has not started yet.
    """
    from .doctor import run

    report = run()
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print()
        print(report.render())
        print()
    return 1 if report.blocking else 0


def cmd_label(args: argparse.Namespace) -> int:
    """A human grades the comparisons a judge was shown, blind to its answers.

    This is how the human-agreement rate on a receipt becomes a measurement
    rather than a typed claim. Interactive by nature; in a pipe it labels
    nothing and says so, rather than reading answers off stdin as if a person
    had typed them.
    """
    from .prove.label import label, load

    ledger = pathlib.Path(args.ledger)
    if not ledger.exists():
        raise ValueError(
            f"{ledger} does not exist — run `onpar prove --judge-sample {ledger}` first"
        )
    if not load(ledger):
        raise ValueError(f"{ledger} holds no judged comparisons")
    if not sys.stdin.isatty():
        print("  `onpar label` needs a terminal: a human has to read each pair.", file=sys.stderr)
        return 2
    print()
    label(ledger, limit=args.limit)
    print()
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    """Render a receipt as a page a stakeholder can be sent."""
    from .atomicio import atomic_write
    from .brief import render
    from .prove.receipt import Receipt

    r = _from_file(args.receipt, Receipt.from_json)
    page = render(r, title=args.title)
    if args.out:
        out = pathlib.Path(args.out)
        atomic_write(out, page)
        print(f"\n  wrote {out} · {len(page):,} bytes · receipt {r.digest()[:12]}")
        print("  self-contained: no script, no network, opens offline.\n")
    else:
        # To stdout, so it pipes. The status line above would corrupt that, which
        # is why it is only printed when writing to a file.
        sys.stdout.write(page)
    return 0


def cmd_receipt(args: argparse.Namespace) -> int:
    """Render or verify a receipt someone handed you."""
    from .prove.receipt import _NON_EVIDENTIARY, Receipt, verify

    r = _from_file(args.receipt, Receipt.from_json)
    if getattr(args, "json", False) and not args.against:
        # A receipt exists to be checked by someone who was not there. That
        # audience is increasingly an agent, and the only way to read a verdict
        # was to parse the rendered block — so the artefact whose whole purpose
        # is machine-checkable evidence could not be machine-read.
        print(r.to_json())
        return 0

    if not args.against:
        print()
        print(r.render())
        print()
        return 0

    other = _from_file(args.against, Receipt.from_json)
    ok, diffs = verify(r, other)
    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "verified": ok,
                    "digest": r.digest(),
                    "against_digest": other.digest(),
                    "differences": [d.render() for d in diffs],
                },
                indent=2,
            )
        )
        return 0 if ok else 1
    print()
    if ok:
        if r.digest() == other.digest():
            print(f"verified · both receipts agree · {r.digest()[:12]}")
        else:
            # `verify` compares evidence, not identity — a rerun carries a
            # later date and often a newer build. Saying "both receipts agree"
            # over one digest invites the reader to check it against the other
            # file, find a different string, and distrust the verification.
            # Name what actually matched, and show both.
            #
            # Read the differing fields rather than assuming which one moved:
            # `tool_version` alone can differ, and asserting "differ in when
            # they were issued" would then be a confident, checkable falsehood
            # in the line that exists to stop exactly that.
            differing = [
                name
                for name in _NON_EVIDENTIARY
                if getattr(r, name, None) != getattr(other, name, None)
            ]
            print(
                f"verified · the evidence agrees · {r.digest()[:12]} vs "
                f"{other.digest()[:12]} (the receipts differ in "
                f"{' and '.join(differing) or 'no evidentiary field'}, "
                f"not in what they claim)"
            )
        print()
        return 0
    print(f"DOES NOT VERIFY · {r.digest()[:12]} vs {other.digest()[:12]}")
    for d in diffs:
        print(f"  · {d.render()}")
    print()
    return 1


def cmd_desktop(args: argparse.Namespace) -> int:
    """Install the app: a native window on macOS, a launcher elsewhere."""
    from . import desktop

    lz = desktop.install(port=args.port)
    print(f"\n  installed {lz.path}")
    print(f"  uninstall with:  {lz.uninstall}\n")
    print("  It starts `onpar ui` and opens it. Nothing is bundled and")
    print("  nothing auto-updates — this only adds the icon.\n")
    return 0


def _plugin_kinds() -> list[str]:
    """vLLM entry-point group names, imported lazily to keep `fit` stdlib-only."""
    from .kernels import PluginKind

    return [k.value for k in PluginKind]


def cmd_kernel(args: argparse.Namespace) -> int:
    """Scaffold a vLLM plugin package, and the plan for proving it."""
    from .kernels import KernelClaim, Plugin, PluginKind, entry_point_target, scaffold

    kind = PluginKind(args.kind)
    plugin = Plugin(
        name=args.name,
        kind=kind,
        # Not a hardcoded `:register` — STAT_LOGGER's entry point is the class
        # itself, so a fixed attribute here generated a package whose entry
        # point named something its own module did not define.
        target=entry_point_target(args.name, kind),
    )
    claim = KernelClaim(
        name=args.name,
        claimed_speedup=args.speedup,
        bit_identical=args.bit_identical,
        expected_drift=args.drift or "",
    )
    out = pathlib.Path(args.out or args.name)
    if out.exists() and any(out.iterdir()):
        print(f"error: {out} exists and is not empty", file=sys.stderr)
        return 1
    for rel, body in scaffold(plugin, claim).items():
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body, encoding="utf-8")
        print(f"  wrote {dest}")
    print(f"\n  Loading is the easy half. {out}/PROVING.md is the other one.\n")
    return 0


def cmd_version(args: argparse.Namespace) -> int:
    """`onpar version`. Prints what is installed, and where it came from.

    On PyPI the distribution, the command and the import are all `onpar`. On
    npm the distribution is `onpar-cli`, because npm refused the bare name as
    too similar to the existing `unhar`. Someone reading a bug report needs to
    know which package to ask about, so the distribution is printed too.
    """
    from . import __version__

    if getattr(args, "json", False):
        # An agent's first call is "what am I talking to". It had no
        # machine-readable answer, so the one command whose entire job is
        # reporting identity could only be screen-scraped.
        print(
            json.dumps(
                {
                    "version": __version__,
                    "distribution": "onpar",
                    "command": "onpar",
                    "python": sys.version.split()[0],
                    "source": str(pathlib.Path(__file__).resolve().parent),
                },
                indent=2,
            )
        )
        return 0

    print(f"onpar {__version__}")
    print("  distribution  onpar")
    print(f"  python        {sys.version.split()[0]}")
    return 0


def cmd_learn(args: argparse.Namespace) -> int:
    """LLM inference curriculum grounded in this machine's actual numbers.

    Every figure is derived from onpar's own solver for the hardware you're
    sitting at. No generic prose — if qwen3-32b at q4 needs 18.4 GB of weights
    on a 96 GB machine, that is the number you see, with the formula beside it.
    """
    from . import learn as _learn

    model_id: str | None = getattr(args, "model", None) or None
    no_quiz: bool = getattr(args, "no_quiz", False)
    as_json: bool = getattr(args, "json", False)
    track: str | None = getattr(args, "track", None)
    lesson_n: int | None = getattr(args, "lesson_n", None)

    if not track:
        if as_json:
            # The index as data: an agent or UI picking a lesson should not
            # have to parse the human listing.
            print(
                json.dumps(
                    {
                        "tracks": {
                            t: {
                                "blurb": blurb,
                                "lessons": [
                                    {"id": ls.id, "n": int(ls.id.split(".")[-1]), "title": ls.title}
                                    for ls in _learn._BY_TRACK[t]
                                ],
                            }
                            for t, blurb in _learn.TRACK_BLURBS.items()
                        }
                    },
                    indent=2,
                )
            )
            return 0
        # List all tracks and their lessons
        print()
        print("  onpar learn — inference from first principles, on this machine's numbers")
        print()
        for t, blurb in _learn.TRACK_BLURBS.items():
            print(f"  {t:<14}  {blurb}")
            for ls in _learn._BY_TRACK[t]:
                n = ls.id.split(".")[-1]
                print(f"    {n}.  {ls.title}")
            print()
        for t in _learn.TRACK_BLURBS:
            print(f"  {'onpar learn ' + t:<30} # walk the {t} track")
        print("  onpar learn basics 3           # one lesson by number")
        print("  onpar learn --model qwen3-32b  # use a specific model")
        print()
        return 0

    # Validate track name
    try:
        lessons_in_track = _learn._track_lessons(track)
    except ValueError as e:
        raise ValueError(str(e)) from e

    ctx = _learn._make_context(model_id)

    if lesson_n is not None:
        # One lesson by 1-indexed number
        idx = lesson_n - 1
        if idx < 0 or idx >= len(lessons_in_track):
            raise UsageError(
                f"lesson {lesson_n} is out of range for track {track!r} (1–{len(lessons_in_track)})"
            )
        results = [_learn.render(lessons_in_track[idx], ctx)]
    else:
        results = _learn.render_all(track, ctx)

    if as_json:
        import json as _json

        print(_json.dumps(_learn.to_json_obj(results), indent=2))
        return 0

    tty = sys.stdin.isatty() and sys.stdout.isatty() and lesson_n is None
    _learn._run_interactive(results, no_quiz=no_quiz, tty=tty)
    print()
    return 0


def cmd_upgrade(args: argparse.Namespace) -> int:
    """`onpar upgrade`. Prints how to upgrade; does not do it.

    Deliberately not self-updating. onpar may be installed by uv, pipx or
    pip, into a tool environment this process cannot see, and a command that
    guesses wrong either fails confusingly or upgrades a different copy from the
    one the user is running. Detecting the installer and naming the exact command
    is honest and cannot corrupt anything.
    """
    from . import __version__

    print(f"onpar {__version__}")
    print()
    print("  Upgrade with whichever installed it:")
    print("    uv tool upgrade onpar")
    print("    pipx upgrade onpar")
    print("    python3 -m pip install --upgrade onpar")
    print()
    print("  Running it once, without installing:")
    print("    uvx --from onpar onpar fit")
    print("    npx onpar-cli fit                    # if node is what you have")
    print()
    # npx has no upgrade step — the shim resolves a version per invocation, so
    # `npx onpar-cli@latest` IS the upgrade. Saying so matters because this text
    # listed three Python installers and no npm one for four releases after the
    # npm package went live, which reads as "npx is not supported".
    print("  Installed via npx? There is nothing to upgrade — the shim resolves")
    print("  per run, so `npx onpar-cli@latest fit` is already the newest, and")
    print(f"  `npx onpar-cli@{__version__} fit` pins one build.")
    print()
    print("  This prints the commands rather than running one: onpar cannot")
    print("  see which tool owns its environment, and upgrading the wrong copy")
    print("  is worse than telling you.")
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    """A bare `onpar`: say what this computer is, ask what to build, plan it, offer a start.

    **It asks only when a person can answer.** With no terminal on both ends it prints
    the machine and the commands to run next, and exits: a command that waits for input
    in a Dockerfile or a CI step hangs the build.
    """
    from . import clients, start

    hw = hardware.detect()
    terminal = sys.stdin.isatty() and sys.stdout.isatty()
    # An agent may give a command a terminal, and nobody would answer there either.
    agent = clients.driven_by(terminal=terminal)
    if args.json or agent or not terminal:
        return start.overview(hw, as_json=args.json, run_by=agent)
    code, argv = start.guide(hw, technical=args.technical)
    if argv is None:
        return code
    print(f"\n  $ onpar {shlex.join(argv)}", flush=True)
    p = build_parser()
    return _styled(p, p.parse_args(argv))


#: The seven stages in the order they are run, for `--help`. Twenty-seven
#: verbs in a flat list told a new user nothing about where to start; the
#: first-run audit's second-worst finding.
LOOP_HELP = """\
new here? run `onpar`. It asks what you want to build and plans it with you.

the loop, in order — start with `onpar fit`, it needs nothing:

  ③ fit       what runs here, with the arithmetic        onpar fit
  ①② observe  the capture proxy, in your request path    onpar observe --upstream URL
     distill  captured traffic -> per-task eval set      onpar distill
  ④ prove     on par? per task, with confidence        onpar prove evalset.json --candidate-endpoint
  ⑤ run       serve it, native config, nothing to edit   onpar run MODEL
  ⑥ migrate   shadow -> canary -> cut, gated on proof    onpar migrate
  ⑦ guard     does the receipt still hold                onpar guard receipt.json

  doctor      what is installed, what to run next        onpar doctor
  label       grade the judge's comparisons, blind       onpar label judged.jsonl
  learn       inference curriculum on this machine's numbers  onpar learn
  learn       pick a track:                              onpar learn basics
"""


class _VersionAction(argparse.Action):
    """`argparse`'s version action, but the version is looked up only when asked for."""

    def __init__(
        self, option_strings, dest=argparse.SUPPRESS, default=argparse.SUPPRESS, help=None
    ):
        super().__init__(option_strings, dest, default=default, nargs=0, help=help)

    def __call__(self, parser, namespace, values, option_string=None):
        from . import __version__

        # stdout, as argparse's own version action does: `parser.exit(message=)` is stderr.
        print(f"onpar {__version__}")
        parser.exit()


def build_parser() -> argparse.ArgumentParser:
    """The whole CLI surface, so docs and tests can read it without parsing anything."""
    p = argparse.ArgumentParser(
        prog="onpar",
        description="Run open models properly on your own hardware — and prove they hold.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=LOOP_HELP,
    )
    # Both spellings. `--version` is the convention; `onpar version` is what
    # people actually type, and answering it with an argparse error over a list
    # of twenty subcommands is a bad first minute after installing.
    p.add_argument(
        "--version",
        "-V",
        action=_VersionAction,
        help="show program's version number and exit",
    )
    # Not required: a bare `onpar` is `onpar start`, because an argparse error over
    # a list of verbs is a bad first minute for someone who does not yet know which
    # verb they want.
    sub = p.add_subparsers(dest="cmd")
    st = sub.add_parser("start", help="say what you want to build; the same as a bare `onpar`")
    wording = st.add_mutually_exclusive_group()
    wording.add_argument(
        "--plain",
        action="store_false",
        dest="technical",
        help="everyday words, no flags or jargon (the default)",
    )
    wording.add_argument(
        "--technical", action="store_true", help="show the arithmetic and the exact commands"
    )
    st.add_argument(
        "--json",
        action="store_true",
        help="this machine and what to run next, as one JSON object; asks nothing",
    )
    st.set_defaults(fn=cmd_start, technical=False)
    v = sub.add_parser("version", help="print the installed version")
    v.add_argument("--json", action="store_true", help="machine-readable")
    v.set_defaults(fn=cmd_version)
    sub.add_parser("upgrade", help="how to upgrade this install").set_defaults(fn=cmd_upgrade)

    f = sub.add_parser("fit", help="what runs on this machine")
    f.add_argument(
        "--context", type=_size_arg, default="32k", help="context length, e.g. 8k, 32k, 128000"
    )
    f.add_argument("--concurrency", type=_pos_int, default=1, help="simultaneous requests")
    f.add_argument("--explain", metavar="MODEL_ID", help="show the arithmetic for one model")
    f.add_argument("--json", action="store_true", help="machine-readable output")
    f.add_argument("--quiet", action="store_true", help="hide the NOT FEASIBLE section")
    f.set_defaults(fn=cmd_fit)

    w = sub.add_parser("where", help="which hardware can run a given model")
    w.add_argument("model", help="catalogue model id, e.g. glm-5.2")
    w.add_argument("--context", type=_size_arg, default="32k", help="context length, e.g. 8k, 32k")
    w.add_argument("--concurrency", type=_pos_int, default=1, help="simultaneous requests")
    w.add_argument("--json", action="store_true", help="machine-readable output")
    w.add_argument("--quiet", action="store_true", help="hide the WILL NOT RUN section")
    w.set_defaults(fn=cmd_where)

    c = sub.add_parser(
        "catalog", help="look up one entry, or verify entries against published configs"
    )
    c.add_argument(
        "model_id",
        nargs="?",
        help=(
            "show this catalogue entry "
            "(the README trains you to expect this; it used to be a usage error)"
        ),
    )
    c.add_argument("--json", action="store_true", help="machine-readable output")
    c.add_argument("--model", help="check one entry instead of all")
    c.add_argument("--network", action="store_true", help="allow network access (required)")
    c.add_argument("--apply", action="store_true", help="write the proposed changes")
    c.set_defaults(fn=cmd_catalog)

    ca = sub.add_parser("catalog-add", help="add a model from its published config, no reinstall")
    ca.add_argument("repo", help="Hugging Face repo, e.g. meta-llama/Llama-3.1-8B")
    ca.add_argument(
        "--params-b",
        type=float,
        required=True,
        dest="params_b",
        help="total parameters in billions — not in config.json, so you supply it",
    )
    ca.add_argument(
        "--active-b",
        type=float,
        dest="active_b",
        help="active parameters for MoE; defaults to total (dense)",
    )
    ca.add_argument("--id", help="catalogue id; defaults to the repo name, lowercased")
    ca.add_argument("--name", help="display name; defaults to the repo name")
    ca.add_argument("--license", default="unknown", help="licence name to record, e.g. Apache-2.0")
    ca.add_argument(
        "--license-ok",
        action="store_true",
        dest="license_ok",
        help="mark the licence as cleanly commercial (read it first)",
    )
    ca.add_argument("--quants", default="q4,q8", help="comma-separated, default q4,q8")
    ca.add_argument("--out", help="write here instead of the drop-in directory")
    ca.add_argument("--network", action="store_true", help="allow network access (required)")
    ca.set_defaults(fn=cmd_catalog_add)

    cs = sub.add_parser("catalog-sources", help="where the catalogue's models come from")
    cs.add_argument("--json", action="store_true", help="machine-readable")
    cs.set_defaults(fn=cmd_catalog_sources)

    b = sub.add_parser("build", help="say what you're building; get a deployment and a proof plan")
    b.add_argument("description", nargs="*", help='e.g. "coding assistant for 20 engineers"')
    b.add_argument("--on", help="hardware profile id; omit to detect this machine")
    b.add_argument(
        "--concurrency", type=_pos_int, help="requests in flight at once; overrides the description"
    )
    b.add_argument(
        "--context",
        type=_size_arg,
        help="context length to size for, e.g. 32k; overrides the description",
    )
    b.add_argument("--ttft-ms", type=int, dest="ttft_ms", help="time-to-first-token budget, in ms")
    b.add_argument(
        "--itl-ms",
        type=int,
        dest="itl_ms",
        help="inter-token latency budget, in ms; a plan that cannot meet it refuses",
    )
    b.add_argument(
        "--prefix-sharing",
        type=float,
        dest="prefix_sharing",
        help="share of prompt tokens that repeat a prefix, 0 to 1 (`onpar distill` measures it)",
    )
    b.add_argument(
        "--tool-calling",
        action="store_true",
        dest="tool_calling",
        help="the workload calls tools; emit the engine's tool-call parser for this model family",
    )
    b.add_argument(
        "--thinking",
        action="store_true",
        help="keep a reasoning model's thinking phase on (default: off for models "
        "whose chat template thinks first, e.g. Qwen3)",
    )
    b.add_argument(
        "--structured-output",
        action="store_true",
        dest="structured_output",
        help="requests carry response_format; the server must enforce it (constrained decoding)",
    )
    b.add_argument("--save", help="write the session state here")
    b.add_argument("--resume", help="continue a saved session")
    b.add_argument("--json", action="store_true", help="machine-readable output")
    b.set_defaults(fn=cmd_build)

    r = sub.add_parser("run", help="serve a model here: resolve weights, launch, wait for healthy")
    r.add_argument("model", help="catalogue model id, e.g. qwen3-30b-a3b")
    r.add_argument("--quant", help="force a quantisation; default is the best that fits")
    r.add_argument("--context", type=_size_arg, default="32k", help="context length, e.g. 8k, 32k")
    r.add_argument(
        "--concurrency",
        type=_pos_int,
        default=4,
        help="simultaneous requests to tune for (a server is not a single-stream benchmark)",
    )
    r.add_argument("--host", default="127.0.0.1", help="bind address (loopback by default)")
    r.add_argument(
        "--port", type=int, default=8000, help="port the engine listens on (default 8000)"
    )
    r.add_argument(
        "--engine",
        help="force this engine rather than letting the planner pick one "
        "(e.g. ollama, which has no hardware signature to be auto-selected by)",
    )
    r.add_argument(
        "--tag",
        help="the Ollama tag to pull, e.g. llama3.1:8b-instruct-q8_0 — required "
        "with --engine ollama, since its registry names are not the catalogue's ids",
    )
    r.add_argument(
        "--thinking",
        action="store_true",
        help="keep a reasoning model's thinking phase on (default: off for models "
        "whose chat template thinks first, e.g. Qwen3)",
    )
    r.add_argument(
        "--use-case",
        dest="use_case",
        choices=["chat", "rag", "agent", "extraction", "batch", "completion", "voice", "reasoning"],
        help="what the traffic is; tunes the server for it (default: interactive chat)",
    )
    r.add_argument(
        "--structured-output",
        action="store_true",
        dest="structured_output",
        help="requests carry response_format; the server must enforce it (constrained decoding)",
    )
    r.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="print the plan and the exact command; start nothing",
    )
    r.set_defaults(fn=cmd_run)

    ho = sub.add_parser("host", help="where to run a model this machine cannot; free tiers first")
    ho.add_argument("model", help="catalogue model id, e.g. deepseek-v3")
    ho.add_argument("--context", type=_size_arg, default="32k", help="context length, e.g. 8k, 32k")
    ho.add_argument("--concurrency", type=_pos_int, default=4, help="simultaneous requests")
    ho.add_argument(
        "--quant", help="force a quantisation; default is the best that fits each shape"
    )
    ho.add_argument(
        "--free-only",
        action="store_true",
        dest="free_only",
        help="only shapes that cost nothing",
    )
    ho.add_argument("--provider", help="pick this provider instead of the cheapest that fits")
    ho.add_argument("--write", metavar="DIR", help="emit the deploy artifact here")
    ho.add_argument("--json", action="store_true", help="machine-readable output")
    ho.set_defaults(fn=cmd_host)

    cc = sub.add_parser("cache", help="what the engines downloaded, and what to evict")
    cc.add_argument(
        "action",
        nargs="?",
        choices=["evict", "pin", "unpin"],
        help="omit to report; evict needs --yes before anything is deleted",
    )
    cc.add_argument("repo", nargs="?", help="repo to pin or unpin, e.g. org/Model-4bit")
    cc.add_argument("--budget", help="cache budget, e.g. 200G; remembered once set")
    cc.add_argument("--yes", action="store_true", help="actually delete (evict prints otherwise)")
    cc.add_argument("--json", action="store_true", help="machine-readable")
    cc.set_defaults(fn=cmd_cache)

    bx = sub.add_parser("box", help="build the OCI box: one artifact, every platform")
    bx.add_argument("model", help="catalogue model id, e.g. qwen3-30b-a3b")
    bx.add_argument("--write", metavar="DIR", help="emit the box here")
    bx.add_argument(
        "--context", type=_size_arg, default="32k", help="context length to tune for, e.g. 8k, 32k"
    )
    bx.add_argument(
        "--concurrency",
        type=_pos_int,
        default=8,
        help="simultaneous requests to tune for (a box is published for a fleet)",
    )
    bx.add_argument("--quant", help="force a quantisation; default is the best that fits each host")
    bx.add_argument("--receipt", help="attach this proof; without it the box claims nothing")
    bx.add_argument("--ref", help="registry reference the printed push commands use")
    bx.add_argument("--json", action="store_true", help="the plan as JSON; nothing is written")
    bx.set_defaults(fn=cmd_box)

    w = sub.add_parser("watch", help="discover new models on a schedule; stages, never publishes")
    w.add_argument("--list", action="store_true", help="show what is staged and waiting")
    w.add_argument("--install", action="store_true", help="print the scheduler fragment")
    w.add_argument(
        "--every-hours",
        type=int,
        default=24,
        dest="every_hours",
        help="interval for --install (default 24)",
    )
    w.add_argument("--limit", type=int, default=40, help="how many index entries to consider")
    w.add_argument("--max-add", type=int, default=5, dest="max_add", help="cap per run")
    w.add_argument("--network", action="store_true", help="allow network access (required)")
    w.add_argument("--json", action="store_true", help="machine-readable output")
    w.set_defaults(fn=cmd_watch)

    d = sub.add_parser("discover", help="trending models not yet in the catalogue")
    d.add_argument("--network", action="store_true", help="allow network access (required)")
    d.add_argument("--limit", type=int, default=40, help="how many index entries to consider")
    d.add_argument("--json", action="store_true", help="machine-readable")
    d.set_defaults(fn=cmd_discover)

    cr = sub.add_parser(
        "crew", help="state a goal; agents size, configure and check it (moves no traffic)"
    )
    cr.add_argument("goal", nargs="+", help="what you are building, in your own words")
    cr.add_argument("--json", action="store_true", help="one event per line as the run proceeds")
    cr.add_argument(
        "--brain-endpoint",
        dest="brain_endpoint",
        help="an OpenAI-compatible base URL for a model that may classify the goal and "
        "write the summary; without it nothing leaves this machine",
    )
    cr.add_argument("--brain-model", dest="brain_model", help="the model name at that endpoint")
    cr.set_defaults(fn=cmd_crew)

    u = sub.add_parser("ui", help="open the local app: explore, deploy, optimize, use, prove")
    u.add_argument("--host", default="127.0.0.1", help="loopback only; anything else is refused")
    u.add_argument(
        "--port", type=int, help="local port for the page (default 7171, or a free one with --app)"
    )
    u.add_argument("--no-open", action="store_true", help="don't open a browser")
    u.add_argument(
        "--app",
        action="store_true",
        help="for a native window: print the address as one JSON line, stop when stdin closes",
    )
    u.set_defaults(fn=cmd_ui)

    ap = sub.add_parser(
        "api",
        help="serve crew runs over HTTP to a host platform; tokens required, moves no traffic",
    )
    ap.add_argument(
        "action", nargs="?", choices=["token"], help="omit to serve; token prints a new credential"
    )
    ap.add_argument("--tokens", metavar="FILE", help="JSON token file, mode 0600 (required)")
    ap.add_argument(
        "--root",
        metavar="DIR",
        help="state root, one directory per tenant (default ONPAR_HOME/api)",
    )
    ap.add_argument(
        "--host", default="127.0.0.1", help="bind address; plain HTTP, so keep it on loopback"
    )
    ap.add_argument("--port", type=int, default=7272, help="port to listen on (default 7272)")
    ap.add_argument(
        "--allow-host",
        action="append",
        default=[],
        dest="allow_host",
        metavar="NAME",
        help="also accept this exact Host header, e.g. the name a proxy forwards; repeatable",
    )
    ap.add_argument("--tenant", help="with token: the tenant it belongs to")
    ap.add_argument("--role", help="with token: viewer (read) or operator (read and start runs)")
    ap.add_argument("--name", help="with token: the caller's name in the audit log")
    ap.set_defaults(fn=cmd_api)

    m = sub.add_parser("models", help="list the catalog")
    m.add_argument("--json", action="store_true", help="machine-readable")
    m.set_defaults(fn=cmd_models)

    ob = sub.add_parser("observe", help="record real traffic through a capture gateway")
    ob.add_argument("--upstream", required=True, help="the provider you use today")
    ob.add_argument(
        "--port", type=int, default=8787, help="local port to listen on; point your base_url here"
    )
    ob.add_argument("--candidate", help="a second backend to shadow against")
    ob.add_argument("--capture", help="where the log goes (default: ~/.onpar/captures.log)")
    ob.add_argument(
        "--no-capture",
        action="store_true",
        dest="no_capture",
        help="proxy only; write nothing to disk",
    )
    ob.set_defaults(fn=cmd_observe)

    di = sub.add_parser("distill", help="turn a capture log into an eval set")
    di.add_argument(
        "--name-endpoint",
        dest="name_endpoint",
        default="",
        help=(
            "OpenAI-compatible endpoint used to give clusters readable names "
            "(e.g. 'Refund requests' instead of 'free text · <=1k context'). "
            "Opt-in per run: naming is the only step that sends captured "
            "prompts anywhere, so it never happens without this flag."
        ),
    )
    di.add_argument(
        "--name-model",
        dest="name_model",
        default="",
        help="model id for --name-endpoint",
    )
    _add_provider_flag(di, "name", "those names")
    di.add_argument("--capture", help="the log to read (default: ~/.onpar/captures.log)")
    di.add_argument("--key", help="the capture key (default: ~/.onpar/capture.key)")
    di.add_argument(
        "--import",
        dest="import_files",
        action="append",
        metavar="FILE",
        help=(
            "trace export to import as capture rows (repeatable; JSONL or JSON). "
            "Formats: request and reply pairs from any provider in `onpar providers` "
            '({"request":{...},"response":{...}}), OpenAI and Anthropic batch files, '
            "Bedrock invocation logs, and exports from OpenTelemetry, LangSmith, "
            "Langfuse, Helicone and LiteLLM. "
            "May be combined with --capture. "
            "Text is redacted before storage (requires onpar-core; see --unredacted)."
        ),
    )
    di.add_argument(
        "--unredacted",
        action="store_true",
        help=(
            "skip redaction of imported traces. "
            "The eval set will contain unredacted text and must not leave this machine."
        ),
    )
    di.add_argument("--out", default="evalset.json", help="where to write the eval set")
    di.add_argument("--budget", type=int, default=200, help="total eval items to sample")
    di.add_argument(
        "--min-per-cluster",
        type=int,
        default=3,
        dest="min_per_cluster",
        help="fewest items any cluster gets",
    )
    di.add_argument("--json", action="store_true", help="machine-readable output")
    di.set_defaults(fn=cmd_distill)

    dr = sub.add_parser("doctor", help="what is installed, what each stage needs, what to run next")
    dr.add_argument("--json", action="store_true", help="machine-readable")
    dr.set_defaults(fn=cmd_doctor)

    le = sub.add_parser("learn", help="LLM inference curriculum grounded in this machine's numbers")
    learn_tracks = _LEARN_TRACKS
    le.add_argument(
        "track",
        nargs="?",
        choices=learn_tracks,
        help=f"track to walk ({', '.join(learn_tracks)})",
    )
    le.add_argument(
        "lesson_n",
        nargs="?",
        type=int,
        metavar="LESSON",
        help="lesson number (1-indexed); walks the whole track if omitted",
    )
    le.add_argument("--model", default="", help="catalogue model id to use as the example")
    le.add_argument(
        "--no-quiz", action="store_true", dest="no_quiz", help="show answers without prompting"
    )
    le.add_argument("--json", action="store_true", help="machine-readable output")
    le.set_defaults(fn=cmd_learn)

    lb = sub.add_parser("label", help="grade judged comparisons blind, to measure the judge")
    lb.add_argument("ledger", help="the JSONL written by `onpar prove --judge-sample`")
    lb.add_argument("--limit", type=int, help="stop after this many labels")
    lb.set_defaults(fn=cmd_label)

    mg = sub.add_parser("migrate", help="walk the loop: distill, prove, and what the gate permits")
    mg.add_argument("--candidate", help="the model being evaluated")
    mg.add_argument("--incumbent", default="incumbent", help="name of the model being replaced")
    mg.add_argument(
        "--candidate-endpoint",
        dest="candidate_endpoint",
        help="OpenAI-compatible base URL to collect the candidate's replies from",
    )
    mg.add_argument(
        "--candidate-model",
        dest="candidate_model",
        help="model id to ask that endpoint for; defaults to --candidate",
    )
    mg.add_argument(
        "--incumbent-endpoint", dest="incumbent_endpoint", help="same, for the model being replaced"
    )
    mg.add_argument(
        "--incumbent-model",
        dest="incumbent_model",
        help="model id to ask that endpoint for; defaults to --incumbent",
    )
    mg.add_argument("--capture", help="capture log (default: ~/.onpar/captures.log)")
    mg.add_argument("--key", help="capture key (default: ~/.onpar/capture.key)")
    mg.add_argument("--state", help="migration state file (default: ~/.onpar/migration.json)")
    mg.add_argument(
        "--gateway",
        help="gateway base URL; take the stage and health from it instead of the state file",
    )
    mg.add_argument("--budget", type=int, default=200, help="total eval items to sample per pass")
    mg.add_argument(
        "--min-per-cluster",
        type=int,
        default=3,
        dest="min_per_cluster",
        help="fewest items any cluster gets",
    )
    mg.add_argument(
        "--bar",
        type=_bar_arg,
        default=0.9,
        help="equivalence bar; a cluster moves only when the whole interval clears it",
    )
    _add_non_inferior_flags(mg, changes="an ADVANCE into a HOLD")
    _add_collection_flags(mg)
    mg.add_argument("--status", action="store_true", help="where the migration is; runs nothing")
    mg.add_argument("--step", action="store_true", help="run one pass (the default)")
    mg.add_argument("--install", action="store_true", help="print a crontab fragment")
    mg.add_argument(
        "--every-hours",
        type=int,
        default=24,
        dest="every_hours",
        help="interval for --install (default 24)",
    )
    mg.add_argument("--json", action="store_true", help="machine-readable")
    mg.set_defaults(fn=cmd_migrate)

    ms = sub.add_parser(
        "measure", help="measure decode throughput or behaviour under load, or refuse to"
    )
    ms.add_argument("--endpoint", required=True, help="an OpenAI-compatible base URL")
    ms.add_argument("--model", default="", help="catalogue id, for the roofline comparison")
    ms.add_argument(
        "--engine",
        choices=["vllm", "sglang", "llm-d", "llama.cpp", "mlx", "ollama", "vllm-tpu"],
        help="the engine behind the endpoint; with --model, a usable measurement is "
        "then remembered for `onpar crew` (it expires after 30 days)",
    )
    ms.add_argument(
        "--served-model",
        dest="served_model",
        default="",
        help="the name the endpoint knows it by, when it differs from the catalogue id",
    )
    ms.add_argument(
        "--samples",
        type=int,
        default=M_DEFAULT_SAMPLES,
        help="timed requests; the median is reported",
    )
    ms.add_argument(
        "--max-tokens",
        type=int,
        default=M_DEFAULT_MAX_TOKENS,
        dest="max_tokens",
        help="tokens to generate per request",
    )
    ms.add_argument(
        "--context",
        type=_size_arg,
        default=None,
        help="compare against the roofline at this context (e.g. 32k) instead of the "
        "context the samples actually ran at",
    )
    ms.add_argument(
        "--warmup",
        type=int,
        default=0,
        metavar="N",
        help="decodes to run and discard before sampling, to reach thermal equilibrium. "
        "On hardware that throttles the first samples are the fastest, so a cold run "
        "measures the burst rate rather than what the machine sustains",
    )
    ms.add_argument(
        "--quant",
        help="quantisation the endpoint actually serves (q4, q8, ...); "
        "without it the roofline assumes the best fit, which may be a different model",
    )
    ms.add_argument(
        "--concurrency",
        type=_pos_int,
        default=1,
        help="concurrency for the roofline estimate; requests are still sent one at a time",
    )
    ms.add_argument(
        "--load",
        type=_levels_arg,
        metavar="LEVELS",
        help="load test instead: comma-separated concurrent streams per level (e.g. 1,4,16); "
        "reports TTFT and inter-token latency percentiles and goodput",
    )
    ms.add_argument(
        "--requests",
        type=_pos_int,
        help="with --load: requests per level (default 100; a p95 needs 100, a p99 500)",
    )
    ms.add_argument(
        "--slo-ttft-ms",
        type=_ms_arg,
        help="with --load: time to first token a request must meet to count (default 500)",
    )
    ms.add_argument(
        "--slo-itl-ms",
        type=_ms_arg,
        help="with --load: mean time per token a request must meet to count (default 50)",
    )
    ms.add_argument("--out", help="write the measurement as JSON")
    ms.add_argument("--json", action="store_true", help="machine-readable output")
    ms.set_defaults(fn=cmd_measure)

    g = sub.add_parser("guard", help="check whether a receipt still holds")
    g.add_argument("receipt", help="path to a receipt JSON file")
    g.add_argument("--traffic", help="JSON file of current cluster shares")
    g.add_argument("--fingerprints", help="JSON file of current model fingerprints")
    g.add_argument(
        "--available", action="append", help="a candidate model that exists now (repeatable)"
    )
    g.add_argument(
        "--today", type=_iso_date_arg, help="ISO date to evaluate against (default: today)"
    )
    g.add_argument(
        "--fail-on",
        dest="fail_on",
        choices=("invalidating", "any"),
        default="invalidating",
        help=(
            "which findings exit nonzero. 'invalidating' (default): only what "
            "voids the proof — the model changed, or traffic moved outside the "
            "eval set. 'any': also age and new releases, for a release gate "
            "that should not deploy on an unreviewed proof."
        ),
    )
    g.add_argument("--json", action="store_true", help="machine-readable output")
    g.set_defaults(fn=cmd_guard)

    ad = sub.add_parser("advise", help="what to change, and where production diverged")
    ad.add_argument("--model", help="catalogue id being served; adds advice about its memory")
    ad.add_argument("--quant", help="with --model: the precision it is served at")
    ad.add_argument(
        "--engine",
        choices=["vllm", "sglang", "llm-d", "llama.cpp", "mlx", "ollama", "vllm-tpu"],
        help="the engine serving it (default: the one the planner would pick)",
    )
    ad.add_argument(
        "--context", type=_size_arg, default="32k", help="planned context length, e.g. 32k"
    )
    ad.add_argument("--concurrency", type=_pos_int, default=1, help="planned requests in flight")
    ad.add_argument(
        "--workload",
        default="interactive",
        choices=["interactive", "realtime", "batch"],
        help="what the latency budget is for",
    )
    ad.add_argument("--ttft-ms", type=int, dest="ttft_ms", help="time-to-first-token budget, in ms")
    ad.add_argument("--itl-ms", type=int, dest="itl_ms", help="inter-token latency budget, in ms")
    ad.add_argument(
        "--prefix-sharing",
        type=float,
        default=0.0,
        dest="prefix_sharing",
        help="share of prompt tokens that repeat a prefix, 0 to 1, as planned",
    )
    ad.add_argument(
        "--structured-output",
        action="store_true",
        dest="structured_output",
        help="the plan under review serves requests that carry response_format",
    )
    ad.add_argument(
        "--tool-calling",
        action="store_true",
        dest="tool_calling",
        help="the plan under review serves requests that offer tools",
    )
    ad.add_argument(
        "--use-case",
        dest="use_case",
        choices=[
            "chat",
            "rag",
            "agent",
            "extraction",
            "batch",
            "completion",
            "voice",
            "embeddings",
            "reasoning",
        ],
        help="what the traffic is for; fills unstated requirements and lists the "
        "techniques that apply, each with the evidence behind it",
    )
    # Observed reality — any subset. Telemetry arrives in pieces.
    ad.add_argument(
        "--seen-concurrency",
        type=int,
        dest="seen_concurrency",
        help="peak concurrency production showed",
    )
    ad.add_argument(
        "--seen-prefix-sharing",
        type=float,
        dest="seen_prefix_sharing",
        help="prefix sharing production showed, 0 to 1",
    )
    ad.add_argument(
        "--seen-ttft-ms",
        type=int,
        dest="seen_ttft_ms",
        help="time to first token production showed, in ms",
    )
    ad.add_argument(
        "--seen-peak-context",
        type=_size_arg,
        dest="seen_peak_context",
        help="longest context production showed, e.g. 48k",
    )
    ad.add_argument(
        "--seen-kv-utilisation",
        type=float,
        dest="seen_kv_utilisation",
        help="peak KV cache fill production showed, 0 to 1; above 0.9 is flagged",
    )
    ad.add_argument("--json", action="store_true", help="machine-readable output")
    ad.set_defaults(fn=cmd_advise)

    sc = sub.add_parser("scan", help="find where a codebase calls a closed model")
    sc.add_argument("path", nargs="?", default=".", help="a folder or a file (default: here)")
    sc.add_argument("--all", action="store_true", help="list every finding, not the first eight")
    sc.add_argument("--json", action="store_true", help="machine-readable")
    sc.set_defaults(fn=cmd_scan)

    mc = sub.add_parser("mcp", help="add onpar to your coding agent, or take it out")
    mc.add_argument(
        "action",
        nargs="?",
        choices=["list", "install", "uninstall"],
        default="list",
        help="list the agents onpar knows; add its MCP server to one, or remove it",
    )
    mc.add_argument("--client", metavar="NAME", help="the agent; without it nothing is written")
    mc.add_argument(
        "--print", action="store_true", dest="print_only", help="show the change, write nothing"
    )
    mc.add_argument(
        "--allow-local-actions",
        action="store_true",
        help="let the agent start and stop a model here, each time naming model and size",
    )
    mc.add_argument("--json", action="store_true", help="with list: machine-readable")
    mc.set_defaults(fn=cmd_mcp)

    pr = sub.add_parser("providers", help="the model providers onpar can call, and their prices")
    pr.add_argument(
        "action",
        nargs="?",
        choices=["list", "check"],
        default="list",
        help="check sends one short prompt to one provider; list contacts nobody",
    )
    pr.add_argument("provider", nargs="?", help="with check: which one")
    pr.add_argument("--model", default="", help="with check: the model to ask")
    pr.add_argument("--endpoint", default="", help="with check: another address for it")
    pr.add_argument("--stream", action="store_true", help="with check: read the answer as a stream")
    pr.add_argument("--timeout", type=float, default=60.0, help="with check: seconds to wait")
    pr.add_argument("--prices", metavar="FILE", help="your own price rows, used before onpar's")
    pr.add_argument("--json", action="store_true", help="machine-readable")
    pr.set_defaults(fn=cmd_providers)

    co = sub.add_parser("cost", help="a month at your provider beside a month on a machine")
    co.add_argument("model", help="the open model you would run")
    co.add_argument("--provider", required=True, help="who you pay now, from `onpar providers`")
    co.add_argument(
        "--provider-model",
        required=True,
        dest="provider_model",
        help="the model you pay for, by the provider's own id",
    )
    co.add_argument("--mtok-in", type=float, default=0.0, help="million input tokens a month")
    co.add_argument("--mtok-out", type=float, required=True, help="million output tokens a month")
    co.add_argument("--context", type=_size_arg, default=32_768, help="context per request")
    co.add_argument("--concurrency", type=_pos_int, default=4, help="requests at once")
    co.add_argument("--quant", help="precision to size at (q4, q8, ...)")
    co.add_argument("--paid", type=float, help="what this machine cost, in dollars")
    co.add_argument("--months", type=float, default=36, help="months you will keep it")
    co.add_argument("--watts", type=float, default=0, help="its power while busy")
    co.add_argument("--kwh", type=float, default=0, help="what a kWh costs you, in dollars")
    co.add_argument("--prices", metavar="FILE", help="your own price rows, used before onpar's")
    co.add_argument("--json", action="store_true", help="machine-readable")
    co.set_defaults(fn=cmd_cost)

    pv = sub.add_parser("prove", help="run the eval suite and print the verdict")
    pv.add_argument("evalset", help="path to an eval-set JSON file")
    pv.add_argument("--candidate", default="candidate", help="the open model under test")
    pv.add_argument("--incumbent", default="incumbent", help="the model being replaced")
    pv.add_argument("--issued", default="", help="ISO date stamped on the receipt")
    pv.add_argument(
        "--bar",
        type=_bar_arg,
        default=0.90,
        help="equivalence bar; a cluster moves only when the whole interval clears it",
    )
    _add_non_inferior_flags(pv, changes="the exit code, not the receipt")
    pv.add_argument(
        "--stop-early",
        action="store_true",
        dest="stop_early",
        help=(
            "with --candidate-endpoint: stop asking about a shape once it is "
            "shown to be off par, at a 5%% chance of a false stop over the whole "
            "run. Saves requests on a failing candidate; never used to call a "
            "shape on par. Not available with a judge"
        ),
    )
    pv.add_argument("--out", help="write the receipt to this path")
    pv.add_argument(
        "--versus",
        metavar="PREFIX",
        default="",
        help="a second build's recorded replies (PREFIX.candidate.jsonl from --resume); "
        "adds a paired report of the items the two builds disagree on. "
        "Reads the ledger only and never changes the verdict or the receipt",
    )
    pv.add_argument(
        "--versus-name",
        dest="versus_name",
        default="",
        help="label for the --versus build (default: the prefix's file name)",
    )
    pv.add_argument("--json", action="store_true", help="print the receipt as JSON")
    # Live collection. Without these the eval set must already carry both
    # answers, which is the original behaviour and still the default.
    pv.add_argument(
        "--candidate-endpoint",
        dest="candidate_endpoint",
        help="OpenAI-compatible base URL to collect the candidate's replies from, "
        "e.g. http://127.0.0.1:8000/v1 (from `onpar run`)",
    )
    pv.add_argument(
        "--candidate-model",
        dest="candidate_model",
        help="model id to ask that endpoint for; defaults to --candidate",
    )
    pv.add_argument(
        "--incumbent-endpoint",
        dest="incumbent_endpoint",
        help="same, for the model being replaced",
    )
    pv.add_argument(
        "--incumbent-model",
        dest="incumbent_model",
        help="model id to ask that endpoint for; defaults to --incumbent",
    )
    # The judge. Optional, and a run without one is the stronger result — it says
    # every verdict came from a deterministic grader.
    pv.add_argument(
        "--judge-endpoint",
        dest="judge_endpoint",
        help="OpenAI-compatible base URL for the tier-3 judge. Only consulted "
        "where the deterministic graders could not decide, and never enough on "
        "its own to move traffic",
    )
    _add_provider_flag(pv, "judge", "the tier-3 judgement")
    pv.add_argument(
        "--judge-model",
        dest="judge_model",
        help="the judge's id. Required with --judge-endpoint and stamped on the "
        "receipt — an undisclosed judge makes every score it touched unauditable",
    )
    pv.add_argument(
        "--judge-agreed",
        dest="judge_agreed",
        type=int,
        default=0,
        help="how many of the sampled comparisons a human agreed with",
    )
    pv.add_argument(
        "--judge-samples",
        dest="judge_samples",
        type=int,
        default=0,
        help="how many comparisons a human checked. Zero means the judge is "
        "UNMEASURED, which the report says out loud and the gate refuses to "
        "advance on",
    )
    pv.add_argument(
        "--judge-sample",
        dest="judge_sample",
        metavar="LEDGER",
        help="append every comparison the judge is shown, and its answer, to this "
        "JSONL ledger — then `onpar label LEDGER` to grade them blind",
    )
    pv.add_argument(
        "--judge-labels",
        dest="judge_labels",
        metavar="LEDGER",
        help="a ledger `onpar label` has worked through; the human-agreement rate "
        "is measured from it instead of typed with --judge-agreed/--judge-samples",
    )
    pv.add_argument(
        "--replay-sessions",
        dest="replay_sessions",
        action="store_true",
        help="also replay each multi-step agent session end to end against "
        "--candidate-endpoint, answering tool calls from the recording; a miss "
        "stops the session (never a live tool call)",
    )
    _add_collection_flags(pv)
    pv.add_argument(
        "--incumbent-cost",
        dest="incumbent_cost",
        type=_cost_arg,
        help=(
            "what you spend on the incumbent per month, in dollars. Without it "
            "the report says the saving is unknown rather than guessing one — a "
            "fabricated saving is the single most damaging number here."
        ),
    )
    pv.add_argument(
        "--candidate-cost",
        dest="candidate_cost",
        type=_cost_arg,
        help=(
            "what the candidate would cost per month. `onpar fit` and "
            "`onpar host` both estimate this for self-hosting; pass the "
            "figure you believe."
        ),
    )
    pv.add_argument(
        "--traffic-window",
        dest="traffic_window",
        default="",
        metavar="PERIOD",
        help=(
            "how long the traffic was captured over, e.g. '14 days'. Captures "
            "carry no timestamps, so this is not derivable — and without it a "
            "monthly saving would be an extrapolation from an unknown period, "
            "which the receipt refuses to make."
        ),
    )
    pv.add_argument(
        "--fingerprints",
        dest="prove_fingerprints",
        help=(
            "JSON file mapping model name to whatever identifies the weights you "
            "served — a digest, a revision, a build id. Recorded in the receipt so "
            "`onpar guard` can later detect a silent provider-side swap. Without "
            "it that check has nothing to compare against and cannot run."
        ),
    )
    pv.set_defaults(fn=cmd_prove)

    rc = sub.add_parser("receipt", help="render or verify a migration receipt")
    rc.add_argument("--json", action="store_true", help="machine-readable")
    rc.add_argument("receipt", help="path to a receipt JSON file")
    rc.add_argument("--against", help="a second receipt to verify this one against")
    rc.set_defaults(fn=cmd_receipt)

    br = sub.add_parser(
        "brief",
        help="render a receipt as a page you can send to someone who did not run it",
    )
    br.add_argument("receipt", help="path to a receipt JSON file")
    br.add_argument("--out", help="write to this file instead of stdout")
    br.add_argument("--title", default="Migration briefing", help="heading for the page")
    br.set_defaults(fn=cmd_brief)

    d = sub.add_parser(
        "desktop", help="install the app (a native window on macOS, a launcher elsewhere)"
    )
    d.add_argument(
        "--port",
        type=int,
        default=7171,
        help="port the launcher opens `onpar ui` on (default 7171)",
    )
    d.set_defaults(fn=cmd_desktop)

    kn = sub.add_parser("kernel", help="scaffold a vLLM plugin and its proof plan")
    kn.add_argument("name", help="plugin name, e.g. fused-rmsnorm")
    kn.add_argument(
        "--kind",
        default="vllm.general_plugins",
        choices=_plugin_kinds(),
        help="vLLM entry-point group",
    )
    kn.add_argument("--speedup", type=float, default=1.0, help="the speedup you claim")
    kn.add_argument("--bit-identical", action="store_true", help="claims byte-for-byte output")
    kn.add_argument("--drift", help="what you expect to change, if not bit-identical")
    kn.add_argument("--out", help="output directory (default: the plugin name)")
    kn.set_defaults(fn=cmd_kernel)
    return p


#: The loop commands a person reads at a terminal. Styled on a TTY only; every
#: other command, and every `--json`, keeps writing exactly what it always did.
_STYLED = frozenset(
    {
        "fit",
        "where",
        "advise",
        "build",
        "run",
        "models",
        "observe",
        "distill",
        "doctor",
        "learn",
        "migrate",
        "measure",
        "guard",
        "prove",
        "receipt",
        "catalog-sources",
    }
)


def _styled(p: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    """Run the command, through `term.styled_stdout` when it is a loop command
    and stdout is a TTY. Off a TTY this is exactly `args.fn(args)`."""
    cmd = args.cmd
    if cmd not in _STYLED or getattr(args, "json", False) or not term.out.on:
        return args.fn(args)
    sub = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
    purpose = next((a.help or "" for a in sub._choices_actions if a.dest == cmd), "")
    with term.styled_stdout(cmd, purpose):
        return args.fn(args)


def main(argv: list[str] | None = None) -> int:
    from .events import configure

    # Reads ONPAR_LOG and does nothing if it is unset, which is the default.
    # Here rather than in each command, because the interesting runs are the
    # ones that failed somewhere between two commands.
    configure()
    term.prepare_console()

    p = build_parser()
    args = p.parse_args(argv)
    if getattr(args, "cmd", None) is None:
        args = p.parse_args(["start"])
    try:
        return _styled(p, args)
    # RuntimeError included: `desktop.install()` documents and raises it on any
    # unsupported platform, and it was not in this tuple — so `onpar desktop`
    # on Linux printed a traceback, breaking the convention stated two lines
    # down. The modules raise it deliberately as "this environment cannot do
    # what you asked", which is a sentence-and-exit-1, not a crash: the
    # invocation was fine, the answer is no.
    except (KeyError, ValueError, OSError, RuntimeError) as e:
        # Convention: a bad path, an altered receipt or an unparseable date is a
        # nonzero exit with a sentence, never a traceback. `json.JSONDecodeError`
        # is a `ValueError`, so malformed input is covered here too.
        #
        # `KeyError.__str__` is the repr of its argument, so an unknown model
        # printed as `error: 'unknown model: nope'` — quotes and all.
        msg = e.args[0] if isinstance(e, KeyError) and e.args else e
        # Messages can quote an endpoint's body or captured text: no live escapes.
        print(f"error: {term.printable(str(msg))}", file=sys.stderr)
        # The one moment a user needs to know diagnostics exist. There is no
        # env-var section in the docs to find it in, and pointing at it from a
        # failure costs a line and lands exactly when it is useful. Suppressed
        # when they already have it on, so the advice is never "do what you are
        # doing".
        if not os.environ.get(EVENTS_ENV):
            print(
                f"  for a trace of what ran, re-run with {EVENTS_ENV}=debug "
                f"(or {EVENTS_ENV}=/path/to/file.log). Nothing leaves this machine.",
                file=sys.stderr,
            )
        # 2 means the invocation itself was wrong (fix it, do not retry); 1 means
        # the call was well-formed and the world did not cooperate or the answer
        # is no. Argparse says 2 for what it catches; the checks that cannot
        # live there raise `UsageError`. Anything else stays 1. A bare
        # `ValueError` raised for a bad argument is therefore still 1: raise
        # `UsageError`.
        #
        # An unknown id (`KeyError`: model, hardware profile) is deliberately 1,
        # not 2. The call is well-formed and the catalogue lacks that id, which
        # `onpar catalog update` can change; the Homebrew formula's test pins
        # this. Decided 1 Nov 2026, briefly reversed in 1.5.5, restored here.
        return 2 if isinstance(e, (UsageError, fit.UnloadablePrecision)) else 1


if __name__ == "__main__":
    sys.exit(main())
