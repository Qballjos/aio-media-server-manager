"""Generic Servarr (*Arr) API helpers for root folders and download clients."""

from __future__ import annotations

import logging
from typing import Any, Optional

import requests

logger = logging.getLogger(__name__)

_PROTOCOL = {"Sabnzbd": "usenet", "Nzbget": "usenet", "QBittorrent": "torrent"}
_CATEGORY_FIELDS = frozenset(
    {"tvcategory", "moviecategory", "musiccategory", "category"}
)


def sabnzbd_download_client_fields(
    *,
    host: str,
    port: int,
    api_key: str,
    category: str,
    username: str = "",
    password: str = "",
) -> list[dict[str, Any]]:
    return [
        {"name": "host", "value": host},
        {"name": "port", "value": int(port) or 8085},
        {"name": "apiKey", "value": api_key},
        {"name": "username", "value": username},
        {"name": "password", "value": password},
        {"name": "useSsl", "value": False},
        {"name": "urlBase", "value": ""},
        {"name": "tvCategory", "value": category},
        {"name": "movieCategory", "value": category},
        {"name": "musicCategory", "value": category},
        {"name": "category", "value": category},
    ]


def post_servarr_download_client(
    base_url: str,
    headers: dict[str, str],
    *,
    name: str,
    implementation: str,
    config_contract: str,
    fields: list[dict[str, Any]],
    label: str,
) -> bool:
    """Create a download client from schema when possible, skipping the live test."""
    payload = _download_client_payload(
        base_url,
        headers,
        name=name,
        implementation=implementation,
        config_contract=config_contract,
        fields=fields,
    )
    try:
        resp = requests.post(
            f"{base_url}/downloadclient",
            headers=headers,
            params={"forceSave": "true"},
            json=payload,
            timeout=15.0,
        )
        if resp.status_code in (200, 201):
            return True
        logger.warning(
            "%s add %s failed (%s): %s",
            label,
            implementation,
            resp.status_code,
            resp.text[:500],
        )
        return False
    except Exception as exc:
        logger.debug("%s add %s error: %s", label, implementation, exc)
        return False


def _download_client_payload(
    base_url: str,
    headers: dict[str, str],
    *,
    name: str,
    implementation: str,
    config_contract: str,
    fields: list[dict[str, Any]],
) -> dict[str, Any]:
    template = _schema_template(base_url, headers, implementation)
    protocol = _PROTOCOL.get(implementation, "torrent")
    if template:
        merged = dict(template)
        merged.pop("presets", None)
        merged["id"] = 0
        merged["enable"] = True
        merged["name"] = name
        merged["implementation"] = implementation
        merged["configContract"] = config_contract
        merged["protocol"] = template.get("protocol") or protocol
        merged["tags"] = template.get("tags") or []
        merged["priority"] = template.get("priority") or 1
        merged["fields"] = _overlay_fields(template.get("fields") or [], fields)
        return merged
    return {
        "enable": True,
        "protocol": protocol,
        "priority": 1,
        "removeCompletedDownloads": True,
        "removeFailedDownloads": True,
        "name": name,
        "implementation": implementation,
        "configContract": config_contract,
        "tags": [],
        "fields": fields,
    }


def _schema_template(
    base_url: str, headers: dict[str, str], implementation: str
) -> dict[str, Any] | None:
    try:
        resp = requests.get(
            f"{base_url}/downloadclient/schema", headers=headers, timeout=8.0
        )
        if resp.status_code != 200:
            return None
        rows = resp.json()
        if not isinstance(rows, list):
            return None
        for row in rows:
            impl = str(row.get("implementation") or "")
            if isinstance(row, dict) and impl.lower() == implementation.lower():
                return row
    except Exception as exc:
        logger.debug("download client schema error: %s", exc)
    return None


