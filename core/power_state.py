"""Process-wide quiet flag read by the background loops. No core imports."""

from __future__ import annotations

_quiet = False


def set_quiet(value: bool) -> None:
    global _quiet
    _quiet = bool(value)


def is_quiet() -> bool:
    return _quiet


def scaled(base: float, quiet: float) -> float:
    return quiet if _quiet else base
