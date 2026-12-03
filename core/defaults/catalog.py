"""Initial rule set: library and download apps, and NeutArr."""

from __future__ import annotations

from typing import Any

from core.defaults.facts import Facts
from core.defaults.rules import Rule
from core.integrations.arr_app import (
    servarr_config_apply,
    servarr_config_read,
    servarr_notification_add,
    servarr_notification_exists,
)
from core import gpu_probe
from core.integrations.arr_app import ConfigUnsupported
from core.integrations.credentials import get_application_api_key
from core.integrations.jellyfin import JellyfinClient
from core.integrations.plex import PlexClient
from core.integrations.hooks import patch_neutarr_file, read_neutarr_file
from core.integrations.sabnzbd import SABnzbdClient

_API = {"sonarr": "v3", "radarr": "v3", "lidarr": "v1", "prowlarr": "v1"}
# Unwanted-file blocklist: executables and scripts that never belong in a media download.
UNWANTED_EXTENSIONS = "exe, com, cmd, bat, scr, msi, vbs, ps1, sh, jar, lnk"
# SABnzbd action_on_unwanted_extensions: 0 off, 1 pause, 2 abort.
SAB_ABORT = 2


def _servarr(app: str, facts: Facts) -> tuple[str, dict[str, str]]:
    key = get_application_api_key(app) or ""
    return (
        f"http://127.0.0.1:{facts.ports[app]}/api/{_API[app]}",
        {"Content-Type": "application/json", "X-Api-Key": key},
    )


def _servarr_rule(
    rule_id: str, app: str, section: str, desired: dict[str, Any], requires, risk: str = "safe"
) -> Rule:
    def read(facts: Facts) -> dict[str, Any]:
        base, headers = _servarr(app, facts)
        return servarr_config_read(base, headers, section, list(desired))

    def apply(facts: Facts, values: dict[str, Any]) -> None:
        base, headers = _servarr(app, facts)
        servarr_config_apply(base, headers, section, values)

    return Rule(
        id=rule_id, version=1, target=app, requires=requires,
        desired=lambda facts: dict(desired), read=read, apply=apply, risk=risk,
    )


def _sab(facts: Facts) -> SABnzbdClient:
    return SABnzbdClient(port=facts.ports["sabnzbd"], api_key=get_application_api_key("sabnzbd"))


def _sabnzbd_rule() -> Rule:
    """Make sure the blocklist holds our extensions. Operator-added ones are never removed."""
    wanted = _norm_ext(UNWANTED_EXTENSIONS)
    keys = ["unwanted_extensions", "action_on_unwanted_extensions"]

    def current(facts: Facts) -> dict[str, Any]:
        cur = _sab(facts).get_misc_config(keys)
        action = cur["action_on_unwanted_extensions"]
        return {"unwanted_extensions": _norm_ext(cur["unwanted_extensions"]),
                "action_on_unwanted_extensions": int(action or 0) if action is not None else None}

    def read(facts: Facts) -> dict[str, Any]:
        cur = current(facts)
        # A longer list that already holds ours is a match; show it as ours so it compares equal.
        if set(wanted.split(", ")) <= set(cur["unwanted_extensions"].split(", ")):
            cur["unwanted_extensions"] = wanted
        return cur

    def apply(facts: Facts, values: dict[str, Any]) -> None:
        merged = sorted(set(wanted.split(", ")) | set(current(facts)["unwanted_extensions"].split(", ")) - {""})
        _sab(facts).set_misc_config({**values, "unwanted_extensions": ", ".join(merged)})

    return Rule(
        id="sabnzbd.unwanted_extensions", version=1, target="sabnzbd",
        requires=lambda f: f.answering("sabnzbd"),
        desired=lambda f: {"unwanted_extensions": wanted, "action_on_unwanted_extensions": SAB_ABORT},
        read=read, apply=apply,
    )


def _norm_ext(value: Any) -> str:
    items = value if isinstance(value, list) else str(value or "").replace(";", ",").split(",")
    return ", ".join(sorted({str(i).strip().lstrip(".").lower() for i in items if str(i).strip()}))


def _neutarr_rule(rule_id: str, file: str, desired: dict[str, Any], requires) -> Rule:
    def read(facts: Facts) -> dict[str, Any]:
        data = read_neutarr_file(facts.config_dirs["neutarr"], file)
        return {key: data.get(key) for key in desired}

    return Rule(
        id=rule_id, version=1, target="neutarr", requires=requires,
        desired=lambda f: dict(desired), read=read,
        apply=lambda f, v: patch_neutarr_file(f.config_dirs["neutarr"], file, v),
    )


