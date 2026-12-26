#!/usr/bin/env python3
"""Record onpar being used, as video, from real runs on this machine.

    python3 tools/demos.py --all            # every demo, about ten minutes
    python3 tools/demos.py --only start     # one of them (repeatable)
    python3 tools/demos.py --check          # do the published files match the manifest?

Terminal demos type into a real shell on a pseudo-terminal and keep the time each
byte arrived. App demos drive the real page in headless Chrome with real mouse and
key events. Neither writes a line of output itself. What the driver adds to the
picture: the frame, a drawn cursor in the app, and a badge while waiting is sped up.

It writes, for each demo:
    site/assets/demos/NAME.mp4 .webm .gif .jpg    the recording and its poster
    docs/assets/demos/NAME.txt                    the transcript
    docs/assets/demos/demos.json                  date, hardware, version, model, commands
The site build merges both folders into /onpar/assets/demos/.

Needs macOS or Linux, Google Chrome, ffmpeg, uv, a Rust toolchain (for the packages
`prove` needs) and the models already in the Hugging Face cache. It downloads no
model: the engines run with HF_HUB_OFFLINE=1. The `prove` demo replays the requests
in ~/.onpar/captures.log, which tools/story_traffic.py wrote, and refuses any other.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime
import fcntl
import getpass
import itertools
import json
import os
import pathlib
import pty
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from html import escape
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from brand import DARK

ROOT = pathlib.Path(__file__).resolve().parents[1]
MEDIA = ROOT / "site" / "assets" / "demos"
TEXT = ROOT / "docs" / "assets" / "demos"
MANIFEST = TEXT / "demos.json"
WORK = ROOT / "build" / "demos"  # ignored by git
VENV = WORK / "venv"

#: Never bound, never contacted: the defaults other programs here may be using.
RESERVED_PORTS = {7171, 8000, 8787}

MAC_CERTS = "/etc/ssl/cert.pem"

WIDTH, HEIGHT = 1440, 900  # CSS pixels, captured at twice that
OUT_WIDTH, FPS = 1920, 30
MAX_MP4, MAX_GIF = 4_000_000, 5_000_000
COLS, ROWS = 110, 33

LLAMA = "Llama 3.1 8B, 4-bit, on MLX"
QWEN_SERVED = "Qwen/Qwen3-30B-A3B-GGUF:Q8_0"


# --------------------------------------------------------------------------- #
# What may never be published
# --------------------------------------------------------------------------- #


def private_patterns() -> list[re.Pattern[str]]:
    """What this machine must not leak. The names are read here, never written down."""
    names = {getpass.getuser(), socket.gethostname(), socket.gethostname().split(".")[0]}
    words = "|".join(re.escape(n) for n in names if len(n) > 2)
    return [
        re.compile(r"/Users/|/home/\w|/private/(tmp|var)/|/var/folders/"),
        re.compile(r"token=\S|Bearer \S{16}|\bhf_\w{16}|\bsk-\w{16}"),
        re.compile(rf"(?<![\w/])({words})(?![\w/])", re.I),
    ]


def refuse_private(text: str, where: str, secrets: tuple[str, ...] = ()) -> None:
    """Raise if `text` holds a path, a key or a name from this machine."""
    for rx in private_patterns():
        if m := rx.search(text):
            # The match itself is private, so it is described and not printed.
            raise SystemExit(f"{where}: private text at offset {m.start()} ({rx.pattern[:18]}…)")
    if any(s and s in text for s in secrets):
        raise SystemExit(f"{where}: this launch's token is in the text")


# --------------------------------------------------------------------------- #
# Chrome, over its own pipe: no port, no websocket, no dependency
# --------------------------------------------------------------------------- #


def find_chrome() -> str:
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    found = os.environ.get("CHROME") or (mac if os.path.exists(mac) else None)
    found = found or shutil.which("google-chrome") or shutil.which("chromium")
    if not found:
        raise SystemExit("Google Chrome was not found; set CHROME to its path")
    return found


class Chrome:
    """One headless page, spoken to in the DevTools protocol."""

    def __init__(self, scale: int = 2, theme: str = "dark") -> None:
        self.profile = tempfile.mkdtemp(prefix="onpar-demo-chrome-")
        theirs_in, self._out = os.pipe()
        self._in, theirs_out = os.pipe()
        argv = [
            *(find_chrome(), "--headless=new", "--remote-debugging-pipe", "--no-first-run"),
            *("--hide-scrollbars", "--force-color-profile=srgb", "--disable-extensions"),
            *("--disable-background-networking", "--disable-sync", "--mute-audio"),
            *(f"--user-data-dir={self.profile}", "about:blank"),
        ]
        # The protocol lives on descriptors 3 and 4. A shell puts them there; `dup2` from
        # Python could overwrite one of ours that already has that number.
        hop = f'exec "$@" 3<&{theirs_in} 4>&{theirs_out}'
        self.proc = subprocess.Popen(
            ["bash", "-c", hop, "chrome", *argv],
            pass_fds=(theirs_in, theirs_out),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.close(theirs_in)
        os.close(theirs_out)
        self._id, self._lock = 0, threading.Lock()
        self._answers: dict[int, dict[str, Any]] = {}
        self._arrived = threading.Condition()
        self.on_event: Callable[[str, dict[str, Any]], None] = lambda method, params: None
        self.session: str | None = None
        threading.Thread(target=self._read, daemon=True).start()
        target = self.call("Target.createTarget", url="about:blank")["targetId"]
        self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)[
            "sessionId"
        ]
        self.call("Page.enable")
        self.size(WIDTH, HEIGHT, scale)
        self.theme(theme)

    def _read(self) -> None:
        rest = b""
        while chunk := os.read(self._in, 1 << 20):
            *whole, rest = (rest + chunk).split(b"\0")
            for raw in whole:
                msg = json.loads(raw)
                if "id" in msg:
                    with self._arrived:
                        self._answers[msg["id"]] = msg
                        self._arrived.notify_all()
                else:
                    self.on_event(msg["method"], msg.get("params", {}))

    def post(self, method: str, **params: Any) -> int:
        """Send without waiting. The only kind an event handler may use."""
        with self._lock:
            self._id += 1
            doc: dict[str, Any] = {"id": self._id, "method": method, "params": params}
            if self.session:
                doc["sessionId"] = self.session
            data = json.dumps(doc).encode() + b"\0"
            while data:
                data = data[os.write(self._out, data) :]
            return self._id

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        mine = self.post(method, **params)
        with self._arrived:
            if not self._arrived.wait_for(lambda: mine in self._answers, timeout=60):
                raise SystemExit(f"Chrome did not answer {method}")
            msg = self._answers.pop(mine)
        if "error" in msg:
            raise SystemExit(f"Chrome refused {method}: {msg['error'].get('message')}")
        return msg["result"]

    def size(self, w: int, h: int, scale: int = 2) -> None:
        self.call(
            "Emulation.setDeviceMetricsOverride",
            width=w, height=h, deviceScaleFactor=scale, mobile=w < 700,
        )  # fmt: skip

    def theme(self, name: str, motion: bool = True) -> None:
        self.call(
            "Emulation.setEmulatedMedia",
            features=[
                {"name": "prefers-color-scheme", "value": name},
                {"name": "prefers-reduced-motion", "value": "" if motion else "reduce"},
            ],
        )

    def js(self, code: str) -> Any:
        r = self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise SystemExit(f"page error: {r['exceptionDetails'].get('text')} in {code[:80]!r}")
        return r["result"].get("value")

    def shot(self, path: pathlib.Path, kind: str = "jpeg", **more: Any) -> None:
        extra = {"quality": 95} if kind == "jpeg" else {}
        r = self.call("Page.captureScreenshot", format=kind, **extra, **more)
        path.write_bytes(base64.b64decode(r["data"]))

    def close(self) -> None:
        self.proc.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.proc.wait(10)
        shutil.rmtree(self.profile, ignore_errors=True)


# --------------------------------------------------------------------------- #
# A recording: pictures with the time each appeared
# --------------------------------------------------------------------------- #


@dataclass
class Film:
    name: str
    frames: list[tuple[float, pathlib.Path]] = field(default_factory=list)
    end: float = 0.0
    #: (from, to, times faster). The badge is on screen for exactly these.
    fast: list[tuple[float, float, int]] = field(default_factory=list)
    poster: float = 0.0
    log: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    setup: list[str] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)

    @property
    def dir(self) -> pathlib.Path:
        return WORK / "frames" / self.name

    def played(self, t: float) -> float:
        """Seconds into the finished video for a moment in the recording."""
        return retime(t, self.fast) - retime(self.frames[0][0], self.fast)


def retime(t: float, fast: list[tuple[float, float, int]]) -> float:
    """`t`, less the time saved by every sped-up stretch before it."""
    return t - sum((min(t, b) - a) * (1 - 1 / n) for a, b, n in fast if t > a)


def ffmpeg(*args: str) -> None:
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", *args], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ffmpeg failed: {r.stderr[-800:]}")


def encode(film: Film) -> dict[str, Any]:
    """The four files, each under its limit. Returns the duration and the sizes."""
    MEDIA.mkdir(parents=True, exist_ok=True)
    times = [film.played(t) for t, _ in film.frames] + [film.played(film.end)]
    listing = film.dir / "frames.txt"
    rows = [
        f"file '{path}'\nduration {max(b - a, 0.001):.4f}"
        for (_, path), (a, b) in zip(film.frames, itertools.pairwise(times), strict=True)
    ]
    listing.write_text("\n".join([*rows, f"file '{film.frames[-1][1]}'", ""]))
    src = ("-f", "concat", "-safe", "0", "-i", str(listing))
    even = f"scale={OUT_WIDTH}:-2:flags=lanczos,fps={FPS},format=yuv420p"
    cut = ("-t", f"{times[-1]:.3f}")
    out = {ext: MEDIA / f"{film.name}.{ext}" for ext in ("mp4", "webm", "gif", "jpg")}
    for crf in (20, 24, 28, 32):
        ffmpeg(*src, *cut, "-vf", even, "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
               "-movflags", "+faststart", "-an", str(out["mp4"]))  # fmt: skip
        if out["mp4"].stat().st_size < MAX_MP4:
            break
    ffmpeg("-i", str(out["mp4"]), "-c:v", "libvpx-vp9", "-crf", "36", "-b:v", "0", "-row-mt", "1",
           "-cpu-used", "3", "-an", str(out["webm"]))  # fmt: skip
    for wide, rate in ((1000, 12), (960, 10), (880, 8), (800, 6), (720, 5)):
        ffmpeg(*src, *cut, "-vf",
               f"fps={rate},scale={wide}:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:"
               "stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
               str(out["gif"]))  # fmt: skip
        if out["gif"].stat().st_size < MAX_GIF:
            break
    ffmpeg("-ss", f"{film.played(film.poster or film.end - 0.5):.2f}", "-i", str(out["mp4"]),
           "-frames:v", "1", "-q:v", "3", str(out["jpg"]))  # fmt: skip
    for ext, limit in (("mp4", MAX_MP4), ("gif", MAX_GIF)):
        size = out[ext].stat().st_size
        assert size < limit, f"{out[ext].name} is {size:,} bytes, over {limit:,}"
    return {"seconds": round(times[-1], 1), "bytes": {k: p.stat().st_size for k, p in out.items()}}


# --------------------------------------------------------------------------- #
# The terminal: a real shell, and enough of a screen to draw what it printed
# --------------------------------------------------------------------------- #

_CSI = re.compile(r"\x1b\[([?]?)([\d;]*)([A-Za-z])")


class Screen:
    """The part of a terminal onpar and a shell use. Anything else is an error, not a guess."""

    def __init__(self, cols: int = COLS, rows: int = ROWS) -> None:
        self.cols, self.rows = cols, rows
        self.lines: list[list[tuple[str, str]]] = [[]]
        self.cleared: list[list[tuple[str, str]]] = []
        self.y = self.x = 0
        self.style: dict[str, str] = {}
        self._rest = ""

    def feed(self, text: str) -> None:
        text, i = self._rest + text, 0
        self._rest = ""
        while i < len(text):
            ch = text[i]
            if ch == "\x1b":
                m = _CSI.match(text, i)
                if m:
                    self._csi(*m.groups())
                    i = m.end()
                    continue
                # A colour escape runs to 22 characters; 16 called a cut one unknown.
                if len(text) - i < 24:  # cut in the middle; the next read has the rest
                    self._rest = text[i:]
                    return
                raise ValueError(f"terminal: unknown escape {text[i : i + 12]!r}")
            if ch == "\n":
                self._down()
            elif ch == "\r":
                self.x = 0
            elif ch == "\b":
                self.x = max(0, self.x - 1)
            elif ch != "\a":
                self._put(ch)
            i += 1

    def _down(self) -> None:
        self.y += 1
        if self.y == len(self.lines):
            self.lines.append([])

    def _put(self, ch: str) -> None:
        if self.x == self.cols:
            self.x = 0
            self._down()
        line = self.lines[self.y]
        line += [(" ", "")] * (self.x - len(line))
        line[self.x : self.x + 1] = [(ch, ";".join(f"{k}:{v}" for k, v in self.style.items()))]
        self.x += 1

    def _csi(self, private: str, args: str, end: str) -> None:
        n = [int(a or 0) for a in args.split(";")]
        if private:
            return  # cursor and paste modes: nothing to draw
        if end == "K" and n == [0]:
            del self.lines[self.y][self.x :]
        elif end == "K" and n == [2]:
            self.lines[self.y].clear()
        elif end == "J" and n[0] in (2, 3):
            self.cleared += self.lines  # gone from the picture, kept in the transcript
            self.lines, self.y, self.x = [[]], 0, 0
        elif end == "H" and args in ("", "1;1"):
            self.y = self.x = 0
        elif end == "m":
            self._sgr(n)
        else:
            raise ValueError(f"terminal: unknown sequence ESC[{args}{end}")

    def _sgr(self, n: list[int]) -> None:
        while n:
            match n:
                case [38, 2, r, g, b, *n]:
                    self.style["color"] = f"rgb({r},{g},{b})"
                case [0, *n]:
                    self.style.clear()
                case [1, *n]:
                    self.style["font-weight"] = "700"
                case [2, *n]:
                    self.style["opacity"] = ".65"
                case _:
                    raise ValueError(f"terminal: unknown style {n}")

    def text(self) -> str:
        return "\n".join("".join(c for c, _ in ln).rstrip() for ln in self.cleared + self.lines)

    def html(self) -> str:
        """The last screenful, with the cursor."""
        top = max(0, len(self.lines) - self.rows)
        out = []
        for i, line in enumerate(self.lines[top:], top):
            cells = [*line]
            if i == self.y:
                cells += [(" ", "")] * (self.x + 1 - len(cells))
                cells[self.x : self.x + 1] = [(cells[self.x][0], f"background:{DARK['accent']}")]
            row, at = "", 0
            while at < len(cells):
                ch, style = cells[at]
                end = at + 1
                # A letter the font lacks comes from another one, so it gets its own cell.
                if ch.isascii():
                    while end < len(cells) and cells[end][1] == style and cells[end][0].isascii():
                        end += 1
                run = escape("".join(c for c, _ in cells[at:end]))
                cls = "" if ch.isascii() else " class=c"
                row += f'<span{cls} style="{style}">{run}</span>' if style or cls else run
                at = end
            out.append(f"<div>{row or ' '}</div>")
        return "".join(out)


class Shell:
    """bash on a pseudo-terminal, typed into at a person's pace."""

    def __init__(self, env: dict[str, str], cwd: pathlib.Path) -> None:
        self.events: list[tuple[float, str]] = []
        self.fast: list[tuple[float, float, int]] = []
        self.commands: list[str] = []
        self.pid, self.fd = pty.fork()
        if not self.pid:
            os.chdir(cwd)
            keep = {k: env[k] for k in env if not k.startswith("PS")}
            keep |= {"PS1": "$ ", "TERM": "xterm-256color", "BASH_SILENCE_DEPRECATION_WARNING": "1"}
            os.execve("/bin/bash", ["bash", "--noprofile", "--norc", "--noediting"], keep)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
        threading.Thread(target=self._read, daemon=True).start()
        self.wait(r"\$ $")

    def _read(self) -> None:
        import codecs

        decode = codecs.getincrementaldecoder("utf-8")().decode
        with contextlib.suppress(OSError):
            while data := os.read(self.fd, 65536):
                self.events.append((time.time(), decode(data)))

    def said(self) -> str:
        return "".join(t for _, t in self.events)

    def wait(self, pattern: str, timeout: float = 60, after: int = 0) -> None:
        """Until the output since `after` matches at its end."""
        until = time.time() + timeout
        rx = re.compile(pattern)
        while time.time() < until:
            if rx.search(re.sub(r"\x1b\[[?\d;]*[A-Za-z]", "", self.said()[after:])):
                return
            time.sleep(0.02)
        raise SystemExit(f"the terminal never showed {pattern!r}; it ends {self.said()[-300:]!r}")

    def type(self, text: str, expect: str = r"\n\$ $", timeout: float = 60) -> None:
        for i, ch in enumerate(text):
            os.write(self.fd, ch.encode())
            time.sleep(0.03 if len(text) > 60 else 0.05 + 0.03 * (i % 3 == 0))
        time.sleep(0.35)
        mark = len(self.said())
        os.write(self.fd, b"\r")
        self.wait(expect, timeout, mark)

    def run(self, command: str, timeout: float = 60, faster: int = 1) -> None:
        self.commands.append(command)
        # The command is typed at normal speed; only the wait for it is sped up.
        for i, part in enumerate((command[:-1], command[-1])):
            if not i:
                for ch in part:
                    os.write(self.fd, ch.encode())
                    time.sleep(0.018 if len(command) > 60 else 0.045)
        a = time.time()
        self.type(command[-1], timeout=timeout)
        if faster > 1:
            self.fast.append((a + 1.0, time.time(), faster))

    def close(self) -> None:
        with contextlib.suppress(OSError):
            os.kill(self.pid, signal.SIGHUP)
            os.close(self.fd)
        with contextlib.suppress(ChildProcessError):
            os.waitpid(self.pid, 0)


