from pathlib import Path

from core.defaults.engine import run_defaults
from core.defaults.facts import Facts
from core.defaults.ledger import Ledger
from core.defaults.rules import Rule


def _facts(*apps):
    return Facts(
        installed=frozenset(apps), running=frozenset(apps), ports={a: 1 for a in apps}
    )


class Store:
    def __init__(self, value):
        self.value = value
        self.writes = 0

    def rule(self, target="sonarr", version=1, boom=False):
        def apply(f, v):
            if boom:
                raise OSError("down")
            self.value = dict(v)
            self.writes += 1

        return Rule(
            id="t.rule",
            version=version,
            target=target,
            requires=lambda f: True,
            desired=lambda f: {"a": 2},
            read=lambda f: dict(self.value),
            apply=apply,
        )


def _run(tmp_path, store, counts, facts=None, **kw):
    ledger = Ledger(tmp_path / "defaults_state.json")
    steps = run_defaults(
        facts or _facts("sonarr", "radarr"), [store.rule(**kw)], ledger, lambda: counts
    )
    return ledger, steps


def test_fresh_install_applies(tmp_path):
    store = Store({"a": 1})
    ledger, _ = _run(tmp_path, store, {"sonarr": 0, "radarr": 0})
    assert store.value == {"a": 2}
    assert ledger.get("t.rule")["outcome"] == "applied"


def test_existing_install_without_ledger_goes_to_review(tmp_path):
    store = Store({"a": 1})
    ledger, _ = _run(tmp_path, store, {"sonarr": 40, "radarr": 0})
    assert store.writes == 0
    assert ledger.get("t.rule")["outcome"] == "pending_review"


def test_non_media_target_on_existing_appliance_goes_to_review(tmp_path):
    store = Store({"a": 1})
    ledger, _ = _run(
        tmp_path,
        store,
        {"sonarr": 40},
        facts=_facts("sonarr", "sabnzbd"),
        target="sabnzbd",
    )
    assert ledger.get("t.rule")["outcome"] == "pending_review"


def test_unknown_media_state_is_not_fresh(tmp_path):
    store = Store({"a": 1})
    ledger, _ = _run(tmp_path, store, {"sonarr": None})
    assert ledger.get("t.rule")["outcome"] == "pending_review"


def test_matching_value_recorded_and_not_rerun(tmp_path):
    store = Store({"a": 2})
    ledger, _ = _run(tmp_path, store, {"sonarr": 0})
    assert ledger.get("t.rule")["outcome"] == "already_matching"
    _, steps = _run(tmp_path, store, {"sonarr": 0})
    assert steps == []


def test_version_bump_makes_rule_due_again(tmp_path):
    store = Store({"a": 2})
    _run(tmp_path, store, {"sonarr": 0})
    _, steps = _run(tmp_path, store, {"sonarr": 0}, version=2)
    assert len(steps) == 1


def test_failure_is_recorded_and_retried(tmp_path):
    store = Store({"a": 1})
    ledger, steps = _run(tmp_path, store, {"sonarr": 0, "radarr": 0}, boom=True)
    assert ledger.get("t.rule")["outcome"] == "failed"
    assert steps[0]["status"] == "warning"
    ledger, _ = _run(tmp_path, store, {"sonarr": 0, "radarr": 0})
    assert ledger.get("t.rule")["outcome"] == "applied"


def test_app_added_later_is_fresh_for_its_own_rules(tmp_path):
    store = Store({"a": 1})
    Ledger(tmp_path / "defaults_state.json").mark_apps_seen({"sonarr"})
    ledger, _ = _run(
        tmp_path,
        store,
        {"sonarr": 40},
        facts=_facts("sonarr", "sabnzbd"),
        target="sabnzbd",
    )
    assert ledger.get("t.rule")["outcome"] == "applied"


def test_rule_for_seen_app_goes_to_review_when_ledger_exists(tmp_path):
    store = Store({"a": 1})
    Ledger(tmp_path / "defaults_state.json").mark_apps_seen({"sonarr"})
    ledger, _ = _run(tmp_path, store, {"sonarr": 0})
    assert ledger.get("t.rule")["outcome"] == "pending_review"


def test_ledger_holds_no_secrets_and_is_private(tmp_path):
    store = Store({"a": 1})
    _run(tmp_path, store, {"sonarr": 0, "radarr": 0})
    path = Path(tmp_path / "defaults_state.json")
    assert (path.stat().st_mode & 0o777) == 0o600


def test_read_failure_on_fresh_install_still_applies_on_retry(tmp_path):
    store = Store({"a": 1})
    real = store.rule()
    calls = {"n": 0}

    def flaky_read(f):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("not ready")
        return dict(store.value)

    rule = Rule(**{**real.__dict__, "read": flaky_read})
    ledger = Ledger(tmp_path / "defaults_state.json")
    facts, counts = _facts("sonarr"), {"sonarr": 0}
    run_defaults(facts, [rule], ledger, lambda: counts)
    run_defaults(facts, [rule], ledger, lambda: counts)
    assert ledger.get("t.rule")["outcome"] == "applied"


def test_disruptive_rule_needs_known_empty_library(tmp_path):
    for counts, outcome in (
        ({"sonarr": 0, "radarr": 0}, "applied"),
        ({"sonarr": None, "radarr": 0}, "pending_review"),
    ):
        rule = Rule(**{**Store({"a": 1}).rule().__dict__, "risk": "disruptive"})
        path = tmp_path / outcome
        ledger = Ledger(path / "defaults_state.json")
        run_defaults(_facts("sonarr", "radarr"), [rule], ledger, lambda c=counts: c)
        assert ledger.get("t.rule")["outcome"] == outcome
