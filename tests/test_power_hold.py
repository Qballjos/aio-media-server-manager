"""Per-app hold and restore for quiet hours, with crash repair through the state file."""

import asyncio
import json
from datetime import datetime

import pytest
import requests

from core import power_hold, update_schedule
from core.power_hold import NotSupported
from core.settings import settings

# Wednesday, Bazarr weekday 2, at 10:00 local time (outside the 01:00-07:00 test window).
NOW = datetime(2026, 12, 9, 10, 0)

REAL_HOLDERS = dict(power_hold.HOLDERS)


class FakePlugin:
    def __init__(self, name, *, installed=True, port=8989, config_dir=None):
        self.name = name
        self.port = port
        self.config_dir = config_dir
        self._installed = installed

    def is_installed(self):
        return self._installed


class FakeCatalog:
    def __init__(self, plugins):
        self._plugins = {plugin.name: plugin for plugin in plugins}

    def has(self, name):
        return name in self._plugins

    def get(self, name):
        return self._plugins[name]


class Env:
    def __init__(self, tmp_path, monkeypatch):
        self.plugins = {}
        self.running = set()
        self.monkeypatch = monkeypatch
        self.state_file = tmp_path / "power_save_held.json"
        monkeypatch.setattr(settings, "config_dir", tmp_path)
        monkeypatch.setattr(power_hold, "_closing", False)
        monkeypatch.setattr(
            power_hold, "_catalog", lambda: FakeCatalog(self.plugins.values())
        )
        monkeypatch.setattr(power_hold, "_running", lambda: set(self.running))
        monkeypatch.setattr(power_hold, "HOLDERS", {})

    def add(self, name, *, installed=True, running=True, port=8989):
        plugin = FakePlugin(name, installed=installed, port=port)
        self.plugins[name] = plugin
        if running:
            self.running.add(name)
        return plugin

    def holder(self, name, holder):
        self.monkeypatch.setitem(power_hold.HOLDERS, name, holder)

    def state(self):
        return json.loads(self.state_file.read_text(encoding="utf-8"))


class Recorder:
    """A fake holder that records calls and can be told to fail."""

    def __init__(
        self, originals=None, read_error=None, apply_error=None, restore_error=None
    ):
        self.originals = originals if originals is not None else {"value": 30}
        self.read_error = read_error
        self.apply_error = apply_error
        self.restore_error = restore_error
        self.applied = []
        self.restored = []
        self.state_existed_at_apply = []
        self.reads = 0

    def read(self, plugin):
        self.reads += 1
        if self.read_error:
            raise self.read_error
        return dict(self.originals)

    def apply(self, plugin, saved):
        self.state_existed_at_apply.append(power_hold._state_path().exists())
        if self.apply_error:
            raise self.apply_error
        self.applied.append(saved)

    def restore(self, plugin, saved):
        if self.restore_error:
            raise self.restore_error
        self.restored.append(saved)

    def as_holder(self):
        return (self.read, self.apply, self.restore)


@pytest.fixture
def env(tmp_path, monkeypatch):
    return Env(tmp_path, monkeypatch)


def run(coro):
    return asyncio.run(coro)


def test_hold_saves_originals_before_change(env):
    env.add("fake")
    rec = Recorder(originals={"value": 30}, apply_error=RuntimeError("boom"))
    env.holder("fake", rec.as_holder())

    assert run(power_hold.hold_all()) == {"fake": "failed"}
    assert rec.state_existed_at_apply == [True]
    assert env.state() == {"fake": {"value": 30}}


def test_failed_hold_does_not_stop_others(env):
    env.add("broken")
    env.add("good")
    env.holder("broken", Recorder(apply_error=RuntimeError("boom")).as_holder())
    good = Recorder()
    env.holder("good", good.as_holder())

    assert run(power_hold.hold_all()) == {"broken": "failed", "good": "held"}
    assert good.applied == [{"value": 30}]


def test_unsupported_reported(env):
    env.add("fake")
    env.holder("fake", Recorder(read_error=NotSupported("no setting")).as_holder())

    assert run(power_hold.hold_all()) == {"fake": "unsupported"}
    assert not env.state_file.exists()


