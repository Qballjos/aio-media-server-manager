"""Approving a Seerr request with a quality or folder the admin picked."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api.app import create_app
from api.routers import homepage
from core.auth import auth_manager
from core.integrations.seerr import SeerrClient

SERVER = {
    "id": 0,
    "name": "Sonarr",
    "isDefault": True,
    "is4k": False,
    "profileId": 4,
    "rootFolder": "/media/tv",
    "tags": [{"id": 2, "name": "kids"}, {"id": 3, "name": "4k"}],
    "profiles": [{"id": 4, "name": "HD"}, {"id": 6, "name": "Ultra"}],
    "folders": [{"path": "/media/tv"}, {"path": "/media/anime"}],
}
PENDING = {
    "id": 5,
    "type": "tv",
    "status": 1,
    "is4k": False,
    "serverId": 0,
    "profileId": 4,
    "rootFolder": "/media/tv",
    "languageProfileId": None,
    "tags": [2],
    "seasons": [{"seasonNumber": 22}, {"seasonNumber": 23}],
}


@pytest.fixture
def client(signed_in):
    client = TestClient(create_app())
    signed_in(client)
    client.headers["Authorization"] = f"Bearer {auth_manager.issue_token('admin')}"
    return client


@pytest.fixture
def seerr(monkeypatch):
    calls = []

    def api(_self, path, payload=None, *, method=None, **_):
        calls.append((method or ("GET" if payload is None else "POST"), path, payload))
        if path.endswith("/approve"):
            return {"id": 5, "status": 2}
        if path.endswith("/decline"):
            return {"id": 5, "status": 3}
        return dict(PENDING)

    monkeypatch.setattr(homepage, "_seerr_client", SeerrClient)
    monkeypatch.setattr(SeerrClient, "_media_users_api", api)
    monkeypatch.setattr(homepage, "homepage_request_options", lambda _: {"servers": [SERVER]})
    return calls


def test_approve_without_changes_only_approves(client, seerr):
    response = client.post("/api/homepage/requests/5/approve")
    assert response.status_code == 200, response.text
    assert [path for _, path, _ in seerr] == ["/request/5/approve"]


def test_chosen_profile_is_saved_before_approval(client, seerr):
    response = client.post("/api/homepage/requests/5/approve", json={"profileId": 6})
    assert response.status_code == 200
    assert [(method, path) for method, path, _ in seerr] == [
        ("GET", "/request/5"),
        ("PUT", "/request/5"),
        ("POST", "/request/5/approve"),
    ]
    assert seerr[1][2] == {
        "mediaType": "tv",
        "serverId": 0,
        "profileId": 6,
        "rootFolder": "/media/tv",
        "tags": [2],
        "seasons": [22, 23],
    }


@pytest.mark.parametrize("tags", [[3], []])
def test_chosen_tags_replace_the_requested_ones(client, seerr, tags):
    response = client.post("/api/homepage/requests/5/approve", json={"tags": tags})
    assert response.status_code == 200, response.text
    assert seerr[1][2]["tags"] == tags


@pytest.mark.parametrize(
    "choice",
    [{"tags": [99]}, {"rootFolder": "/etc"}, {"profileId": 99}, {"serverId": 7}, {"seasons": [1]}],
)
def test_unknown_choice_changes_and_approves_nothing(client, seerr, choice):
    response = client.post("/api/homepage/requests/5/approve", json=choice)
    assert response.status_code == 422
    assert not [call for call in seerr if call[0] != "GET"]


def test_failed_change_does_not_approve(client, seerr, monkeypatch):

    def refuse(*_):
        raise HTTPException(502, "Seerr did not confirm the change.")

    monkeypatch.setattr(SeerrClient, "update_request", refuse)
    response = client.post("/api/homepage/requests/5/approve", json={"profileId": 6})
    assert response.status_code == 502
    assert not [call for call in seerr if call[1].endswith("/approve")]
