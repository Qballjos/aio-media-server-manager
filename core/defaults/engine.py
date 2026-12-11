"""Evaluate defaults rules against a facts snapshot and the ledger."""

from __future__ import annotations

import logging
from typing import Any, Callable

from core.defaults.facts import Facts
from core.defaults.ledger import Ledger
from core.defaults.rules import Rule
from core.integrations.arr_app import ConfigUnsupported

logger = logging.getLogger(__name__)


def is_fresh(
    facts: Facts, ledger: Ledger, rule: Rule, media_counts: dict[str, int | None]
) -> bool:
    """Positive evidence only: unknown media state counts as an existing install."""
    if ledger.exists():
        # App added later: fresh for its own rules, but only if it holds no media.
        fresh = rule.target not in ledger.apps_seen()
    else:
        counts = [media_counts.get(app) for app in ("sonarr", "radarr")]
        fresh = all(c == 0 for c in counts if c is not None) and any(
            c == 0 for c in counts
        )
    if not fresh:
        return False
    # Disruptive rules need a known empty library; an unreadable count is not empty.
    return media_counts.get(rule.target) == 0 if rule.risk == "disruptive" else True


def _matches(current: dict[str, Any], desired: dict[str, Any]) -> bool:
    return all(current.get(k) == v for k, v in desired.items())


def _step(rule: Rule, status: str, detail: str) -> dict[str, Any]:
    return {
        "target": rule.target,
        "action": f"default:{rule.id}",
        "status": status,
        "detail": detail,
    }


def run_defaults(
    facts: Facts,
    rules: list[Rule],
    ledger: Ledger,
    media_counts: Callable[[], dict[str, int | None]],
) -> list[dict[str, Any]]:
    """One wiring phase. A rule failure never raises; it is recorded and retried."""
    steps: list[dict[str, Any]] = []
    counts: dict[str, int | None] | None = None
    for rule in rules:
        fresh = False
        try:
            if not (rule.requires(facts) and facts.answering(rule.target)):
                continue
            fp = rule.fingerprint(facts) if rule.fingerprint else None
            if not ledger.is_due(rule.id, rule.version, fp):
                continue
            if counts is None:
                counts = media_counts()
            prev = ledger.get(rule.id) or {}
            fresh = (
                prev.get("outcome") == "failed" and bool(prev.get("fresh"))
            ) or is_fresh(facts, ledger, rule, counts)
            desired = rule.desired(facts)
            current = rule.read(facts)
            if _matches(current, desired):
                ledger.record(
                    rule.id,
                    version=rule.version,
                    fingerprint=fp,
                    outcome="already_matching",
                )
                steps.append(_step(rule, "success", "already matching"))
                continue
            if fresh:
                rule.apply(facts, desired)
                ledger.record(
                    rule.id,
                    version=rule.version,
                    fingerprint=fp,
                    outcome="applied",
                    desired=desired,
                )
                steps.append(_step(rule, "success", "applied"))
            else:
                ledger.record(
                    rule.id,
                    version=rule.version,
                    fingerprint=fp,
                    outcome="pending_review",
                    current=current,
                    desired=desired,
                )
                steps.append(_step(rule, "success", "recommended; waiting for review"))
        except ConfigUnsupported as exc:
            ledger.record(
                rule.id,
                version=rule.version,
                fingerprint=None,
                outcome="skipped",
                detail=str(exc),
            )
            steps.append(_step(rule, "skipped", str(exc)))
        except Exception as exc:
            logger.debug("Default %s failed: %s", rule.id, exc)
            ledger.record(
                rule.id,
                version=rule.version,
                fingerprint=None,
                outcome="failed",
                detail=type(exc).__name__,
                fresh=fresh,
            )
            steps.append(_step(rule, "warning", f"{type(exc).__name__}; will retry"))
    ledger.mark_apps_seen(set(facts.installed))
    return steps