def _neutarr_ok(facts: Facts, *needs: str) -> bool:
    return facts.answering("neutarr") and all(n in facts.installed for n in needs)


# Folder names carry the database id so Plex and Jellyfin match titles reliably (TRaSH Guides).
FOLDER_FORMATS = {
    ("plex", "sonarr"): ("seriesFolderFormat", "{Series TitleYear} {tvdb-{TvdbId}}"),
    ("jellyfin", "sonarr"): ("seriesFolderFormat", "{Series TitleYear} [tvdbid-{TvdbId}]"),
    ("plex", "radarr"): ("movieFolderFormat", "{Movie CleanTitle} ({Release Year}) {tmdb-{TmdbId}}"),
    ("jellyfin", "radarr"): ("movieFolderFormat", "{Movie CleanTitle} ({Release Year}) [tmdbid-{TmdbId}]"),
}


def _folder_name_rules() -> list[Rule]:
    return [
        _servarr_rule(
            f"arr.folder_names.{server}.{app}", app, "naming", {key: fmt},
            lambda f, app=app, server=server: f.answering(app) and f.primary_media_server == server,
            risk="disruptive",
        )
        for (server, app), (key, fmt) in FOLDER_FORMATS.items()
    ]


def _jellyfin_connection_rule(app: str) -> Rule:
    """Library refresh: tell Jellyfin when the app imports, upgrades or renames a file.

    Plex needs a plex.tv sign-in token the manager may not hold, so it has no rule here.
    """
    def fields(facts: Facts) -> dict[str, Any]:
        return {
            "host": "127.0.0.1", "port": facts.ports["jellyfin"], "useSsl": False,
            "apiKey": get_application_api_key("jellyfin") or "", "notify": False, "updateLibrary": True,
        }

    def read(facts: Facts) -> dict[str, Any]:
        base, headers = _servarr(app, facts)
        return {"jellyfin_connection": servarr_notification_exists(base, headers, "MediaBrowser")}

    def apply(facts: Facts, values: dict[str, Any]) -> None:
        base, headers = _servarr(app, facts)
        servarr_notification_add(
            base, headers, implementation="MediaBrowser", name="Jellyfin (AMM)", fields=fields(facts)
        )

    return Rule(
        id=f"arr.connect.jellyfin.{app}", version=1, target=app,
        requires=lambda f, app=app: f.answering(app) and f.answering("jellyfin"),
        desired=lambda f: {"jellyfin_connection": True}, read=read, apply=apply,
    )


def _jellyfin_hwaccel_options(gpu: gpu_probe.Gpu) -> dict[str, Any]:
    """EncodingOptions for the verified capabilities of one device. Software stays the fallback."""
    ok = gpu.verified
    opts: dict[str, Any] = {"EnableThrottling": True, "EnableSegmentDeletion": True, "EnableHardwareEncoding": True}
    if gpu.vendor == "intel":
        opts.update(
            HardwareAccelerationType="qsv", QsvDevice=gpu.node, VaapiDevice=gpu.node,
            EnableDecodingColorDepth10Hevc=bool(ok.get("hevc10_decode")),
            EnableDecodingColorDepth10Vp9=bool(ok.get("hevc10_decode")),
            EnableIntelLowPowerH264HwEncoder=gpu.cls != "intel-gen9",
            EnableIntelLowPowerHevcHwEncoder=gpu.cls != "intel-gen9",
            EnableVppTonemapping=bool(ok.get("hevc10_decode")),
            AllowHevcEncoding=gpu.cls in ("intel-gen11plus", "arc"),
        )
        if gpu.cls == "arc":
            opts["AllowAv1Encoding"] = bool(ok.get("av1_encode"))
    elif gpu.vendor == "nvidia":
        opts.update(HardwareAccelerationType="nvenc", EnableEnhancedNvdecDecoder=True,
                    EnableDecodingColorDepth10Hevc=bool(ok.get("hevc10_decode")))
    elif gpu.vendor == "amd":
        opts.update(HardwareAccelerationType="vaapi", VaapiDevice=gpu.node)
    else:
        opts.update(HardwareAccelerationType="rkmpp")
    return opts


