"""Initial rule set: library and download apps, and NeutArr."""

from __future__ import annotations

import hashlib
from typing import Any

from core.defaults.facts import Facts
from core.defaults.rules import Rule
from core.integrations.arr_app import (
    STOCK_QUALITY_PROFILES,
    servarr_clients_apply,
    servarr_delete_profiles,
    servarr_removable_stock_profiles,
    servarr_clients_read,
    servarr_config_apply,
    servarr_config_read,
    servarr_notification_add,
    servarr_notification_schema,
    servarr_notification_test,
    servarr_notification_update,
    servarr_notifications,
    servarr_supported_events,
)
from core import gpu_probe
from core.integrations.arr_app import ConfigUnsupported
from core.integrations.credentials import get_application_api_key
from core.integrations.bazarr import BazarrClient
from core.integrations.jellyfin import JellyfinClient
from core.integrations.nzbget import NZBGetClient
from core.integrations.qbittorrent import QBittorrentClient
from core.integrations.plex import PlexClient
from core.integrations.hooks import patch_neutarr_file, read_neutarr_file
import requests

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
    rule_id: str,
    app: str,
    section: str,
    desired: dict[str, Any],
    requires,
    risk: str = "safe",
) -> Rule:
    def read(facts: Facts) -> dict[str, Any]:
        base, headers = _servarr(app, facts)
        return servarr_config_read(base, headers, section, list(desired))

    def apply(facts: Facts, values: dict[str, Any]) -> None:
        base, headers = _servarr(app, facts)
        servarr_config_apply(base, headers, section, values)

    return Rule(
        id=rule_id,
        version=1,
        target=app,
        requires=requires,
        desired=lambda facts: dict(desired),
        read=read,
        apply=apply,
        risk=risk,
    )


def _sab(facts: Facts) -> SABnzbdClient:
    return SABnzbdClient(
        port=facts.ports["sabnzbd"], api_key=get_application_api_key("sabnzbd")
    )


def _sabnzbd_rule() -> Rule:
    """Make sure the blocklist holds our extensions. Operator-added ones are never removed."""
    wanted = _norm_ext(UNWANTED_EXTENSIONS)
    keys = ["unwanted_extensions", "action_on_unwanted_extensions"]

    def current(facts: Facts) -> dict[str, Any]:
        cur = _sab(facts).get_misc_config(keys)
        action = cur["action_on_unwanted_extensions"]
        return {
            "unwanted_extensions": _norm_ext(cur["unwanted_extensions"]),
            "action_on_unwanted_extensions": (
                int(action or 0) if action is not None else None
            ),
        }

    def read(facts: Facts) -> dict[str, Any]:
        cur = current(facts)
        # A longer list that already holds ours is a match; show it as ours so it compares equal.
        if set(wanted.split(", ")) <= set(cur["unwanted_extensions"].split(", ")):
            cur["unwanted_extensions"] = wanted
        return cur

    def apply(facts: Facts, values: dict[str, Any]) -> None:
        merged = sorted(
            set(wanted.split(", "))
            | set(current(facts)["unwanted_extensions"].split(", ")) - {""}
        )
        _sab(facts).set_misc_config(
            {**values, "unwanted_extensions": ", ".join(merged)}
        )

    return Rule(
        id="sabnzbd.unwanted_extensions",
        version=1,
        target="sabnzbd",
        requires=lambda f: f.answering("sabnzbd"),
        desired=lambda f: {
            "unwanted_extensions": wanted,
            "action_on_unwanted_extensions": SAB_ABORT,
        },
        read=read,
        apply=apply,
    )


# TRaSH SABnzbd Basic Setup (post-processing and duplicate handling). Integers as SABnzbd stores them.
SAB_TRASH = {
    "enable_all_par": 0,  # Download all par2 files: off
    "sfv_check": 1,  # SFV-based checks: on
    "safe_postproc": 1,  # Post-process only verified jobs: on
    "enable_recursive": 1,  # Recursive unpacking: on
    "flat_unpack": 1,  # Ignore any folders inside archives: on
    "ignore_samples": 0,  # Leave samples to the Starr apps
    "deobfuscate_final_filenames": 1,
    "fail_hopeless_jobs": 1,  # Abort jobs that cannot be completed
    # Encrypted RAR: abort so the Starr app tries another release. SABnzbd tries every known
    # password first (NZB name, metadata, password file), so only unlockable jobs are aborted.
    "pause_on_pwrar": 2,
    "no_dupes": 4,  # Identical duplicates: tag
    "no_smart_dupes": 4,  # Smart duplicates: tag
    "unwanted_extensions_mode": 0,  # Blacklist
}


