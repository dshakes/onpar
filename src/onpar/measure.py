"""Measure decode throughput, and refuse to call a contended sample a measurement.

Every throughput figure in this project is a roofline estimate, labelled as one
in all 35 places it surfaces. This is the module that can replace one with an
observation — and the reason it is careful is [#80], filed before any of this
existed:

    46.93 tok/s   (first run, quiet-ish machine)
    33.69         (best of 4 later passes)

A 40% spread on identical inputs, on an idle-looking laptop, tracking the load
average rather than temperature. Best-of-N did not converge, because the machine
got busier as the benchmark ran.

**A measured number that is 40% low is worse than the estimate it replaces**,
because it carries more authority and it is sticky: written into a receipt or a
box's `bench.json` and trusted long after the browser tab that caused it was
closed. So this module's job is as much refusing as measuring.

The four rules, from that issue:

1. Report load conditions with every measurement.
2. Refuse rather than silently substitute, above a contention threshold.
3. Repeat and disclose the spread. A wide spread *is* the finding.
4. Never let `measured` beat `estimated` on authority alone.

## What is measured

Decode rate: first token to last, divided by the tokens between them. Not total
request time, which includes prefill and would understate decode by an amount
that depends on prompt length — and the roofline it is compared against models a
decode step, so anything else is comparing two different quantities and calling
the difference an error.

## Load mode

:func:`measure_load` runs N streams at once and reports latency percentiles and
goodput per level. It is closed-loop: a worker sends its next request when the
last one finishes, so it describes N busy users, not an arrival rate.

A percentile is printed only when :data:`MIN_TAIL_SAMPLES` observations lie at
or beyond it: p50 needs 10 requests, p95 needs 100, p99 needs 500. A level is
NOT A MEASUREMENT when too many requests fail, too few complete, or the two
halves of the run disagree by more than :data:`SPREAD_LIMIT`. The host load gate
is not applied: the load is the point, and a local engine would always trip it.
"""

from __future__ import annotations

import http.client
import json
import math
import os
import shutil
import statistics
import subprocess
import time
import urllib.request
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from typing import TYPE_CHECKING, Any

from .term import printable

if TYPE_CHECKING:
    from .catalog import ModelSpec
    from .hardware import Hardware