def terminal_page(title: str) -> str:
    font = base64.b64encode(
        (ROOT / "site/assets/fonts/GeistMono-Variable.woff2").read_bytes()
    ).decode()
    return f"""<!doctype html><meta charset=utf-8><style>
@font-face{{font-family:GM;src:url(data:font/woff2;base64,{font});font-weight:100 900}}
*{{box-sizing:border-box;margin:0}}body{{background:{DARK["bg"]};height:100vh;overflow:hidden}}
#w{{height:100vh;color:{DARK["ink"]};font:500 20px/25px GM,Menlo,monospace;
display:flex;flex-direction:column}}
#b{{height:44px;flex:none;border-bottom:1px solid {DARK["line"]};background:{DARK["surface"]};
color:{DARK["ink2"]};font-size:15px;line-height:44px;padding:0 60px;
display:flex;justify-content:space-between}}
#t{{padding:9px 60px;white-space:pre}}#t div{{height:25px}}
.c{{display:inline-block;width:1ch;height:25px;vertical-align:top;overflow:visible}}
#x{{color:{DARK["bg"]};background:{DARK["amber"]};border-radius:6px;padding:0 12px;
line-height:28px;margin:8px 0;font-weight:700;visibility:hidden}}</style>
<div id=w><div id=b><span>{escape(title)}</span><span id=x></span></div><div id=t></div></div>"""


