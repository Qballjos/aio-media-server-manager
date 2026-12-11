import hashlib
import json
from pathlib import Path

import pytest

from applications import shelfmark_mirrors


@pytest.fixture
def shared_login(monkeypatch):
    monkeypatch.setattr(
        "core.shared_credentials.shared_admin_credentials",
        lambda: ("amm", "SharedPass123!"),
    )


def _security(config_dir: Path) -> dict:
    return json.loads(
        (config_dir / "plugins" / "security.json").read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("existing", [None, {"AUTH_METHOD": "none"}])
def test_open_shelfmark_gets_the_shared_login(tmp_path: Path, shared_login, existing):
    if existing:
        (tmp_path / "plugins").mkdir()
        (tmp_path / "plugins" / "security.json").write_text(
            json.dumps(existing), encoding="utf-8"
        )

    shelfmark_mirrors.require_shelfmark_login(tmp_path)

    data = _security(tmp_path)
    assert data["AUTH_METHOD"] == "builtin"
    assert data["BUILTIN_USERNAME"] == "amm"
    assert "SharedPass123!" not in json.dumps(data)
    # Werkzeug's format, which Shelfmark verifies against.
    method, salt, digest = data["BUILTIN_PASSWORD_HASH"].split("$")
    _, algorithm, rounds = method.split(":")
    assert (
        hashlib.pbkdf2_hmac(
            algorithm, b"SharedPass123!", salt.encode(), int(rounds)
        ).hex()
        == digest
    )


@pytest.mark.parametrize("method", ["builtin", "oidc", "proxy", "cwa"])
def test_operator_chosen_login_is_left_alone(tmp_path: Path, shared_login, method):
    (tmp_path / "plugins").mkdir()
    path = tmp_path / "plugins" / "security.json"
    path.write_text(json.dumps({"AUTH_METHOD": method}), encoding="utf-8")

    shelfmark_mirrors.require_shelfmark_login(tmp_path)

    assert _security(tmp_path) == {"AUTH_METHOD": method}


def test_without_a_shared_login_nothing_is_written(tmp_path: Path, monkeypatch, caplog):
    # Enabling login with no account would lock the operator out.
    monkeypatch.setattr(
        "core.shared_credentials.shared_admin_credentials", lambda: None
    )

    shelfmark_mirrors.require_shelfmark_login(tmp_path)

    assert not (tmp_path / "plugins" / "security.json").exists()
    assert "Shelfmark has no login" in caplog.text


def test_every_start_applies_the_login(tmp_path: Path, shared_login):
    shelfmark_mirrors.prepare_shelfmark_runtime(
        tmp_path, tmp_path / "install", port=8084
    )

    assert _security(tmp_path)["AUTH_METHOD"] == "builtin"


def test_symlinked_settings_are_not_read(tmp_path: Path, shared_login):
    # The manager runs as root; an app-planted link must not copy another file into Shelfmark's config.
    secret = tmp_path / "secret.json"
    secret.write_text('{"token": "x"}', encoding="utf-8")
    (tmp_path / "plugins").mkdir()
    link = tmp_path / "plugins" / "security.json"
    link.symlink_to(secret)

    shelfmark_mirrors.require_shelfmark_login(tmp_path)

    assert link.is_symlink()


def test_changed_aio_password_reaches_shelfmark(tmp_path: Path, monkeypatch):
    # Shelfmark re-applies the stored hash at every start, so a stale one would pin the old password.
    login = ["amm", "SharedPass123!"]
    monkeypatch.setattr(
        "core.shared_credentials.shared_admin_credentials", lambda: tuple(login)
    )
    shelfmark_mirrors.require_shelfmark_login(tmp_path)
    path = tmp_path / "plugins" / "security.json"
    first = path.read_text(encoding="utf-8")

    shelfmark_mirrors.require_shelfmark_login(tmp_path)
    assert path.read_text(encoding="utf-8") == first

    login[1] = "NewPass456!"
    shelfmark_mirrors.require_shelfmark_login(tmp_path)
    method, salt, digest = _security(tmp_path)["BUILTIN_PASSWORD_HASH"].split("$")
    assert (
        hashlib.pbkdf2_hmac(
            "sha256", b"NewPass456!", salt.encode(), int(method.split(":")[2])
        ).hex()
        == digest
    )


def test_another_builtin_account_is_left_alone(tmp_path: Path, shared_login):
    (tmp_path / "plugins").mkdir()
    path = tmp_path / "plugins" / "security.json"
    existing = {
        "AUTH_METHOD": "builtin",
        "BUILTIN_USERNAME": "someone",
        "BUILTIN_PASSWORD_HASH": "x",
    }
    path.write_text(json.dumps(existing), encoding="utf-8")

    shelfmark_mirrors.require_shelfmark_login(tmp_path)

    assert _security(tmp_path) == existing