def test_second_hold_keeps_first_originals(env):
    env.add("fake")
    rec = Recorder(originals={"value": 30})
    env.holder("fake", rec.as_holder())
    run(power_hold.hold_all())
    rec.originals = {"value": 0}  # the app now reports the held value
    run(power_hold.hold_all())

    assert env.state() == {"fake": {"value": 30}}
    assert rec.reads == 1
    assert rec.applied == [{"value": 30}, {"value": 30}]


def test_failed_restore_stays_in_state_file(env):
    env.add("fake")
    rec = Recorder(restore_error=RuntimeError("boom"))
    env.holder("fake", rec.as_holder())
    run(power_hold.hold_all())

    assert run(power_hold.restore_all()) == {"fake": "failed"}
    assert env.state() == {"fake": {"value": 30}}


def test_repair_on_startup_restores_leftover_state(env):
    env.add("fake")
    rec = Recorder()
    env.holder("fake", rec.as_holder())
    env.state_file.write_text(json.dumps({"fake": {"value": 30}}), encoding="utf-8")

    run(power_hold.repair_on_startup())

    assert rec.restored == [{"value": 30}]
    assert not env.state_file.exists()


def test_restore_without_state_file_touches_nothing(env):
    env.add("fake")
    rec = Recorder()
    env.holder("fake", rec.as_holder())

    assert run(power_hold.restore_all()) == {}
    assert rec.restored == []
    assert rec.reads == 0


def test_uninstalled_app_entry_is_dropped(env):
    env.add("fake", installed=False)
    rec = Recorder()
    env.holder("fake", rec.as_holder())
    env.state_file.write_text(json.dumps({"fake": {"value": 30}}), encoding="utf-8")

    assert run(power_hold.restore_all()) == {}
    assert rec.restored == []
    assert not env.state_file.exists()


def test_not_running_app_entry_is_kept(env):
    env.add("fake", running=False)
    rec = Recorder()
    env.holder("fake", rec.as_holder())
    env.state_file.write_text(json.dumps({"fake": {"value": 30}}), encoding="utf-8")

    assert run(power_hold.restore_all()) == {"fake": "failed"}
    assert rec.restored == []
    assert env.state() == {"fake": {"value": 30}}


def test_stopped_or_uninstalled_apps_are_not_held(env):
    env.add("stopped", running=False)
    env.add("gone", installed=False)
    stopped, gone = Recorder(), Recorder()
    env.holder("stopped", stopped.as_holder())
    env.holder("gone", gone.as_holder())

    assert run(power_hold.hold_all()) == {}
    assert stopped.reads == 0 and gone.reads == 0
    assert not env.state_file.exists()


def test_hold_noop_after_shutdown(env):
    env.add("fake")
    rec = Recorder()
    env.holder("fake", rec.as_holder())

    run(power_hold.restore_for_shutdown())

    assert run(power_hold.hold_all()) == {}
    assert rec.reads == 0


def test_corrupt_state_file_is_left_alone(env):
    env.add("fake")
    rec = Recorder()
    env.holder("fake", rec.as_holder())
    env.state_file.write_text("{not json", encoding="utf-8")

    assert run(power_hold.restore_all()) == {"state_file": "failed"}
    assert run(power_hold.hold_all()) == {"state_file": "failed"}
    assert rec.reads == 0 and rec.restored == []
    assert env.state_file.read_text(encoding="utf-8") == "{not json"


class _Resp:
    def __init__(self, body=None, status=200):
        self._body = body
        self.status_code = status

    def json(self):
        return self._body

    def raise_for_status(self):
        return None