def _sabnzbd_trash_rule() -> Rule:
    from core.integrations.arr_app import ConfigUnsupported

    def read(facts: Facts) -> dict[str, Any]:
        cur = _sab(facts).get_misc_config(list(SAB_TRASH))
        missing = [k for k, v in cur.items() if v is None]
        if missing:
            raise ConfigUnsupported(f"SABnzbd has no {', '.join(missing)}")
        return {k: int(str(v).strip() or 0) for k, v in cur.items()}

    return Rule(
        id="sabnzbd.trash_basics",
        version=1,
        target="sabnzbd",
        requires=lambda f: f.answering("sabnzbd"),
        desired=lambda f: dict(SAB_TRASH),
        read=read,
        apply=lambda f, v: _sab(f).set_misc_config(v),
    )


def _servarr_library_rules() -> list[Rule]:
    """Servarr wiki: rescan after refresh Always (Radarr: recommended, Never not recommended)."""
    rules = [
        _servarr_rule(
            f"arr.rescan_always.{app}",
            app,
            "mediamanagement",
            {"rescanAfterRefresh": "always"},
            lambda f, app=app: f.answering(app),
        )
        for app in ("sonarr", "radarr", "lidarr")
    ]
    # Sonarr wiki: "Episode Title Required" is best at "Only for Bulk Season Releases".
    rules.append(
        _servarr_rule(
            "arr.episode_title.sonarr",
            "sonarr",
            "mediamanagement",
            {"episodeTitleRequired": "bulkSeasonReleases"},
            lambda f: f.answering("sonarr"),
        )
    )
    return rules


def _norm_ext(value: Any) -> str:
    items = (
        value
        if isinstance(value, list)
        else str(value or "").replace(";", ",").split(",")
    )
    return ", ".join(
        sorted({str(i).strip().lstrip(".").lower() for i in items if str(i).strip()})
    )


def _neutarr_rule(rule_id: str, file: str, desired: dict[str, Any], requires) -> Rule:
    def read(facts: Facts) -> dict[str, Any]:
        data = read_neutarr_file(facts.config_dirs["neutarr"], file)
        return {key: data.get(key) for key in desired}

    return Rule(
        id=rule_id,
        version=1,
        target="neutarr",
        requires=requires,
        desired=lambda f: dict(desired),
        read=read,
        apply=lambda f, v: patch_neutarr_file(f.config_dirs["neutarr"], file, v),
    )


def _neutarr_ok(facts: Facts, *needs: str) -> bool:
    return facts.answering("neutarr") and all(n in facts.installed for n in needs)


# Folder names carry the database id so Plex and Jellyfin match titles reliably (TRaSH Guides).
FOLDER_FORMATS = {
    ("plex", "sonarr"): ("seriesFolderFormat", "{Series TitleYear} {tvdb-{TvdbId}}"),
    ("jellyfin", "sonarr"): (
        "seriesFolderFormat",
        "{Series TitleYear} [tvdbid-{TvdbId}]",
    ),
    ("plex", "radarr"): (
        "movieFolderFormat",
        "{Movie CleanTitle} ({Release Year}) {tmdb-{TmdbId}}",
    ),
    ("jellyfin", "radarr"): (
        "movieFolderFormat",
        "{Movie CleanTitle} ({Release Year}) [tmdbid-{TmdbId}]",
    ),
}


def _folder_name_rules() -> list[Rule]:
    return [
        _servarr_rule(
            f"arr.folder_names.{server}.{app}",
            app,
            "naming",
            {key: fmt},
            lambda f, app=app, server=server: f.answering(app)
            and f.primary_media_server == server,
            risk="disruptive",
        )
        for (server, app), (key, fmt) in FOLDER_FORMATS.items()
    ]


# Events after which the app asks Jellyfin to rescan the changed item: new files, upgrades,
# renames and deletes. Grab, health and app-update events change nothing on disk. Each app
# version gets the subset its schema supports (supportsOn…), so Lidarr's names need no guess.
LIBRARY_EVENTS = frozenset(
    {
        "onDownload",
        "onUpgrade",
        "onRename",
        "onImportComplete",
        "onSeriesAdd",
        "onSeriesDelete",
        "onEpisodeFileDelete",
        "onEpisodeFileDeleteForUpgrade",
        "onMovieDelete",
        "onMovieFileDelete",
        "onMovieFileDeleteForUpgrade",
        "onReleaseImport",
        "onArtistAdd",
        "onArtistDelete",
        "onAlbumDelete",
        "onTrackRetag",
    }
)
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _jellyfin_row(rows: list[dict[str, Any]], port: int) -> dict[str, Any] | None:
    """The connection that reaches this appliance's Jellyfin: same port, loopback host first.

    A connection on another port points at some other Jellyfin and is left alone. One on the
    same port through a LAN address is the operator's own and is reused with its host kept.
    """

    def fields(row: dict[str, Any]) -> dict[str, Any]:
        return {f.get("name"): f.get("value") for f in row.get("fields") or []}

    same_port = [r for r in rows if str(fields(r).get("port")) == str(port)]
    same_port.sort(key=lambda r: str(fields(r).get("host")) not in _LOOPBACK)
    return same_port[0] if same_port else None


