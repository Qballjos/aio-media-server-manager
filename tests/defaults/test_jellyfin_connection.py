"""Jellyfin library refresh from Sonarr, Radarr and Lidarr (rule arr.connect.jellyfin.*)."""

import copy

import pytest

from core.defaults import catalog
from core.defaults.catalog import build_rules
from core.defaults.facts import Facts
from core.integrations import arr_app
from core.integrations.arr_app import ConfigUnsupported

JELLYFIN_PORT = 8096
SONARR_EVENTS = {
    "onDownload",
    "onUpgrade",
    "onRename",
    "onImportComplete",
    "onSeriesAdd",
    "onSeriesDelete",
    "onEpisodeFileDelete",
    "onEpisodeFileDeleteForUpgrade",
}


def _schema(supported):
    row = {
        "implementation": "MediaBrowser",
        "name": "",
        "id": 0,
        "fields": [
            {"name": n, "value": None}
            for n in (
                "host",
                "port",
                "useSsl",
                "urlBase",
                "apiKey",
                "notify",
                "updateLibrary",
                "mapFrom",
                "mapTo",
            )
        ],
    }
    for event in supported:
        row[f"supportsO{event[1:]}"] = True
        row[event] = False
    row["supportsOnGrab"], row["onGrab"] = True, False
    return row


def _row(
    rid=1,
    host="127.0.0.1",
    port=JELLYFIN_PORT,
    update_library=True,
    events=SONARR_EVENTS,
    name="Emby / Jellyfin",
):
    row = _schema(SONARR_EVENTS)
    row.update(id=rid, name=name)
    values = {
        "host": host,
        "port": port,
        "apiKey": "********",
        "updateLibrary": update_library,
        "notify": False,
    }
    for field in row["fields"]:
        if field["name"] in values:
            field["value"] = values[field["name"]]
    for event in events:
        row[event] = True
    return row


class FakeServarr:
    """Just enough of /notification, /notification/schema and /notification/test."""

    def __init__(
        self,
        monkeypatch,
        rows=(),
        supported=SONARR_EVENTS,
        test_ok=True,
        has_mediabrowser=True,
    ):
        self.rows = [copy.deepcopy(r) for r in rows]
        self.schema = (
            [_schema(supported)]
            if has_mediabrowser
            else [{"implementation": "Kodi", "fields": []}]
        )
        self.test_ok = test_ok
        self.posted, self.put = [], []
        monkeypatch.setattr(arr_app.requests, "get", self.get)
        monkeypatch.setattr(arr_app.requests, "post", self.post)
        monkeypatch.setattr(arr_app.requests, "put", self.put_)

    def get(self, url, **kw):
        if url.endswith("/notification/schema"):
            return _Resp(copy.deepcopy(self.schema))
        return _Resp(copy.deepcopy(self.rows))

    def post(self, url, json=None, **kw):
        if url.endswith("/notification/test"):
            return _Resp(None, 204 if self.test_ok else 400)
        self.posted.append(json)
        self.rows.append({**json, "id": len(self.rows) + 1})
        return _Resp(json, 201)

    def put_(self, url, json=None, **kw):
        self.put.append((url, json))
        self.rows = [json if r["id"] == json["id"] else r for r in self.rows]
        return _Resp(json, 202)


class _Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def json(self):
        return self._data


@pytest.fixture(autouse=True)
def _keys(monkeypatch):
    monkeypatch.setattr(
        catalog, "get_application_api_key", lambda app, *a: f"{app}-key"
    )


def _rule(app="sonarr"):
    return next(r for r in build_rules() if r.id == f"arr.connect.jellyfin.{app}")


def _facts(app="sonarr"):
    apps = frozenset({app, "jellyfin"})
    return Facts(
        installed=apps, running=apps, ports={app: 8989, "jellyfin": JELLYFIN_PORT}
    )


def _fields(row):
    return {f["name"]: f["value"] for f in row["fields"]}


def test_working_connection_with_all_library_events_matches(monkeypatch):
    FakeServarr(monkeypatch, rows=[_row()])
    rule = _rule()
    assert rule.read(_facts()) == rule.desired(_facts())


