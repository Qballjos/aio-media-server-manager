import subprocess
import sys

import pytest

from applications.sabnzbd import _IMPORT_PROBE


@pytest.mark.parametrize(
    "modules,ok",
    [
        (["sabctools", "uvicorn", "starlette"], True),  # SABnzbd 5.x
        (["sabctools", "cherrypy"], False),  # 4.x stack is gone
        (["uvicorn", "starlette"], False),  # no sabctools
    ],
)
def test_import_probe_wants_the_5x_web_stack(tmp_path, modules, ok):
    for name in modules:
        (tmp_path / f"{name}.py").write_text("")
    code = subprocess.run(
        [sys.executable, "-S", "-c", _IMPORT_PROBE],
        cwd=tmp_path,
        env={"PYTHONPATH": str(tmp_path)},
        capture_output=True,
    ).returncode
    assert (code == 0) is ok
