"""Operator review of recommended settings (outcome ``pending_review``)."""

from __future__ import annotations

from typing import Any

from core.defaults.facts import Facts
from core.defaults.ledger import Ledger
from core.defaults.rules import Rule


class NotPending(LookupError):
    """No pending recommendation has this rule id."""


def list_pending(rules: list[Rule], ledger: Ledger) -> list[dict[str, Any]]:
    """Rule ids carry the UI text (i18n); the API returns data only."""
    by_id = {rule.id: rule for rule in rules}
    items = []
    for rule_id, entry in sorted(ledger.rules().items()):
        rule = by_id.get(rule_id)
        if rule is None or entry.get("outcome") != "pending_review":
            continue
        items.append(
            {
                "id": rule_id,
                "target": rule.target,
                "risk": rule.risk,
                "current": entry.get("current"),
                "recommended": entry.get("desired"),
            }
        )
    return items


def _pending(
    rules: list[Rule], ledger: Ledger, rule_id: str
) -> tuple[Rule, dict[str, Any]]:
    entry = ledger.get(rule_id)
    rule = next((r for r in rules if r.id == rule_id), None)
    if rule is None or not entry or entry.get("outcome") != "pending_review":
        raise NotPending(rule_id)
    return rule, entry


def apply_pending(
    facts: Facts, rules: list[Rule], ledger: Ledger, rule_id: str
) -> None:
    rule, entry = _pending(rules, ledger, rule_id)
    if not facts.answering(rule.target):
        raise RuntimeError("target app is not running")
    desired = rule.desired(facts)
    rule.apply(facts, desired)
    ledger.record(
        rule_id,
        version=entry.get("version", rule.version),
        fingerprint=entry.get("fingerprint"),
        outcome="applied",
        desired=desired,
    )


def dismiss_pending(rules: list[Rule], ledger: Ledger, rule_id: str) -> None:
    _, entry = _pending(rules, ledger, rule_id)
    ledger.record(
        rule_id,
        version=entry.get("version", 1),
        fingerprint=entry.get("fingerprint"),
        outcome="declined",
    )