def test_grab_and_app_update_events_are_not_required(monkeypatch):
    row = _row()
    row["onGrab"] = False
    FakeServarr(monkeypatch, rows=[row])
    rule = _rule()
    assert rule.read(_facts()) == rule.desired(_facts())


def test_missing_delete_events_is_a_mismatch_and_apply_updates_the_row(monkeypatch):
    fake = FakeServarr(
        monkeypatch, rows=[_row(events={"onDownload", "onUpgrade", "onRename"})]
    )
    rule = _rule()
    assert rule.read(_facts()) != rule.desired(_facts())
    rule.apply(_facts(), rule.desired(_facts()))
    assert not fake.posted, "an existing connection must be updated, never duplicated"
    url, sent = fake.put[0]
    assert url.endswith("/notification/1")
    assert all(sent[e] for e in SONARR_EVENTS)
    assert sent["onGrab"] is False
    assert rule.read(_facts()) == rule.desired(_facts())


def test_failing_test_counts_as_mismatch_and_apply_repairs_the_key(monkeypatch):
    fake = FakeServarr(monkeypatch, rows=[_row()], test_ok=False)
    rule = _rule()
    current = rule.read(_facts())
    assert current["connection_works"] is False
    rule.apply(_facts(), rule.desired(_facts()))
    assert _fields(fake.put[0][1])["apiKey"] == "jellyfin-key"
    assert not fake.posted


def test_working_row_keeps_its_own_key(monkeypatch):
    fake = FakeServarr(monkeypatch, rows=[_row(update_library=False)])
    _rule().apply(_facts(), _rule().desired(_facts()))
    sent = _fields(fake.put[0][1])
    assert sent["apiKey"] == "********" and sent["updateLibrary"] is True


def test_no_connection_adds_one_with_library_events(monkeypatch):
    fake = FakeServarr(monkeypatch, rows=[])
    rule = _rule()
    assert rule.read(_facts())["jellyfin_connection"] is False
    rule.apply(_facts(), rule.desired(_facts()))
    assert len(fake.posted) == 1
    sent = fake.posted[0]
    expected = {
        "host": "127.0.0.1",
        "port": JELLYFIN_PORT,
        "apiKey": "jellyfin-key",
        "updateLibrary": True,
    }
    assert expected.items() <= _fields(sent).items()
    assert all(sent[e] for e in SONARR_EVENTS) and sent["onGrab"] is False


def test_user_row_on_lan_address_is_reused_and_its_host_kept(monkeypatch):
    fake = FakeServarr(
        monkeypatch, rows=[_row(host="192.168.2.82", events={"onDownload"})]
    )
    rule = _rule()
    assert rule.read(_facts())["jellyfin_connection"] is True
    rule.apply(_facts(), rule.desired(_facts()))
    assert not fake.posted
    assert _fields(fake.put[0][1])["host"] == "192.168.2.82"


def test_connection_to_another_jellyfin_is_left_alone(monkeypatch):
    fake = FakeServarr(monkeypatch, rows=[_row(host="jellyfin.example.com", port=443)])
    rule = _rule()
    assert rule.read(_facts())["jellyfin_connection"] is False
    rule.apply(_facts(), rule.desired(_facts()))
    assert not fake.put and len(fake.posted) == 1


def test_lidarr_without_mediabrowser_is_unsupported(monkeypatch):
    FakeServarr(monkeypatch, has_mediabrowser=False)
    with pytest.raises(ConfigUnsupported):
        _rule("lidarr").read(_facts("lidarr"))


def test_fingerprint_changes_when_jellyfin_key_changes(monkeypatch):
    rule = _rule()
    before = rule.fingerprint(_facts())
    monkeypatch.setattr(
        catalog,
        "get_application_api_key",
        lambda app, *a: "new-key" if app == "jellyfin" else "k",
    )
    assert rule.fingerprint(_facts()) != before
    assert "jellyfin-key" not in before and "new-key" not in rule.fingerprint(_facts())


def test_rule_covers_sonarr_radarr_and_lidarr():
    ids = {r.id for r in build_rules()}
    assert {
        "arr.connect.jellyfin.sonarr",
        "arr.connect.jellyfin.radarr",
        "arr.connect.jellyfin.lidarr",
    } <= ids
    assert _rule().version >= 2
