"""The rejected logos and the old palette stay in their archive.

Three logos were rejected and one palette replaced. Each time, something kept the old one:
180 captures the site was still serving, a recording under a former name, two drawings built
from the first logo. The archive is docs/brand/, and the code that draws it is in tools/.
Nothing else may hold an old colour, describe an old mark or link to one.

No browser here, so a picture (PNG, JPEG, GIF, video) is not looked at: whoever changes the
logo has to retake those.
"""

import pathlib
import re
import subprocess
import sys
import tomllib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import brand  # noqa: E402

ARCHIVE = (
    "docs/brand/",
    "tools/brand.py",
    "tools/marks",
    "tools/palettes.py",
    "tests/test_brand.py",
)
OLD = re.compile(
    r"c8f53c|9d8cff|ffb547|ff6b5e|0b0c0e"  # the lime palette
    r"|\bacid lime\b|\bbrand's own lime\b"
    r"|\b(?:split|half-filled) (?:disc|circle)|\bhalf-(?:disc|moon)\b"  # halves
    r"|\b(?:fan eyes|fans for eyes|(?:graphics )?card with a mind)\b"  # pal
    r"|\b(?:bar|line) over a (?:wave|moving)|\btwo level lines\b"  # the bar and the wave
    r"|brand/(?:concepts|palettes)",  # a link into the archive
    re.I,
)


def tracked() -> list[str]:
    got = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True)
    if got.returncode:
        pytest.skip("not a git checkout")
    return [f for f in got.stdout.split("\0") if f and not f.startswith(ARCHIVE)]


def test_no_text_outside_the_archive_holds_an_old_colour_or_describes_an_old_mark():
    found, read = [], 0
    for name in tracked():
        path = ROOT / name
        if name == "pyproject.toml" or not path.is_file():  # it names the archive to leave it out
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        read += 1
        found += [f"{name}: {m.group()!r}" for m in OLD.finditer(text)]
    assert read > 500, f"only {read} files read: the search is not looking at the repository"
    assert not found, "\n".join(found)


@pytest.mark.parametrize(
    "old",
    ["fill:#C8F53C", "a half-filled circle", "a graphics card with a mind", "A bar over a wave"],
)
def test_the_search_can_fail(old: str):
    assert OLD.search(old)


def test_every_logo_file_is_what_the_generator_draws():
    assert (brand.chosen().name, brand.PALETTE.name) == ("strata", "patina")
    want = brand.files()
    for folder in brand.OUTS:
        assert {p.name for p in folder.iterdir()} == {*want, "logo.gif", "logo-hero.gif"}
        for name, text in want.items():
            assert (folder / name).read_text() == text, f"{folder / name}: run tools/brand.py"
    assert brand.FAVICON.read_text() == want["favicon.svg"]


def test_what_carries_the_logo_inline_carries_this_one():
    c = brand.chosen()
    app = (c.plain or c.art)("var(--violet-mark)", "var(--mark-open)", "var(--ink)")
    assert (ROOT / "src/onpar/workbench.html").read_text().count(app) == 2
    small = c.small(*brand.WAYS["dark"])
    captures = [p for d in ("docs", "site") for p in (ROOT / d / "assets/shots").glob("term-*.svg")]
    assert captures
    for p in captures:
        assert small in p.read_text(), f"{p}: run tools/shots.py"


def test_the_terminal_does_not_print_an_old_logo():
    """Each of these was `term.BRAND` for a logo that is gone."""
    from onpar import term

    assert term.BRAND not in {"◐", "≂", "▮▮"}
    for folder in ("src/onpar", "docs/guide/_runs"):
        for p in (ROOT / folder).rglob("*"):
            if p.suffix in {".py", ".txt"}:
                assert "◐" not in p.read_text(encoding="utf-8"), p


def test_the_archive_ships_in_no_package():
    build = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]
    left_out = build["targets"]["sdist"]["exclude"]
    pictures = [
        p.relative_to(ROOT / "docs/brand").parts[0]
        for p in (ROOT / "docs/brand").rglob("*")
        if p.suffix in {".svg", ".png"}
    ]
    assert pictures
    stems = tuple(x.removeprefix("/docs/brand/").rstrip("*") for x in left_out)
    assert all(name.startswith(stems) for name in pictures), left_out
    assert build["targets"]["wheel"]["packages"] == ["src/onpar"]
    # postbuild copies docs/assets/, never docs/brand/, into the published site.
    assert "brand" not in (ROOT / "site/scripts/postbuild.mjs").read_text()