def _jellyfin_connection_rule(app: str) -> Rule:
    """Library refresh: tell Jellyfin when the app adds, upgrades, renames or deletes a file.

    The check runs the app's own connection test, so a dead API key counts as a mismatch. The
    fingerprint follows Jellyfin's key, so a reinstalled Jellyfin makes the rule due again.
    Plex needs a plex.tv sign-in token the manager may not hold, so it has no rule here.
    """

    def events(schema: dict[str, Any]) -> tuple[str, ...]:
        return tuple(sorted(LIBRARY_EVENTS & servarr_supported_events(schema)))

    def state(
        facts: Facts,
    ) -> tuple[str, dict[str, str], tuple[str, ...], dict[str, Any] | None]:
        base, headers = _servarr(app, facts)
        schema = servarr_notification_schema(base, headers, "MediaBrowser")
        row = _jellyfin_row(
            servarr_notifications(base, headers, "MediaBrowser"),
            facts.ports["jellyfin"],
        )
        return base, headers, events(schema), row

    def read(facts: Facts) -> dict[str, Any]:
        base, headers, wanted, row = state(facts)
        if row is None:
            return {
                "jellyfin_connection": False,
                "library_refresh": False,
                "connection_works": False,
            }
        update_library = any(
            f.get("name") == "updateLibrary" and f.get("value") is True
            for f in row["fields"]
        )
        return {
            "jellyfin_connection": True,
            "library_refresh": update_library
            and all(row.get(e) is True for e in wanted),
            "connection_works": servarr_notification_test(base, headers, row),
        }

    def apply(facts: Facts, values: dict[str, Any]) -> None:
        base, headers, wanted, row = state(facts)
        key = get_application_api_key("jellyfin") or ""
        if row is not None:
            changes: dict[str, Any] = {"updateLibrary": True}
            if key and not servarr_notification_test(base, headers, row):
                changes["apiKey"] = key  # repairs a key Jellyfin no longer accepts
            servarr_notification_update(
                base, headers, row, fields=changes, flags=wanted
            )
            return
        servarr_notification_add(
            base,
            headers,
            implementation="MediaBrowser",
            name="Jellyfin (AMM)",
            flags=wanted,
            fields={
                "host": "127.0.0.1",
                "port": facts.ports["jellyfin"],
                "useSsl": False,
                "apiKey": key,
                "notify": False,
                "updateLibrary": True,
            },
        )

    def fingerprint(facts: Facts) -> str:
        key = get_application_api_key("jellyfin") or ""
        return hashlib.sha256(
            f"{facts.ports.get('jellyfin')}:{key}".encode()
        ).hexdigest()[:12]

    return Rule(
        id=f"arr.connect.jellyfin.{app}",
        version=2,
        target=app,
        requires=lambda f, app=app: f.answering(app) and f.answering("jellyfin"),
        desired=lambda f: {
            "jellyfin_connection": True,
            "library_refresh": True,
            "connection_works": True,
        },
        read=read,
        apply=apply,
        fingerprint=fingerprint,
    )