def test_sonarr_holder_sets_interval_zero_and_restores(env, monkeypatch):
    monkeypatch.setattr(power_hold, "HOLDERS", {"sonarr": REAL_HOLDERS["sonarr"]})
    env.add("sonarr")
    store = {"rssSyncInterval": 30, "enableRss": True}
    puts = []

    def fake_get(url, headers=None, timeout=None):
        assert url.endswith("/api/v3/config/indexer")
        assert headers["X-Api-Key"] == "KEY"
        return _Resp(dict(store))

    def fake_put(url, headers=None, json=None, timeout=None):
        puts.append(dict(json))
        store.clear()
        store.update(json)
        return _Resp(None, 202)

    monkeypatch.setattr(
        power_hold, "get_application_api_key", lambda name, *a, **k: "KEY"
    )
    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "put", fake_put)

    assert run(power_hold.hold_all()) == {"sonarr": "held"}
    assert puts[-1]["rssSyncInterval"] == 0
    assert store["rssSyncInterval"] == 0
    assert env.state() == {"sonarr": {"rssSyncInterval": 30}}

    assert run(power_hold.restore_all()) == {"sonarr": "restored"}
    assert puts[-1]["rssSyncInterval"] == 30
    assert store["rssSyncInterval"] == 30
    assert not env.state_file.exists()


def test_jellyfin_holder_clears_and_restores_triggers(env, monkeypatch):
    monkeypatch.setattr(power_hold, "HOLDERS", {"jellyfin": REAL_HOLDERS["jellyfin"]})
    env.add("jellyfin")
    triggers = [{"Type": "IntervalTrigger", "IntervalTicks": 36000000000}]
    posts = []

    def fake_get(url, headers=None, timeout=None):
        assert url.endswith("/ScheduledTasks")
        return _Resp(
            [
                {"Key": "Other", "Id": "x", "Triggers": []},
                {"Key": "RefreshLibrary", "Id": "abc/1", "Triggers": triggers},
            ]
        )

    def fake_post(url, headers=None, json=None, timeout=None):
        posts.append((url, json))
        return _Resp(None, 204)

    monkeypatch.setattr(
        power_hold, "get_application_api_key", lambda name, *a, **k: "JKEY"
    )
    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    assert run(power_hold.hold_all()) == {"jellyfin": "held"}
    assert posts[-1] == ("http://127.0.0.1:8989/ScheduledTasks/abc%2F1/Triggers", [])
    assert env.state() == {"jellyfin": {"task_id": "abc/1", "triggers": triggers}}

    assert run(power_hold.restore_all()) == {"jellyfin": "restored"}
    assert posts[-1] == (
        "http://127.0.0.1:8989/ScheduledTasks/abc%2F1/Triggers",
        triggers,
    )
    assert not env.state_file.exists()


def test_shutdown_sets_closing_without_taking_the_lock(env, monkeypatch):
    class ForbiddenLock:
        def __enter__(self):
            raise AssertionError("shutdown must not wait for _LOCK on the event loop")

        def __exit__(self, *exc):
            return False

    async def fake_restore_all():
        return {}

    monkeypatch.setattr(power_hold, "_LOCK", ForbiddenLock())
    monkeypatch.setattr(power_hold, "restore_all", fake_restore_all)
    assert run(power_hold.restore_for_shutdown()) == {}
    assert power_hold._closing is True


def test_hold_stops_once_shutdown_starts(env):
    env.add("first")
    env.add("second")
    first = Recorder()
    second = Recorder()

    def read_then_close(plugin):
        power_hold._closing = True
        return {"value": 1}

    env.holder("first", (read_then_close, first.apply, first.restore))
    env.holder("second", second.as_holder())

    assert run(power_hold.hold_all()) == {"first": "held"}
    assert second.reads == 0


def test_release_for_maintenance_restores_held_app(env):
    env.add("fake")
    rec = Recorder(originals={"value": 30})
    env.holder("fake", rec.as_holder())
    run(power_hold.hold_all())

    run(power_hold.release_for_maintenance())

    assert rec.restored == [{"value": 30}]
    assert not env.state_file.exists()


def test_release_for_maintenance_never_raises(monkeypatch):
    async def broken():
        raise RuntimeError("boom")

    monkeypatch.setattr(power_hold, "restore_all", broken)
    run(power_hold.release_for_maintenance())


