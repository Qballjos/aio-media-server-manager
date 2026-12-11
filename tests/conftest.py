import bcrypt
import pytest

_gensalt = bcrypt.gensalt


@pytest.fixture(autouse=True)
def _fast_bcrypt(monkeypatch):
    """Minimum bcrypt cost keeps auth tests fast; production keeps the default."""
    monkeypatch.setattr(
        bcrypt, "gensalt", lambda rounds=4, prefix=b"2b": _gensalt(4, prefix)
    )


@pytest.fixture(autouse=True)
def _reset_power_save_state():
    """Quiet, window and shutdown flags are process-wide; keep one test's value out of the next."""
    from core import power_hold, power_state

    power_state.set_quiet(False)
    power_state.set_window(False)
    power_hold._closing = False
    yield
    power_state.set_quiet(False)
    power_state.set_window(False)
    power_hold._closing = False


ADMIN_PASSWORD = "StrongPassword123!"


def create_admin_session(
    client,
    username: str = "admin",
    password: str = ADMIN_PASSWORD,
    email: str = "admin@example.com",
) -> dict[str, str]:
    """Create the first admin through /api/auth/setup (with the one-time setup token).

    Every /api route is closed until an admin exists. The client keeps the HttpOnly
    session cookie; the returned CSRF header authorizes mutating requests.
    """
    from core.auth import auth_manager

    auth_manager._setup_rate._hits.clear()
    response = client.post(
        "/api/auth/setup",
        json={
            "username": username,
            "password": password,
            "email": email,
            "setup_token": auth_manager.ensure_setup_token(),
        },
    )
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": response.json()["csrf_token"]}


@pytest.fixture
def admin_session():
    """Call admin_session(client) to sign a TestClient in as the first admin."""
    return create_admin_session


@pytest.fixture
def signed_in(tmp_path, monkeypatch):
    """Isolated auth store; call signed_in(client) to create the first admin and sign that client in."""
    from core.auth import auth_manager
    from core.settings import Settings

    store = Settings(config_dir=tmp_path / "auth-store")
    store.config_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(auth_manager, "_settings", store)
    return create_admin_session


@pytest.fixture
def setup_complete(monkeypatch):
    """For tests that stub authenticate_request: report that the first admin exists."""
    from core.auth import auth_manager

    monkeypatch.setattr(auth_manager, "setup_required", lambda: False)
