import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from core.defaults import review
from core.defaults.facts import Facts
from core.defaults.ledger import Ledger
from core.defaults.rules import Rule


def _rule(store):
    def apply(f, v):
        store.update(v)

    return Rule(
        id="t.rule",
        version=1,
        target="sonarr",
        requires=lambda f: True,
        desired=lambda f: {"a": 2},
        read=lambda f: dict(store),
        apply=apply,
    )


def _pending(tmp_path):
    ledger = Ledger(tmp_path / "defaults_state.json")
    ledger.record(
        "t.rule",
        version=1,
        fingerprint=None,
        outcome="pending_review",
        current={"a": 1},
        desired={"a": 2},
    )
    return ledger


FACTS = Facts(installed=frozenset({"sonarr"}), running=frozenset({"sonarr"}))


def test_list_apply_dismiss(tmp_path):
    store = {"a": 1}
    rules, ledger = [_rule(store)], _pending(tmp_path)
    assert review.list_pending(rules, ledger) == [
        {
            "id": "t.rule",
            "target": "sonarr",
            "risk": "safe",
            "current": {"a": 1},
            "recommended": {"a": 2},
        }
    ]
    review.apply_pending(FACTS, rules, ledger, "t.rule")
    assert store == {"a": 2} and ledger.get("t.rule")["outcome"] == "applied"
    assert review.list_pending(rules, ledger) == []
    with pytest.raises(review.NotPending):
        review.apply_pending(FACTS, rules, ledger, "t.rule")


def test_dismiss_is_final_and_failed_apply_stays_pending(tmp_path):
    store = {"a": 1}
    rules, ledger = [_rule(store)], _pending(tmp_path)
    with pytest.raises(RuntimeError):
        review.apply_pending(Facts(), rules, ledger, "t.rule")
    assert ledger.get("t.rule")["outcome"] == "pending_review"
    review.dismiss_pending(rules, ledger, "t.rule")
    assert ledger.get("t.rule")["outcome"] == "declined"
    assert ledger.is_due("t.rule", 1, None) is False


def test_recommendation_endpoints(signed_in, tmp_path, monkeypatch):
    from core.integrations.engine import integration_engine

    monkeypatch.setattr(integration_engine._settings, "config_dir", tmp_path)
    ledger = Ledger(tmp_path / "defaults_state.json")
    ledger.record(
        "neutarr.queue_limit",
        version=1,
        fingerprint=None,
        outcome="pending_review",
        current={"minimum_download_queue_size": 1},
        desired={"minimum_download_queue_size": 5},
    )
    client = TestClient(create_app())
    assert client.get("/api/integrations/recommendations").status_code in (401, 403)
    client.headers.update(signed_in(client))
    items = client.get("/api/integrations/recommendations").json()["items"]
    assert [i["id"] for i in items] == ["neutarr.queue_limit"]
    assert (
        client.post("/api/integrations/recommendations/nope/apply").status_code == 404
    )
    assert client.post(
        "/api/integrations/recommendations/neutarr.queue_limit/dismiss"
    ).json() == {"ok": True}
    assert client.get("/api/integrations/recommendations").json()["items"] == []