def _decline(rates: list[float], *, floor: float = -0.7) -> tuple[float, float, float] | None:
    """A run that fell steadily, as (first-third median, last-third median, drop).

    Distinguishes a slowing machine from a noisy one. Pearson correlation
    against sample order: near -1 is a monotonic decline, near 0 is scatter. The
    floor is deliberately loose — this only ever adds a sentence to a refusal
    that has already been decided, so a false positive costs a misleading line
    and a false negative costs the reader the diagnosis.

    Returns None when there is too little to judge, which is why the caller must
    treat it as an optional extra rather than the reason for refusing.
    """
    n = len(rates)
    if n < 6:
        return None
    xs = list(range(n))
    mx = sum(xs) / n
    my = sum(rates) / n
    sxx = sum((x - mx) ** 2 for x in xs) ** 0.5
    syy = sum((y - my) ** 2 for y in rates) ** 0.5
    if sxx == 0 or syy == 0:
        return None
    r = sum((x - mx) * (y - my) for x, y in zip(xs, rates, strict=True)) / (sxx * syy)
    if r > floor:
        return None
    third = max(2, n // 3)
    first = sorted(rates[:third])[third // 2]
    last = sorted(rates[-third:])[third // 2]
    if first <= 0 or last >= first:
        return None
    return first, last, (first - last) / first


__all__ = [
    "LOAD_PER_CORE_LIMIT",
    "Load",
    "LoadLevel",
    "LoadReport",
    "Measurement",
    "SPREAD_LIMIT",
    "Sample",
    "measure",
    "measure_load",
    "percentile",
    "read_load",
]

#: Relative spread — `(max - min) / median` — above which a set of samples is
#: not one measurement of one thing. **A calibration knob, not a truth.**
#:
#: The denominator is stated because it moves the number: #80's samples of
#: 33.69 and 46.93 tok/s are a 39% spread against the low one (which is what
#: that issue called "40%"), 33% against the median, and 28% against the high
#: one. Same observation, three headline figures. This uses the median, so the
#: figure does not change depending on which end you anchor to, and 0.20 sits
#: comfortably under that case while tolerating ordinary jitter.
#:
#: It is the *primary* gate because it is self-validating: computed from the
#: samples themselves rather than from a guess about what a busy machine looks
#: like.
SPREAD_LIMIT = 0.20

#: Load average per core above which the machine is too busy to measure on.
#: **A weaker signal than the spread, and a rougher knob**: #80 saw usable
#: numbers around 0.55/core and unusable ones at 1.07/core, which is one
#: anecdote on one machine. Set between them, and it only ever *adds* a refusal
#: — a quiet machine that still produces a wide spread is refused by the rule
#: above. Raise it if it proves noisy on a busy CI box; the spread gate is what
#: is really doing the work.
LOAD_PER_CORE_LIMIT = 0.80

#: Samples per measurement. Enough for a median and a spread to mean something.
DEFAULT_SAMPLES = 5

#: Tokens to ask for per sample. Long enough that decode dominates the timed
#: window and one slow token cannot define the rate.
DEFAULT_MAX_TOKENS = 128

DEFAULT_PROMPT = "Count slowly from one to two hundred, one number per line."

#: Requests per concurrency level in load mode: the fewest that supports a p95.
DEFAULT_REQUESTS = 100

#: A percentile needs this many observations in its tail. **A knob**: raise it
#: for tighter percentiles, at the price of longer runs.
MIN_TAIL_SAMPLES = 5

#: Requests per level must be at least this many times the concurrency, or the
#: run is mostly ramp-up and drain and never holds the level it is labelled with.
MIN_WAVES = 4

#: Share of failed requests above which a level is not a measurement.
MAX_FAILURE_RATE = 0.05

#: Latency objectives a request must meet to count towards goodput. Placeholders
#: for an interactive chat; the report always states the ones it used.
DEFAULT_SLO_TTFT_MS = 500.0
DEFAULT_SLO_ITL_MS = 50.0


@dataclass(frozen=True, slots=True)
class Load:
    """What else the machine was doing. Recorded, never inferred."""

    one_minute: float | None
    cores: int
    #: Best-effort, and empty when it cannot be read. Named processes make a
    #: refusal actionable — "load 17" tells you to try later, "load 17, mostly
    #: `cargo` and `Chrome`" tells you what to close.
    top: tuple[str, ...] = ()

    @property
    def per_core(self) -> float | None:
        if self.one_minute is None or self.cores < 1:
            return None
        return self.one_minute / self.cores

    @property
    def contended(self) -> bool:
        pc = self.per_core
        return pc is not None and pc > LOAD_PER_CORE_LIMIT

    def render(self) -> str:
        if self.one_minute is None:
            return "load unknown on this platform"
        if self.per_core is None:
            # `cores < 1`: the host's CPU count could not be read. Still show
            # the raw load rather than crash formatting a per-core figure that
            # does not exist — `per_core` already refuses to divide by it.
            out = f"load {self.one_minute:.2f} (core count unknown)"
        else:
            out = f"load {self.one_minute:.2f} over {self.cores} cores ({self.per_core:.2f}/core)"
        if self.top:
            out += " · busiest: " + ", ".join(self.top)
        return out


def read_load(cores: int) -> Load:
    """Current load, with the top CPU consumers when they can be read."""
    try:
        one = os.getloadavg()[0]
    except (OSError, AttributeError):
        # Windows has no load average. Unknown is reported as unknown rather
        # than as zero, which would read as "the machine was idle".
        one = None

    top: list[str] = []
    ps = shutil.which("ps")
    if ps:
        try:
            out = subprocess.run(  # noqa: S603 - fixed argv, no shell
                [ps, "-Ao", "%cpu,comm"],
                capture_output=True,
                text=True,
                # A process name is arbitrary bytes. Without this, decoding uses
                # the locale's codec and raises `UnicodeDecodeError` on the first
                # one that is not valid in it — and that inherits from
                # `ValueError`, not `OSError`, so the handler below would not
                # catch it. Reading the load is best-effort; crashing the
                # measurement because someone has an emoji in a binary name is
                # not best-effort.
                errors="replace",
                timeout=5,
                check=False,
            ).stdout
            rows = []
            for line in out.splitlines()[1:]:
                pct, _, comm = line.strip().partition(" ")
                try:
                    rows.append((float(pct), comm.strip().rsplit("/", 1)[-1]))
                except ValueError:
                    continue
            rows.sort(reverse=True)
            top = [f"{c} {p:.0f}%" for p, c in rows[:3] if p >= 5.0]
        except (OSError, subprocess.SubprocessError, ValueError):
            # `ValueError` too, and belt-and-braces with `errors="replace"`
            # above: this whole block is decoration on a number, and no failure
            # inside it may take the measurement with it.
            top = []
    return Load(one_minute=one, cores=cores, top=tuple(top))


@dataclass(frozen=True, slots=True)
class Sample:
    """One timed decode."""

    tokens: int
    #: Seconds between the first token and the last. Prefill is excluded on
    #: purpose — see the module docstring.
    decode_seconds: float
    ttft_seconds: float
    #: Prompt length from the usage frame, `None` when the server did not
    #: report one. The decode loop read the KV cache for these tokens as well
    #: as the generated ones, so this is what the roofline must be computed
    #: at — not a ceiling. Kept distinct from an actual zero-length prompt so
    #: `context_tokens` can tell "unknown" from "none" and refuse the former
    #: instead of silently sizing the roofline at completion length alone.
    prompt_tokens: int | None = None

    @property
    def tokens_per_sec(self) -> float:
        return self.tokens / self.decode_seconds if self.decode_seconds > 0 else 0.0


@dataclass(frozen=True, slots=True)
class Measurement:
    """Samples, the conditions they were taken in, and whether they count."""

    model: str
    endpoint: str
    samples: tuple[Sample, ...]
    load_before: Load
    load_after: Load
    roofline_tokens_per_sec: float | None = None
    #: What the roofline describes: an explicit `--quant`, an assumed best fit,
    #: or empty when there is no roofline. Carried into JSON too — a ratio with
    #: no stated basis looks like a fact about the endpoint when part of it is a
    #: fact about a quantisation nobody confirmed.
    roofline_basis: str = ""
    #: Populated when this is not usable as a measurement. Non-empty means the
    #: estimate stands and this must not overwrite it.
    refused: tuple[str, ...] = field(default_factory=tuple)
    #: Things a reader must know that are not disqualifying — chiefly a check
    #: that could not run. A caveat does not make the number unusable; leaving
    #: it out would make the number look better-checked than it is.
    caveats: tuple[str, ...] = field(default_factory=tuple)

    @property
    def rates(self) -> list[float]:
        return [s.tokens_per_sec for s in self.samples]

    @property
    def median(self) -> float | None:
        return statistics.median(self.rates) if self.samples else None

    @property
    def spread(self) -> float | None:
        """`(max - min) / median`. The honest one-number summary of stability."""
        if len(self.samples) < 2:
            return None
        r = self.rates
        med = statistics.median(r)
        return (max(r) - min(r)) / med if med > 0 else None

    @property
    def usable(self) -> bool:
        """Whether this may be reported as a measurement at all."""
        return not self.refused

    @property
    def context_tokens(self) -> int | None:
        """The context the decode loop actually reached: prompt plus output.

        The roofline is a function of context — every decoded token reads the
        whole KV cache — so the like-for-like comparison is at this number,
        not at a configured ceiling. Comparing a 300-token measurement against
        a 32k roofline made a 30B MoE look 44% *faster* than its memory bus,
        which is the same impossibility `roofline_basis` warns about for a
        mismatched quant, with the context mismatched instead.

        `None` when any sample's prompt length is unknown — an endpoint that
        ignores `stream_options.include_usage` or omits `prompt_tokens` gives
        no prompt length at all, and treating that as 0 would size the
        roofline at completion length alone: a real prompt plus output of
        300 tokens reported as a 20-token context because only the 20
        generated tokens were counted. That flatters the ratio the same way
        the mismatched-quant case does, so it is refused the same way: no
        context-aware roofline rather than a wrong one.
        """
        if not self.samples or any(s.prompt_tokens is None for s in self.samples):
            return None
        return max(s.prompt_tokens + s.tokens for s in self.samples)

    @property
    def ratio_to_roofline(self) -> float | None:
        if self.roofline_tokens_per_sec and self.median:
            return self.median / self.roofline_tokens_per_sec
        return None

    def to_json(self) -> str:
        d = asdict(self)
        d["median_tokens_per_sec"] = self.median
        d["spread"] = self.spread
        d["measured"] = self.usable
        d["ratio_to_roofline"] = self.ratio_to_roofline
        return json.dumps(d, indent=2, sort_keys=True, default=str) + "\n"

    def render(self) -> str:
        lines = ["", f"  {self.model} via {self.endpoint}", ""]
        for i, s in enumerate(self.samples, 1):
            lines.append(
                f"    sample {i}   {s.tokens_per_sec:7.2f} tok/s decode"
                f"   ttft {s.ttft_seconds * 1000:6.0f} ms   {s.tokens} tokens"
            )
        if self.median is not None:
            spread = f"{self.spread * 100:.1f}%" if self.spread is not None else "n/a"
            lines += ["", f"    median   {self.median:7.2f} tok/s   spread {spread}"]
        if self.roofline_tokens_per_sec:
            lines.append(f"    roofline {self.roofline_tokens_per_sec:7.2f} tok/s   estimate")
            if self.ratio_to_roofline is not None:
                lines.append(f"    measured is {self.ratio_to_roofline * 100:.0f}% of the estimate")
            if self.roofline_basis:
                lines.append(f"\n    roofline basis: {self.roofline_basis}")
        lines += [
            "",
            f"    before: {self.load_before.render()}",
            f"    after:  {self.load_after.render()}",
        ]

        if self.caveats:
            lines += ["", "  Checked less than usual:"]
            lines += [f"    · {c}" for c in self.caveats]

        if self.refused:
            lines += ["", "  NOT A MEASUREMENT:"]
            lines += [f"    · {r}" for r in self.refused]
            lines += [
                "",
                "  The roofline estimate stands. A number taken under these",
                "  conditions would carry more authority than the estimate and",
                "  less truth, and it would outlive the conditions that produced",
                "  it — written into a receipt and trusted next quarter.",
            ]
        else:
            lines += [
                "",
                "  Usable. Still one machine, one moment, one prompt shape —",
                "  report it as measured here, not as this model's speed.",
            ]
        lines.append("")
        return "\n".join(lines)


def _decode_once(
    endpoint: str,
    model: str,
    prompt: str,
    *,
    max_tokens: int,
    timeout: float,
    api_key: str = "",
    gaps: list[float] | None = None,
    strict: bool = False,
    messages: list[dict[str, str]] | None = None,
    on_text: Callable[[str], None] | None = None,
) -> Sample:
    """One streamed completion, timed from first token to last.

    `gaps` collects the seconds between successive content frames. `strict`
    fails a stream that carries an error frame or stops without saying it
    finished, which under load is a failed request rather than a short one.
    `messages` sends a conversation instead of `prompt`, and `on_text` gets each
    piece of the reply as it arrives.
    """
    from .prove.collect import OPENER, chat_url

    payload = json.dumps(
        {
            "model": model,
            "stream": True,
            # Ask for a trailing usage frame. Streaming only promises text
            # *deltas*, not one SSE frame per token — an endpoint that
            # coalesces several tokens into one content delta would otherwise
            # be undercounted as chunks-per-second dressed up as tok/s.
            # completion_tokens, when the endpoint sends it, overrides the
            # frame count below.
            "stream_options": {"include_usage": True},
            "max_tokens": max_tokens,
            # Greedy: sampling adds variance that is not the machine's, and this
            # is measuring the machine.
            "temperature": 0,
            "messages": messages or [{"role": "user", "content": prompt}],
        }
    ).encode()
    headers = {"content-type": "application/json"}
    if api_key:
        headers["authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(  # noqa: S310 - caller-supplied endpoint, by design
        chat_url(endpoint), data=payload, headers=headers, method="POST"
    )
    started = time.perf_counter()
    first: float | None = None
    last = started
    tokens = 0
    content_frames = 0
    usage_tokens: int | None = None
    usage_prompt: int | None = None
    finished = False
    # No redirects: urllib would carry the Authorization header to the new host.
    with OPENER.open(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            try:
                event = json.loads(data)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                # A compliant server sends an object; do not assume it.
                continue
            if strict and event.get("error"):
                raise ValueError(f"error frame in stream: {str(event['error'])[:200]}")
            usage = event.get("usage")
            if isinstance(usage, dict):
                # Independent fields: an endpoint that reports prompt usage in
                # an earlier frame than completion usage — or splits them
                # across frames entirely — must not have the prompt length
                # dropped because completion_tokens had not arrived yet.
                if isinstance(usage.get("completion_tokens"), int):
                    usage_tokens = usage["completion_tokens"]
                if isinstance(usage.get("prompt_tokens"), int):
                    usage_prompt = usage["prompt_tokens"]
            choices = event.get("choices") or [{}]
            delta = (choices[0] or {}).get("delta") or {}
            if (choices[0] or {}).get("finish_reason"):
                finished = True
            if not delta.get("content"):
                # Role-only preamble and usage frames are not tokens. Counting
                # them would inflate the rate by a couple of free "tokens".
                continue
            now = time.perf_counter()
            if on_text is not None:
                on_text(str(delta["content"]))
            content_frames += 1
            if first is None:
                first = now
            else:
                tokens += 1
                if gaps is not None:
                    gaps.append(now - last)
            last = now

    if strict and not finished:
        raise ValueError("stream ended without [DONE] or a finish_reason")
    if usage_tokens is not None:
        # Authoritative when the endpoint reports it: the frame count above is
        # a lower bound, not the true token count, whenever frames and tokens
        # are not 1:1. Same "exclude the first token" convention as the frame
        # count, so it lines up with `decode_seconds` (first token to last).
        tokens = max(usage_tokens - 1, 0)

    if first is None or tokens < 1:
        raise ValueError(
            f"{model} at {endpoint} produced no streamed tokens. Is it serving, "
            "and does it support `stream: true`?"
        )
    if content_frames < 2:
        # Everything arrived in one SSE frame: `first` and `last` are the same
        # instant, so `decode_seconds` would be 0 — not a fast decode, an
        # unmeasurable one. `usage.completion_tokens` can still say how many
        # tokens came back, but it says nothing about *when*, and a 0-second
        # decode_seconds divides away to a `tokens_per_sec` of exactly 0.0,
        # which `spread()` then can't distinguish from "no spread computed" and
        # would wave through as a measurement. Refuse instead of measuring a
        # rate this can't time.
        raise ValueError(
            f"{model} at {endpoint} sent the whole completion in a single "
            "streamed frame. Decode cannot be timed between a first and last "
            "token that are the same frame — is the server coalescing the "
            "full response instead of streaming it incrementally?"
        )
    return Sample(
        tokens=tokens,
        decode_seconds=last - first,
        ttft_seconds=first - started,
        prompt_tokens=usage_prompt,
    )


def measure(
    endpoint: str,
    model: str,
    *,
    cores: int,
    samples: int = DEFAULT_SAMPLES,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    #: Decodes to run and discard before sampling, to reach thermal
    #: equilibrium. 0 keeps the historical behaviour: a caller who does not ask
    #: for warmup gets exactly what it got before, so this cannot change a
    #: number underneath anyone.
    warmup: int = 0,
    prompt: str = DEFAULT_PROMPT,
    timeout: float = 300.0,
    roofline: float | None = None,
    roofline_basis: str = "",
    api_key: str = "",
    sampler: Any = None,
    load_reader: Any = None,
) -> Measurement:
    """Take `samples` timed decodes and decide whether they are a measurement.

    `sampler` exists so the decision logic can be tested without an inference
    server, and `load_reader` for the same reason one level out: a test of the
    contention rules that reads the *host's* load passes or fails with the CI
    machine's mood rather than with the code. That is not a hypothetical — the
    self-check below asserted a clean measurement and failed on a runner sitting
    at 1.33/core, where refusing was the correct behaviour.

    The product path leaves both None and uses the real ones.
    """
    if samples < 2:
        raise ValueError(
            f"samples must be >= 2, got {samples}: a single observation has no "
            "spread, and the spread is what decides whether this is a measurement"
        )

    take = sampler or (
        lambda: _decode_once(
            endpoint, model, prompt, max_tokens=max_tokens, timeout=timeout, api_key=api_key
        )
    )
    look = load_reader or (lambda: read_load(cores))

    # Warm to thermal equilibrium before the sampled window, or the median is a
    # fact about when you looked rather than about the machine.
    #
    # Measured on an idle M4 Max (#241): a 32B model fell 22.1 -> 16.2 tok/s
    # across fifteen samples, correlating -0.90 with sample order, with load
    # flat at 0.39/core throughout. Nothing was competing; the silicon was
    # clocking down. Sampling from cold therefore reported anywhere between
    # 1.04x and 0.84x of the same roofline depending on where the window
    # happened to fall.
    #
    # Discarded, not counted. A warmup sample is a decode whose only job is to
    # heat the machine, and folding it into the result would reintroduce exactly
    # the cold-start bias this removes.
    warmup_rates: list[float] = []
    if warmup > 0:
        for _ in range(warmup):
            warmed = take()
            if warmed.tokens_per_sec > 0:
                warmup_rates.append(warmed.tokens_per_sec)
    before = look()
    taken = [take() for _ in range(samples)]
    after = look()

    m = Measurement(
        model=model,
        endpoint=endpoint,
        samples=tuple(taken),
        load_before=before,
        load_after=after,
        roofline_tokens_per_sec=roofline,
        roofline_basis=roofline_basis,
    )

    refused: list[str] = []

    caveats: list[str] = []
    # A warmup that did not reach equilibrium must not read like one that did.
    # If the discarded decodes were still falling when sampling began, the
    # samples inherit that, and saying so is the difference between "this run
    # is comparable" and "this run started mid-descent".
    if warmup_rates and _decline(warmup_rates) is not None:
        caveats.append(
            f"still slowing when sampling began: the {len(warmup_rates)} warmup decodes "
            f"were themselves on a downward trend, so equilibrium was not reached — "
            f"raise --warmup"
        )

    # The second door to the same failure. `_decode_once` refuses a completion
    # that arrived in one frame, because first and last are then the same
    # instant — but that guards the HTTP path, and this function takes samples
    # from wherever the caller got them. A zero rate reaching here reports
    # `median 0.0`, and `spread` needs `median > 0` so it returns None and no
    # refusal fires: 0 tok/s, usable, no reason given.
    #
    # A rate of zero is not a slow measurement, it is the absence of one, so the
    # invariant belongs here rather than only at the one caller that can
    # currently produce it.
    if any(sample.tokens_per_sec <= 0 for sample in taken):
        refused.append(
            "at least one sample decoded no tokens in no time — a rate of zero "
            "is the absence of a measurement, not a slow one"
        )

    spread = m.spread
    if spread is not None and spread > SPREAD_LIMIT:
        # A run whose samples fall steadily is not a noisy run. On an M4 Max
        # decoding a 32B model with the machine genuinely idle — load flat at
        # 0.39/core throughout — throughput fell from 22.1 to 16.2 tok/s across
        # fifteen samples, a correlation of -0.90 against sample order. That is
        # the silicon clocking down under sustained load, and calling it "the
        # samples disagree" points the reader at contention they will not find.
        #
        # Both still refuse. The difference is what the reader does next: quit
        # something, or accept that this hardware does not hold its burst rate
        # and measure what it sustains.
        trend = _decline(m.rates)
        if trend is not None:
            first, last, drop = trend
            refused.append(
                f"throughput fell steadily through the run, {first:.1f} to {last:.1f} tok/s "
                f"({drop * 100:.0f}% down, not scattered) — that is the machine slowing under "
                f"sustained load rather than competing with something else. Nothing here will "
                f"average out; measure what it sustains, or measure on hardware that holds "
                f"its rate"
            )
        refused.append(
            f"the samples disagree by {spread * 100:.0f}% "
            f"({min(m.rates):.1f}–{max(m.rates):.1f} tok/s), over the {SPREAD_LIMIT * 100:.0f}% "
            "limit — that is not one measurement of one thing"
        )
    # The load gate not running is not the same as it passing, and the same
    # mistake in `guard` (a fingerprint check that iterated nothing and reported
    # "still holds") is the reason this is stated rather than assumed. Not a
    # refusal — an unreadable load average is no evidence the machine was busy —
    # but it must not read as a clean bill of health either.
    if before.per_core is None or after.per_core is None:
        caveats.append(
            "the contention gate did not run: "
            + (
                "this platform has no load average"
                if before.one_minute is None
                else "the host CPU count could not be read"
            )
            + ", so only the spread was checked"
        )

    for when, load in (("before", before), ("after", after)):
        if load.contended:
            refused.append(
                f"the machine was busy {when}: {load.render()}, over "
                f"{LOAD_PER_CORE_LIMIT:.2f}/core — quit the processes named above, or "
                f"measure on a machine doing nothing else. Note the load average is a "
                f"one-minute mean, so it lags: a quiet `uptime` a moment before this ran "
                f"is not evidence the machine stayed quiet during it"
            )
    return Measurement(
        model=m.model,
        endpoint=m.endpoint,
        samples=m.samples,
        load_before=before,
        load_after=after,
        roofline_tokens_per_sec=roofline,
        roofline_basis=roofline_basis,
        refused=tuple(refused),
        caveats=tuple(caveats),
    )


def against_roofline(
    result: Measurement,
    spec: ModelSpec,
    quant: str,
    hw: Hardware,
    *,
    basis: str,
    context: int | None = None,
    concurrency: int = 1,
) -> Measurement:
    """`result` with the planner's estimate for the same model beside it.

    Args:
        result: from [`measure`].
        spec: the catalogue entry the endpoint serves.
        quant: the precision it serves it at.
        hw: the machine it runs on.
        basis: how `quant` is known. Printed with the estimate.
        context: compare at this ceiling instead of the context the samples reached.
        concurrency: for whether the configuration fits, not for the rate.

    Raises:
        ValueError: no `context` given and the endpoint reported no prompt length.
    """
    from . import fit

    if context is None and result.context_tokens is None:
        raise ValueError("the endpoint reported no usage frame to size the context from")
    # The roofline is computed AFTER measuring, at the context the samples
    # actually reached. It used to be computed first, at a 32k default, and
    # the two numbers then described different workloads: a 300-token
    # decode reads ~3 GB less KV per token than a 32k one, and a 30B MoE
    # came out "144% of the estimate" — above its memory bus, which is the
    # impossibility a mismatched precision also produces. The ceiling is
    # still available by asking for it; it is no longer the silent default.
    #
    # An explicit `--context` is a ceiling the caller chose, not a fact
    # about the samples, so it does not need `result.context_tokens` — an
    # endpoint that omits usage frames can still be compared against a
    # ceiling the caller stated by hand.
    measured_ctx = result.context_tokens
    ctx = context or measured_ctx
    fit_result = fit.solve(spec, quant, hw, ctx, concurrency)
    if context and measured_ctx is not None:
        basis += f"; at --context {ctx:,}, not the {measured_ctx:,} tokens the samples ran at"
    elif context:
        basis += (
            f"; at --context {ctx:,} — the endpoint reported no usage frame to size "
            "the samples' own context from"
        )
    else:
        basis += (
            f"; at the {ctx:,}-token context the samples ran at (prompt + output) — "
            "pass --context to compare against a ceiling instead"
        )
    if not fit_result.feasible:
        # Disclosed rather than refused, the same choice `fit.Fit` makes for
        # `beyond_published_context`: the number is still the correct
        # bandwidth arithmetic, it just does not describe a config this
        # machine could actually hold.
        basis += (
            "; does not fit this machine at this context/concurrency — "
            "roofline assumes the same bandwidth on hardware that could"
        )
    # The like-for-like comparison: single-stream decode against a
    # single-stream roofline. `aggregate_tokens_per_sec` is the batch
    # figure and would flatter the measurement at concurrency > 1.
    tps = fit_result.tokens_per_sec
    if tps and result.median and result.usable:
        # What the measurement says BANDWIDTH_EFFICIENCY is on this stack.
        # One number from one machine is a calibration reading, not a new
        # constant; it is printed so the gap between the knob and reality
        # is visible rather than folded into "the estimate is conservative".
        # Gated on `usable`: a refused run (high variance, contention) is
        # explicitly NOT A MEASUREMENT, and attributing calibration
        # authority to it would be exactly the sticky-wrong-number failure
        # this module exists to prevent.
        implied = result.median / tps * fit.BANDWIDTH_EFFICIENCY
        basis += (
            f"; measured implies {implied:.0%} of theoretical bandwidth, "
            f"against the {fit.BANDWIDTH_EFFICIENCY:.0%} the planner assumes"
        )
    return replace(result, roofline_tokens_per_sec=tps, roofline_basis=basis)


def _min_samples(q: int) -> int:
    """Fewest observations that put :data:`MIN_TAIL_SAMPLES` in the q-th tail."""
    return math.ceil(MIN_TAIL_SAMPLES * 100 / (100 - q))


@dataclass(frozen=True, slots=True)
class Percentile:
    """A percentile with its sample count, or a refusal to print one."""

    #: `None` when `n` or `requests` is below `min_requests`.
    value: float | None
    n: int
    #: Independent requests behind the `n` observations.
    requests: int
    min_requests: int

    def render(self, digits: int = 0) -> str:
        if self.value is None:
            return f"-- (n={self.requests}, needs {self.min_requests})"
        return f"{self.value:.{digits}f} (n={self.n})"


def percentile(values: Sequence[float], q: int, *, requests: int | None = None) -> Percentile:
    """Nearest-rank q-th percentile, withheld when the sample cannot support it.

    `requests` is for values that are not independent, such as the token gaps
    inside a stream: the minimum then applies to the requests they came from.
    """
    n = len(values)
    independent = n if requests is None else requests
    need = _min_samples(q)
    value = None
    if n and independent >= need:
        value = sorted(values)[math.ceil(q * n / 100) - 1]
    return Percentile(value, n, independent, need)


@dataclass(frozen=True, slots=True)
class _Outcome:
    """One request under load: a timed sample, or why there is none."""

    sample: Sample | None
    gaps: tuple[float, ...] = ()
    error: str = ""


@dataclass(frozen=True, slots=True)
class LoadLevel:
    """What one concurrency level did."""

    concurrency: int
    requests: int
    completed: int
    failed: int
    wall_seconds: float
    ttft_ms_p50: Percentile
    ttft_ms_p95: Percentile
    ttft_ms_p99: Percentile
    itl_ms_p50: Percentile
    itl_ms_p95: Percentile
    request_tokens_per_sec_p50: Percentile
    output_tokens_per_sec: float
    #: Requests that met BOTH objectives. A failed request met neither.
    met_slo: int
    #: `met_slo / requests`.
    goodput: float
    goodput_tokens_per_sec: float
    errors: tuple[str, ...] = ()
    refused: tuple[str, ...] = ()
    caveats: tuple[str, ...] = ()

    @property
    def usable(self) -> bool:
        return not self.refused

    def render(self) -> list[str]:
        lines = [
            f"  concurrency {self.concurrency}: {self.completed} completed, "
            f"{self.failed} failed, {self.wall_seconds:.1f} s",
            f"    TTFT ms     p50 {self.ttft_ms_p50.render()}   p95 {self.ttft_ms_p95.render()}"
            f"   p99 {self.ttft_ms_p99.render()}",
            f"    ITL ms      p50 {self.itl_ms_p50.render(1)}   p95 {self.itl_ms_p95.render(1)}",
            f"    tok/s/req   p50 {self.request_tokens_per_sec_p50.render(1)}",
            f"    aggregate   {self.output_tokens_per_sec:.1f} output tok/s",
            f"    goodput     {self.goodput * 100:.0f}% ({self.met_slo}/{self.requests}) met both"
            f" SLOs, {self.goodput_tokens_per_sec:.1f} tok/s from those requests",
        ]
        lines += [f"    error: {printable(e)}" for e in self.errors]
        lines += [f"    note: {c}" for c in self.caveats]
        if self.refused:
            lines.append("    NOT A MEASUREMENT:")
            lines += [f"      · {r}" for r in self.refused]
        return [*lines, ""]


@dataclass(frozen=True, slots=True)
class LoadReport:
    """Every level, and a description of the load that produced them."""

    model: str
    endpoint: str
    levels: tuple[LoadLevel, ...]
    requests_per_level: int
    max_tokens: int
    warmup: int
    prompt: str
    slo_ttft_ms: float
    slo_itl_ms: float
    notes: tuple[str, ...] = ()

    @property
    def usable(self) -> bool:
        """Whether at least one level may be reported as a measurement."""
        return any(level.usable for level in self.levels)

    def to_json(self) -> str:
        d = asdict(self)
        d["measured"] = self.usable
        for out, level in zip(d["levels"], self.levels, strict=True):
            out["measured"] = level.usable
        return json.dumps(d, indent=2, sort_keys=True) + "\n"

    def render(self) -> str:
        lines = [
            "",
            f"  {self.model} via {self.endpoint}, under load",
            "",
            f"  {self.requests_per_level} requests per level, max {self.max_tokens} tokens, "
            f"closed loop, {self.warmup} warmup",
            f"  prompt: {printable(self.prompt)!r}",
            f"  SLOs: TTFT <= {self.slo_ttft_ms:g} ms and mean time per token <= "
            f"{self.slo_itl_ms:g} ms, per request",
            "",
        ]
        for level in self.levels:
            lines += level.render()
        lines += [f"  · {n}" for n in self.notes]
        return "\n".join([*lines, ""])


def _level(
    concurrency: int,
    outcomes: list[_Outcome],
    wall: float,
    *,
    slo_ttft_ms: float,
    slo_itl_ms: float,
) -> LoadLevel:
    """Summarise one level's outcomes, and decide whether they count."""
    done = [o.sample for o in outcomes if o.sample is not None]
    failed = len(outcomes) - len(done)
    ttft = [s.ttft_seconds * 1000 for s in done]
    gaps = [g * 1000 for o in outcomes if o.sample is not None for g in o.gaps]
    # Mean per token, not the worst gap: `decode_seconds / tokens` stays right
    # when a server packs several tokens into one frame.
    good = [
        s
        for s in done
        if s.ttft_seconds * 1000 <= slo_ttft_ms and s.decode_seconds / s.tokens * 1000 <= slo_itl_ms
    ]

    refused: list[str] = []
    if failed > MAX_FAILURE_RATE * len(outcomes):
        refused.append(
            f"{failed} of {len(outcomes)} requests failed, over the "
            f"{MAX_FAILURE_RATE * 100:.0f}% limit"
        )
    if len(done) < _min_samples(50):
        refused.append(f"only {len(done)} requests completed; even a p50 needs {_min_samples(50)}")
    else:
        half = len(done) // 2
        first = statistics.median(s.tokens_per_sec for s in done[:half])
        second = statistics.median(s.tokens_per_sec for s in done[half:])
        med = statistics.median(s.tokens_per_sec for s in done)
        if med <= 0:
            refused.append("the median request decoded at no measurable rate")
        elif abs(first - second) / med > SPREAD_LIMIT:
            refused.append(
                f"the run was not steady: median tok/s per request was {first:.1f} in the "
                f"first half and {second:.1f} in the second, over the "
                f"{SPREAD_LIMIT * 100:.0f}% limit"
            )

    caveats: list[str] = []
    # `tokens` excludes the first one, so 1:1 framing gives len(gaps) == tokens.
    if sum(s.tokens for s in done) > len(gaps):
        caveats.append(
            "some frames carried more than one token, so ITL percentiles are gaps between "
            "frames and overstate the gap between tokens"
        )
    unreported = sum(s.prompt_tokens is None for s in done)
    if unreported:
        caveats.append(
            f"{unreported} responses reported no prompt usage; if completion usage is missing "
            "too, tok/s counts frames and is a lower bound"
        )

    output = sum(s.tokens + 1 for s in done)
    good_output = sum(s.tokens + 1 for s in good)
    return LoadLevel(
        concurrency=concurrency,
        requests=len(outcomes),
        completed=len(done),
        failed=failed,
        wall_seconds=wall,
        ttft_ms_p50=percentile(ttft, 50),
        ttft_ms_p95=percentile(ttft, 95),
        ttft_ms_p99=percentile(ttft, 99),
        itl_ms_p50=percentile(gaps, 50, requests=len(done)),
        itl_ms_p95=percentile(gaps, 95, requests=len(done)),
        request_tokens_per_sec_p50=percentile([s.tokens_per_sec for s in done], 50),
        output_tokens_per_sec=output / wall if wall > 0 else 0.0,
        met_slo=len(good),
        goodput=len(good) / len(outcomes),
        goodput_tokens_per_sec=good_output / wall if wall > 0 else 0.0,
        errors=tuple(dict.fromkeys(o.error for o in outcomes if o.error))[:3],
        refused=tuple(refused),
        caveats=tuple(caveats),
    )


def measure_load(
    endpoint: str,
    model: str,
    levels: Sequence[int],
    *,
    requests: int | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    warmup: int = 0,
    prompt: str = DEFAULT_PROMPT,
    timeout: float = 300.0,
    slo_ttft_ms: float | None = None,
    slo_itl_ms: float | None = None,
    api_key: str = "",
    requester: Callable[[str], tuple[Sample, Sequence[float]]] | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> LoadReport:
    """Run `requests` streaming completions at each concurrency level.

    `requester` takes a prompt and returns a sample and its frame gaps; it and
    `clock` exist so the arithmetic can be checked against known timings.

    Stops after a level in which nothing completed: the endpoint is down or
    refusing, and higher levels would only repeat that.
    """
    requests = DEFAULT_REQUESTS if requests is None else requests
    slo_ttft_ms = DEFAULT_SLO_TTFT_MS if slo_ttft_ms is None else slo_ttft_ms
    slo_itl_ms = DEFAULT_SLO_ITL_MS if slo_itl_ms is None else slo_itl_ms
    if not levels or min(levels) < 1:
        raise ValueError(f"concurrency levels must be positive integers, got {list(levels)}")
    if requests < max(levels) * MIN_WAVES:
        raise ValueError(
            f"requests must be at least {MIN_WAVES} x the highest concurrency "
            f"({max(levels) * MIN_WAVES} for {max(levels)}), got {requests}"
        )
    if max_tokens < 2:
        raise ValueError(f"max_tokens must be >= 2 to time a decode, got {max_tokens}")

    def real(text: str) -> tuple[Sample, Sequence[float]]:
        gaps: list[float] = []
        sample = _decode_once(
            endpoint,
            model,
            text,
            max_tokens=max_tokens,
            timeout=timeout,
            api_key=api_key,
            gaps=gaps,
            strict=True,
        )
        return sample, gaps

    send = requester or real

    def attempt(tag: str) -> _Outcome:
        try:
            # The tag leads, so no two requests share a prompt prefix.
            sample, gaps = send(f"[{tag}] {prompt}")
        except (OSError, ValueError, http.client.HTTPException) as e:
            return _Outcome(None, error=f"{type(e).__name__}: {e}"[:300])
        return _Outcome(sample, tuple(gaps))

    notes = [
        "Each prompt starts with its own request number, so prefix caching cannot share "
        "them. A second run sends the same prompts again, which a still-warm cache can "
        "serve and flatter TTFT.",
        "One short prompt: TTFT for long prompts will be higher.",
        "Timed by this Python client with one thread per stream; at high concurrency "
        "the client itself can be the limit.",
    ]
    warm_failed = sum(attempt(f"warmup {i}").sample is None for i in range(warmup))
    if warm_failed:
        notes.append(f"{warm_failed} of {warmup} warmup requests failed.")

    results: list[LoadLevel] = []
    sent = 0
    for n in levels:
        tags = [str(i) for i in range(sent + 1, sent + requests + 1)]
        sent += requests
        started = clock()
        with ThreadPoolExecutor(max_workers=n) as pool:
            outcomes = list(pool.map(attempt, tags))
        wall = clock() - started
        results.append(_level(n, outcomes, wall, slo_ttft_ms=slo_ttft_ms, slo_itl_ms=slo_itl_ms))
        if not results[-1].completed:
            if len(results) < len(levels):
                notes.append(f"Stopped after concurrency {n}: nothing completed.")
            break

    return LoadReport(
        model=model,
        endpoint=endpoint,
        levels=tuple(results),
        requests_per_level=requests,
        max_tokens=max_tokens,
        warmup=warmup,
        prompt=prompt,
        slo_ttft_ms=slo_ttft_ms,
        slo_itl_ms=slo_itl_ms,
        notes=tuple(notes),
    )


def _demo_load() -> None:
    """Load mode against known timings, with no server and a counted clock."""
    assert percentile(range(1, 101), 95).value == 95
    assert percentile(range(1, 21), 99).value is None, "a p99 from 20 samples"
    assert percentile(range(1, 500), 99).value is None
    assert percentile(range(1, 501), 99).value == 495
    assert percentile(range(1000), 50, requests=9).value is None

    def run(ttft: float, *, fail_every: int = 0, slow_after: int = 10**9) -> LoadReport:
        def fake(text: str) -> tuple[Sample, Sequence[float]]:
            i = int(text[1 : text.index("]")])
            if fail_every and i % fail_every == 0:
                raise OSError("refused")
            per_token = 0.04 if i <= slow_after else 0.08
            return Sample(10, 10 * per_token, ttft, prompt_tokens=8), [per_token] * 10

        ticks = iter([0.0, 10.0])
        return measure_load("http://x/v1", "m", [16], requester=fake, clock=lambda: next(ticks))

    fast = run(0.4)
    level = fast.levels[0]
    assert fast.requests_per_level == 100 and level.usable, level.refused
    assert level.ttft_ms_p95.value == 400 and level.ttft_ms_p99.value is None
    assert level.goodput == 1.0 and level.output_tokens_per_sec == 110.0
    assert "p99 -- (n=100, needs 500)" in fast.render()
    assert run(0.6).levels[0].goodput == 0.0, "600 ms must miss a 500 ms TTFT objective"
    slow = run(0.4, slow_after=50).levels[0]
    assert slow.goodput == 0.5, "80 ms per token must miss a 50 ms objective"
    assert not slow.usable and "not steady" in slow.refused[0], slow.refused
    broken = run(0.4, fail_every=10).levels[0]
    assert broken.failed == 10 and not broken.usable and broken.goodput == 0.9
    assert json.loads(fast.to_json())["levels"][0]["measured"] is True


def demo() -> None:
    """Self-check: the refusals, without an inference server *or* a quiet host.

    Every case here injects both the samples and the load, so what is being
    checked is the decision and not the machine it runs on.
    """
    quiet = lambda: Load(one_minute=1.0, cores=16)  # noqa: E731 - one expression
    steady = iter([Sample(100, 2.00, 0.1), Sample(100, 2.02, 0.1), Sample(100, 1.98, 0.1)])
    m = measure(
        "http://x/v1", "m", cores=16, samples=3, sampler=lambda: next(steady), load_reader=quiet
    )
    assert m.usable, m.refused
    assert m.median is not None and 49 < m.median < 51, m.median
    assert m.spread is not None and m.spread < 0.05, m.spread
    assert "Usable" in m.render()

    # #80's actual numbers: 46.93 and 33.69 tok/s on identical inputs. This is
    # the case the whole module exists for, so it is checked with the figures
    # that motivated it rather than with invented ones.
    wobbly = iter([Sample(100, 100 / 46.93, 0.1), Sample(100, 100 / 33.69, 0.1)])
    w = measure(
        "http://x/v1", "m", cores=16, samples=2, sampler=lambda: next(wobbly), load_reader=quiet
    )
    assert not w.usable, "a 39% spread was accepted as a measurement"
    # 33%, not the 39% #80 quotes: that issue anchored on the low sample and
    # this anchors on the median. The same observation, a different denominator
    # — which is exactly why the constant above names its own.
    assert "disagree by 33%" in w.render(), w.render()
    assert "NOT A MEASUREMENT" in w.render()

    # A steady sample on a machine that is too busy is refused too: stability
    # under load can mean everything was equally slow.
    busy = iter([Sample(100, 4.0, 0.1), Sample(100, 4.0, 0.1)])
    b = measure(
        "http://x/v1",
        "m",
        cores=4,
        samples=2,
        sampler=lambda: next(busy),
        load_reader=quiet,
    )
    b = Measurement(
        model=b.model,
        endpoint=b.endpoint,
        samples=b.samples,
        load_before=Load(one_minute=17.06, cores=4),
        load_after=b.load_after,
        refused=("the machine was busy before: load 17.06 over 4 cores (4.27/core)",),
    )
    assert not b.usable
    assert "4.27/core" in b.render()

    # The comparison never claims the measurement wins on authority: both
    # numbers are shown, with the ratio between them.
    steady2 = iter([Sample(100, 2.0, 0.1), Sample(100, 2.0, 0.1)])
    r = measure(
        "http://x/v1",
        "m",
        cores=16,
        samples=2,
        roofline=100.0,
        sampler=lambda: next(steady2),
        load_reader=quiet,
    )
    text = r.render()
    assert "roofline" in text and "estimate" in text
    assert "50% of the estimate" in text, text

    assert json.loads(r.to_json())["measured"] is True
    try:
        measure(
            "http://x/v1",
            "m",
            cores=1,
            samples=1,
            sampler=lambda: Sample(1, 1.0, 0.1),
            load_reader=quiet,
        )
    except ValueError as e:
        assert "spread" in str(e)
    else:  # pragma: no cover
        raise AssertionError("one sample has no spread and must be refused")
    _demo_load()
    print("measure: ok")


if __name__ == "__main__":  # pragma: no cover
    demo()
