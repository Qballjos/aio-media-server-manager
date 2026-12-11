"""Per-device GPU discovery and proof by test encode (see docs/design/best-practice-defaults.md).

Discovery reads sysfs and /dev. PCI IDs only choose which options to try; a device
counts only for the capabilities its test encode actually passed.
"""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Sequence

FFMPEG = "/usr/lib/jellyfin-ffmpeg/ffmpeg"
TEST_TIMEOUT = 15
# Best first. A device whose basic test encode failed is skipped.
PREFERENCE = ("nvidia", "arc", "intel-gen11plus", "amd-vcn", "intel-gen9", "rkmpp")
VENDORS = {"0x8086": "intel", "0x1002": "amd", "0x10de": "nvidia"}

Runner = Callable[[Sequence[str], int], bool]


@dataclass(frozen=True)
class Gpu:
    vendor: str
    device_id: str
    node: str  # /dev/dri/renderD128, /dev/nvidia0, /dev/mpp_service
    cls: str  # one of PREFERENCE, or "intel-legacy", "amd-old", "unknown"
    verified: dict[str, bool] = field(default_factory=dict, hash=False, compare=True)
    reason: str = ""

    @property
    def usable(self) -> bool:
        return bool(self.verified.get("h264_encode"))


def intel_class(device_id: str, integrated: bool) -> str:
    """Generation class from the PCI device id. Only a hint for which tests to run."""
    try:
        did = int(device_id, 16)
    except ValueError:
        return "unknown"
    high = did >> 8
    if not integrated and (0x56 <= high <= 0x57 or high == 0xE2):
        return "arc"
    if high in (0x19, 0x59, 0x3E, 0x9B, 0x87, 0x5A, 0x31, 0x3E) or did in (
        0x3184,
        0x3185,
    ):
        return "intel-gen9"
    if high <= 0x16 or high in (0x0F, 0x22):
        return "intel-legacy"
    return "intel-gen11plus"


def _read(path: Path) -> str:
    try:
        return path.read_text().strip().lower()
    except OSError:
        return ""


def _pci_slot(device_dir: Path) -> str:
    try:
        return device_dir.resolve().name
    except OSError:
        return ""


def discover(
    *,
    drm: Path = Path("/sys/class/drm"),
    dev: Path = Path("/dev"),
    arch: str = "amd64",
    run_text: Callable[[Sequence[str]], str] | None = None,
) -> list[Gpu]:
    """List GPU candidates without proving them."""
    found: list[Gpu] = []
    for node in sorted(drm.glob("renderD*")) if drm.is_dir() else []:
        device_dir = node / "device"
        vendor = VENDORS.get(_read(device_dir / "vendor"))
        device_id = _read(device_dir / "device")
        if (
            vendor is None or vendor == "nvidia"
        ):  # NVIDIA is driven through its own driver nodes
            continue
        path = str(dev / "dri" / node.name)
        if vendor == "intel":
            integrated = _pci_slot(device_dir).endswith(":00:02.0")
            cls = intel_class(device_id, integrated)
        else:
            cls = "amd-vcn"  # the test encode decides whether VAAPI really works
        found.append(Gpu(vendor, device_id, path, cls))
    if (dev / "nvidia0").exists():
        name = (run_text or _no_text)(
            ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"]
        )
        if name.strip():
            found.append(
                Gpu(
                    "nvidia",
                    name.strip().splitlines()[0],
                    str(dev / "nvidia0"),
                    "nvidia",
                )
            )
    if arch == "arm64" and (dev / "mpp_service").exists():
        found.append(Gpu("rockchip", "rk3588", str(dev / "mpp_service"), "rkmpp"))
    return found


def _no_text(_cmd: Sequence[str]) -> str:
    return ""


