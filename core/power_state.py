"""Process-wide quiet and window flags read by the background loops. No core imports."""

from __future__ import annotations

_quiet = False
_window = False


def set_quiet(value: bool) -> None:
    global _quiet
    _quiet = bool(value)


def is_quiet() -> bool:
    return _quiet


def set_window(value: bool) -> None:
    global _window
    _window = bool(value)


def window_active() -> bool:
    return _window


def scaled(base: float, quiet: float) -> float:
    return quiet if _quiet else base
