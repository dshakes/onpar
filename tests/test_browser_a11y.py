"""What a real browser found, held in place without one.

The checks in docs/browser-accessibility.md need three browser engines. These need
only the files, so they run on every pull request. Each guards one defect that the
audit found and fixed.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LANDING = (ROOT / "site/index.html").read_text()
DEMOS = (ROOT / "site/demos/index.html").read_text()
SITE_JS = (ROOT / "site/assets/site.js").read_text()
SHEETS = {
    name: re.sub(r"/\*.*?\*/", "", (ROOT / name).read_text(), flags=re.S)
    for name in ("site/assets/site.css", "site/trust/page.css", "src/onpar/workbench.css")
}


@pytest.mark.parametrize("page", ["site/index.html", "site/demos/index.html"])
def test_every_video_plays_in_webkit_and_has_a_transcript(page: str):
    text = (ROOT / page).read_text()
    videos = re.findall(r"<video.*?</video>", text, re.S)
    assert videos
    for v in videos:
        kinds = re.findall(r'<source src="[^"]+\.(\w+)" type="video/(\w+)"', v)
        assert kinds[0] == ("mp4", "mp4"), f"WebKit needs mp4, and first: {kinds}"
        assert "controls" in v and "aria-label=" in v and "autoplay" not in v
        name = re.search(r"assets/demos/([\w-]+)\.mp4", v)
        assert name and f"assets/demos/{name[1]}.txt" in text, "no transcript link"
        assert (ROOT / f"docs/assets/demos/{name[1]}.txt").read_text().strip()


def test_each_demo_carries_its_transcript_on_the_page():
    cards = re.findall(r"<article.*?</article>", DEMOS, re.S)
    assert cards and all("<summary>Read the transcript</summary><pre" in c for c in cards)


@pytest.mark.parametrize("sheet", SHEETS)
def test_nothing_is_revealed_by_hover_alone(sheet: str):
    """A finger and a keyboard have no hover. What hover shows, focus must show too."""
    css = SHEETS[sheet]
    shown = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    for selector, body in shown:
        reveals = re.search(r"opacity:1|visibility:visible|display:(?!none)", body)
        if ":hover" in selector and reveals:
            twin = selector.replace(":hover", ":focus")
            assert ":focus" in selector or twin.strip() in css, f"hover only: {selector.strip()}"


@pytest.mark.parametrize("sheet", SHEETS)
def test_each_sheet_handles_forced_colours_and_reduced_motion(sheet: str):
    assert "@media (forced-colors:active)" in SHEETS[sheet]
    assert "prefers-reduced-motion:reduce" in SHEETS[sheet]


@pytest.mark.parametrize("sheet", ["site/assets/site.css", "src/onpar/workbench.css"])
def test_touch_targets_are_44_px(sheet: str):
    block = SHEETS[sheet].partition("@media (pointer:coarse)")[2]
    assert "min-height:44px" in block[:700], "the touch rules are gone"


class _Svg(HTMLParser):
    """Collect SVG elements that take focus or act as a control, and have no name."""

    def __init__(self) -> None:
        super().__init__()
        self.depth, self.bad = 0, []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        self.depth += tag == "svg"
        role = a.get("role") in {"button", "link", "slider", "img"}
        if self.depth and (a.get("tabindex") == "0" or role) and not a.get("aria-label"):
            self.bad.append((tag, a))

    def handle_endtag(self, tag: str) -> None:
        self.depth -= tag == "svg"


@pytest.mark.parametrize("page", ["index.html", "demos/index.html", "trust/index.html"])
def test_every_svg_control_has_a_name(page: str):
    p = _Svg()
    p.feed((ROOT / "site" / page).read_text())
    assert not p.bad
    for tag in re.findall(r"<g [^>]*tabindex=[^>]*>", SITE_JS):
        assert "aria-label=" in tag, tag


def test_newer_browser_features_have_a_fallback():
    css = SHEETS["site/assets/site.css"]
    assert "!document.startViewTransition" in SITE_JS, "View Transitions are called unguarded"
    app_js = (ROOT / "src/onpar/workbench.js").read_text()
    assert "CSS.supports('color', 'light-dark(" in app_js, "no colours before Safari 17.5"
    # In a list, one selector a browser does not know throws away the whole rule.
    assert "@supports selector(:has(a))" in css
    for sheet, text in SHEETS.items():
        for line in text.splitlines():
            if "animation-timeline" in line:
                assert "@supports" in text, f"{sheet}: scroll-driven animation without a guard"
    # WebKit reports an error when the callback itself changes the size it watches.
    assert "new ResizeObserver(() => requestAnimationFrame(" in SITE_JS


def test_landing_is_whole_without_javascript():
    css = SHEETS["site/assets/site.css"]
    assert re.search(r"html:not\(\.js\) :is\([^)]*\.stage[^)]*\)\{display:none\}", css)
    assert LANDING.count("<noscript>") >= 2
    assert ".js .nav nav{display:none}" in css, "a phone without scripts has no menu"


def test_agents_are_announced_and_headings_step_by_one():
    app = (ROOT / "src/onpar/workbench.html").read_text()
    assert 'id="sim-said" role="status"' in LANDING
    assert re.search(r'id="crew-said"[^>]*role="status"|role="status"[^>]*id="crew-said"', app)
    assert "$('#sim-said').textContent" in SITE_JS
    for page in (LANDING, DEMOS, (ROOT / "site/trust/index.html").read_text()):
        levels = [int(n) for n in re.findall(r"<h([1-6])\b", page)]
        assert levels[0] == 1 and levels.count(1) == 1
        assert all(b <= a + 1 for a, b in zip(levels, levels[1:], strict=False)), levels


def test_regions_on_the_trust_page_have_different_names():
    trust = (ROOT / "site/trust/index.html").read_text()
    names = re.findall(r'role="region" aria-label="([^"]+)"', trust)
    assert names and len(names) == len(set(names)), names


def test_the_logo_is_still_when_motion_is_reduced():
    marks = re.findall(r"<picture>.*?</picture>", LANDING, re.S)
    assert len([m for m in marks if "mark-animated" in m]) == 2
    assert LANDING.count('src="assets/brand/mark-animated') == 2, "one is outside a picture"
    assert all("(prefers-reduced-motion:reduce)" in m for m in marks)
