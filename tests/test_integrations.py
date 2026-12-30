"""
tests/test_integrations.py — Tests for the automatic integration engine and client adapters.
"""

from configparser import ConfigParser
from pathlib import Path
import json
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

from api.app import create_app
from core.crypto import secret_store
from core.integrations.credentials import (
    get_application_api_key,
    set_application_api_key,
)
from core.integrations.bazarr import BazarrClient
from core.integrations.hooks import (
    write_neutarr_config,
    write_recyclarr_config,
)
from core.integrations.nzbget import NZBGetClient
from core.integrations.prowlarr import ProwlarrClient
from applications.qbittorrent.webui import (
    ensure_vpn_network_interface,
    ensure_webui_localhost_access,
    qbittorrent_pbkdf2,
)
from core.integrations.qbittorrent import QBittorrentClient
from core.integrations.sabnzbd import SABnzbdClient, write_bootstrap_ini
from core.integrations.seerr import SeerrClient
from core.integrations.sonarr import SonarrClient
from core.integrations.engine import IntegrationEngine, _register_download_clients
from core.vpn import TORRENT_BRIDGE_HOST


def test_credentials_discovery(tmp_path: Path):
    app_cfg_dir = tmp_path / "sonarr"
    app_cfg_dir.mkdir(parents=True)
    xml_file = app_cfg_dir / "config.xml"
    xml_file.write_text(
        "<Config><ApiKey>0123456789abcdef0123456789abcdef</ApiKey></Config>",
        encoding="utf-8",
    )

    key = get_application_api_key("sonarr", app_config_dir=app_cfg_dir)
    assert key == "0123456789abcdef0123456789abcdef"

    # Verify persisted in SecretStore
    assert (
        secret_store.get_secret("sonarr_api_key") == "0123456789abcdef0123456789abcdef"
    )

    # Test explicit set
    set_application_api_key("radarr", "fedcba9876543210fedcba9876543210")
    assert get_application_api_key("radarr") == "fedcba9876543210fedcba9876543210"

    sab_dir = tmp_path / "sabnzbd"
    sab_dir.mkdir()
    set_application_api_key("sabnzbd", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
    (sab_dir / "sabnzbd.ini").write_text(
        '[misc]\napi_key = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"\nusername = amm\n',
        encoding="utf-8",
    )
    assert (
        get_application_api_key("sabnzbd", app_config_dir=sab_dir)
        == "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    )

    seerr_dir = tmp_path / "seerr"
    seerr_dir.mkdir()
    (seerr_dir / "settings.json").write_text(
        '{"main":{"apiKey":"seerr-api-key-abcdefghijklmnopqrstuvwxyz"}}',
        encoding="utf-8",
    )
    assert (
        get_application_api_key("seerr", app_config_dir=seerr_dir)
        == "seerr-api-key-abcdefghijklmnopqrstuvwxyz"
    )

    baz_dir = tmp_path / "bazarr"
    (baz_dir / "config").mkdir(parents=True)
    (baz_dir / "config" / "config.yaml").write_text(
        "auth:\n  apikey: abcdef0123456789abcdef0123456789\n  username: amm\nsonarr:\n  apikey: ''\n",
        encoding="utf-8",
    )
    assert (
        get_application_api_key("bazarr", app_config_dir=baz_dir)
        == "abcdef0123456789abcdef0123456789"
    )

    set_application_api_key(
        "jellyfin", "jf-user-supplied-key-abcdefghijklmnopqrstuvwxyz"
    )
    assert get_application_api_key(
        "jellyfin", app_config_dir=tmp_path / "jellyfin-empty"
    ) == ("jf-user-supplied-key-abcdefghijklmnopqrstuvwxyz")


@patch("requests.get")
def test_sabnzbd_client(mock_get):
    cats = ["default"]
    servers: list[dict] = []

    def fake_get(url, params=None, timeout=5.0):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mode = (params or {}).get("mode")
        payload: dict = {"status": True}
        if mode == "get_cats":
            payload = {"categories": list(cats), "status": True}
        elif mode == "get_config" and (params or {}).get("section") == "servers":
            payload = {"config": {"servers": list(servers)}, "status": True}
        elif mode == "set_config" and (params or {}).get("section") == "categories":
            cats.append(str((params or {}).get("name") or ""))
            payload = {"status": True, "categories": list(cats)}
        elif mode == "set_config" and (params or {}).get("section") == "servers":
            servers.append(
                {
                    "name": (params or {}).get("name"),
                    "host": (params or {}).get("host"),
                    "username": (params or {}).get("username"),
                }
            )
            payload = {"status": True, "config": {"servers": list(servers)}}
        elif mode == "del_config":
            ident = str((params or {}).get("keyword") or "").lower()
            servers[:] = [
                row for row in servers if str(row.get("name") or "").lower() != ident
            ]
        mock_resp.content = b"{}"
        mock_resp.json.return_value = payload
        return mock_resp

    mock_get.side_effect = fake_get
    client = SABnzbdClient(api_key="sab_key_123")
    assert "default" in client.get_categories()
    assert client.add_category("sonarr", "tv") is True
    assert "sonarr" in cats
    cat_call = next(
        call.kwargs["params"]
        for call in mock_get.call_args_list
        if call.kwargs["params"].get("mode") == "set_config"
        and call.kwargs["params"].get("section") == "categories"
    )
    assert cat_call["name"] == "sonarr"
    assert cat_call["dir"] == "tv"
    mock_get.reset_mock()
    assert (
        client.add_news_server(
            host="news.example.com", username="nzb-user", password="secret"
        )
        is True
    )
    server_calls = [
        call.kwargs["params"]
        for call in mock_get.call_args_list
        if call.kwargs["params"].get("mode") == "set_config"
        and call.kwargs["params"].get("section") == "servers"
    ]
    assert len(server_calls) == 1
    saved = server_calls[0]
    assert "keyword" not in saved
    assert saved["name"] == "news.example.com"
    assert saved["host"] == "news.example.com"
    assert saved["username"] == "nzb-user"
    assert saved["password"] == "secret"
    assert saved["ssl"] == "1"
    assert saved["enable"] == "1"
    assert not any(
        call.kwargs["params"].get("mode") == "addserver"
        for call in mock_get.call_args_list
    )


@patch("requests.get")
def test_sabnzbd_news_server_skips_existing_and_drops_junk_rows(mock_get):
    servers = [
        {"name": "host", "host": "news.example.com"},
        {"name": "ssl", "host": ""},
        {"name": "news.example.com", "host": "news.example.com"},
    ]

    def fake_get(url, params=None, timeout=5.0):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mode = (params or {}).get("mode")
        if mode == "get_config":
            payload = {"config": {"servers": list(servers)}, "status": True}
        elif mode == "del_config":
            ident = str((params or {}).get("keyword") or "").lower()
            servers[:] = [
                row for row in servers if str(row.get("name") or "").lower() != ident
            ]
            payload = {"status": True}
        else:
            payload = {"status": True}
        mock_resp.content = b"{}"
        mock_resp.json.return_value = payload
        return mock_resp

    mock_get.side_effect = fake_get
    client = SABnzbdClient(api_key="k")
    assert (
        client.add_news_server(host="news.example.com", username="u", password="p")
        is True
    )
    names = {row["name"] for row in servers}
    assert names == {"news.example.com"}
    assert not any(
        call.kwargs["params"].get("mode") == "set_config"
        for call in mock_get.call_args_list
    )


def test_strip_junk_servers_ini(tmp_path: Path):
    from core.integrations.sabnzbd import strip_junk_servers_ini

    path = tmp_path / "sabnzbd.ini"
    path.write_text(
        "[servers]\n"
        "[[connections]]\n"
        "host = news.newshosting.com\n"
        "[[displayname]]\n"
        "enable = 1\n"
        "[[enable]]\n"
        "ssl = 1\n"
        "[[host]]\n"
        "port = 563\n"
        "[[news.newshosting.com]]\n"
        "host = news.newshosting.com\n"
        "username = nzb-user\n",
        encoding="utf-8",
    )
    assert strip_junk_servers_ini(path) == 4
    text = path.read_text(encoding="utf-8")
    assert "[[news.newshosting.com]]" in text
    assert "[[connections]]" not in text
    assert "[[displayname]]" not in text
    assert "[[enable]]" not in text
    assert "[[host]]" not in text


def test_sabnzbd_bootstrap_ini_includes_usenet(tmp_path: Path):
    path = tmp_path / "sabnzbd.ini"
    written = write_bootstrap_ini(
        path,
        port=8085,
        complete_dir="/data/downloads/complete",
        incomplete_dir="/data/downloads/incomplete",
        username="admin",
        password="space pass",
        usenet={
            "host": "news.example.com",
            "port": 563,
            "ssl": True,
            "username": "nzb-user",
            "password": "p#secret",
            "connections": 20,
        },
        api_key="aabbccddeeff00112233445566778899",
    )
    text = written.read_text(encoding="utf-8")
    assert "port = 8085" in text
    assert "api_key = aabbccddeeff00112233445566778899" in text
    assert "[[sonarr]]" in text
    assert "dir = tv" in text
    assert "[[radarr]]" in text
    assert "[[news.example.com]]" in text
    assert "connections = 20" in text
    assert "ssl = 1" in text
    assert "helpful_warnings = 0" in text
    assert "inet_exposure = 5" in text
    assert "host_whitelist = localhost,127.0.0.1,::1" in text
    assert "local_ranges = 10.0.0.0/8,172.16.0.0/12,192.168.0.0/16" in text
    write_bootstrap_ini(path, port=1, complete_dir="x", incomplete_dir="y")
    assert "port = 8085" in path.read_text(encoding="utf-8")


def test_ensure_sabnzbd_public_access_sets_exposure_and_whitelist(
    tmp_path: Path, monkeypatch
):
    from core.integrations.sabnzbd import ensure_sabnzbd_public_access
    from core.public_hostnames import save_hostnames
    from core.settings import Settings

    cfg = Settings(config_dir=tmp_path, public_app_base_domain="example.com")
    monkeypatch.setattr("core.settings.settings", cfg)
    monkeypatch.setattr("core.public_hostnames.settings", cfg)
    sab_dir = tmp_path / "sabnzbd"
    sab_dir.mkdir()
    ini = sab_dir / "sabnzbd.ini"
    ini.write_text(
        "[misc]\n"
        "host = 0.0.0.0\n"
        "port = 8085\n"
        "api_key = aabbccddeeff00112233445566778899\n"
        "username = admin\n"
        "password = secret\n"
        "inet_exposure = 0\n"
        "host_whitelist = localhost\n"
        "\n[categories]\n",
        encoding="utf-8",
    )
    save_hostnames(
        {"sabnzbd": {"subdomain": "usenet", "enabled": True}},
        app_settings=cfg,
    )
    assert ensure_sabnzbd_public_access(sab_dir, port=8085) is True
    config = ConfigParser(interpolation=None)
    config.read(ini, encoding="utf-8")
    assert config["misc"].getint("inet_exposure") == 5
    whitelist = {host.strip() for host in config["misc"]["host_whitelist"].split(",")}
    assert {"usenet.example.com", "localhost"} <= whitelist
    # SABnzbd always trusts loopback and warns when it is listed here.
    assert config["misc"]["local_ranges"] == "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
    # Second pass should be a no-op once values match.
    assert ensure_sabnzbd_public_access(sab_dir, port=8085) is False


def test_sabnzbd_post_install_seeds_ini_and_api_key(tmp_path: Path, monkeypatch):
    from applications.sabnzbd import SabnzbdApp
    from core.integrations.credentials import get_application_api_key

    monkeypatch.setattr(
        "core.integrations.usenet.load_usenet_server",
        lambda: {
            "host": "news.example.com",
            "port": 563,
            "ssl": True,
            "username": "nzb-user",
            "password": "nzb-secret",
            "connections": 12,
        },
    )
    monkeypatch.setattr(
        "core.shared_credentials.shared_admin_credentials",
        lambda: ("admin", "shared-pass"),
    )
    app = SabnzbdApp(
        base_config_dir=tmp_path / "config", base_install_dir=tmp_path / "apps"
    )
    app.post_install()
    ini = app.config_dir / "sabnzbd.ini"
    text = ini.read_text(encoding="utf-8")
    from core.integrations.sabnzbd import read_sabnzbd_ini_server

    assert read_sabnzbd_ini_server(app.config_dir)["host"] == "news.example.com"
    assert "connections = 12" in text
    assert "username = admin" in text
    key = get_application_api_key("sabnzbd", app_config_dir=app.config_dir)
    assert key
    assert len(key) >= 32
    mode = ini.stat().st_mode & 0o777
    assert mode == 0o600


@patch("requests.Session.post")
@patch("requests.Session.get")
def test_qbittorrent_client(mock_get, mock_post):
    mock_post_resp = MagicMock()
    mock_post_resp.status_code = 200
    mock_post_resp.text = "Ok."
    mock_post_resp.headers = {}
    mock_post.return_value = mock_post_resp

    mock_get_resp = MagicMock()
    mock_get_resp.status_code = 200
    mock_get_resp.json.return_value = {}
    mock_get.return_value = mock_get_resp

    client = QBittorrentClient()
    assert client.login() is True
    assert client.create_category("sonarr", "/downloads/torrents/tv") is True
    assert (
        client.set_download_paths(
            "/data/downloads/torrents", "/data/downloads/incomplete"
        )
        is True
    )
    posted = mock_post.call_args_list[-1]
    body = posted.kwargs.get("data") or posted[1].get("data")
    prefs = json.loads(body["json"])
    assert prefs["lsd"] is False
    assert prefs["max_ratio"] == -1
    assert prefs["max_seeding_time"] == -1
    assert prefs["max_connec"] == 800
    assert prefs["upnp"] is False
    assert prefs["anonymous_mode"] is False


@patch("requests.get")
@patch("requests.post")
def test_sonarr_client(mock_post, mock_get):
    mock_get_resp = MagicMock()
    mock_get_resp.status_code = 200
    mock_get_resp.json.return_value = []
    mock_get.return_value = mock_get_resp

    mock_post_resp = MagicMock()
    mock_post_resp.status_code = 201
    mock_post.return_value = mock_post_resp

    client = SonarrClient(api_key="sonarr_key_123")
    assert client.add_root_folder("/data/media/tv") is True
    assert client.add_sabnzbd_client(api_key="sab_key") is True
    assert client.add_qbittorrent_client() is True
    assert client.add_nzbget_client() is True


@patch("requests.get")
@patch("requests.put")
def test_sonarr_naming_uses_servarr_tokens(mock_put, mock_get):
    mock_get.return_value.status_code = 200
    mock_get.return_value.json.return_value = {"id": 1}
    mock_put.return_value.status_code = 202

    assert SonarrClient(api_key="k").configure_naming_defaults() is True
    payload = mock_put.call_args.kwargs["json"]
    assert "{season:00}" in payload["standardEpisodeFormat"]
    assert "{episode:00}" in payload["standardEpisodeFormat"]
    assert "{season:02d}" not in payload["standardEpisodeFormat"]


def test_register_download_clients_skips_clients_that_are_not_ready():
    called: list[str] = []
    assert (
        _register_download_clients(
            ["qbittorrent"],
            add_sab=lambda: called.append("sab") or True,
            add_nzb=lambda: called.append("nzb") or True,
            add_qb=lambda: called.append("qb") or True,
        )
        is True
    )
    assert called == ["qb"]
    assert (
        _register_download_clients(
            [], add_sab=lambda: False, add_nzb=lambda: False, add_qb=lambda: False
        )
        is True
    )


def test_downloaders_for_arr_uses_running_apps():
    engine = IntegrationEngine()
    with (
        patch.object(
            engine,
            "_installed",
            side_effect=lambda name: name in {"sabnzbd", "qbittorrent"},
        ),
        patch.object(
            engine,
            "_is_app_running",
            side_effect=lambda name: name in {"sabnzbd", "qbittorrent"},
        ),
    ):
        assert engine._downloaders_for_arr(sab_key="abc") == ["sabnzbd", "qbittorrent"]
        assert engine._downloaders_for_arr(sab_key=None) == ["qbittorrent"]


def test_prowlarr_reaches_usenet_over_the_vpn_bridge():
    engine = IntegrationEngine()
    with patch(
        "core.integrations.engine.vpn_manager.uses_netns_isolation", return_value=False
    ):
        assert engine._prowlarr_client_host("sabnzbd") == "127.0.0.1"
        assert engine._prowlarr_client_host("qbittorrent") == "127.0.0.1"
    with patch(
        "core.integrations.engine.vpn_manager.uses_netns_isolation", return_value=True
    ):
        assert engine._prowlarr_client_host("sabnzbd") == TORRENT_BRIDGE_HOST
        assert engine._prowlarr_client_host("nzbget") == TORRENT_BRIDGE_HOST
        assert engine._prowlarr_client_host("qbittorrent") == "127.0.0.1"


@patch("requests.get")
@patch("requests.post")
def test_sonarr_adds_download_client_with_force_save(mock_post, mock_get):
    def fake_get(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if url.endswith("/downloadclient/schema"):
            resp.json.return_value = [
                {
                    "implementation": "QBittorrent",
                    "protocol": "torrent",
                    "priority": 1,
                    "fields": [
                        {"name": "host", "value": ""},
                        {"name": "port", "value": 8080},
                        {"name": "username", "value": ""},
                        {"name": "password", "value": ""},
                        {"name": "tvCategory", "value": ""},
                    ],
                }
            ]
        else:
            resp.json.return_value = []
        return resp

    mock_get.side_effect = fake_get
    mock_post.return_value.status_code = 201
    assert (
        SonarrClient(api_key="k").add_qbittorrent_client(
            port=8081, username="amm", password="pw"
        )
        is True
    )
    assert mock_post.call_args.kwargs["params"] == {"forceSave": "true"}
    fields = {
        item["name"]: item.get("value")
        for item in mock_post.call_args.kwargs["json"]["fields"]
    }
    assert fields["host"] == "127.0.0.1"
    assert fields["port"] == 8081
    assert fields["password"] == "pw"
    assert mock_post.call_args.kwargs["json"]["protocol"] == "torrent"


@patch("requests.get")
@patch("requests.post")
def test_sonarr_adds_sabnzbd_from_pascal_schema(mock_post, mock_get):
    def fake_get(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if url.endswith("/downloadclient/schema"):
            resp.json.return_value = [
                {
                    "implementation": "Sabnzbd",
                    "protocol": "usenet",
                    "priority": 1,
                    "fields": [
                        {"name": "Host", "value": "localhost"},
                        {"name": "Port", "value": 8080},
                        {"name": "ApiKey", "value": ""},
                        {"name": "Username", "value": ""},
                        {"name": "Password", "value": ""},
                        {"name": "TvCategory", "value": "tv"},
                    ],
                }
            ]
        else:
            resp.json.return_value = []
        return resp

    mock_get.side_effect = fake_get
    mock_post.return_value.status_code = 201
    assert (
        SonarrClient(api_key="k").add_sabnzbd_client(
            port=8085,
            api_key="sabkeysabkeysabkeysabkeysabkey12",
            category="sonarr",
            username="amm",
            password="pw",
        )
        is True
    )
    fields = {
        item["name"]: item.get("value")
        for item in mock_post.call_args.kwargs["json"]["fields"]
    }
    assert fields["Host"] == "127.0.0.1"
    assert fields["Port"] == 8085
    assert fields["ApiKey"] == "sabkeysabkeysabkeysabkeysabkey12"
    assert fields["TvCategory"] == "sonarr"
    assert fields["Username"] == "amm"
    assert mock_post.call_args.kwargs["json"]["protocol"] == "usenet"


def test_qbittorrent_profile_bypasses_localhost_auth(tmp_path: Path):
    conf = ensure_webui_localhost_access(tmp_path)
    text = conf.read_text(encoding="utf-8")
    assert "WebUI\\LocalHostAuth=false" in text
    assert "127.0.0.0/8" in text
    assert "10.200.200.0/24" in text
    assert "Session\\LSDEnabled=false" in text
    assert "Session\\GlobalMaxRatio=-1" in text
    assert "Bittorrent\\Encryption=0" in text
    assert "Connection\\InterfaceListenIPv6=false" in text
    assert "Connection\\UPnP=false" in text
    nested = tmp_path / "qBittorrent" / "config" / "qBittorrent.conf"
    assert nested.is_file()
    assert "10.200.200.0/24" in nested.read_text(encoding="utf-8")


def test_qbittorrent_binds_vpn_interface_and_disables_ipv6(tmp_path: Path):
    ensure_webui_localhost_access(tmp_path)
    ensure_vpn_network_interface(tmp_path, "wg0")
    text = (tmp_path / "qBittorrent" / "qBittorrent.conf").read_text(encoding="utf-8")
    assert "Session\\Interface=wg0" in text
    assert "Session\\InterfaceName=wg0" in text
    assert "Connection\\Interface=wg0" in text
    assert "Connection\\InterfaceName=wg0" in text
    assert "Connection\\InterfaceListenIPv6=false" in text
    ensure_vpn_network_interface(tmp_path, None)
    cleared = (tmp_path / "qBittorrent" / "qBittorrent.conf").read_text(
        encoding="utf-8"
    )
    assert (
        "Session\\Interface=\n" in cleared
        or "Session\\Interface=\r\n" in cleared
        or "Session\\Interface=" in cleared
    )
    assert "Session\\InterfaceName=" in cleared
    assert "Session\\Interface=wg0" not in cleared


def test_vuetorrent_ui_root_requires_public_folder(tmp_path: Path):
    from applications.qbittorrent.vuetorrent import (
        _find_ui_root,
        ui_ready,
        vuetorrent_dir,
    )

    staging = tmp_path / "staging"
    wrapped = staging / "vuetorrent"
    public = wrapped / "public"
    public.mkdir(parents=True)
    (public / "index.html").write_text("<html></html>", encoding="utf-8")
    (wrapped / "version.txt").write_text("1\n", encoding="utf-8")
    assert _find_ui_root(staging) == wrapped
    assert _find_ui_root(wrapped) == wrapped

    # Wrong layout (index.html at RootFolder) must not count as ready.
    bad = vuetorrent_dir(tmp_path / "qb-config")
    bad.mkdir(parents=True)
    (bad / "index.html").write_text("<html></html>", encoding="utf-8")
    assert ui_ready(tmp_path / "qb-config") is False
    good_public = bad / "public"
    good_public.mkdir()
    (good_public / "index.html").write_text("<html></html>", encoding="utf-8")
    assert ui_ready(tmp_path / "qb-config") is True


def test_qbittorrent_conf_quotes_vuetorrent_path_with_spaces(tmp_path: Path):
    profile = tmp_path / "AIO Media Server Manager" / "qbittorrent"
    ui = profile / "vuetorrent"
    (ui / "public").mkdir(parents=True)
    (ui / "public" / "index.html").write_text("<html></html>", encoding="utf-8")
    conf = ensure_webui_localhost_access(profile, alternative_ui_root=ui)
    text = conf.read_text(encoding="utf-8")
    line = next(
        item for item in text.splitlines() if item.startswith("WebUI\\RootFolder=")
    )
    assert line.startswith('WebUI\\RootFolder="')
    assert "AIO Media Server Manager" in line
    assert line.endswith('"')


def test_qbittorrent_conf_enables_vuetorrent(tmp_path: Path):
    ui = tmp_path / "vuetorrent"
    (ui / "public").mkdir(parents=True)
    (ui / "public" / "index.html").write_text("<html></html>", encoding="utf-8")
    conf = ensure_webui_localhost_access(tmp_path, alternative_ui_root=ui)
    text = conf.read_text(encoding="utf-8")
    assert "WebUI\\AlternativeUIEnabled=true" in text
    assert str(ui.resolve()) in text
    conf = ensure_webui_localhost_access(tmp_path, alternative_ui_root=None)
    text = conf.read_text(encoding="utf-8")
    assert "WebUI\\AlternativeUIEnabled=false" in text


def test_qbittorrent_profile_seeds_shared_webui_password(tmp_path: Path):
    conf = ensure_webui_localhost_access(
        tmp_path, username="amm", password="SharedPass123!"
    )
    text = conf.read_text(encoding="utf-8")
    assert "WebUI\\Username=amm" in text
    assert "WebUI\\Password_PBKDF2=" in text
    hashed = qbittorrent_pbkdf2("SharedPass123!", salt=b"0123456789abcdef")
    assert hashed.startswith('"@ByteArray(')
    first = next(
        line for line in text.splitlines() if line.startswith("WebUI\\Password_PBKDF2=")
    )
    ensure_webui_localhost_access(tmp_path, username="amm", password="OtherPass123!")
    second = next(
        line
        for line in conf.read_text(encoding="utf-8").splitlines()
        if line.startswith("WebUI\\Password_PBKDF2=")
    )
    assert first != second


@patch("requests.get")
@patch("requests.post")
def test_prowlarr_client(mock_post, mock_get):
    mock_get_resp = MagicMock()
    mock_get_resp.status_code = 200
    mock_get_resp.json.return_value = []
    mock_get.return_value = mock_get_resp

    mock_post_resp = MagicMock()
    mock_post_resp.status_code = 201
    mock_post.return_value = mock_post_resp

    client = ProwlarrClient(api_key="prowlarr_key_123")
    assert client.sync_sonarr(sonarr_api_key="sonarr_key") is True
    assert client.sync_radarr(radarr_api_key="radarr_key") is True
    assert client.sync_lidarr(lidarr_api_key="lidarr_key") is True
    assert client.add_flaresolverr() is True


@patch("requests.get")
@patch("requests.post")
def test_prowlarr_adds_download_clients(mock_post, mock_get):
    def fake_get(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if url.endswith("/downloadclient/schema"):
            resp.json.return_value = [
                {
                    "implementation": "Sabnzbd",
                    "protocol": "usenet",
                    "priority": 1,
                    "fields": [
                        {"name": "host", "value": "localhost"},
                        {"name": "port", "value": 8080},
                        {"name": "apiKey", "value": ""},
                        {"name": "category", "value": "prowlarr"},
                    ],
                },
                {
                    "implementation": "QBittorrent",
                    "protocol": "torrent",
                    "priority": 1,
                    "fields": [
                        {"name": "host", "value": "localhost"},
                        {"name": "port", "value": 8080},
                        {"name": "username", "value": ""},
                        {"name": "password", "value": ""},
                        {"name": "category", "value": "prowlarr"},
                    ],
                },
                {
                    "implementation": "Nzbget",
                    "protocol": "usenet",
                    "priority": 1,
                    "fields": [
                        {"name": "host", "value": "localhost"},
                        {"name": "port", "value": 6789},
                        {"name": "username", "value": ""},
                        {"name": "password", "value": ""},
                        {"name": "category", "value": "prowlarr"},
                    ],
                },
            ]
        else:
            resp.json.return_value = []
        return resp

    mock_get.side_effect = fake_get
    mock_post.return_value.status_code = 201
    client = ProwlarrClient(api_key="prowlarr_key_123")
    assert (
        client.add_sabnzbd_client(
            host="10.200.200.1",
            port=8085,
            api_key="sab_key",
            username="amm",
            password="pw",
        )
        is True
    )
    assert (
        client.add_qbittorrent_client(port=8081, username="amm", password="pw") is True
    )
    assert (
        client.add_nzbget_client(
            host="10.200.200.1", port=6789, username="nzb", password="secret"
        )
        is True
    )
    posted = [call.kwargs["json"] for call in mock_post.call_args_list]
    assert [item["implementation"] for item in posted] == [
        "Sabnzbd",
        "QBittorrent",
        "Nzbget",
    ]
    assert all(
        call.kwargs["params"] == {"forceSave": "true"}
        for call in mock_post.call_args_list
    )
    sab_fields = {item["name"]: item.get("value") for item in posted[0]["fields"]}
    qb_fields = {item["name"]: item.get("value") for item in posted[1]["fields"]}
    assert sab_fields["host"] == "10.200.200.1"
    assert sab_fields["apiKey"] == "sab_key"
    assert sab_fields["category"] == "prowlarr"
    assert qb_fields["host"] == "127.0.0.1"
    assert qb_fields["port"] == 8081
    assert posted[1]["protocol"] == "torrent"


@patch("requests.get")
@patch("requests.post")
def test_prowlarr_skips_download_client_that_already_exists(mock_post, mock_get):
    mock_get.return_value.status_code = 200
    mock_get.return_value.json.return_value = [
        {"implementation": "QBittorrent", "name": "qBittorrent"}
    ]
    client = ProwlarrClient(api_key="k")
    assert client.add_qbittorrent_client() is True
    mock_post.assert_not_called()


def test_seerr_client():
    http = MagicMock()
    get_resp = MagicMock()
    get_resp.status_code = 200
    get_resp.json.return_value = []
    http.get.return_value = get_resp
    post_resp = MagicMock()
    post_resp.status_code = 201
    http.post.return_value = post_resp

    client = SeerrClient(api_key="seerr_key_123", http=http)
    assert client.connect_sonarr(api_key="sonarr_key") is True
    assert client.connect_radarr(api_key="radarr_key") is True
    assert client.connect_jellyfin(api_key="jelly_key") is True
    assert client.connect_plex(port=32400) is True


def test_integration_endpoints(signed_in):
    app = create_app()
    client = TestClient(app)
    client.headers.update(signed_in(client))

    # Status
    res_status = client.get("/api/integrations/status")
    assert res_status.status_code == 200
    assert "integrations" in res_status.json()

    # Run wiring
    res_run = client.post("/api/integrations/run")
    assert res_run.status_code == 200
    data = res_run.json()
    assert data["status"] == "completed"
    assert len(data["steps"]) >= 4
    targets = {step["target"] for step in data["steps"]}
    assert {
        "storage",
        "seerr",
        "bazarr",
        "recyclarr",
        "nzbget",
        "jellyfin",
        "lidarr",
    }.issubset(targets)
    skipped = {step["target"] for step in data["steps"] if step["status"] == "skipped"}
    assert "lidarr" in skipped
    assert "whisparr" not in targets
    assert "readarr" not in targets
    assert "libraries" in data["layout"]
    assert "tv" in data["layout"]["libraries"]
    assert "books" in data["layout"]["libraries"]
    assert "audiobooks" not in data["layout"]["libraries"]
    assert "incomplete" in data["layout"]


@patch("requests.post")
def test_nzbget_client(mock_post):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"result": []}
    mock_post.return_value = mock_resp
    client = NZBGetClient()
    assert client.add_category("sonarr", "tv") is True
    assert (
        client.add_news_server(
            host="news.example.com", username="nzb-user", password="secret"
        )
        is True
    )


@patch("requests.post")
def test_bazarr_client(mock_post, tmp_path: Path):
    mock_resp = MagicMock()
    mock_resp.status_code = 204
    mock_resp.text = ""
    mock_post.return_value = mock_resp
    client = BazarrClient(api_key="baz")
    assert client.pair_sonarr("http://127.0.0.1:8989", "sonarr-key", tmp_path) is True
    assert client.pair_radarr("http://10.0.0.5:7878", "radarr-key", tmp_path) is True
    first = mock_post.call_args_list[0]
    assert first.kwargs["data"]["settings-sonarr-apikey"] == "sonarr-key"
    assert first.kwargs["data"]["settings-general-use_sonarr"] == "true"
    yaml_text = (tmp_path / "config" / "config.yaml").read_text(encoding="utf-8")
    assert "use_sonarr: true" in yaml_text
    assert "use_radarr: true" in yaml_text
    assert "apikey: sonarr-key" in yaml_text
    assert "apikey: radarr-key" in yaml_text
    assert "ip: 10.0.0.5" in yaml_text


@patch("core.integrations.bazarr.BazarrClient._reload")
@patch("requests.post")
def test_bazarr_pair_libraries_does_not_restart(mock_post, mock_reload, tmp_path: Path):
    mock_post.return_value = MagicMock(status_code=500, text="nope")
    client = BazarrClient(api_key="baz")
    assert (
        client.pair_libraries(
            sonarr_url="http://127.0.0.1:8989",
            sonarr_key="sonarr-key",
            radarr_url="http://127.0.0.1:7878",
            radarr_key="radarr-key",
            config_dir=tmp_path,
        )
        is True
    )
    mock_reload.assert_not_called()


def test_patch_bazarr_arr_yaml_enables_existing_blocks(tmp_path: Path):
    from core.integrations.bazarr import patch_bazarr_arr_yaml

    config = tmp_path / "config" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text(
        "general:\n  use_sonarr: false\n  use_radarr: false\n"
        "sonarr:\n  ip: 127.0.0.1\n  port: 8989\n  apikey: ''\n"
        "radarr:\n  ip: 127.0.0.1\n  port: 7878\n  apikey: ''\n",
        encoding="utf-8",
    )
    assert patch_bazarr_arr_yaml(tmp_path, "sonarr", "127.0.0.1", 8989, "s-key") is True
    assert patch_bazarr_arr_yaml(tmp_path, "radarr", "127.0.0.1", 7878, "r-key") is True
    text = config.read_text(encoding="utf-8")
    assert "use_sonarr: true" in text
    assert "use_radarr: true" in text
    assert "apikey: s-key" in text
    assert "apikey: r-key" in text
    assert "use_sonarr: false" not in text


@patch("requests.post")
def test_bazarr_set_ui_auth_sends_plaintext_and_hashes_yaml(mock_post, tmp_path: Path):
    from core.integrations.local_auth import bazarr_password_hash

    mock_post.return_value = MagicMock(status_code=201)
    client = BazarrClient(api_key="baz")
    assert client.set_ui_auth("amm", "SharedPass123!", tmp_path) is True
    payload = mock_post.call_args.kwargs["json"]
    assert payload["auth"]["username"] == "amm"
    assert payload["auth"]["password"] == "SharedPass123!"
    yaml_text = (tmp_path / "config" / "config.yaml").read_text(encoding="utf-8")
    assert "type: form" in yaml_text
    assert bazarr_password_hash("SharedPass123!") in yaml_text


@patch("core.integrations.local_auth.restart_bazarr_if_running")
@patch("requests.post")
def test_bazarr_set_ui_auth_skips_restart_when_api_ok(
    mock_post, mock_restart, tmp_path: Path
):
    mock_post.return_value = MagicMock(status_code=201)
    client = BazarrClient(api_key="baz")
    assert client.set_ui_auth("amm", "SharedPass123!", tmp_path) is True
    mock_restart.assert_not_called()


def test_optimization_hooks(tmp_path: Path):
    rec = write_recyclarr_config(
        tmp_path / "recyclarr",
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="s",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="r",
    )
    assert rec.is_file()
    rec_text = rec.read_text(encoding="utf-8")
    assert "base_url: http://127.0.0.1:8989" in rec_text
    assert rec_text.count("base_url: http://127.0.0.1:8989") == 1
    assert rec_text.count("base_url: http://127.0.0.1:7878") == 1
    assert "  tv:" in rec_text
    assert "  movies:" in rec_text
    assert "  web-1080p:" not in rec_text
    assert "d1498e7d189fbe6c7110ceaabb7473e6" in rec_text  # WEB-2160p is on by default
    assert "trash_id: 72dae194fc92bf828f32cde7744e51a1" in rec_text
    assert "trash_id: d1d67249d3890e49bc12e275d989a7e9" in rec_text
    assert "trash_id: 722b624f9af1e492284c4bc842153a38" in rec_text
    assert "reset_unmatched_scores" in rec_text
    assert (
        rec_text.count("custom_format_groups:") == 1
    )  # only the older tv shows scores
    assert "plex-imdb" in rec_text
    neu = write_neutarr_config(
        tmp_path / "neutarr",
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="s",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="r",
        lidarr_url="http://127.0.0.1:8686",
        lidarr_key="l",
    )
    assert neu.is_file()
    sonarr_hunt = (tmp_path / "neutarr" / "sonarr.json").read_text(encoding="utf-8")
    assert "hourly_cap" in sonarr_hunt
    assert "http://127.0.0.1:8989" in sonarr_hunt
    assert (tmp_path / "neutarr" / "lidarr.json").is_file()


def test_neutarr_wiring_fills_empty_default_instance(tmp_path: Path):
    root = tmp_path / "neutarr"
    root.mkdir()
    (root / "sonarr.json").write_text(
        '{"instances":[{"name":"Default","api_url":"","api_key":"","enabled":false}],"sleep_duration":1200}\n',
        encoding="utf-8",
    )
    (root / "radarr.json").write_text(
        '{"instances":[{"name":"Radarr (AMM)","api_url":"http://127.0.0.1:7878","api_key":"kept","enabled":true}]}\n',
        encoding="utf-8",
    )
    write_neutarr_config(
        root,
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="sonarr-key",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="radarr-key",
    )
    sonarr = json.loads((root / "sonarr.json").read_text(encoding="utf-8"))
    assert sonarr["instances"] == [
        {
            "name": "Sonarr (AMM)",
            "api_url": "http://127.0.0.1:8989",
            "api_key": "sonarr-key",
            "enabled": True,
        }
    ]
    assert sonarr["sleep_duration"] == 1200
    radarr = json.loads((root / "radarr.json").read_text(encoding="utf-8"))
    assert radarr["instances"][0]["api_key"] == "kept"
