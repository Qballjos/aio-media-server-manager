"""Pick the iptables backend whose xtables matches the running kernel supports.

Debian ships ``iptables`` as the nf_tables front end. Kernels without
``nft_compat`` (Synology DSM, for example) reject every match such as ``owner``
or ``udp`` through it ("Extension owner revision 0 not supported") although the
``xt_*`` modules exist. The legacy front end uses them directly, so use it only
when the default one fails that check and the legacy one passes it.
"""

from __future__ import annotations

import functools
import logging
import shutil
import subprocess

logger = logging.getLogger(__name__)

_PROBE = ["-C", "OUTPUT", "-m", "owner", "--uid-owner", "0", "-j", "ACCEPT"]


def _supports_owner_match(binary: str) -> bool:
    try:
        result = subprocess.run(
            [binary, *_PROBE], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    # 0: rule exists, 1: rule absent. Anything else means the match or table is unusable.
    return result.returncode in (0, 1)


@functools.lru_cache(maxsize=None)
def iptables_binary(name: str = "iptables") -> str | None:
    """Path of *name* (``iptables`` or ``ip6tables``), preferring ``<name>-legacy`` when needed."""
    default = shutil.which(name)
    legacy = shutil.which(f"{name}-legacy")
    if default is None or legacy is None:
        return default
    if _supports_owner_match(default):
        return default
    if _supports_owner_match(legacy):
        logger.info(
            "Using %s: %s cannot load the xtables matches on this kernel.",
            legacy,
            default,
        )
        return legacy
    return default
