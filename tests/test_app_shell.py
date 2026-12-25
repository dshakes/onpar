"""The macOS window is compiled when it can be, and is never a hard dependency."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from onpar import desktop

SHELL = Path(desktop.__file__).with_name("shell.swift")


def test_without_swiftc_the_browser_launcher_is_written(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(desktop.shutil, "which", lambda _: None)
    app = tmp_path / "onpar.app"
    exe = app / "Contents" / "MacOS" / "onpar"
    exe.parent.mkdir(parents=True)
    assert desktop._native_window(app, exe, sys.executable) is False
    assert not exe.exists()


def test_the_window_shows_only_the_loopback_server_and_stops_it_on_quit() -> None:
    src = SHELL.read_text()
    assert '"ui", "--app"' in src
    assert 'url.host == "127.0.0.1"' in src, "never a window onto another host"
    assert "hasPrefix(origin)" in src and "decisionHandler(.cancel)" in src
    assert "toServer.fileHandleForWriting.close()" in src, "quit must close the server's stdin"


@pytest.mark.skipif(
    sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs macOS swiftc"
)
def test_the_window_compiles_into_the_bundle(tmp_path) -> None:
    launcher = desktop.install(target=tmp_path, python=sys.executable)
    exe = launcher.path / "Contents" / "MacOS" / "onpar"
    assert exe.read_bytes()[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"), "a Mach-O binary"
    assert (launcher.path / "Contents" / "Resources" / "python").read_text().strip() == (
        sys.executable
    )