QUIET_BAZARR = {
    "sonarr.full_update": "Manually",
    "sonarr.full_update_day": "0",
    "sonarr.full_update_hour": "3",
    "radarr.full_update": "Manually",
    "radarr.full_update_day": "1",
    "radarr.full_update_hour": "3",
    "general.wanted_search_frequency": "6",
    "general.wanted_search_frequency_movie": "876000",
    "general.upgrade_frequency": "876000",
}

DUE_BAZARR = {
    "sonarr.full_update": "Daily",
    "sonarr.full_update_day": "0",
    "sonarr.full_update_hour": "3",
    "radarr.full_update": "Weekly",
    "radarr.full_update_day": "1",
    "radarr.full_update_hour": "3",
    "general.wanted_search_frequency": "24",
    "general.wanted_search_frequency_movie": "6",
    "general.upgrade_frequency": "876000",
}


class FakeBazarr:
    """Bazarr's settings and tasks API. Settings are stored as the strings its form would save."""

    def __init__(self, values):
        self.store = dict(values)
        self.tasks = []
        self.fail_tasks = set()

    def get(self, url, headers=None, timeout=None):
        assert url.endswith("/api/system/settings")
        assert headers["X-API-KEY"] == "BKEY"
        nested = {}
        for key, value in self.store.items():
            section, name = key.split(".", 1)
            nested.setdefault(section, {})[name] = value
        return _Resp(nested)

    def post(self, url, headers=None, data=None, timeout=None):
        if url.endswith("/system/tasks"):
            self.tasks.append(data["taskid"])
            return _Resp(None, 500 if data["taskid"] in self.fail_tasks else 204)
        assert url.endswith("/api/system/settings")
        for field, value in data.items():
            section, name = field[len("settings-") :].split("-", 1)
            self.store[f"{section}.{name}"] = value
        return _Resp(None, 204)


def use_bazarr(env, monkeypatch, values, *, now=NOW):
    monkeypatch.setattr(power_hold, "HOLDERS", {"bazarr": REAL_HOLDERS["bazarr"]})
    monkeypatch.setattr(
        power_hold, "get_application_api_key", lambda name, *a, **k: "BKEY"
    )
    monkeypatch.setattr(update_schedule, "local_now", lambda tz, **k: now)
    monkeypatch.setattr(settings, "power_save_enabled", True)
    monkeypatch.setattr(settings, "power_save_start", "01:00")
    monkeypatch.setattr(settings, "power_save_end", "07:00")
    monkeypatch.setattr(settings, "power_save_days", "0,1,2,3,4,5,6")
    fake = FakeBazarr(values)
    monkeypatch.setattr(requests, "get", fake.get)
    monkeypatch.setattr(requests, "post", fake.post)
    env.add("bazarr", port=6767)
    return fake


def test_bazarr_holder_sets_manual_and_never_and_restores(env, monkeypatch):
    fake = use_bazarr(env, monkeypatch, QUIET_BAZARR)

    assert run(power_hold.hold_all()) == {"bazarr": "held"}
    assert fake.store["sonarr.full_update"] == "Manually"
    assert fake.store["radarr.full_update"] == "Manually"
    assert fake.store["general.wanted_search_frequency"] == "876000"
    assert fake.store["general.wanted_search_frequency_movie"] == "876000"
    assert fake.store["general.upgrade_frequency"] == "876000"
    assert env.state() == {"bazarr": QUIET_BAZARR}

    assert run(power_hold.restore_all()) == {"bazarr": "restored"}
    assert fake.store == QUIET_BAZARR
    assert fake.tasks == []
    assert not env.state_file.exists()


def test_bazarr_catch_up_runs_due_jobs_after_window(env, monkeypatch):
    fake = use_bazarr(env, monkeypatch, DUE_BAZARR)
    env.state_file.write_text(json.dumps({"bazarr": DUE_BAZARR}), encoding="utf-8")

    assert run(power_hold.restore_all()) == {"bazarr": "restored"}
    assert fake.store == DUE_BAZARR
    assert fake.tasks == [
        "series_full_scan_subtitles",
        "wanted_search_missing_subtitles_series",
    ]


