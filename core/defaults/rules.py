"""Rule type for best-practice defaults."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal

from core.defaults.facts import Facts


@dataclass(frozen=True)
class Rule:
    id: str
    version: int
    target: str
    requires: Callable[[Facts], bool]
    desired: Callable[[Facts], dict[str, Any]]
    read: Callable[[Facts], dict[str, Any]]
    apply: Callable[[Facts, dict[str, Any]], None]
    risk: Literal["safe", "disruptive"] = "safe"
    fingerprint: Callable[[Facts], str] | None = None