def film_terminal(chrome: Chrome, film: Film, shell: Shell) -> None:
    """Replay the bytes through the screen, photographing every state a viewer could see."""
    chrome.size(WIDTH, HEIGHT, 2)
    frame = chrome.call("Page.getFrameTree")["frameTree"]["frame"]["id"]
    chrome.call(
        "Page.setDocumentContent", frameId=frame, html=terminal_page("onpar, in a terminal")
    )
    chrome.js("document.fonts.ready.then(() => document.fonts.load('20px GM')).then(() => 1)")
    film.dir.mkdir(parents=True, exist_ok=True)
    screen, badge, events = Screen(), 0, shell.events
    edges = [(t, "") for a, b, _ in shell.fast for t in (a, b)]  # the badge comes and goes
    merged = sorted([*events, *edges], key=lambda e: e[0])
    i = 0
    while i < len(merged):
        t = merged[i][0]
        # A thirtieth of a second is one picture.
        while i < len(merged) and merged[i][0] < t + 1 / FPS:
            screen.feed(merged[i][1])
            i += 1
        speed = next((n for a, b, n in shell.fast if a <= t < b), 0)
        chrome.js(f"document.getElementById('t').innerHTML={json.dumps(screen.html())}")
        if speed != badge:
            badge = speed
            chrome.js(
                f"(x=>{{x.textContent='waiting, sped up ×{speed}';"
                f"x.style.visibility='{'visible' if speed else 'hidden'}'}})"
                "(document.getElementById('x'))"
            )
        path = film.dir / f"{len(film.frames):05d}.jpg"
        chrome.shot(path)
        film.frames.append((t, path))
    film.fast, film.commands = shell.fast, shell.commands
    film.log = screen.text().splitlines()


