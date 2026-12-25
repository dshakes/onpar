#!/usr/bin/env python3
"""Write the trust page, the demos page and the generated parts of docs/trust.md.

    python3 tools/trust.py            # write them
    python3 tools/trust.py --check    # fail if any is out of date

The words are in docs/trust.md, the claims in docs/assets/trust/claims.json and the
recordings in docs/assets/demos/demos.json. The two pages under site/ are output: edit
those three files, or the templates here, and run this again.
"""

# ruff: noqa: E501 (page templates)

from __future__ import annotations

import argparse
import html
import json
import pathlib
import posixpath
import re
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLAIMS = ROOT / "docs/assets/trust/claims.json"
DEMOS = ROOT / "docs/assets/demos/demos.json"
DOC = ROOT / "docs/trust.md"
BLOB = "https://github.com/dshakes/onpar/blob/main/"
esc = html.escape

# --------------------------------------------------------------------------- #
# The generated parts of docs/trust.md
# --------------------------------------------------------------------------- #


#: What to say where there is no date, because there was no run.
ELSEWHERE = {
    "measured": "undated",
    "computed": "arithmetic only",
    "stubs": "in the test suite",
    "unverified": "not run",
}


def label(path: str) -> str:
    name = pathlib.PurePosixPath(path).name
    return f"ADR-{name[:4]}" if path.startswith("docs/adr/") else name


def ledger(data: dict[str, Any]) -> str:
    """One table per status, the strongest evidence first."""
    out = []
    for key, status in data["statuses"].items():
        rows = [c for c in data["claims"] if c["status"] == key]
        out += [f"### {status['name']}: {len(rows)}", "", status["means"], ""]
        out += ["| Claim | Evidence | When and where | Limit |", "|---|---|---|---|"]
        for c in rows:
            files = ", ".join(
                f"[{label(e)}]({posixpath.relpath(e, 'docs')})" for e in c["evidence"]
            )
            at = ", ".join(x for x in (c["date"], c["hardware"]) if x and x != "none")
            out.append(f"| {c['claim']} | {files} | {at or ELSEWHERE[key]} | {c['limit']} |")
        out.append("")
    return "\n".join(out).rstrip()


def tests() -> str:
    """The published count, which tools/testcount.py keeps true. Run that first."""
    pitch = (ROOT / "docs/60-pitch.md").read_text()
    found = re.search(r"(\d+) tests \((\d+) Python, (\d+) Rust\)", pitch)
    if not found:
        raise SystemExit("docs/60-pitch.md no longer states the test count")
    total, py, rust = (f"{int(n):,}" for n in found.groups())
    return (
        f"- **Tests.** {total} automated tests: {py} in Python and {rust} in Rust. "
        "They run on every pull request. Most use made-up input. They show that the code does "
        "what its author meant, not that it suits you."
    )


def fill(text: str, name: str, body: str) -> str:
    start, end = f"<!-- gen:{name} -->", f"<!-- /gen:{name} -->"
    head, _, rest = text.partition(start)
    _, found, tail = rest.partition(end)
    if not found:
        raise SystemExit(f"{DOC.name} has no {start} ... {end}")
    return f"{head}{start}\n{body}\n{end}{tail}"


# --------------------------------------------------------------------------- #
# Markdown to HTML
# --------------------------------------------------------------------------- #


def slug(text: str) -> str:
    return re.sub(r"[^\w\- ]", "", text.lower()).strip().replace(" ", "-")


def link(target: str) -> str:
    """Where a link in docs/ goes from site/trust/. Repo files are read on GitHub."""
    if target.startswith(("#", "https://")):
        return target
    path, _, frag = target.partition("#")
    return BLOB + posixpath.normpath(f"docs/{path}") + (f"#{frag}" if frag else "")


def inline(text: str) -> str:
    # Code first, held aside, so nothing inside it is read as markup.
    held: list[str] = []

    def hold(m: re.Match[str]) -> str:
        held.append(f"<code>{esc(m[1], quote=False)}</code>")
        return f"\0{len(held) - 1}\0"

    text = esc(re.sub(r"`([^`]+)`", hold, text), quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{esc(link(m[2]))}">{m[1]}</a>', text
    )
    return re.sub(r"\0(\d+)\0", lambda m: held[int(m[1])], text)


def table(lines: list[str], name: str) -> str:
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    head, body = rows[0], rows[2:]
    if any(len(r) != len(head) for r in body):
        raise SystemExit(f"a table row has the wrong number of cells, under {head}")
    out = [
        f'<div class="scroll" tabindex="0" role="region" aria-label="{esc(name)}, table">'
        "<table><thead><tr>"
    ]
    out += [f'<th scope="col">{inline(c)}</th>' for c in head]
    out.append("</tr></thead><tbody>")
    for r in body:
        # The column's name is repeated for a narrow screen, where a row becomes a card.
        cells = "".join(
            f'<td data-h="{esc(h)}">{inline(c)}</td>' for h, c in zip(head, r, strict=True)
        )
        out.append(f"<tr>{cells}</tr>")
    return "".join([*out, "</tbody></table></div>"])