def _overlay_fields(
    schema_fields: list[Any], overrides: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    values = {
        str(item.get("name") or "").lower(): item.get("value")
        for item in overrides
        if item.get("name")
    }
    category = next(
        (
            values[name]
            for name in ("tvcategory", "moviecategory", "musiccategory", "category")
            if name in values
        ),
        None,
    )
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for field in schema_fields:
        if not isinstance(field, dict):
            continue
        item = dict(field)
        field_name = str(item.get("name") or "")
        lname = field_name.lower()
        if lname in values:
            item["value"] = values[lname]
            seen.add(lname)
        elif category is not None and lname in _CATEGORY_FIELDS:
            item["value"] = category
            seen.add(lname)
        merged.append(item)
    for item in overrides:
        lname = str(item.get("name") or "").lower()
        if lname and lname not in seen:
            merged.append(dict(item))
            seen.add(lname)
    return merged


class ArrAppClient:
    """Minimal *Arr v1 client used for Lidarr wiring."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8686,
        api_key: Optional[str] = None,
        *,
        api_prefix: str = "/api/v1",
        category_field: str = "musicCategory",
        label: str = "Arr",
    ) -> None:
        self.base_url = f"http://{host}:{port}{api_prefix}"
        self.api_key = api_key
        self.category_field = category_field
        self.label = label

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-Api-Key"] = self.api_key
        return headers

    def get_root_folders(self) -> list[dict[str, Any]]:
        try:
            resp = requests.get(
                f"{self.base_url}/rootfolder", headers=self._headers(), timeout=5.0
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as exc:
            logger.debug("%s get_root_folders error: %s", self.label, exc)
        return []

    def add_root_folder(self, path: str) -> bool:
        folders = self.get_root_folders()
        if any(
            str(item.get("path", "")).rstrip("/") == path.rstrip("/")
            for item in folders
        ):
            logger.info("%s root folder '%s' already configured.", self.label, path)
            return True
        try:
            resp = requests.post(
                f"{self.base_url}/rootfolder",
                headers=self._headers(),
                json={"path": path},
                timeout=5.0,
            )
            return resp.status_code in (200, 201)
        except Exception as exc:
            logger.debug("%s add_root_folder error: %s", self.label, exc)
            return False

    def get_download_clients(self) -> list[dict[str, Any]]:
        try:
            resp = requests.get(
                f"{self.base_url}/downloadclient", headers=self._headers(), timeout=5.0
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as exc:
            logger.debug("%s get_download_clients error: %s", self.label, exc)
        return []

    def add_sabnzbd_client(
        self,
        host: str = "127.0.0.1",
        port: int = 8085,
        api_key: str = "",
        category: str = "",
        username: str = "",
        password: str = "",
    ) -> bool:
        if any(
            item.get("implementation") == "Sabnzbd"
            for item in self.get_download_clients()
        ):
            return True
        return self._post_download_client(
            "SABnzbd (AMM)",
            "Sabnzbd",
            "SabnzbdSettings",
            sabnzbd_download_client_fields(
                host=host,
                port=port,
                api_key=api_key,
                category=category,
                username=username,
                password=password,
            ),
        )

    def add_nzbget_client(
        self,
        host: str = "127.0.0.1",
        port: int = 6789,
        username: str = "nzbget",
        password: str = "tegbzn6789",
        category: str = "",
    ) -> bool:
        if any(
            item.get("implementation") == "Nzbget"
            for item in self.get_download_clients()
        ):
            return True
        return self._post_download_client(
            "NZBGet (AMM)",
            "Nzbget",
            "NzbgetSettings",
            [
                {"name": "host", "value": host},
                {"name": "port", "value": port},
                {"name": "username", "value": username},
                {"name": "password", "value": password},
                {"name": self.category_field, "value": category},
                {"name": "useSsl", "value": False},
            ],
        )

    def add_qbittorrent_client(
        self,
        host: str = "127.0.0.1",
        port: int = 8081,
        username: str = "admin",
        password: str = "adminadmin",
        category: str = "",
    ) -> bool:
        if any(
            item.get("implementation") == "QBittorrent"
            for item in self.get_download_clients()
        ):
            return True
        return self._post_download_client(
            "qBittorrent (AMM)",
            "QBittorrent",
            "QBittorrentSettings",
            [
                {"name": "host", "value": host},
                {"name": "port", "value": port},
                {"name": "username", "value": username},
                {"name": "password", "value": password},
                {"name": self.category_field, "value": category},
                {"name": "useSsl", "value": False},
            ],
        )

    def _post_download_client(
        self,
        name: str,
        implementation: str,
        config_contract: str,
        fields: list[dict[str, Any]],
    ) -> bool:
        return post_servarr_download_client(
            self.base_url,
            self._headers(),
            name=name,
            implementation=implementation,
            config_contract=config_contract,
            fields=fields,
            label=self.label,
        )


class ConfigUnsupported(Exception):
    """The app's settings API does not expose a field this rule needs."""


def servarr_config_get(
    base_url: str, headers: dict[str, str], section: str
) -> dict[str, Any]:
    resp = requests.get(f"{base_url}/config/{section}", headers=headers, timeout=5.0)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, dict):
        raise ConfigUnsupported(f"config/{section} returned no object")
    return data