# --------------------------------------------------------------------------- #
# The app: the real page, with a cursor drawn where the mouse is
# --------------------------------------------------------------------------- #

#: Runs before the page's own script. Draws on top; reads and changes nothing of the page.
OVERLAY = re.sub(
    "@(\\w+)@",
    lambda m: DARK[m[1]],
    """
(() => { if (window.__demo) return; const N='http://www.w3.org/2000/svg';
const make = () => {
  const c=document.createElementNS(N,'svg'); c.setAttribute('viewBox','0 0 28 28');
  c.setAttribute('aria-hidden','true');
  const p=document.createElementNS(N,'path');
  p.setAttribute('d','M4 2l18 11-8 2-4 8z'); p.setAttribute('fill','#fff');
  p.setAttribute('stroke','@bg@'); p.setAttribute('stroke-width','1.6'); c.append(p);
  const box=document.createElement('div'); box.popover='manual'; box.append(c);
  Object.assign(box.style,{position:'fixed',inset:'0 auto auto 0',margin:0,padding:0,border:0,
    background:'none',overflow:'visible',pointerEvents:'none',width:'30px',height:'30px',
    transform:'translate(720px,960px)'});
  Object.assign(c.style,{width:'30px',height:'30px',display:'block',stroke:'none',
    filter:'drop-shadow(0 2px 4px rgba(0,0,0,.5))'});
  const badge=document.createElement('div'); badge.popover='manual';
  Object.assign(badge.style,{position:'fixed',inset:'auto auto 18px 50%',margin:0,border:0,
    transform:'translateX(-50%)',padding:'8px 16px',borderRadius:'8px',background:'@amber@',
    color:'@bg@',font:'600 16px system-ui',pointerEvents:'none'});
  document.body.append(box,badge); box.showPopover();
  let top=null;
  const lift=()=>{const d=document.querySelector('dialog[open]');
    if(d!==top){top=d;box.hidePopover();box.showPopover()}};
  new MutationObserver(lift).observe(document.body,{subtree:true,attributeFilter:['open']});
  addEventListener('mousemove',e=>{lift();
    box.style.transform=`translate(${e.clientX-4}px,${e.clientY-2}px)`},true);
  addEventListener('mousedown',e=>{const r=document.createElement('div');
    Object.assign(r.style,{position:'absolute',left:'-16px',top:'-18px',width:'40px',height:'40px',
      borderRadius:'99px',border:'3px solid @accent@'}); box.append(r);
    r.animate([{transform:'scale(.2)',opacity:1},{transform:'scale(1.5)',opacity:0}],
      {duration:550,easing:'ease-out'}).onfinish=()=>r.remove()},true);
  window.__demo={fast:n=>{badge.textContent=n?`waiting, sped up ×${n}`:'';
    n?badge.showPopover():badge.hidePopover()}};
};
document.body ? make() : addEventListener('DOMContentLoaded',make); })()
""",
)

#: The element a step names: a CSS selector, or `tag:has text` as "button~Measure speed".
FIND = """(q=>{const [css,word]=q.split('~');
const seen=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
return [...document.querySelectorAll(css)].find(e=>seen(e)&&(!word||
(e.textContent+(e.getAttribute('aria-label')||'')).includes(word)))})"""