def markdown(text: str) -> str:
    """ponytail: the Markdown docs/trust.md uses and no more. Anything else is an error."""
    out: list[str] = []
    under = ""  # the heading a table sits under names it for a screen reader
    text = re.sub(r"<!--.*?-->\n?", "", text)
    parts = re.split(r"(?ms)^```\w*\n(.*?)^```$", text)
    for i, part in enumerate(parts):
        if i % 2:
            out.append(f'<pre tabindex="0"><code>{esc(part.rstrip(), quote=False)}</code></pre>')
            continue
        for block in re.split(r"\n\s*\n", part.strip()):
            lines = block.splitlines()
            if not lines:
                continue
            if m := re.match(r"(#{1,3}) (.+)", block):
                n, under = len(m[1]), re.sub(r"[`*]", "", m[2])
                out.append(f'<h{n} id="{slug(m[2])}">{inline(m[2])}</h{n}>')
            elif block.startswith("> "):
                inner = "\n".join(ln.removeprefix(">").strip() for ln in lines)
                out.append(f'<aside class="box">{markdown(inner)}</aside>')
            elif block.startswith("|"):
                out.append(table(lines, under))
            elif m := re.match(r"(- |\d\. )", block):
                tag = "ul" if m[1] == "- " else "ol"
                said = [re.sub(r"^(- |\d\. )", "", ln) for ln in lines]
                items = "".join(f"<li>{inline(x)}</li>" for x in said)
                out.append(f"<{tag}>{items}</{tag}>")
            elif re.match(r"[<#!]", block):
                raise SystemExit(f"tools/trust.py cannot draw this: {block[:80]!r}")
            else:
                out.append(f"<p>{inline(' '.join(lines))}</p>")
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# The pages
# --------------------------------------------------------------------------- #


def page(title: str, about: str, here: str, body: str) -> str:
    def tab(name: str, label: str) -> str:
        now = ' aria-current="page"' if name == here else ""
        return f'<a href="../{name}/"{now}>{label}</a>'

    return f"""<!DOCTYPE html>
<!-- GENERATED by tools/trust.py. Edit there, or the files it reads, not here. -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · onpar</title>
<meta name="description" content="{esc(about)}">
<link rel="icon" href="../assets/brand/favicon.svg" type="image/svg+xml">
<link rel="preload" href="../assets/fonts/Geist-Variable.woff2" as="font" type="font/woff2" crossorigin>
<script>try{{const d=document.documentElement;d.classList.add('js');const t=localStorage.getItem('onpar-theme');if(t)d.dataset.theme=t}}catch{{}}</script>
<link rel="stylesheet" href="../assets/brand/tokens.css">
<link rel="stylesheet" href="../trust/page.css">
</head>
<body class="{here}">
<a class="skip" href="#main">Skip to content</a>
<header class="nav"><div class="wrap">
  <a class="home" href="../" aria-label="onpar, home"><img class="for-dark" src="../assets/brand/lockup-horizontal-on-dark.svg" alt="" width="101" height="32"><img class="for-light" src="../assets/brand/lockup-horizontal.svg" alt="" width="101" height="32"></a>
  <nav aria-label="Main">{tab("demos", "Demos")}{tab("trust", "Trust")}<a href="../learn/">Learn</a><a href="../docs/">Docs</a><a class="wide" href="https://github.com/dshakes/onpar">GitHub</a></nav>
  <button class="theme" type="button" aria-label="Switch between light and dark"><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/></svg></button>
</div></header>
<main id="main" class="wrap">
{body}
</main>
<footer class="wrap"><p>Apache-2.0. No cookies and no requests to anyone else on this page.</p></footer>
<script>
document.querySelector('.theme').onclick=()=>{{const d=document.documentElement,now=getComputedStyle(d).colorScheme.includes('light')?'dark':'light';d.dataset.theme=now;try{{localStorage.setItem('onpar-theme',now)}}catch{{}}}};
document.querySelectorAll('video').forEach((v,_,all)=>v.addEventListener('play',()=>all.forEach(o=>o!==v&&o.pause())));
</script>
</body>
</html>
"""


NUMBER = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"]


def pace(demo: dict[str, Any]) -> str:
    if not demo["sped_up"]:
        return "real time throughout"
    real = sum(x["real_seconds"] for x in demo["sped_up"])
    return f"real time, except {real:.0f} s of waiting shown at ×{demo['sped_up'][0]['times']} and marked"