def _jellyfin_hwaccel_options(gpu: gpu_probe.Gpu) -> dict[str, Any]:
    """EncodingOptions for the verified capabilities of one device. Software stays the fallback."""
    ok = gpu.verified
    opts: dict[str, Any] = {
        "EnableThrottling": True,
        "EnableSegmentDeletion": True,
        "EnableHardwareEncoding": True,
    }
    if gpu.vendor == "intel":
        opts.update(
            HardwareAccelerationType="qsv",
            QsvDevice=gpu.node,
            VaapiDevice=gpu.node,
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
        opts.update(
            HardwareAccelerationType="nvenc",
            EnableEnhancedNvdecDecoder=True,
            EnableDecodingColorDepth10Hevc=bool(ok.get("hevc10_decode")),
        )
    elif gpu.vendor == "amd":
        opts.update(HardwareAccelerationType="vaapi", VaapiDevice=gpu.node)
    else:
        opts.update(HardwareAccelerationType="rkmpp")
    return opts


def _jellyfin_hwaccel_rule() -> Rule:
    def client(facts: Facts) -> JellyfinClient:
        return JellyfinClient(
            port=facts.ports["jellyfin"], api_key=get_application_api_key("jellyfin")
        )

    def best(facts: Facts) -> gpu_probe.Gpu | None:
        return gpu_probe.choose(facts.gpus)

    def desired(facts: Facts) -> dict[str, Any]:
        gpu = best(facts)
        return _jellyfin_hwaccel_options(gpu) if gpu else {}

    return Rule(
        id="jellyfin.hwaccel",
        version=1,
        target="jellyfin",
        requires=lambda f: f.answering("jellyfin") and best(f) is not None,
        desired=desired,
        read=lambda f: client(f).read_encoding(list(desired(f))),
        apply=lambda f, v: client(f).apply_encoding(v),
        fingerprint=lambda f: gpu_probe.fingerprint(f.gpus),
    )


def _plex_hwaccel_rule() -> Rule:
    def client(facts: Facts) -> PlexClient:
        return PlexClient(
            port=facts.ports["plex"], config_dir=facts.config_dirs.get("plex")
        )

    def best(facts: Facts) -> gpu_probe.Gpu | None:
        gpu = gpu_probe.choose(facts.gpus)
        return gpu if gpu and gpu.vendor in ("intel", "amd", "nvidia") else None

    def desired(facts: Facts) -> dict[str, Any]:
        gpu = best(facts)
        if gpu is None:
            return {}
        values: dict[str, Any] = {
            "HardwareAcceleratedCodecs": True,
            "HardwareAcceleratedEncoders": True,
        }
        if gpu.node.startswith("/dev/dri/"):
            values["HardwareDevicePath"] = gpu.node
        return values

    def read(facts: Facts) -> dict[str, Any]:
        # Hardware transcoding is a Plex Pass feature. False is final; None retries later.
        if facts.plex_pass is False:
            raise ConfigUnsupported("Plex Pass required")
        current = client(facts).read_prefs(list(desired(facts)))
        return {
            k: (bool(int(v)) if isinstance(desired(facts)[k], bool) else v)
            for k, v in current.items()
        }

    return Rule(
        id="plex.hwaccel",
        version=1,
        target="plex",
        requires=lambda f: f.answering("plex")
        and best(f) is not None
        and f.plex_pass is not None,
        desired=desired,
        read=read,
        apply=lambda f, v: client(f).set_prefs(v),
        fingerprint=lambda f: gpu_probe.fingerprint(f.gpus),
    )


def _plex_library_rules() -> list[Rule]:
    """TRaSH Plex media server tips. Deletion stays off only when a Servarr app manages the files."""

    def client(facts: Facts) -> PlexClient:
        return PlexClient(
            port=facts.ports["plex"], config_dir=facts.config_dirs.get("plex")
        )

    def make(rule_id: str, desired: dict[str, Any], requires) -> Rule:
        def read(facts: Facts) -> dict[str, Any]:
            cur = client(facts).read_prefs(list(desired))
            return {
                k: (bool(int(v)) if isinstance(desired[k], bool) else v)
                for k, v in cur.items()
            }

        return Rule(
            id=rule_id,
            version=1,
            target="plex",
            requires=requires,
            desired=lambda f: dict(desired),
            read=read,
            apply=lambda f, v: client(f).set_prefs(v),
        )

    managed = lambda f: f.answering("plex") and any(
        a in f.installed for a in LIBRARY_APPS
    )
    return [
        make(
            "plex.library.scanning",
            {
                "FSEventLibraryUpdatesEnabled": True,
                "FSEventLibraryPartialScanEnabled": True,
                "ScheduledLibraryUpdatesEnabled": False,
                "autoEmptyTrash": True,
            },
            lambda f: f.answering("plex"),
        ),
        make("plex.library.arr_managed", {"allowMediaDeletion": False}, managed),
        make(
            "plex.library.thumbnails",
            {"GenerateBIFBehavior": "never"},
            lambda f: f.answering("plex"),
        ),
    ]


def _cleanuparr_rules() -> list[Rule]:
    """Make Cleanuparr act on what the installed apps can support.

    Errored cleaning needs a client that reports errors (qBittorrent); the docs set the minimum at
    3 strikes. Proactive Seeker search duplicates NeutArr, so it runs only when NeutArr is absent.
    """
    from core.integrations.cleanuparr import CleanuparrClient

    def client(facts: Facts) -> CleanuparrClient:
        return CleanuparrClient(port=facts.ports["cleanuparr"])

    def errored_read(facts: Facts) -> dict[str, Any]:
        cur = client(facts).request("GET", "configuration/queue_cleaner")
        return {"errored_max_strikes": (cur.get("errored") or {}).get("maxStrikes")}

    def errored_apply(facts: Facts, values: dict[str, Any]) -> None:
        api = client(facts)
        cur = api.request("GET", "configuration/queue_cleaner")
        errored = {
            **(cur.get("errored") or {}),
            "maxStrikes": values["errored_max_strikes"],
        }
        api.request("PUT", "configuration/queue_cleaner", {**cur, "errored": errored})
        if errored_read(facts) != values:
            raise RuntimeError("Cleanuparr did not save the errored download setting")

    def seeker_wanted(facts: Facts) -> bool:
        return "neutarr" not in facts.installed

    def seeker_read(facts: Facts) -> dict[str, Any]:
        cur = client(facts).request("GET", "configuration/seeker")
        instances = cur.get("instances") or []
        return {
            "proactiveSearchEnabled": bool(cur.get("proactiveSearchEnabled")),
            "instancesEnabled": bool(instances)
            and all(i.get("enabled") for i in instances),
        }

    def seeker_apply(facts: Facts, values: dict[str, Any]) -> None:
        api = client(facts)
        cur = api.request("GET", "configuration/seeker")
        instances = [
            {**i, "enabled": values["instancesEnabled"]}
            for i in cur.get("instances") or []
        ]
        api.request(
            "PUT",
            "configuration/seeker",
            {
                **cur,
                "proactiveSearchEnabled": values["proactiveSearchEnabled"],
                "instances": instances,
            },
        )
        if seeker_read(facts) != values:
            raise RuntimeError("Cleanuparr did not save the Seeker setting")

    arr = lambda f: any(a in f.installed for a in ("sonarr", "radarr"))
    return [
        Rule(
            id="cleanuparr.errored_downloads",
            version=1,
            target="cleanuparr",
            requires=lambda f: f.answering("cleanuparr")
            and f.answering("qbittorrent")
            and arr(f),
            desired=lambda f: {"errored_max_strikes": 3},
            read=errored_read,
            apply=errored_apply,
        ),
        Rule(
            id="cleanuparr.seeker",
            version=1,
            target="cleanuparr",
            requires=lambda f: f.answering("cleanuparr") and arr(f),
            desired=lambda f: {
                "proactiveSearchEnabled": seeker_wanted(f),
                "instancesEnabled": seeker_wanted(f),
            },
            read=seeker_read,
            apply=seeker_apply,
            fingerprint=lambda f: "neutarr" if "neutarr" in f.installed else "alone",
        ),
    ]


def _grimmory_rules() -> list[Rule]:
    """Libraries and bookdrop settings so books dropped by Shelfmark are importable.

    Grimmory never imports a bookdrop file by itself, so the libraries are what an import lands in.
    A login that differs from the AIO one means the operator owns the admin: those rules skip.
    """
    from core.integrations.arr_app import ConfigUnsupported
    from core.integrations.grimmory import GrimmoryClient, GrimmoryLoginDiffers
    from core.library_layout import LibraryLayout
    from core.settings import settings as live_settings

    def client(facts: Facts) -> GrimmoryClient:
        return GrimmoryClient(port=facts.ports["grimmory"])

    def guard(call):
        try:
            return call()
        except GrimmoryLoginDiffers as exc:
            raise ConfigUnsupported(str(exc)) from None

    def admin_read(facts: Facts) -> dict[str, Any]:
        return {"setup_completed": guard(lambda: client(facts).setup_completed())}

    def library_rule(rule_id: str, name: str, folder, extra: dict[str, Any]) -> Rule:
        def path() -> str:
            return str(getattr(LibraryLayout.from_settings(live_settings), folder))

        def read(facts: Facts) -> dict[str, Any]:
            libs = guard(lambda: client(facts).libraries())
            held = any(
                p.get("path") == path() for lib in libs for p in lib.get("paths") or []
            )
            return {"library_for_folder": held}

        def apply(facts: Facts, values: dict[str, Any]) -> None:
            guard(
                lambda: client(facts).create_library(
                    {
                        "name": name,
                        "paths": [{"path": path()}],
                        "watch": True,
                        "organizationMode": "BOOK_PER_FILE",
                        "metadataSource": "EMBEDDED",
                        **extra,
                    }
                )
            )

        return Rule(
            id=rule_id,
            version=1,
            target="grimmory",
            requires=lambda f: f.answering("grimmory"),
            desired=lambda f: {"library_for_folder": True},
            read=read,
            apply=apply,
        )

    books_priority = ["EPUB", "AZW3", "MOBI", "PDF", "FB2", "CBX", "AUDIOBOOK"]

    def settings_read(facts: Facts) -> dict[str, Any]:
        return {
            "metadataDownloadOnBookdrop": bool(
                guard(lambda: client(facts).settings()).get(
                    "metadataDownloadOnBookdrop"
                )
            )
        }

    return [
        Rule(
            id="grimmory.admin",
            version=1,
            target="grimmory",
            requires=lambda f: f.answering("grimmory"),
            desired=lambda f: {"setup_completed": True},
            read=admin_read,
            apply=lambda f, v: guard(lambda: client(f).create_admin()),
        ),
        library_rule(
            "grimmory.library.books",
            "Books",
            "books",
            {"formatPriority": books_priority},
        ),
        library_rule(
            "grimmory.library.comics",
            "Comics",
            "comics",
            {"formatPriority": ["CBX"], "allowedFormats": ["CBX"]},
        ),
        Rule(
            id="grimmory.bookdrop.metadata",
            version=1,
            target="grimmory",
            requires=lambda f: f.answering("grimmory"),
            desired=lambda f: {"metadataDownloadOnBookdrop": True},
            read=settings_read,
            apply=lambda f, v: guard(
                lambda: client(f).put_settings({"METADATA_DOWNLOAD_ON_BOOKDROP": True})
            ),
        ),
    ]


DOWNLOADERS = ("qbittorrent", "sabnzbd", "nzbget")
LIBRARY_APPS = ("sonarr", "radarr", "lidarr")


def _has_downloader(facts: Facts) -> bool:
    return any(facts.answering(d) for d in DOWNLOADERS)


def _servarr_download_rules() -> list[Rule]:
    """Hardlinks and download handling; needs a downloader to be worth setting."""
    rules = []
    for app in ("sonarr", "radarr"):
        rules.append(
            _servarr_rule(
                f"arr.mediamanagement.{app}",
                app,
                "mediamanagement",
                {"copyUsingHardlinks": True, "enableMediaInfo": True},
                lambda f, app=app: f.answering(app),
            )
        )
        rules.append(
            _servarr_rule(
                f"arr.download_handling.{app}",
                app,
                "downloadclient",
                {"enableCompletedDownloadHandling": True, "autoRedownloadFailed": True},
                lambda f, app=app: f.answering(app) and _has_downloader(f),
            )
        )
        keys = ("removeCompletedDownloads", "removeFailedDownloads")
        # Torrents are removed only once Prowlarr's seed goals are met; seeding is never set here.
        rules.append(
            Rule(
                id=f"arr.clients.remove_finished.{app}",
                version=1,
                target=app,
                requires=lambda f, app=app: f.answering(app) and _has_downloader(f),
                desired=lambda f: {k: True for k in keys},
                read=lambda f, app=app: servarr_clients_read(*_servarr(app, f), keys),
                apply=lambda f, v, app=app: servarr_clients_apply(*_servarr(app, f), v),
            )
        )
    return rules


# Seerr requests land in the profile Seerr names. Servarr's "Any" is removed once Recyclarr has
# synced, so Seerr moves to the closest Recyclarr profile first and cleanup spares what Seerr uses.
SEERR_PROFILE = {"radarr": "HD Bluray + WEB", "sonarr": "WEB-1080p"}
SEERR_KIND = {"radarr": "radarr", "sonarr": "sonarr"}


def _seerr_servers(kind: str) -> tuple[Any, list[dict[str, Any]]]:
    from core.integrations.seerr import local_seerr_client

    client = local_seerr_client()
    if client is None:
        raise RuntimeError("Seerr API key unavailable")
    resp = client.http.get(
        f"{client.base_url}/settings/{kind}", headers=client._headers(), timeout=8.0
    )
    resp.raise_for_status()
    return client, [s for s in resp.json() if isinstance(s, dict)]


def _seerr_used_profile_ids(app: str) -> frozenset[int]:
    """Quality profile ids Seerr requests into; raises when Seerr cannot be read so cleanup waits."""
    try:
        return frozenset(
            int(s["activeProfileId"])
            for s in _seerr_servers(SEERR_KIND[app])[1]
            if "activeProfileId" in s
        )
    except (
        Exception
    ) as exc:  # noqa: BLE001 - any failure means "unknown", which must not delete
        raise RuntimeError(f"Seerr profiles unreadable: {type(exc).__name__}") from exc


def _seerr_server_rule(app: str) -> Rule:
    from core.integrations.arr_app import ConfigUnsupported

    kind = SEERR_KIND[app]
    wanted = SEERR_PROFILE[app]

    def default_server(facts: Facts) -> tuple[Any, dict[str, Any]]:
        client, servers = _seerr_servers(kind)
        server = next(
            (s for s in servers if s.get("isDefault")), servers[0] if servers else None
        )
        if server is None:
            raise ConfigUnsupported(f"Seerr has no {app} server")
        return client, server

    def read(facts: Facts) -> dict[str, Any]:
        _, server = default_server(facts)
        name = server.get("activeProfileName")
        # Any profile the operator or Recyclarr made is fine; only Servarr's built-ins get replaced.
        return {
            "activeProfileName": (
                wanted if name and name not in STOCK_QUALITY_PROFILES else name
            ),
            "syncEnabled": bool(server.get("syncEnabled")),
            "preventSearch": bool(server.get("preventSearch")),
        }

    def apply(facts: Facts, values: dict[str, Any]) -> None:
        client, server = default_server(facts)
        base, headers = _servarr(app, facts)
        resp = requests.get(f"{base}/qualityprofile", headers=headers, timeout=8.0)
        resp.raise_for_status()
        profile = next((p for p in resp.json() if p.get("name") == wanted), None)
        if profile is None:
            raise RuntimeError(f"{app} has no {wanted} profile yet")
        body = {**server, **values, "activeProfileId": profile["id"]}
        put = client.http.put(
            f"{client.base_url}/settings/{kind}/{server['id']}",
            headers=client._headers(),
            json=body,
            timeout=8.0,
        )
        if put.status_code not in (200, 201):
            raise RuntimeError(f"Seerr {app} update failed ({put.status_code})")

    return Rule(
        id=f"seerr.arr_server.{app}",
        version=1,
        target="seerr",
        requires=lambda f: f.answering("seerr")
        and f.answering(app)
        and "recyclarr" in f.installed,
        desired=lambda f: {
            "activeProfileName": wanted,
            "syncEnabled": True,
            "preventSearch": False,
        },
        read=read,
        apply=apply,
    )


def _profile_cleanup_rules() -> list[Rule]:
    """Recyclarr's profiles replace the built-in ones. Profiles in use are never touched."""
    rules = []

    def _keep(app: str, facts: Facts) -> frozenset[int]:
        return (
            _seerr_used_profile_ids(app) if "seerr" in facts.installed else frozenset()
        )

    for app, path in (("sonarr", "/series"), ("radarr", "/movie")):
        rules.append(
            Rule(
                id=f"arr.quality_profiles.recyclarr_only.{app}",
                version=1,
                target=app,
                requires=lambda f, app=app: f.answering(app)
                and "recyclarr" in f.installed,
                desired=lambda f: {"stock_profiles": []},
                read=lambda f, app=app, path=path: {
                    "stock_profiles": sorted(
                        p["name"]
                        for p in servarr_removable_stock_profiles(
                            *_servarr(app, f), path, _keep(app, f)
                        )
                    )
                },
                apply=lambda f, v, app=app, path=path: servarr_delete_profiles(
                    *_servarr(app, f),
                    servarr_removable_stock_profiles(
                        *_servarr(app, f), path, _keep(app, f)
                    ),
                ),
                risk="disruptive",
            )
        )
    return rules


def _qbittorrent_rule() -> Rule:
    """Category-based save paths. Seeding goals live in Prowlarr, never here."""
    desired = {
        "auto_tmm_enabled": True,
        "category_changed_tmm_enabled": True,
        "save_path_changed_tmm_enabled": True,
        "anonymous_mode": False,
        "add_trackers_enabled": False,
    }

    def client(f: Facts) -> QBittorrentClient:
        return QBittorrentClient(port=f.ports["qbittorrent"])

    return Rule(
        id="qbittorrent.category_paths",
        version=1,
        target="qbittorrent",
        requires=lambda f: f.answering("qbittorrent")
        and any(a in f.installed for a in LIBRARY_APPS),
        desired=lambda f: dict(desired),
        read=lambda f: client(f).read_prefs(list(desired)),
        apply=lambda f, v: client(f).write_prefs(v),
    )


NZBGET_DESIRED = {
    "CrcCheck": "yes",
    "ParQuick": "yes",
    "ParRename": "yes",
    "RarRename": "yes",
    "DirectRename": "yes",
    "ReorderFiles": "yes",
    "DupeCheck": "yes",
    "NzbCleanupDisk": "yes",
    "UnpackCleanupDisk": "yes",
    "ContinuePartial": "yes",
}


def _nzbget_rule() -> Rule:
    def client(f: Facts) -> NZBGetClient:
        return NZBGetClient(port=f.ports["nzbget"])

    return Rule(
        id="nzbget.checks_and_cleanup",
        version=1,
        target="nzbget",
        requires=lambda f: f.answering("nzbget"),
        desired=lambda f: dict(NZBGET_DESIRED),
        read=lambda f: {
            k: str(v).lower()
            for k, v in client(f).read_config(list(NZBGET_DESIRED)).items()
        },
        apply=lambda f, v: client(f).write_config(v),
    )


def _bazarr_rules() -> list[Rule]:
    def client(f: Facts) -> BazarrClient:
        return BazarrClient(
            port=f.ports["bazarr"], api_key=get_application_api_key("bazarr")
        )

    def rule(rule_id: str, desired: dict[str, Any], requires) -> Rule:
        wanted: dict[str, list[str]] = {}
        for name in desired:
            section, key = name.split(".", 1)
            wanted.setdefault(section, []).append(key)
        return Rule(
            id=rule_id,
            version=1,
            target="bazarr",
            requires=lambda f: f.answering("bazarr") and requires(f),
            desired=lambda f: dict(desired),
            read=lambda f: client(f).read_settings(wanted),
            apply=lambda f, v: client(f).write_settings(v),
        )

    return [
        # Scores follow TRaSH Guides: higher than Bazarr's default keeps out subs that will not sync.
        rule(
            "bazarr.score.series",
            {"general.minimum_score": 90},
            lambda f: "sonarr" in f.installed,
        ),
        rule(
            "bazarr.score.movies",
            {"general.minimum_score_movie": 80},
            lambda f: "radarr" in f.installed,
        ),
        rule(
            "bazarr.upgrades",
            {"general.upgrade_subs": True, "general.upgrade_manual": True},
            lambda f: "sonarr" in f.installed or "radarr" in f.installed,
        ),
        rule(
            "bazarr.subsync.series",
            {
                "subsync.use_subsync": True,
                "subsync.use_subsync_threshold": True,
                "subsync.subsync_threshold": 96,
            },
            lambda f: "sonarr" in f.installed,
        ),
        rule(
            "bazarr.subsync.movies",
            {
                "subsync.use_subsync": True,
                "subsync.use_subsync_movie_threshold": True,
                "subsync.subsync_movie_threshold": 86,
            },
            lambda f: "radarr" in f.installed,
        ),
    ]


def build_rules() -> list[Rule]:
    rules = [
        _servarr_rule(
            f"arr.loglevel.info.{app}",
            app,
            "host",
            {"logLevel": "info"},
            lambda f, app=app: f.answering(app),
        )
        for app in ("sonarr", "radarr", "lidarr", "prowlarr")
    ]
    rules += [
        _servarr_rule(
            f"arr.propers.do_not_prefer.{app}",
            app,
            "mediamanagement",
            {"downloadPropersAndRepacks": "doNotPrefer"},
            lambda f, app=app: f.answering(app) and "recyclarr" in f.installed,
        )
        for app in ("sonarr", "radarr")
    ]
    rules += _folder_name_rules()
    rules += [_jellyfin_connection_rule(app) for app in ("sonarr", "radarr", "lidarr")]
    rules += _servarr_download_rules()
    rules += [_seerr_server_rule(a) for a in ("sonarr", "radarr")]
    rules += _profile_cleanup_rules()
    rules += [_qbittorrent_rule(), _nzbget_rule(), *_bazarr_rules()]
    rules.append(_sabnzbd_rule())
    rules.append(_sabnzbd_trash_rule())
    rules += _servarr_library_rules()
    rules += [
        _jellyfin_hwaccel_rule(),
        _plex_hwaccel_rule(),
        *_plex_library_rules(),
        *_cleanuparr_rules(),
        *_grimmory_rules(),
    ]
    rules += [
        # NeutArr is a file-backed app, so "answering" means installed and running.
        _neutarr_rule(
            "neutarr.queue_limit",
            "general.json",
            {"minimum_download_queue_size": 5},
            lambda f: _neutarr_ok(f),
        ),
        _neutarr_rule(
            "neutarr.sonarr.season_packs",
            "sonarr.json",
            {
                "upgrade_mode": "seasons_packs",
                "hunt_missing_mode": "seasons_packs",
                "hunt_missing_items": 2,
            },
            lambda f: _neutarr_ok(f, "sonarr"),
        ),
        _neutarr_rule(
            "neutarr.radarr.release_types",
            "radarr.json",
            {"release_types": ["digital", "physical"], "hunt_missing_movies": 2},
            lambda f: _neutarr_ok(f, "radarr"),
        ),
        # Upgrades only make sense once Recyclarr scores releases; otherwise hunting them is noise.
        *[
            Rule(
                id=f"neutarr.upgrades.{app}",
                version=1,
                target="neutarr",
                requires=lambda f, app=app: _neutarr_ok(f, app),
                desired=lambda f, key=key: {
                    key: 1 if "recyclarr" in f.installed else 0
                },
                read=lambda f, file=file, key=key: {
                    key: read_neutarr_file(f.config_dirs["neutarr"], file).get(key)
                },
                apply=lambda f, v, file=file: patch_neutarr_file(
                    f.config_dirs["neutarr"], file, v
                ),
                fingerprint=lambda f: (
                    "recyclarr" if "recyclarr" in f.installed else "none"
                ),
            )
            for app, file, key in (
                ("sonarr", "sonarr.json", "hunt_upgrade_items"),
                ("radarr", "radarr.json", "hunt_upgrade_movies"),
            )
        ],
    ]
    return rules
