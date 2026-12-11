"""iptables backend choice: legacy only when the default front end lacks the xtables matches."""

from __future__ import annotations

from subprocess import CompletedProcess

import pytest

from core import iptables_backend as ib


@pytest.fixture(autouse=True)
def _clear_cache():
    ib.iptables_binary.cache_clear()
    yield
    ib.iptables_binary.cache_clear()


def _setup(monkeypatch, *, present: dict[str, str], rc: dict[str, int]):
    monkeypatch.setattr(ib.shutil, "which", lambda name: present.get(name))
    monkeypatch.setattr(
        ib.subprocess,
        "run",
        lambda argv, **kw: CompletedProcess(argv, rc[argv[0]], "", ""),
    )


PATHS = {
    "iptables": "/usr/sbin/iptables",
    "iptables-legacy": "/usr/sbin/iptables-legacy",
}


def test_keeps_default_when_it_supports_the_owner_match(monkeypatch):
    _setup(
        monkeypatch,
        present=PATHS,
        rc={PATHS["iptables"]: 1, PATHS["iptables-legacy"]: 1},
    )
    assert ib.iptables_binary("iptables") == PATHS["iptables"]


def test_switches_to_legacy_when_default_rejects_the_match(monkeypatch):
    _setup(
        monkeypatch,
        present=PATHS,
        rc={PATHS["iptables"]: 2, PATHS["iptables-legacy"]: 1},
    )
    assert ib.iptables_binary("iptables") == PATHS["iptables-legacy"]


def test_keeps_default_when_legacy_fails_too(monkeypatch):
    _setup(
        monkeypatch,
        present=PATHS,
        rc={PATHS["iptables"]: 2, PATHS["iptables-legacy"]: 4},
    )
    assert ib.iptables_binary("iptables") == PATHS["iptables"]


def test_returns_default_without_a_legacy_binary(monkeypatch):
    _setup(monkeypatch, present={"iptables": PATHS["iptables"]}, rc={})
    assert ib.iptables_binary("iptables") == PATHS["iptables"]
    assert ib.iptables_binary("ip6tables") is None