def test_bazarr_catch_up_skipped_inside_window(env, monkeypatch):
    fake = use_bazarr(env, monkeypatch, DUE_BAZARR, now=NOW.replace(hour=3))
    env.state_file.write_text(json.dumps({"bazarr": DUE_BAZARR}), encoding="utf-8")

    # As after a restart in quiet hours: the repair runs before any power save tick.
    run(power_hold.repair_on_startup())
    assert fake.store == DUE_BAZARR
    assert fake.tasks == []


def test_bazarr_catch_up_needs_scan_hour_in_window_and_long_interval(env, monkeypatch):
    values = dict(DUE_BAZARR)
    values.update(
        {
            "sonarr.full_update_hour": "12",
            "radarr.full_update_day": "2",
            "radarr.full_update_hour": "5",
            "general.wanted_search_frequency": "876000",
            "general.wanted_search_frequency_movie": "168",
            "general.upgrade_frequency": "24",
        }
    )
    fake = use_bazarr(env, monkeypatch, values)
    env.state_file.write_text(json.dumps({"bazarr": values}), encoding="utf-8")

    assert run(power_hold.restore_all()) == {"bazarr": "restored"}
    assert fake.tasks == [
        "movies_full_scan_subtitles",
        "wanted_search_missing_subtitles_movies",
        "upgrade_subtitles",
    ]


def test_bazarr_failed_catch_up_does_not_fail_restore(env, monkeypatch, caplog):
    fake = use_bazarr(env, monkeypatch, DUE_BAZARR)
    fake.fail_tasks.add("series_full_scan_subtitles")
    env.state_file.write_text(json.dumps({"bazarr": DUE_BAZARR}), encoding="utf-8")

    assert run(power_hold.restore_all()) == {"bazarr": "restored"}
    assert fake.store == DUE_BAZARR
    assert fake.tasks == [
        "series_full_scan_subtitles",
        "wanted_search_missing_subtitles_series",
    ]
    assert not env.state_file.exists()
    assert "series_full_scan_subtitles" in caplog.text
    assert "RuntimeError" in caplog.text


def use_neutarr(env, monkeypatch, tmp_path):
    monkeypatch.setattr(power_hold, "HOLDERS", {"neutarr": REAL_HOLDERS["neutarr"]})
    plugin = env.add("neutarr")
    plugin.config_dir = tmp_path / "neutarr"
    plugin.config_dir.mkdir()
    return plugin.config_dir


def test_neutarr_holder_pauses_existing_files_and_restores(env, monkeypatch, tmp_path):
    folder = use_neutarr(env, monkeypatch, tmp_path)
    (folder / "sonarr.json").write_text(
        json.dumps({"enabled": True, "instances": []}), encoding="utf-8"
    )
    (folder / "radarr.json").write_text(json.dumps({"instances": []}), encoding="utf-8")

    assert run(power_hold.hold_all()) == {"neutarr": "held"}
    assert json.loads((folder / "sonarr.json").read_text(encoding="utf-8")) == {
        "enabled": False,
        "instances": [],
    }
    assert json.loads((folder / "radarr.json").read_text(encoding="utf-8")) == {
        "instances": [],
        "enabled": False,
    }
    assert not (folder / "lidarr.json").exists()
    assert env.state() == {"neutarr": {"sonarr.json": True, "radarr.json": True}}

    assert run(power_hold.restore_all()) == {"neutarr": "restored"}
    assert (
        json.loads((folder / "sonarr.json").read_text(encoding="utf-8"))["enabled"]
        is True
    )
    assert (
        json.loads((folder / "radarr.json").read_text(encoding="utf-8"))["enabled"]
        is True
    )
    assert not env.state_file.exists()


def test_neutarr_without_hunt_files_is_unsupported(env, monkeypatch, tmp_path):
    use_neutarr(env, monkeypatch, tmp_path)

    assert run(power_hold.hold_all()) == {"neutarr": "unsupported"}
    assert not env.state_file.exists()