class App:
    """`onpar ui --app`, and a person using it."""

    def __init__(self, chrome: Chrome, env: dict[str, str], film: Film) -> None:
        self.chrome, self.film, self.rolling = chrome, film, False
        self.proc = subprocess.Popen(
            [str(VENV / "bin" / "onpar"), "ui", "--app"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=env, cwd=env["ONPAR_HOME"], text=True, start_new_session=True,
        )  # fmt: skip
        assert self.proc.stdout is not None
        doc = json.loads(self.proc.stdout.readline())
        assert doc["port"] not in RESERVED_PORTS, "the app took a reserved port"
        self._token = doc["url"].partition("token=")[2]
        self.x, self.y = 720.0, 880.0
        self.overlay = chrome.call("Page.addScriptToEvaluateOnNewDocument", source=OVERLAY)
        chrome.size(WIDTH, HEIGHT, 2)
        chrome.call("Page.navigate", url=doc["url"])
        self.until("document.querySelector('#disk table, #disk .empty')")
        time.sleep(0.6)

    # -- looking --------------------------------------------------------------- #

    def look(self) -> str:
        """Everything on screen, checked. Called often enough to see every state."""
        text = self.chrome.js("document.title+'\\n'+(document.body?.innerText||'')") or ""
        refuse_private(text, self.film.name, (self._token,))
        return text

    def read(self, css: str) -> str:
        """The text of an element, for the transcript."""
        found = self.chrome.js(f"{FIND}({json.dumps(css)})?.innerText||''")
        found = re.sub(r"(\d)(words|tokens|ms|GB)\b", r"\1 \2", found)  # set apart by a margin
        return re.sub(r"\s*\n\s*", "\n", found.strip())

    def until(self, condition: str, timeout: float = 60) -> None:
        end = time.time() + timeout
        while time.time() < end:
            if self.chrome.js(f"!!({condition})"):
                self.look()
                return
            self.look()
            time.sleep(0.1)
        raise SystemExit(f"{self.film.name}: the page never reached {condition}\n{self.look()}")

    def gone(self, css: str, timeout: float = 60) -> None:
        self.until(f"!{FIND}({json.dumps(css)})", timeout)

    def shows(self, css: str, timeout: float = 60) -> None:
        self.until(f"{FIND}({json.dumps(css)})", timeout)

    # -- doing ------------------------------------------------------------------ #

    def _mouse(self, kind: str, **more: Any) -> None:
        self.chrome.call("Input.dispatchMouseEvent", type=kind, x=self.x, y=self.y, **more)

    def to(self, css: str) -> None:
        """Move to an element, scrolling it into view first."""
        self.shows(css)
        where = f"{FIND}({json.dumps(css)})"
        # Below the fold: scroll as a wheel would, not in one jump.
        moved = self.chrome.js(
            f"(e=>{{const r=e.getBoundingClientRect();if(r.top>70&&"
            f"r.bottom<innerHeight-20)return 0;"
            f"e.scrollIntoView({{block:'center',behavior:'smooth'}});return 1}})({where})"
        )
        if moved:
            time.sleep(0.9)
        x, y, w, h = self.chrome.js(
            f"(r=>[r.x,r.y,r.width,r.height])({where}.getBoundingClientRect())"
        )
        ax, ay, bx, by = self.x, self.y, x + min(w / 2, 220), y + h / 2
        steps = max(12, min(36, int(((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 / 22)))
        for i in range(1, steps + 1):
            k = i / steps
            k = k * k * (3 - 2 * k)
            self.x, self.y = ax + (bx - ax) * k, ay + (by - ay) * k
            self._mouse("mouseMoved")
            time.sleep(1 / 60)

    def click(self, css: str, say: str) -> None:
        self.to(css)
        time.sleep(0.25)
        self.note(f"click: {say}")
        for kind in ("mousePressed", "mouseReleased"):
            self._mouse(kind, button="left", clickCount=1)
            time.sleep(0.06)
        self.look()

    def type(self, text: str) -> None:
        self.note(f"type: {text}")
        for ch in text:
            self.chrome.call("Input.insertText", text=ch)
            time.sleep(0.045)

    def enter(self) -> None:
        for kind in ("keyDown", "keyUp"):
            self.chrome.call(
                "Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter", text="\r",
                windowsVirtualKeyCode=13,
            )  # fmt: skip

    def aside(self) -> None:
        """Take the cursor off what a viewer is about to read."""
        self.to("#activity-title")

    def rest(self, seconds: float) -> None:
        """Hold still so a viewer can read."""
        end = time.time() + seconds
        while time.time() < end:
            self.look()
            time.sleep(0.2)

    def poster(self) -> None:
        self.film.poster = time.time()

    # -- recording ---------------------------------------------------------------- #

    def note(self, line: str) -> None:
        if self.rolling:
            at = time.time() - self.film.frames[0][0] if self.film.frames else 0
            self.film.log.append(f"[{at:5.1f} s] {line}")

    def saw(self, css: str) -> None:
        body = self.read(css)
        assert body, f"{self.film.name}: nothing on screen at {css!r}"
        self.note("on screen:")
        self.film.log += [f"          {ln}" for ln in body.splitlines()]

    @contextlib.contextmanager
    def faster(self, n: int) -> Iterator[None]:
        """Waiting inside this block is sped up, and says so on screen."""
        self.chrome.js(f"__demo.fast({n})")
        a = time.time()
        yield
        self.film.fast.append((a, time.time(), n))
        self.chrome.js("__demo.fast(0)")
        for _ in range(6):  # every second picture is kept, so one repaint could be lost
            self.y += 1
            self._mouse("mouseMoved")
            time.sleep(0.04)

    def roll(self) -> None:
        film = self.film
        film.dir.mkdir(parents=True, exist_ok=True)

        def on(method: str, p: dict[str, Any]) -> None:
            if method == "Page.screencastFrame":
                self.chrome.post("Page.screencastFrameAck", sessionId=p["sessionId"])
                path = film.dir / f"{len(film.frames):05d}.jpg"
                path.write_bytes(base64.b64decode(p["data"]))
                film.frames.append((p["metadata"]["timestamp"], path))

        self.chrome.on_event = on
        self.chrome.call(
            "Page.startScreencast", format="jpeg", quality=92,
            maxWidth=WIDTH * 2, maxHeight=HEIGHT * 2, everyNthFrame=2,
        )  # fmt: skip
        had, end = len(film.frames), time.time() + 10
        while len(film.frames) == had and time.time() < end:
            self.y -= 1  # a still page sends no picture until something moves
            self._mouse("mouseMoved")
            time.sleep(0.05)
        assert len(film.frames) > had, "Chrome sent no pictures"
        self.rolling = True

    @contextlib.contextmanager
    def held(self) -> Iterator[None]:
        """Hold the picture still. Filming draws on the same chip the model runs on."""
        time.sleep(0.15)  # the badge reaches the picture that is held
        self.cut()
        # A page that animates is drawn sixty times a second whether or not it is filmed.
        self.chrome.theme("dark", motion=False)
        try:
            yield
        finally:
            self.chrome.theme("dark")
            self.roll()

    def cut(self) -> None:
        self.film.end = time.time()
        self.chrome.call("Page.stopScreencast")
        self.rolling = False
        self.chrome.on_event = lambda method, params: None

    def close(self) -> None:
        """Closing its stdin is how the app is told to stop, engine included."""
        mine = tree(self.proc.pid)
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        stop(self.proc, mine)
        self.chrome.call(
            "Page.removeScriptToEvaluateOnNewDocument", identifier=self.overlay["identifier"]
        )
        self.chrome.call("Page.navigate", url="about:blank")


# --------------------------------------------------------------------------- #
# Processes: only what was started here, and none of it left behind
# --------------------------------------------------------------------------- #


def tree(pid: int) -> list[int]:
    """`pid` and everything under it."""
    out = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout
    kids: dict[int, list[int]] = {}
    for row in out.splitlines():
        child, parent = map(int, row.split())
        kids.setdefault(parent, []).append(child)
    found, at = [pid], 0
    while at < len(found):
        found += kids.get(found[at], [])
        at += 1
    return found


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def stop(proc: subprocess.Popen[Any], mine: list[int]) -> None:
    """Wait for `proc` to go; end by pid whatever of its own it left."""
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(20)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        left = [p for p in mine if alive(p)]
        for p in left:
            with contextlib.suppress(ProcessLookupError):
                os.kill(p, sig)
        if left:
            time.sleep(2)
        proc.poll()  # a child that has ended still answers to its pid until it is read
    left = [p for p in mine if alive(p)]
    assert not left, f"still running: {left}"


def free_port() -> int:
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            if (port := s.getsockname()[1]) not in RESERVED_PORTS:
                return port


def wait_for_quiet(limit: float = 0.65, timeout: float = 900) -> float:
    """onpar refuses to measure a busy machine, so a demo of measuring waits for a quiet one."""
    until = time.time() + timeout
    while (load := os.getloadavg()[0] / (os.cpu_count() or 1)) > limit:
        if time.time() > until:
            print(f"  still busy at {load:.2f} per core; recording anyway")
            break
        time.sleep(5)
    return round(load, 2)


# --------------------------------------------------------------------------- #
# The demos
# --------------------------------------------------------------------------- #

PROMPT = "Explain in three sentences why a small business might run AI on its own computer."


def _row(screen: str, label: str) -> str:
    """The number of the menu row carrying `label`, in the menu shown last."""
    plain = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", screen)
    found = re.findall(rf"(\d+)\s+{re.escape(label)}", plain)
    assert found, f"no menu row says {label!r}"
    return found[-1]


def start(chrome: Chrome, film: Film, env: dict[str, str]) -> None:
    sh = Shell(env, scratch("start"))
    try:
        time.sleep(0.8)
        sh.commands.append("onpar")
        sh.type("onpar", r"› $")
        time.sleep(3.5)
        sh.type("1", r"What next\?[\s\S]*› $")
        film.poster = time.time()
        time.sleep(8)
        # Rows are found by their label: the menu gains rows between releases.
        sh.type(_row(sh.said(), "Show me the working"), r"What next\?[\s\S]*› $")
        time.sleep(6)
        sh.type(_row(sh.said(), "Quit"))
        time.sleep(1.5)
        film.end = time.time()
    finally:
        sh.close()
    film_terminal(chrome, film, sh)


def fit_explain(chrome: Chrome, film: Film, env: dict[str, str]) -> None:
    sh = Shell(env, scratch("fit"))
    try:
        time.sleep(0.8)
        sh.run("onpar fit --context 32k --concurrency 8 --quiet")
        time.sleep(8)
        sh.run("clear")
        sh.commands.pop()
        sh.run("onpar fit --explain qwen3-30b-a3b --context 32k --concurrency 8")
        film.poster = time.time()
        time.sleep(11)
        film.end = time.time()
    finally:
        sh.close()
    film_terminal(chrome, film, sh)


def app_agents(chrome: Chrome, film: Film, env: dict[str, str]) -> None:
    app = App(chrome, env, film)
    try:
        app.roll()
        app.rest(1.6)
        app.click("#goal", "the question box")
        app.type("a helpdesk assistant for 20 people")
        time.sleep(0.4)
        app.click("#plan-it", "Plan it")
        app.shows("#result .card", 60)
        app.rest(2.2)
        app.saw("#agents")
        app.saw("#result .split")
        app.poster()
        app.rest(4)
        app.click("#agents [data-role=critic] button~Why", "Why, on the Critic")
        app.shows("#sheet[open]")
        app.rest(5)
        app.saw("#sheet-body")
        app.click("#sheet-close", "Close")
        app.click("#agents [data-role=scout] button~Why", "Why, on the Scout")
        app.shows("#sheet[open]")
        app.rest(4.5)
        app.click("#sheet-close", "Close")
        app.rest(1.5)
        app.cut()
    finally:
        app.close()


def app_run_measure(chrome: Chrome, film: Film, env: dict[str, str]) -> None:
    film.facts["load_per_core_before"] = wait_for_quiet()
    app = App(chrome, env, film)
    try:
        app.roll()
        app.rest(1.4)
        app.click("#disk button~Choose Llama 3.1 8B", "Choose, beside Llama 3.1 8B")
        app.rest(2.2)
        app.click("#start", "Start Llama 3.1 8B")
        app.shows("#stop:not([disabled])", 30)
        app.shows("#lamp~Llama", 180)
        app.rest(2.5)
        app.saw("#running")
        app.click("nav [data-go=optimize]", "Optimize")
        app.rest(1.5)
        film.setup.append(
            "the picture is held still while the app times the model, so that filming does not "
            "disturb it"
        )
        # A refused result says to measure again, so the demo does, once, and shows both.
        tries: list[dict[str, Any]] = []
        for button in ("Measure speed", "Measure again"):
            app.chrome.theme("dark", motion=False)
            app.click("#measure", button)
            with app.faster(6):
                with app.held():
                    time.sleep(20)  # five replies take about eight seconds
                app.aside()
                app.gone("#measured .skel", 180)
                app.shows("#measured .versus", 180)
            app.poster()
            app.rest(6)
            app.saw("#measured")
            tries.append(
                app.chrome.js(
                    "(m=>({predicted_tok_s:m.roofline_tokens_per_sec,"
                    "seen_tok_s:m.median_tokens_per_sec,usable:m.measured,"
                    "samples:m.samples.length,first_token_ms:m.ttft_ms}))(now.measurement)"
                )
            )
            if tries[-1]["usable"]:
                break
        film.facts["timings"] = tries
        app.click("#stop, nav [data-go=deploy]", "Deploy")
        app.click("#stop", "Stop")
        app.shows("#lamp~Nothing running", 60)
        app.rest(1.5)
        app.cut()
    finally:
        app.close()


def app_use(chrome: Chrome, film: Film, env: dict[str, str]) -> None:
    app = App(chrome, env, film)
    try:
        # The start is the other demo's subject, so it happens before this one rolls.
        app.click("#disk button~Choose Llama 3.1 8B", "")
        app.click("#start", "")
        app.shows("#lamp~Llama", 180)
        film.setup.append("Llama 3.1 8B was started in the app before the recording began")
        app.click("nav [data-go=home]", "")
        app.rest(7)  # the start's own notices leave
        app.roll()
        app.rest(1.2)
        app.click("nav [data-go=use]", "Use")
        app.rest(1.2)
        app.click("#prompt", "the prompt box")
        app.type(PROMPT)
        time.sleep(0.4)
        app.click("#send", "Send")
        app.aside()
        app.shows("#talk .figs", 120)
        app.rest(5)
        app.saw("#talk")
        app.poster()
        app.click("#prompt", "the prompt box")
        app.type("Now say it in one sentence, for a shop owner.")
        app.click("#send", "Send")
        app.aside()
        app.until("document.querySelectorAll('#talk .figs').length===2", 120)
        app.rest(5)
        app.saw("#talk .turn:last-child")
        app.cut()
    finally:
        app.close()


def prove(chrome: Chrome, film: Film, env: dict[str, str]) -> None:
    cwd = scratch("prove")
    port = free_port()
    serve = ["onpar", "run", "qwen3-30b-a3b", "--structured-output", "--port", str(port)]
    log = (cwd / "engine.log").open("w+")
    engine = subprocess.Popen(
        [str(VENV / "bin" / serve[0]), *serve[1:]],
        stdout=log, stderr=log, env=env, cwd=cwd, start_new_session=True,
    )  # fmt: skip
    try:
        until = time.time() + 400
        while "READY" not in (said := (cwd / "engine.log").read_text()).upper():
            if engine.poll() is not None or time.time() > until:
                raise SystemExit(f"the candidate did not start: {said[-600:]}")
            time.sleep(1)
        film.setup.append(f"served first, in another terminal: {' '.join(serve)}")
        # The scripted requests are in onpar's usual home, and distill looks for their key there.
        sh = Shell({k: v for k, v in env.items() if k != "ONPAR_HOME"}, cwd)
        try:
            time.sleep(0.6)
            sh.run("onpar distill --capture ~/.onpar/captures.log --out evalset.json")
            items = json.loads((cwd / "evalset.json").read_text())["items"]
            by_hand = refuse_foreign_traffic(items)
            time.sleep(6)
            sh.run("clear")
            sh.commands.pop()
            sh.run(
                f"onpar prove evalset.json --candidate-endpoint http://127.0.0.1:{port}/v1 "
                f"--candidate qwen3-30b-a3b --candidate-model {QWEN_SERVED} "
                "--incumbent gpt-4o-mini --collect-workers 4 --out receipt.json",
                timeout=900,
                faster=12,
            )
            time.sleep(5)
            sh.run("clear")
            sh.commands.pop()
            sh.run("onpar receipt receipt.json")
            film.poster = time.time() + 1
            time.sleep(10)
            film.end = time.time()
        finally:
            sh.close()
        if any(text in sh.said() for text in by_hand):
            raise SystemExit("a request that was not scripted is readable in this recording")
        body = json.loads((cwd / "receipt.json").read_text())["receipt"]
        film.facts |= {
            "requests_replayed": len(items),
            "requests_scripted": len(items) - len(by_hand),
            "proven_tasks": len(body["proven"]),
            "unproven_tasks": len(body["unproven"]) + len(body.get("regret") or []),
        }
    finally:
        mine = tree(engine.pid)
        engine.send_signal(signal.SIGINT)
        stop(engine, mine)
        log.close()
    film_terminal(chrome, film, sh)


def refuse_foreign_traffic(items: list[dict[str, Any]]) -> list[str]:
    """Only the scripted requests may be filmed. Anyone else's traffic is private.

    One short test message was sent by hand on the day the script ran. It is allowed,
    returned so that the recording can be checked for it, and counted out loud.
    """
    story = (ROOT / "tools" / "story_traffic.py").read_text()
    firsts = [item["messages"][0]["content"] for item in items]
    # The script wraps long strings, so its opening words are what is looked for.
    other = [text for text in firsts if text[:40] not in story]
    if len(other) > 1 or any(len(text) > 20 for text in other):
        raise SystemExit("captures.log holds requests tools/story_traffic.py did not send")
    return other


@dataclass(frozen=True)
class Demo:
    name: str
    title: str
    about: str
    model: str
    act: Callable[[Chrome, Film, dict[str, str]], None]
    commands: tuple[str, ...] = ()  # for the app demos; a terminal demo's are what it typed


DEMOS = (
    Demo("start", "Ask for something, get a plan",
         "Type onpar and pick a goal. Four agents plan it for this computer and say what is "
         "not proven. Nothing is downloaded or started.",
         "none was run", start),
    Demo("app-agents", "The same thing with buttons",
         "Type a goal in the app. Each agent shows its result, and Why opens the values "
         "behind it.",
         "none was run", app_agents, ("onpar ui",)),
    Demo("app-run-measure", "Start a model, then time it",
         "The app starts a model that is already on this computer, times five replies and sets "
         "the result beside its own estimate.",
         LLAMA, app_run_measure,
         ("onpar ui",)),
    Demo("app-use", "Send it a prompt",
         "The model answers on the test bench as you watch. Each reply shows how long the first "
         "word took and how fast the rest came.",
         LLAMA, app_use, ("onpar ui",)),
    Demo("fit-explain", "See the arithmetic",
         "onpar lists what fits this computer, then opens one model and shows every sum behind "
         "its memory and speed estimate.",
         "none was run", fit_explain),
    Demo("prove", "Test it against the paid model",
         "197 test requests, answered earlier by gpt-4o-mini, are asked again of an open model "
         "running here. A script wrote 196 of them. The receipt says which kinds of work are "
         "proven and which are not.",
         "Qwen3 30B-A3B, 8-bit, on llama.cpp, against recorded gpt-4o-mini replies", prove),
)  # fmt: skip


# --------------------------------------------------------------------------- #
# Running them
# --------------------------------------------------------------------------- #


def scratch(name: str) -> pathlib.Path:
    path = WORK / "cwd" / name
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    return path


def prepare() -> dict[str, str]:
    """This checkout's onpar in its own environment, with none of the user's onpar state."""
    if not (VENV / "bin" / "onpar-gateway").exists():
        print("building onpar from this checkout")
        env = os.environ | {"CARGO_TARGET_DIR": str(WORK / "target")}
        subprocess.run(["uv", "venv", "-q", "--clear", "--python", "3.13", VENV], check=True)
        python = f"--python={VENV}/bin/python"
        packages = ["-e", ".", "./onpar-py", "./onpar-gateway"]
        subprocess.run(["uv", "pip", "install", "-q", python, *packages],
                       check=True, cwd=ROOT, env=env)  # fmt: skip
    # A film shows what a person sees, so the recorder must not look like a coding agent.
    agent = ("CLAUDE", "GEMINI_CLI", "CURSOR_AGENT", "CODEX_", "OPENCODE", "COPILOT_CLI")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("ONPAR_", "HF_", *agent))}
    clean.pop("NO_COLOR", None)
    return clean | {
        "PATH": f"{VENV / 'bin'}:{os.environ['PATH']}",
        "ONPAR_HOME": str(scratch("home")),
        "XDG_CONFIG_HOME": str(scratch("config")),
        "XDG_STATE_HOME": str(scratch("state")),
        "HF_HUB_OFFLINE": "1",
        # python.org's Python does not look where macOS keeps its certificates.
        **({"SSL_CERT_FILE": MAC_CERTS} if os.path.exists(MAC_CERTS) else {}),
    }


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def machine() -> str:
    code = "from onpar.hardware import detect as d;h=d();print(f'{h.name}, {h.total_gb:.0f} GB')"
    out = subprocess.run([VENV / "bin" / "python", "-c", code], capture_output=True, text=True)
    name = out.stdout.strip()
    return f"Apple {name}" if sys.platform == "darwin" else name


BUSY = (
    " When the replies disagree too much, or the Mac is busy, onpar refuses to call its own "
    "number a measurement. That happens here."
)


def record(demo: Demo, chrome: Chrome, env: dict[str, str]) -> dict[str, Any]:
    film = Film(demo.name)
    shutil.rmtree(film.dir, ignore_errors=True)
    demo.act(chrome, film, env)
    refuse_private("\n".join([*film.log, *film.commands, *film.setup]), demo.name)
    print(f"  {demo.name}: {len(film.frames)} pictures, encoding", flush=True)
    made = encode(film)
    shutil.rmtree(film.dir)
    version = (VENV / "bin" / "onpar").exists() and subprocess.run(
        [VENV / "bin" / "onpar", "version"], capture_output=True, text=True
    ).stdout.split()[1]
    # The app may decline to call its own figure a measurement, and then the page says so.
    refused = any(not t["usable"] for t in film.facts.get("timings", []))
    entry: dict[str, Any] = {
        "name": demo.name,
        "title": demo.title,
        "about": demo.about + (BUSY if refused else ""),
        "date": datetime.datetime.now(datetime.UTC).date().isoformat(),
        "hardware": machine(),
        "onpar": version,
        "commit": git("rev-parse", "--short", "HEAD")
        + (" with local changes" if git("status", "--porcelain", "--", "src") else ""),
        "model": demo.model,
        "seconds": made["seconds"],
        "commands": list(demo.commands or film.commands),
        "before_recording": film.setup,
        "sped_up": [
            {
                "from_s": round(film.played(a), 1),
                "to_s": round(film.played(b), 1),
                "times": n,
                "real_seconds": round(b - a, 1),
            }
            for a, b, n in film.fast
        ],
        "facts": film.facts,
        "bytes": made["bytes"],
    }
    TEXT.mkdir(parents=True, exist_ok=True)
    head = [
        f"# {demo.title}",
        f"# recorded {entry['date']} on {entry['hardware']} · onpar {version} · "
        f"commit {entry['commit']} · {made['seconds']} s",
        *(f"# before recording: {s}" for s in film.setup),
        *(f"# waiting sped up x{n}: {b - a:.1f} s of real time" for a, b, n in film.fast),
        "",
    ]
    text = "\n".join([*head, *(ln.rstrip() for ln in film.log)]).rstrip() + "\n"
    refuse_private(text, demo.name)
    (TEXT / f"{demo.name}.txt").write_text(text)
    return entry


def check() -> int:
    """Whether what is published is whole: every demo, every file, nothing private."""
    rows = {r["name"]: r for r in json.loads(MANIFEST.read_text())["demos"]}
    wrong = [f"{d.name}: not in the manifest" for d in DEMOS if d.name not in rows]
    for name, row in rows.items():
        for ext, size in row["bytes"].items():
            path = MEDIA / f"{name}.{ext}"
            if not path.is_file() or path.stat().st_size != size:
                wrong.append(f"{path.name}: missing, or not the file the manifest describes")
        text = TEXT / f"{name}.txt"
        if not text.is_file():
            wrong.append(f"{text.name}: missing")
        else:
            refuse_private(text.read_text(), text.name)
    refuse_private(MANIFEST.read_text(), MANIFEST.name)
    print("\n".join(wrong) or f"demos: {len(rows)} recordings, all whole")
    return 1 if wrong else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Record the onpar demos from real runs.")
    ap.add_argument("--all", action="store_true", help="record every demo")
    ap.add_argument("--only", action="append", choices=[d.name for d in DEMOS], default=[])
    ap.add_argument("--check", action="store_true", help="check the published files")
    args = ap.parse_args()
    if args.check:
        return check()
    todo = [d for d in DEMOS if args.all or d.name in args.only]
    if not todo:
        ap.error("pass --all, --only NAME or --check")
    for tool in ("ffmpeg", "uv", "bash"):
        if not shutil.which(tool):
            raise SystemExit(f"{tool} is not installed (on a Mac: brew install {tool})")
    WORK.mkdir(parents=True, exist_ok=True)
    env = prepare()
    old = json.loads(MANIFEST.read_text())["demos"] if MANIFEST.exists() else []
    rows = {r["name"]: r for r in old}
    chrome = Chrome()
    try:
        for demo in todo:
            print(f"recording {demo.name}", flush=True)
            rows[demo.name] = record(demo, chrome, env)
            doc = {"demos": [rows[d.name] for d in DEMOS if d.name in rows]}
            TEXT.mkdir(parents=True, exist_ok=True)
            MANIFEST.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
            row = rows[demo.name]
            print(f"  {row['seconds']} s, mp4 {row['bytes']['mp4']:,}, gif {row['bytes']['gif']:,}")
    finally:
        chrome.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
