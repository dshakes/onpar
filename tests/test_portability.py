"""What must hold on Windows, checked from any system."""

from __future__ import annotations

import ast
import io
import sys
from pathlib import Path

import pytest

from onpar import app, hardware, launch, term

SRC = Path(__file__).resolve().parents[1] / "src" / "onpar"


def _text_io_without_encoding(tree: ast.AST) -> list[int]:
    """Lines that read or write text in whatever the machine's code page is."""
    lines = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call) or any(k.arg in ("encoding", None) for k in n.keywords):
            continue
        f = n.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        if name == "read_text" and not n.args or name == "write_text" and len(n.args) == 1:
            lines.append(n.lineno)
        elif name == "open":
            if isinstance(f, ast.Name):
                mode = n.args[1] if len(n.args) > 1 else None
            elif getattr(f.value, "id", "") in ("os", "OPENER", "opener", "webbrowser"):
                continue
            else:
                mode = n.args[0] if n.args else None
            mode = next((k.value for k in n.keywords if k.arg == "mode"), mode)
            if mode is None or isinstance(mode, ast.Constant) and "b" not in str(mode.value):
                lines.append(n.lineno)
    return lines


def test_every_text_file_is_opened_with_an_encoding() -> None:
    assert _text_io_without_encoding(ast.parse("p.read_text(); open(p); p.open('w')")) == [1] * 3
    found = [
        f"{path.relative_to(SRC)}:{line}"
        for path in SRC.rglob("*.py")
        for line in _text_io_without_encoding(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert not found, f"add encoding='utf-8' at {found}"


def test_windows_refuses_to_start_a_model_before_spawning(monkeypatch) -> None:
    assert launch.CAN_START is (sys.platform != "win32")
    monkeypatch.setattr(launch, "CAN_START", False)
    monkeypatch.setattr(launch.subprocess, "Popen", lambda *a, **k: pytest.fail("spawned"))
    with pytest.raises(RuntimeError, match="WSL"):
        launch.serve(None)  # type: ignore[arg-type]  # refused before the plan is read
    session = app.Session(
        hardware.Hardware("cpu", "x86", 64 * hardware.GB, 40 * hardware.GB, None, 8)
    )
    with pytest.raises(app.Conflict, match="WSL"):
        session.deploy({"model": "llama-3.1-8b"})
    assert session.state == "stopped" and not session.ledger.entries


def test_a_cp1252_pipe_can_take_what_onpar_prints(monkeypatch) -> None:
    pytest.importorskip("ctypes")
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    if sys.platform != "win32":  # the console calls exist only there
        import ctypes

        class Kernel32:
            def GetStdHandle(self, which: int) -> int:
                return which

            def GetConsoleMode(self, handle: int, mode: object) -> int:
                return 0  # a pipe, not a console

        monkeypatch.setattr(ctypes, "windll", type("W", (), {"kernel32": Kernel32()}), False)
        monkeypatch.setattr(sys, "platform", "win32")
    term.prepare_console()
    print(term.BRAND + " ✓", flush=True)
    assert raw.getvalue().decode("utf-8").startswith("≡ ✓")


def test_windows_memory_is_read_only_on_windows() -> None:
    got = hardware._windows_memory()
    assert got > 2**30 if sys.platform == "win32" else got == 0