def card(demo: dict[str, Any]) -> str:
    name, media = demo["name"], "../assets/demos/"
    facts = {
        "Length": f"{demo['seconds']:.0f} s, {pace(demo)}",
        "Model": demo["model"],
        "Computer": demo["hardware"],
        "Recorded": f"{demo['date']}, onpar {demo['onpar']}, commit {demo['commit']}",
        "Note": "; ".join(demo["before_recording"]),
    }
    rows = "".join(f"<div><dt>{k}</dt><dd>{esc(v)}</dd></div>" for k, v in facts.items() if v)
    # One option to a line when a command is long. It can still be pasted.
    commands = esc(
        "\n".join(c if len(c) < 60 else c.replace(" --", " \\\n  --") for c in demo["commands"]),
        quote=False,
    )
    transcript = (ROOT / f"docs/assets/demos/{name}.txt").read_text().rstrip()
    more = ""
    if name == "prove":
        more = (
            f'<p class="fine">The requests come from <a href="{BLOB}tools/story_traffic.py">'
            "story_traffic.py</a>. To make your own copy you need an OpenAI key and a few cents. "
            "The port will differ.</p>"
        )
    return f"""<article id="{name}">
<video controls playsinline preload="none" width="1440" height="900" poster="{media}{name}.jpg" aria-label="{esc(demo["title"])}. No sound. The transcript follows.">
<source src="{media}{name}.mp4" type="video/mp4"><source src="{media}{name}.webm" type="video/webm">
<a href="{media}{name}.mp4">Download the recording</a></video>
<div class="say"><h2>{esc(demo["title"])}</h2><p>{esc(demo["about"])}</p>
<pre tabindex="0"><code>{commands}</code></pre>{more}
<dl>{rows}</dl>
<details><summary>Read the transcript</summary><pre tabindex="0" role="region" aria-label="Transcript: {esc(demo["title"])}"><code>{esc(transcript, quote=False)}</code></pre>
<p class="fine"><a href="{media}{name}.txt">Transcript as a text file</a></p></details></div>
</article>"""


def demos_page(demos: list[dict[str, Any]]) -> str:
    jump = "".join(f'<li><a href="#{d["name"]}">{esc(d["title"])}</a></li>' for d in demos)
    where = " and ".join(sorted({d["hardware"] for d in demos}))
    head = f"""<h1>Watch it run.</h1>
<p class="lead">{NUMBER[len(demos)]} recordings of the real program on one computer, an {esc(where)}. No mock-ups and no sound. Where waiting was sped up, the picture says so.</p>
<ul class="jump">{jump}</ul>"""
    foot = f"""<section class="after"><h2>Make them again</h2>
<p><a href="{BLOB}tools/demos.py">One script</a> records all of them, start to finish, on a Mac with the two models already downloaded and the test requests already captured. It fails if a recording shows a user name, a home folder or a key.</p>
<pre tabindex="0"><code>python3 tools/demos.py --all</code></pre>
<p><a href="../trust/">See how each claim was checked</a></p></section>"""
    cards = "\n".join(card(d) for d in demos)
    return page("Demos", "Recordings of onpar running on a real computer, with the commands, "
                "the model and the transcript of each.", "demos", f"{head}\n{cards}\n{foot}")  # fmt: skip


def trust_page(doc: str, data: dict[str, Any]) -> str:
    body = markdown(doc)
    tally = "".join(
        f'<li class="{key}"><b>{sum(c["status"] == key for c in data["claims"])}</b> '
        f"<span>{esc(s['name'])}</span></li>"
        for key, s in data["statuses"].items()
    )
    # The opening paragraph is the lead, and the count of each status follows it.
    head, _, rest = body.partition("</p>")
    head = head.replace("<p>", '<p class="lead">')
    tally = f'<ul class="tally" aria-label="Claims by how they were checked">{tally}</ul>'
    for key, s in data["statuses"].items():
        rest = rest.replace(f">{s['name']}: ", f' class="{key}">{s["name"]}: ')
    return page("Trust", "Every claim onpar makes, how it was checked, and how to check it "
                "yourself.", "trust", f"{head}</p>\n{tally}\n{rest}")  # fmt: skip


def build() -> dict[pathlib.Path, str]:
    data = json.loads(CLAIMS.read_text())
    doc = fill(DOC.read_text(), "ledger", ledger(data))
    doc = fill(doc, "tests", tests())
    return {
        DOC: doc,
        ROOT / "site/trust/index.html": trust_page(doc, data),
        ROOT / "site/demos/index.html": demos_page(json.loads(DEMOS.read_text())["demos"]),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="write nothing; fail if out of date")
    args = ap.parse_args()
    made = build()
    stale = [p for p, text in made.items() if not p.exists() or p.read_text() != text]
    for path in stale:
        if not args.check:
            path.write_text(made[path])
        print(f"{'out of date' if args.check else 'wrote'}: {path.relative_to(ROOT)}")
    return int(bool(stale) and args.check)


if __name__ == "__main__":
    sys.exit(main())
