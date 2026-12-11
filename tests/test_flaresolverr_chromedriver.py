import io
import subprocess
import zipfile

import applications.community as community


def test_driver_is_fetched_once_per_chrome_major(tmp_path, monkeypatch):
    chrome = tmp_path / "_internal" / "chrome" / "chrome"
    chrome.parent.mkdir(parents=True)
    chrome.write_bytes(b"chrome")
    link = tmp_path / "chromedriver"
    major, fetched = ["153"], []

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("chromedriver-linux64/chromedriver", b"driver")

    def urlopen(url, timeout):
        fetched.append(url)
        return io.BytesIO(
            archive.getvalue() if url.endswith(".zip") else f"{major[0]}.0.1.2".encode()
        )

    monkeypatch.setattr(community, "FLARESOLVERR_DRIVER_LINK", link)
    monkeypatch.setattr(community.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(
        community.subprocess,
        "run",
        lambda cmd, **_: subprocess.CompletedProcess(
            cmd, 0, f"Chromium {major[0]}.0.1.2\n"
        ),
    )
    from core.vpn import vpn_manager
    from core.vpn_isolation import VPN_APP_UID

    owners = []
    monkeypatch.setattr(vpn_manager.settings, "vpn_enabled", True)
    monkeypatch.setattr(community.os, "geteuid", lambda: 0)
    monkeypatch.setattr(community.os, "chown", lambda *args: owners.append(args))
    provide = community.FlaresolverrApp._provide_chromedriver

    provide(tmp_path)
    provide(tmp_path)
    assert link.read_bytes() == b"driver"
    assert owners[-1] == (tmp_path / "aio-chromedriver-153", VPN_APP_UID, -1)
    assert len(fetched) == 2  # release number and zip, only on the first start

    major[0] = "154"
    provide(tmp_path)
    assert link.resolve().name == "aio-chromedriver-154"

    def offline(url, timeout):
        raise OSError("403")

    monkeypatch.setattr(community.urllib.request, "urlopen", offline)
    major[0] = "155"
    provide(tmp_path)  # does not raise, and drops the stale driver
    assert not link.exists()

    link.write_bytes(b"own driver")
    provide(tmp_path)
    assert link.read_bytes() == b"own driver"
