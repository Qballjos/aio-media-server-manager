"""Ledger of applied defaults: one entry per rule, stored in ``defaults_state.json``."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from core.storage import read_text_nofollow, write_text_nofollow

FINAL_OUTCOMES = frozenset(
    {
        "applied",
        "already_matching",
        "skipped_user_value",
        "declined",
        "pending_review",
        "skipped",
    }
)
_lock = threading.RLock()


class Ledger:
    def __init__(self, path: Path):
        self.path = Path(path)

    def exists(self) -> bool:
        return self.path.is_file()

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(read_text_nofollow(self.path))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def rules(self) -> dict[str, dict[str, Any]]:
        rules = self._load().get("rules")
        return rules if isinstance(rules, dict) else {}

    def apps_seen(self) -> set[str]:
        seen = self._load().get("apps_seen")
        return {str(item) for item in seen} if isinstance(seen, list) else set()

    def get(self, rule_id: str) -> dict[str, Any] | None:
        entry = self.rules().get(rule_id)
        return entry if isinstance(entry, dict) else None

    def is_due(self, rule_id: str, version: int, fingerprint: str | None) -> bool:
        entry = self.get(rule_id)
        if entry is None:
            return True
        if entry.get("outcome") not in FINAL_OUTCOMES:
            return True  # failed rules retry on the next run
        return (
            entry.get("version") != version or entry.get("fingerprint") != fingerprint
        )

    def record(
        self,
        rule_id: str,
        *,
        version: int,
        fingerprint: str | None,
        outcome: str,
        detail: str = "",
        current: Any = None,
        desired: Any = None,
        fresh: bool | None = None,
    ) -> None:
        """Atomically store one outcome. Values only; callers never pass credentials."""
        with _lock:
            data = self._load()
            rules = data.setdefault("rules", {})
            rules[rule_id] = {
                "version": version,
                "fingerprint": fingerprint,
                "outcome": outcome,
                "applied_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "detail": detail[:300],
                **({"current": current} if current is not None else {}),
                **({"desired": desired} if desired is not None else {}),
                **({"fresh": fresh} if fresh is not None else {}),
            }
            self._save(data)

    def mark_apps_seen(self, apps: set[str]) -> None:
        with _lock:
            data = self._load()
            data["apps_seen"] = sorted(self.apps_seen() | apps)
            data.setdefault("rules", {})
            self._save(data)

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_text_nofollow(
            self.path, json.dumps(data, indent=2, sort_keys=True) + "\n", mode=0o600
        )
