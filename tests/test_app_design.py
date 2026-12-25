"""The app's page holds together: icons, labels, themes, contrast and figures.

There is no browser in this suite, so these read the shipped files. Each one is a
way the page breaks without an error: an icon that names no symbol draws nothing,
a colour with one theme's value is invisible in the other, an unlabelled field is
silent to a screen reader.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest

from onpar import app, ui
from onpar.hardware import Hardware

GB = 1024**3
M4 = Hardware("apple", "M4 Max", 128 * GB, 96 * GB, 546.0, 16)
PAGE = ui.ASSET.read_text()
CSS = ui.ASSET.with_suffix(".css").read_text()
JS = ui.ASSET.with_suffix(".js").read_text()
VOID = {"meta", "link", "input", "rect", "circle", "path", "use", "br"}


class _Page(HTMLParser):
    """Every element with its attributes, its ancestors and the text inside it."""

    def __init__(self) -> None:
        super().__init__()
        self.open: list[SimpleNamespace] = []
        self.all: list[SimpleNamespace] = []

    def handle_starttag(self, tag, attrs):
        el = SimpleNamespace(tag=tag, attrs=dict(attrs), up=list(self.open), text="")
        self.all.append(el)
        if tag not in VOID:
            self.open.append(el)

    def handle_startendtag(self, tag, attrs):
        self.all.append(SimpleNamespace(tag=tag, attrs=dict(attrs), up=list(self.open), text=""))

    def handle_endtag(self, tag):
        while self.open and self.open.pop().tag != tag:
            pass

    def handle_data(self, data):
        for el in self.open:
            el.text += data


@pytest.fixture(scope="module")
def page() -> list[SimpleNamespace]:
    parser = _Page()
    parser.feed(PAGE)
    return parser.all


# --- icons -------------------------------------------------------------------------


def test_every_icon_used_is_defined_once_and_every_defined_icon_is_used(page):
    symbols = [e.attrs["id"] for e in page if e.tag == "symbol"]
    assert len(symbols) == len(set(symbols))
    static = {e.attrs["href"] for e in page if e.tag == "use"}
    assert all(h.startswith("#") for h in static), "an icon must come from this page"
    # In the script a name is an argument of `icon`, or the first of [icon, word, ...].
    named = set(re.findall(r"\bicon\('([a-z]+)'", JS)) | set(
        re.findall(r"\['([a-z]+)', '[A-Z]", JS)
    )
    # Pairs of the same shape that are not icons: memory segments and stepper states.
    named -= {"weights", "context", "overhead", "waiting", "running", "done", "failed"}
    used = {h[1:] for h in static} | {f"i-{n}" for n in named}
    assert used == set(symbols), used ^ set(symbols)


# --- structure and names -----------------------------------------------------------


def test_every_field_has_a_label(page):
    labelled = {e.attrs.get("for") for e in page if e.tag == "label"}
    fields = [e for e in page if e.tag in ("input", "select", "textarea")]
    assert len(fields) > 10
    for f in fields:
        inside = any(a.tag == "label" for a in f.up)
        assert inside or f.attrs.get("id") in labelled, f.attrs


def test_every_button_has_a_name_and_ids_are_unique(page):
    for b in (e for e in page if e.tag == "button"):
        # `lamp` is filled by the script; it still carries a name before that.
        assert b.text.strip() or b.attrs.get("aria-label"), b.attrs
    ids = [e.attrs["id"] for e in page if "id" in e.attrs]
    assert len(ids) == len(set(ids))


def test_every_element_the_script_asks_for_is_on_the_page(page):
    ids = {e.attrs["id"] for e in page if "id" in e.attrs}
    asked = set(re.findall(r"\$\('([\w-]+)'\)", JS)) | set(
        re.findall(r"\b(?:put|once|setText|loading)\('([\w-]+)'", JS)
    )
    assert len(asked) > 30 and not asked - ids, asked - ids


def test_the_page_has_landmarks_and_one_heading_per_screen(page):
    tags = {e.tag for e in page}
    assert {"header", "nav", "main", "aside"} <= tags
    screens = {e.attrs["data-screen"] for e in page if "data-screen" in e.attrs}
    buttons = {e.attrs["data-go"] for e in page if "data-go" in e.attrs}
    assert screens == buttons and len(screens) == 8
    for name in screens:
        inside = [
            e
            for e in page
            if e.tag == "h1" and any(a.attrs.get("data-screen") == name for a in e.up)
        ]
        assert len(inside) == 1, name
    live = {
        e.attrs["id"]: e.attrs.get("role") for e in page if "role" in e.attrs and "id" in e.attrs
    }
    assert live["alert"] == "alert" and live["toasts"] == "status"


# --- nothing from outside becomes HTML ------------------------------------------------


@pytest.mark.parametrize("name", [n for n, ctype in ui.STATIC.values() if "javascript" in ctype])
def test_no_served_script_can_turn_text_into_html(name):
    script = (ui.ASSET.parent / name).read_text()
    for sink in (
        *("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "DOMParser"),
        *("createContextualFragment", "setHTML", "srcdoc", "eval(", "Function(", "importNode"),
    ):
        assert sink not in script, sink
    # Styles are set as numbers through the object model. A `style` attribute is
    # refused by the policy, and `h` refuses any name not on its short list.
    assert "cssText" not in script and "setAttribute('style'" not in script
    allowed = re.search(r"const ALLOWED = \[(.*?)\];", script, re.S)[1]
    assert not re.search(r"'(style|href|src|on\w+|action|formaction)'", allowed)


def test_every_script_and_style_on_disk_is_one_the_server_lists():
    here = {p.name for p in ui.ASSET.parent.glob("*.js")} | {
        p.name for p in ui.ASSET.parent.glob("*.css")
    }
    assert here <= {name for name, _ in ui.STATIC.values()}


# --- the tokens ----------------------------------------------------------------------


def _themes() -> dict[str, tuple[str, str]]:
    root = CSS.split(":root{", 1)[1].split("\n}", 1)[0]
    return {
        name: (light, dark)
        for name, light, dark in re.findall(
            r"--([\w-]+):light-dark\((#[0-9a-f]{6}|rgb\([^)]*\)),(#[0-9a-f]{6}|rgb\([^)]*\))\);",
            root,
        )
    }


def test_both_themes_define_every_colour():
    root, rest = CSS.split(":root{", 1)[1].split("\n}", 1)
    for line in re.findall(r"--[\w-]+:[^;]+;", root):
        if "#" in line or "rgb(" in line:
            assert line.count("light-dark(") == 1, line
    assert len(_themes()) >= 20
    # And nothing outside the tokens names a colour, which only one theme would suit.
    assert not re.findall(r"#[0-9a-f]{3,8}\b(?=[;}\s,)])|rgb\(|hsl\(", rest)
    assert ":root[data-theme=light]{color-scheme:light}" in rest
    assert ":root[data-theme=dark]{color-scheme:dark}" in rest


def test_every_token_used_is_defined():
    defined = set(re.findall(r"(--[\w-]+):", CSS.split(":root{", 1)[1].split("\n}", 1)[0]))
    assert set(re.findall(r"var\((--[\w-]+)\)", CSS)) <= defined


def _contrast(a: str, b: str) -> float:
    def light(c: str) -> float:
        parts = [int(c[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("theme", [0, 1], ids=["light", "dark"])
def test_text_and_edges_meet_wcag_aa(theme):
    t = {k: v[theme] for k, v in _themes().items() if v[theme].startswith("#")}
    assert _contrast("#000000", "#ffffff") == pytest.approx(21)
    grounds = ("bg", "surface", "raised", "sunken")
    for text in ("ink", "ink2", "accent-text", "violet", "amber", "red"):
        for ground in grounds:
            assert _contrast(t[text], t[ground]) >= 4.5, (text, ground)
    for text, ground in (
        *(("on-accent", "accent"), ("on-accent", "accent-hover")),
        *(("accent-text", "wash"), ("ink", "wash"), ("ink2", "wash")),
        *(("ink", "amber-wash"), ("amber", "amber-wash"), ("ink", "red-wash"), ("red", "red-wash")),
    ):
        assert _contrast(t[text], t[ground]) >= 4.5, (text, ground)
    # Field edges, bars and the focus ring need 3:1 against what they sit on.
    for mark in ("edge", "accent-text", "violet", "amber", "m-weights", "m-context", "m-overhead"):
        for ground in ("bg", "surface"):
            assert _contrast(t[mark], t[ground]) >= 3, (mark, ground)


def test_motion_is_optional_and_focus_is_visible():
    assert "@media (prefers-reduced-motion:reduce)" in CSS
    assert ":focus-visible{outline:3px solid var(--accent-text)" in CSS
    # The goal field hides its own ring because the bar around it draws one.
    assert "#ask:focus-within{outline:3px solid" in CSS


def test_a_colour_means_one_thing():
    """Green is open, fits, measured; violet is the paid model; amber is an estimate or
    not proven; red is refused. The page picks a class, so the classes are what to hold."""
    kinds = dict(re.findall(r"(\w+): \['\w+', '[^']+', '(\w+)'\]", JS))
    assert kinds["estimate"] == "est" and kinds["measured"] == "good"
    assert kinds["unusable"] == "bad" and kinds["fits"] == "good" and kinds["no"] == "bad"
    assert ".est{color:var(--amber)}" in CSS and ".good{color:var(--accent-text)}" in CSS
    assert ".meter i.closed{background:var(--violet)}" in CSS
    # Violet appears where the closed model does and nowhere else.
    assert CSS.count("var(--violet)") == 2


def test_the_mark_moves_only_while_something_works():
    mark = CSS.split("/* gen:mark */")[1].split("/* /gen:mark */")[0]
    rules = re.findall(r"([^{}\n]+)\{animation:", mark)
    states = ("[data-busy] .logo ", "[data-done] .logo ")
    assert rules and all(s.startswith(states) for r in rules for s in r.split(","))
    # The nod at the end plays once. Only work repeats.
    ending = re.findall(r"\[data-done\][^{]*\{([^}]*)\}", mark)
    assert not any("infinite" in rule for rule in ending)
    assert "root.dataset.busy = ''" in JS and "delete root.dataset.busy" in JS
    assert "setTimeout(() => delete root.dataset.done" in JS


def test_every_everyday_choice_and_agent_has_an_icon():
    from onpar import start

    for name in [u.value for u, *_ in start.CHOICES] + [role for role, *_ in start.AGENTS]:
        assert re.search(rf"\b{name}: \['[a-z]+', '", JS), name


def test_the_working_is_one_button_beside_what_it_changes(page):
    """It was a Plain / Technical switch in the corner of every screen. On seven of the
    nine measured it changed nothing or nearly nothing, so it sits with the plan now."""
    assert ":root:not([data-words=technical]) .tech-only{display:none" in CSS
    [button] = [e for e in page if "aria-pressed" in e.attrs]
    assert button.attrs["id"] == "technical" and button.text == "Show the working"
    assert "crew" in {a.attrs.get("id") for a in button.up}, "it is away from the agents"
    # Showing it adds to the plain words and never takes them away.
    assert "plain-only" not in CSS + JS
    # Only the agents, the plan and the refusal have working to show; it stays out of the rest.
    lines = [ln for ln in JS.splitlines() if "tech-only" in ln]
    assert len(lines) == 5
    # The change is said, not only shown, and it is kept.
    assert "$('crew-said').textContent = on ? 'The working is shown" in JS
    assert "post('/api/wording', {technical: on})" in JS
    assert '"/api/wording"' in Path(ui.__file__).read_text()
    from onpar import advise

    source = Path(advise.__file__).read_text().split("def reconcile", 1)[0]
    ids = set(re.findall(r'id="([a-z-]+)"', source))
    assert ids and ids <= set(app.PLAIN_ADVICE), "advice with no plain wording"


# --- the figures the page draws ---------------------------------------------------------


def test_the_memory_parts_add_up_and_follow_the_precision_chosen():
    q = {"model": "llama-3.1-8b", "context": "32768", "concurrency": "4"}
    best, q4 = app.explain(q, M4), app.explain(q | {"quant": "q4", "engine": ""}, M4)
    assert (best["quant"], q4["quant"]) == ("q8", "q4")
    assert q4["memory"]["weights_gb"] < best["memory"]["weights_gb"]
    for d in (best, q4):
        m = d["memory"]
        parts = m["weights_gb"] + m["kv_gb"] + m["overhead_gb"]
        assert parts == pytest.approx(m["total_gb"]) and m["usable_gb"] == 96
        assert f"@ {d['quant']}," in d["arithmetic"] and d["refusal"] is None
    assert best["command"].startswith("onpar fit --explain ")
    assert "--quant q4" in q4["command"] and q4["command"].endswith("--dry-run")


def test_a_model_that_does_not_fit_says_so_with_a_way_out():
    d = app.explain({"model": "deepseek-v3"}, M4)
    assert d["memory"]["total_gb"] > d["memory"]["usable_gb"]
    assert "short by" in d["refusal"]["reason"] and "onpar host" in d["refusal"]["next_step"]


def test_a_precision_the_model_does_not_have_is_refused():
    with pytest.raises(ValueError, match="does not publish"):
        app.explain({"model": "llama-3.1-8b", "quant": "fp8", "engine": "vllm"}, M4)


def test_home_says_whether_the_engine_is_installed(monkeypatch):
    monkeypatch.setattr(app.shutil, "which", lambda name: None)
    e = app.engine_here(M4)
    assert e["name"] == "mlx" and e["installed"] is False and "install" in e["install"]
    monkeypatch.setattr(app.shutil, "which", lambda name: f"/bin/{name}")
    assert app.engine_here(M4)["installed"] is True


def test_a_plan_ends_in_a_step_that_measures_and_marks_its_alternative(monkeypatch):
    here = {
        "model": "llama-3.1-8b",
        "name": "Llama 3.1 8B",
        "quant": "q4",
        "bytes": 4 * GB,
        "command": "onpar run llama-3.1-8b",
    }
    monkeypatch.setattr(app.Session, "ready_to_start", lambda self: [here])
    s = app.Session(M4)
    steps = app.goal(s, "run the best model that fits")["steps"]
    assert [x["action"] for x in steps] == ["plan", "deploy", "measure", None, "deploy"]
    assert [bool(x.get("alternative")) for x in steps] == [False] * 4 + [True]
    assert s.run is None and not s.ledger.entries


def test_home_does_not_call_an_unusable_timing_a_measurement():
    s = app.Session(M4)
    s.state = "ready"
    s.run = SimpleNamespace(plan=SimpleNamespace(base="http://127.0.0.1:9", repo="org/it's"))
    s.measurement = {"measured": True}
    good = s._next([])
    assert "running and measured" in good["why"]
    s.measurement = {"measured": False}
    assert "not usable" in s._next([])["why"]
    # The command is the whole request, quoted, not an address that answers 404.
    import shlex

    argv = shlex.split(good["command"])
    assert argv[0] == "curl" and json.loads(argv[-1])["model"] == "org/it's"