def servarr_config_read(
    base_url: str, headers: dict[str, str], section: str, keys: list[str]
) -> dict[str, Any]:
    """Current values of *keys*; a missing key means this app version lacks the setting."""
    cfg = servarr_config_get(base_url, headers, section)
    missing = [key for key in keys if key not in cfg]
    if missing:
        raise ConfigUnsupported(f"config/{section} has no {', '.join(missing)}")
    return {key: cfg[key] for key in keys}


def servarr_config_apply(
    base_url: str, headers: dict[str, str], section: str, values: dict[str, Any]
) -> None:
    """Read-then-write round trip, like the app's own UI; only *values* change."""
    cfg = servarr_config_get(base_url, headers, section)
    cfg.update(values)
    resp = requests.put(
        f"{base_url}/config/{section}", headers=headers, json=cfg, timeout=8.0
    )
    if resp.status_code not in (200, 201, 202):
        raise RuntimeError(f"config/{section} update failed ({resp.status_code})")


def servarr_notifications(
    base_url: str, headers: dict[str, str], implementation: str
) -> list[dict[str, Any]]:
    """The app's connections of one kind (Settings → Connect). Secret fields come back masked."""
    resp = requests.get(f"{base_url}/notification", headers=headers, timeout=5.0)
    resp.raise_for_status()
    rows = resp.json()
    if not isinstance(rows, list):
        return []
    return [
        row
        for row in rows
        if isinstance(row, dict) and row.get("implementation") == implementation
    ]


def servarr_notification_schema(
    base_url: str, headers: dict[str, str], implementation: str
) -> dict[str, Any]:
    """The app's template for one connection kind. No schema entry means unsupported."""
    resp = requests.get(f"{base_url}/notification/schema", headers=headers, timeout=8.0)
    resp.raise_for_status()
    schema = next(
        (
            row
            for row in resp.json()
            if isinstance(row, dict) and row.get("implementation") == implementation
        ),
        None,
    )
    if schema is None:
        raise ConfigUnsupported(f"no {implementation} connection in this app version")
    return schema


def servarr_supported_events(schema: dict[str, Any]) -> set[str]:
    """Event flags (onDownload, onRename, …) this connection kind supports in this app version."""
    return {
        f"on{key[len('supportsOn'):]}"
        for key, value in schema.items()
        if key.startswith("supportsOn") and value
    }


def servarr_notification_test(
    base_url: str, headers: dict[str, str], row: dict[str, Any]
) -> bool:
    """Run the app's own connection test. A masked secret is filled in by the app itself."""
    resp = requests.post(
        f"{base_url}/notification/test", headers=headers, json=row, timeout=20.0
    )
    return resp.status_code in (200, 201, 202, 204)


def servarr_notification_update(
    base_url: str,
    headers: dict[str, str],
    row: dict[str, Any],
    *,
    fields: dict[str, Any],
    flags: tuple[str, ...] = (),
) -> None:
    """Change only *fields* and turn on *flags* in an existing connection; the rest stays as it is."""
    payload = {**row, "fields": [dict(f) for f in row.get("fields") or []]}
    for field in payload["fields"]:
        if field.get("name") in fields:
            field["value"] = fields[field["name"]]
    for flag in flags:
        payload[flag] = True
    resp = requests.put(
        f"{base_url}/notification/{row['id']}",
        headers=headers,
        params={"forceSave": "true"},
        json=payload,
        timeout=15.0,
    )
    if resp.status_code not in (200, 201, 202):
        raise RuntimeError(f"notification update failed ({resp.status_code})")


