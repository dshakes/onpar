def _detect_version() -> str:
    """The installed version, or the source tree's if this is not installed.

    Metadata first: that is what the user actually has. The pyproject fallback
    exists because the repo is normally run with `PYTHONPATH=src`, where no
    distribution is installed and `PackageNotFoundError` would otherwise make
    `--version` fail for every developer.

    The distribution, the command and the import are all `onpar`.
    """
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("onpar")
    except PackageNotFoundError:
        pass
    import re
    from pathlib import Path

    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    try:
        m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"), re.M)
    except OSError:
        return "unknown"
    return m.group(1) if m else "unknown"


def __getattr__(name: str) -> str:
    # PEP 562: importlib.metadata costs ~15 ms, so resolve on first use, not at import.
    if name == "__version__":
        global __version__
        __version__ = _detect_version()
        return __version__
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