def _encode_cmd(gpu: Gpu, codec: str) -> list[str]:
    base = [FFMPEG, "-v", "error", "-y"]
    src = ["-f", "lavfi", "-i", "testsrc2=size=256x256:rate=5", "-t", "1"]
    if gpu.cls == "nvidia":
        return [*base, *src, "-c:v", f"{codec}_nvenc", "-f", "null", "-"]
    if gpu.cls == "rkmpp":
        return [
            *base,
            *src,
            "-pix_fmt",
            "nv12",
            "-c:v",
            f"{codec}_rkmpp",
            "-f",
            "null",
            "-",
        ]
    if gpu.vendor == "intel" and gpu.cls in ("intel-gen11plus", "arc", "intel-gen9"):
        init = [
            "-init_hw_device",
            f"vaapi=va:{gpu.node}",
            "-init_hw_device",
            "qsv=qs@va",
            "-filter_hw_device",
            "qs",
        ]
        return [
            *base,
            *init,
            *src,
            "-vf",
            "format=nv12,hwupload=extra_hw_frames=64",
            "-c:v",
            f"{codec}_qsv",
            "-f",
            "null",
            "-",
        ]
    init = ["-init_hw_device", f"vaapi=va:{gpu.node}", "-filter_hw_device", "va"]
    return [
        *base,
        *init,
        *src,
        "-vf",
        "format=nv12,hwupload",
        "-c:v",
        f"{codec}_vaapi",
        "-f",
        "null",
        "-",
    ]


def _decode_cmd(gpu: Gpu, clip: Path) -> list[str]:
    if gpu.cls == "nvidia":
        return [
            FFMPEG,
            "-v",
            "error",
            "-hwaccel",
            "cuda",
            "-i",
            str(clip),
            "-f",
            "null",
            "-",
        ]
    return [
        FFMPEG,
        "-v",
        "error",
        "-hwaccel",
        "vaapi",
        "-hwaccel_device",
        gpu.node,
        "-hwaccel_output_format",
        "vaapi",
        "-i",
        str(clip),
        "-f",
        "null",
        "-",
    ]


def default_runner(cmd: Sequence[str], timeout: int) -> bool:
    """Run one test as the app user, so group mismatches on NAS platforms show up."""
    from core.process_identity import run_as_app_user

    try:
        done = run_as_app_user(cmd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def prove(
    gpu: Gpu,
    run: Runner = default_runner,
    *,
    make_clip: Callable[[], Path | None] | None = None,
) -> Gpu:
    """Run the test encodes for *gpu* and record which capabilities passed."""
    verified = {"h264_encode": run(_encode_cmd(gpu, "h264"), TEST_TIMEOUT)}
    if not verified["h264_encode"]:
        return replace(gpu, verified=verified, reason="test encode failed")
    if gpu.cls in ("intel-gen11plus", "arc", "nvidia"):
        clip = (make_clip or _make_hevc10_clip)()
        verified["hevc10_decode"] = bool(clip) and run(
            _decode_cmd(gpu, clip), TEST_TIMEOUT
        )
    if gpu.cls == "arc":
        verified["av1_encode"] = run(_encode_cmd(gpu, "av1"), TEST_TIMEOUT)
    return replace(gpu, verified=verified)


def _make_hevc10_clip() -> Path | None:
    """A 1-second 10-bit HEVC clip, made in software; None when that fails."""
    out = Path(tempfile.gettempdir()) / "amm-hevc10-probe.mkv"
    cmd = [
        FFMPEG,
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=256x256:rate=5",
        "-t",
        "1",
        "-pix_fmt",
        "yuv420p10le",
        "-c:v",
        "libx265",
        str(out),
    ]
    from core.process_identity import run_as_app_user

    try:
        done = run_as_app_user(cmd, capture_output=True, timeout=TEST_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out if done.returncode == 0 and out.is_file() else None


def choose(gpus: Sequence[Gpu]) -> Gpu | None:
    usable = [g for g in gpus if g.usable and g.cls in PREFERENCE]
    return min(usable, key=lambda g: PREFERENCE.index(g.cls), default=None)


def fingerprint(gpus: Sequence[Gpu]) -> str:
    rows = sorted(
        (g.vendor, g.device_id, g.node, tuple(sorted(g.verified.items()))) for g in gpus
    )
    return hashlib.sha256(repr(rows).encode()).hexdigest()[:16]


_cache: dict[str, list[Gpu]] = {}


def probe_gpus(
    *, arch: str = "amd64", run: Runner = default_runner, **discover_kwargs
) -> tuple[Gpu, ...]:
    """Discover and prove every candidate. Cached per hardware layout for this process."""
    candidates = discover(arch=arch, **discover_kwargs)
    key = repr([(g.vendor, g.device_id, g.node, g.cls) for g in candidates])
    if key not in _cache or run is not default_runner:
        proven = [prove(g, run) for g in candidates]
        if run is default_runner:
            _cache[key] = proven
        return tuple(proven)
    return tuple(_cache[key])