def servarr_notification_add(
    base_url: str,
    headers: dict[str, str],
    *,
    implementation: str,
    name: str,
    fields: dict[str, Any],
    flags: tuple[str, ...] = ("onGrab", "onDownload", "onUpgrade", "onRename"),
) -> None:
    """Create a connection from the app's own schema. No schema entry means unsupported."""
    schema = servarr_notification_schema(base_url, headers, implementation)
    known = {f.get("name") for f in schema.get("fields") or []}
    missing = [key for key in fields if key not in known]
    if missing:
        raise ConfigUnsupported(f"{implementation} has no field {', '.join(missing)}")
    for field in schema["fields"]:
        if field.get("name") in fields:
            field["value"] = fields[field["name"]]
    payload = {**schema, "name": name}
    for flag in flags:
        if flag in schema or flag in servarr_supported_events(schema):
            payload[flag] = True
    post = requests.post(
        f"{base_url}/notification",
        headers=headers,
        params={"forceSave": "true"},
        json=payload,
        timeout=15.0,
    )
    if post.status_code not in (200, 201):
        raise RuntimeError(f"notification create failed ({post.status_code})")


def servarr_clients_read(
    base_url: str, headers: dict[str, str], keys: tuple[str, ...]
) -> dict[str, Any]:
    """True per key only when every download client has it on."""
    resp = requests.get(f"{base_url}/downloadclient", headers=headers, timeout=5.0)
    resp.raise_for_status()
    clients = [c for c in resp.json() if isinstance(c, dict)]
    if not clients:
        raise ConfigUnsupported("no download client yet")
    missing = [k for k in keys if any(k not in c for c in clients)]
    if missing:
        raise ConfigUnsupported(f"download client has no {', '.join(missing)}")
    return {k: all(bool(c[k]) for c in clients) for k in keys}


def servarr_clients_apply(
    base_url: str, headers: dict[str, str], values: dict[str, Any]
) -> None:
    resp = requests.get(f"{base_url}/downloadclient", headers=headers, timeout=5.0)
    resp.raise_for_status()
    for client in resp.json():
        if not isinstance(client, dict) or all(
            client.get(k) == v for k, v in values.items()
        ):
            continue
        client.update(values)
        put = requests.put(
            f"{base_url}/downloadclient/{client['id']}",
            headers=headers,
            params={"forceSave": "true"},
            json=client,
            timeout=10.0,
        )
        if put.status_code not in (200, 202):
            raise RuntimeError(f"download client update failed ({put.status_code})")


STOCK_QUALITY_PROFILES = frozenset(
    {"Any", "SD", "HD-720p", "HD-1080p", "Ultra-HD", "HD - 720p/1080p"}
)


def servarr_removable_stock_profiles(
    base_url: str,
    headers: dict[str, str],
    library_path: str,
    keep_ids: frozenset[int] = frozenset(),
) -> list[dict[str, Any]]:
    """Unused built-in profiles, but only once other profiles (Recyclarr's) exist.

    Raises when none exist yet, so the rule retries after Recyclarr has synced.
    """
    resp = requests.get(f"{base_url}/qualityprofile", headers=headers, timeout=8.0)
    resp.raise_for_status()
    profiles = [p for p in resp.json() if isinstance(p, dict)]
    if not any(p.get("name") not in STOCK_QUALITY_PROFILES for p in profiles):
        raise RuntimeError("no synced quality profiles yet")
    items = requests.get(f"{base_url}{library_path}", headers=headers, timeout=20.0)
    items.raise_for_status()
    used = {
        i.get("qualityProfileId") for i in items.json() if isinstance(i, dict)
    } | set(keep_ids)
    return [
        p
        for p in profiles
        if p.get("name") in STOCK_QUALITY_PROFILES and p.get("id") not in used
    ]


def servarr_delete_profiles(
    base_url: str, headers: dict[str, str], profiles: list[dict[str, Any]]
) -> None:
    for profile in profiles:
        resp = requests.delete(
            f"{base_url}/qualityprofile/{profile['id']}", headers=headers, timeout=8.0
        )
        if resp.status_code not in (200, 204):
            raise RuntimeError(f"quality profile delete failed ({resp.status_code})")
