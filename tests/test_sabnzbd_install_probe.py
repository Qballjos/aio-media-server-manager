import subprocess
import sys

import pytest

from applications.sabnzbd import _IMPORT_PROBE


def _probe(tmp_path, modules):
    for name in modules:
        (tmp_path / f"{name}.py").write_text("")
    return subprocess.run(
        [sys.executable, "-S", "-c", _IMPORT_PROBE],
        cwd=tmp_path,
        env={"PYTHONPATH": str(tmp_path)},
        capture_output=True,
    ).returncode


@pytest.mark.parametrize(
    "modules,ok",
    [
        (["sabctools", "cherrypy"], True),  # SABnzbd 4.x
        (["sabctools", "uvicorn"], True),  # SABnzbd 5.x
        (["sabctools"], False),  # no web stack
        (["uvicorn"], False),  # no sabctools
    ],
)
def test_import_probe_accepts_both_web_stacks(tmp_path, modules, ok):
    assert (_probe(tmp_path, modules) == 0) is ok