def _jellyfin_hwaccel_rule() -> Rule:
    def client(facts: Facts) -> JellyfinClient:
        return JellyfinClient(port=facts.ports["jellyfin"], api_key=get_application_api_key("jellyfin"))

    def best(facts: Facts) -> gpu_probe.Gpu | None:
        return gpu_probe.choose(facts.gpus)

    def desired(facts: Facts) -> dict[str, Any]:
        gpu = best(facts)
        return _jellyfin_hwaccel_options(gpu) if gpu else {}

    return Rule(
        id="jellyfin.hwaccel", version=1, target="jellyfin",
        requires=lambda f: f.answering("jellyfin") and best(f) is not None,
        desired=desired,
        read=lambda f: client(f).read_encoding(list(desired(f))),
        apply=lambda f, v: client(f).apply_encoding(v),
        fingerprint=lambda f: gpu_probe.fingerprint(f.gpus),
    )


def _plex_hwaccel_rule() -> Rule:
    def client(facts: Facts) -> PlexClient:
        return PlexClient(port=facts.ports["plex"], config_dir=facts.config_dirs.get("plex"))

    def best(facts: Facts) -> gpu_probe.Gpu | None:
        gpu = gpu_probe.choose(facts.gpus)
        return gpu if gpu and gpu.vendor in ("intel", "amd", "nvidia") else None

    def desired(facts: Facts) -> dict[str, Any]:
        gpu = best(facts)
        if gpu is None:
            return {}
        values: dict[str, Any] = {"HardwareAcceleratedCodecs": True, "HardwareAcceleratedEncoders": True}
        if gpu.node.startswith("/dev/dri/"):
            values["HardwareDevicePath"] = gpu.node
        return values

    def read(facts: Facts) -> dict[str, Any]:
        # Hardware transcoding is a Plex Pass feature. False is final; None retries later.
        if facts.plex_pass is False:
            raise ConfigUnsupported("Plex Pass required")
        current = client(facts).read_prefs(list(desired(facts)))
        return {k: (bool(int(v)) if isinstance(desired(facts)[k], bool) else v) for k, v in current.items()}

    return Rule(
        id="plex.hwaccel", version=1, target="plex",
        requires=lambda f: f.answering("plex") and best(f) is not None and f.plex_pass is not None,
        desired=desired, read=read,
        apply=lambda f, v: client(f).set_prefs(v),
        fingerprint=lambda f: gpu_probe.fingerprint(f.gpus),
    )


def build_rules() -> list[Rule]:
    rules = [
        _servarr_rule(
            f"arr.loglevel.info.{app}", app, "host", {"logLevel": "info"},
            lambda f, app=app: f.answering(app),
        )
        for app in ("sonarr", "radarr", "lidarr", "prowlarr")
    ]
    rules += [
        _servarr_rule(
            f"arr.propers.do_not_prefer.{app}", app, "mediamanagement",
            {"downloadPropersAndRepacks": "doNotPrefer"},
            lambda f, app=app: f.answering(app) and "recyclarr" in f.installed,
        )
        for app in ("sonarr", "radarr")
    ]
    rules += _folder_name_rules()
    rules += [_jellyfin_connection_rule(app) for app in ("sonarr", "radarr")]
    rules.append(_sabnzbd_rule())
    rules += [_jellyfin_hwaccel_rule(), _plex_hwaccel_rule()]
    rules += [
        # NeutArr is a file-backed app, so "answering" means installed and running.
        _neutarr_rule("neutarr.queue_limit", "general.json", {"minimum_download_queue_size": 5},
                      lambda f: _neutarr_ok(f)),
        _neutarr_rule(
            "neutarr.sonarr.season_packs", "sonarr.json",
            {"upgrade_mode": "seasons_packs", "hunt_missing_mode": "seasons_packs", "hunt_missing_items": 2},
            lambda f: _neutarr_ok(f, "sonarr"),
        ),
        _neutarr_rule(
            "neutarr.radarr.release_types", "radarr.json",
            {"release_types": ["digital", "physical"], "hunt_missing_movies": 2},
            lambda f: _neutarr_ok(f, "radarr"),
        ),
        # Upgrades only make sense once Recyclarr scores releases; otherwise hunting them is noise.
        *[
            Rule(
                id=f"neutarr.upgrades.{app}", version=1, target="neutarr",
                requires=lambda f, app=app: _neutarr_ok(f, app),
                desired=lambda f, key=key: {key: 1 if "recyclarr" in f.installed else 0},
                read=lambda f, file=file, key=key: {key: read_neutarr_file(f.config_dirs["neutarr"], file).get(key)},
                apply=lambda f, v, file=file: patch_neutarr_file(f.config_dirs["neutarr"], file, v),
                fingerprint=lambda f: "recyclarr" if "recyclarr" in f.installed else "none",
            )
            for app, file, key in (
                ("sonarr", "sonarr.json", "hunt_upgrade_items"),
                ("radarr", "radarr.json", "hunt_upgrade_movies"),
            )
        ],
    ]
    return rules
