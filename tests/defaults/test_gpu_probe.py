from pathlib import Path

from core import gpu_probe
from core.defaults.catalog import _jellyfin_hwaccel_options, build_rules
from core.defaults.facts import Facts


def _tree(root: Path, nodes: dict[str, tuple[str, str, str]], nvidia=False, mpp=False):
    """nodes: renderD name -> (vendor, device, pci slot)."""
    drm, dev = root / "drm", root / "dev"
    (dev / "dri").mkdir(parents=True)
    drm.mkdir()
    for name, (vendor, device, slot) in nodes.items():
        pci = root / "pci" / slot
        pci.mkdir(parents=True)
        (pci / "vendor").write_text(vendor + "\n")
        (pci / "device").write_text(device + "\n")
        (drm / name).mkdir()
        (drm / name / "device").symlink_to(pci)
        (dev / "dri" / name).write_text("")
    if nvidia:
        (dev / "nvidia0").write_text("")
    if mpp:
        (dev / "mpp_service").write_text("")
    return drm, dev


def _discover(root, **kw):
    arch = kw.pop("arch", "amd64")
    return gpu_probe.discover(drm=root / "drm", dev=root / "dev", arch=arch, **kw)


def test_no_gpu(tmp_path):
    assert _discover(Path(_tree(tmp_path, {})[0]).parent) == []


def test_intel_uhd630_is_gen9_integrated(tmp_path):
    _tree(tmp_path, {"renderD128": ("0x8086", "0x3e92", "0000:00:02.0")})
    (gpu,) = _discover(tmp_path)
    assert (gpu.vendor, gpu.cls) == ("intel", "intel-gen9")


def test_uhd630_plus_arc_prefers_arc_when_proven(tmp_path):
    _tree(
        tmp_path,
        {
            "renderD128": ("0x8086", "0x3e92", "0000:00:02.0"),
            "renderD129": ("0x8086", "0x56a6", "0000:03:00.0"),
        },
    )
    gpus = _discover(tmp_path)
    assert sorted(g.cls for g in gpus) == ["arc", "intel-gen9"]
    proven = [
        gpu_probe.prove(g, lambda cmd, t: True, make_clip=lambda: Path("clip"))
        for g in gpus
    ]
    assert gpu_probe.choose(proven).cls == "arc"
    assert gpu_probe.choose(proven).verified["av1_encode"] is True
    # A failed Arc encode falls back to the integrated GPU.
    ran = []

    def run(cmd, timeout):
        ran.append(cmd)
        return "renderD129" not in " ".join(cmd)

    proven = [gpu_probe.prove(g, run, make_clip=lambda: Path("clip")) for g in gpus]
    assert gpu_probe.choose(proven).cls == "intel-gen9"


def test_amd_nvidia_rockchip(tmp_path):
    _tree(
        tmp_path,
        {"renderD128": ("0x1002", "0x73bf", "0000:0a:00.0")},
        nvidia=True,
        mpp=True,
    )
    gpus = _discover(tmp_path, arch="arm64", run_text=lambda cmd: "RTX 3060, 550.1\n")
    assert sorted(g.cls for g in gpus) == ["amd-vcn", "nvidia", "rkmpp"]
    assert [
        g.cls for g in _discover(tmp_path, arch="amd64", run_text=lambda c: "")
    ] == ["amd-vcn"]


def test_group_mismatch_means_not_usable(tmp_path):
    _tree(tmp_path, {"renderD128": ("0x8086", "0x3e92", "0000:00:02.0")})
    (gpu,) = _discover(tmp_path)
    proven = gpu_probe.prove(gpu, lambda cmd, t: False)
    assert not proven.usable and proven.reason == "test encode failed"
    assert gpu_probe.choose([proven]) is None


def test_fingerprint_changes_with_hardware(tmp_path):
    _tree(tmp_path, {"renderD128": ("0x8086", "0x3e92", "0000:00:02.0")})
    (gpu,) = _discover(tmp_path)
    a = gpu_probe.prove(gpu, lambda c, t: True, make_clip=lambda: None)
    assert gpu_probe.fingerprint([a]) != gpu_probe.fingerprint([])
    assert gpu_probe.fingerprint([a]) == gpu_probe.fingerprint([a])


def _facts(gpus, **kw):
    return Facts(
        installed=frozenset({"jellyfin", "plex"}),
        running=frozenset({"jellyfin", "plex"}),
        ports={"jellyfin": 1, "plex": 2},
        gpus=tuple(gpus),
        **kw,
    )


ARC = gpu_probe.Gpu(
    "intel",
    "0x56a6",
    "/dev/dri/renderD129",
    "arc",
    {"h264_encode": True, "hevc10_decode": True, "av1_encode": True},
)
UHD = gpu_probe.Gpu(
    "intel", "0x3e92", "/dev/dri/renderD128", "intel-gen9", {"h264_encode": True}
)


def test_jellyfin_options_use_only_verified_capabilities():
    arc = _jellyfin_hwaccel_options(ARC)
    assert arc["HardwareAccelerationType"] == "qsv" and arc["AllowAv1Encoding"] is True
    assert arc["QsvDevice"] == "/dev/dri/renderD129"
    uhd = _jellyfin_hwaccel_options(UHD)
    assert (
        uhd["EnableDecodingColorDepth10Hevc"] is False
        and uhd["AllowHevcEncoding"] is False
    )
    assert uhd["EnableThrottling"] is True


def test_hwaccel_rules_need_a_proven_device_and_plex_pass():
    rules = {r.id: r for r in build_rules()}
    jf, plex = rules["jellyfin.hwaccel"], rules["plex.hwaccel"]
    assert not jf.requires(_facts([]))
    assert jf.requires(_facts([UHD]))
    assert not plex.requires(_facts([UHD], plex_pass=None))  # unknown: wait
    assert plex.requires(_facts([UHD], plex_pass=True))
    assert (
        plex.desired(_facts([UHD], plex_pass=True))["HardwareDevicePath"]
        == "/dev/dri/renderD128"
    )


def test_plex_rule_skips_without_plex_pass():
    import pytest
    from core.integrations.arr_app import ConfigUnsupported

    plex = next(r for r in build_rules() if r.id == "plex.hwaccel")
    with pytest.raises(ConfigUnsupported):
        plex.read(_facts([UHD], plex_pass=False))


def test_gpu_change_makes_rule_due_again():
    from core.defaults.ledger import Ledger

    jf = next(r for r in build_rules() if r.id == "jellyfin.hwaccel")
    import tempfile

    ledger = Ledger(Path(tempfile.mkdtemp()) / "s.json")
    fp1 = jf.fingerprint(_facts([UHD]))
    ledger.record(jf.id, version=1, fingerprint=fp1, outcome="applied")
    assert not ledger.is_due(jf.id, 1, fp1)
    assert ledger.is_due(jf.id, 1, jf.fingerprint(_facts([UHD, ARC])))
