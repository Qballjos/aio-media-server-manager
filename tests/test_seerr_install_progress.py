"""Seerr reports safe progress while build commands run and preserves failures."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from applications.seerr import SeerrApp, _install_progress, _limit_build_memory


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (
            "Progress: resolved 123, reused 4, downloaded 52, added 9, done",
            "Installing dependencies: 52 downloaded, 4 cached, 9 installed (123 resolved)",
        ),
        (
            "Generating static pages using 1 worker (3/42)",
            "Generating Seerr pages: 3/42",
        ),
        (
            "Creating an optimized production build ...",
            "Building Seerr's web interface…",
        ),
        ("Running TypeScript ...", "Checking Seerr's code and types…"),
        ("tsc --project server/tsconfig.build.json", "Building Seerr's server…"),
        ("Fetch failed https://user:secret@example.org/package?token=private", None),
    ],
)
def test_install_progress_only_publishes_known_counts_and_phases(line, expected):
    assert _install_progress(line) == expected


@pytest.fixture
def app(tmp_path):
    plugin = SeerrApp(
        base_config_dir=tmp_path / "config", base_install_dir=tmp_path / "apps"
    )
    plugin.install_dir.mkdir(parents=True)
    return plugin


@pytest.mark.parametrize("runner_name", ["seerr", "run-seerr"])
def test_seerr_is_installed_only_after_the_build_writes_a_runner(app, runner_name):
    assert app.is_installed() is False
    app.metadata_path().write_text('{"version": "v1"}')
    assert app.is_installed() is False
    runner = app.install_dir / runner_name
    runner.mkdir()
    assert app.is_installed() is False
    runner.rmdir()
    runner.write_text("#!/bin/sh\nexec node dist/index.js\n")
    assert app.is_installed() is True
    app.metadata_path().unlink()
    assert app.is_installed() is False


def test_progress_is_published_before_command_finishes(app, monkeypatch):
    messages = []

    def publish(name, status, message):
        assert (name, status) == ("seerr", "installing")
        messages.append(message)
        (app.install_dir / "progress-seen").touch()

    monkeypatch.setattr("applications.seerr.set_job", publish)
    script = """
import pathlib, time
print('Progress: resolved 123, reused 4, downloaded 52, added 9 https://secret.invalid', flush=True)
deadline = time.monotonic() + 5
while not pathlib.Path('progress-seen').exists() and time.monotonic() < deadline:
    time.sleep(0.01)
if not pathlib.Path('progress-seen').exists():
    raise SystemExit(4)
print('Generating static pages (3/42)', flush=True)
print('https://user:secret@example.org/package?token=private', flush=True)
"""
    app._run_install_step([sys.executable, "-c", script], dict(os.environ))
    assert messages == [
        "Installing dependencies: 52 downloaded, 4 cached, 9 installed (123 resolved)",
        "Generating Seerr pages: 3/42",
    ]


def test_failed_build_keeps_bounded_combined_output(app):
    script = """
import sys
for index in range(60):
    print(str(index) + 'x' * 3000, flush=True)
print('Final compiler error', file=sys.stderr, flush=True)
raise SystemExit(7)
"""
    command = [sys.executable, "-c", script]
    with pytest.raises(subprocess.CalledProcessError) as caught:
        app._run_install_step(command, dict(os.environ))
    assert caught.value.returncode == 7
    assert caught.value.cmd == command
    assert caught.value.output.endswith("Final compiler error\n")
    assert len(caught.value.output) <= 30 * 2048


@pytest.mark.parametrize("probe_code", [0, 1])
def test_sqlite_probe_only_rebuilds_incompatible_binary(app, monkeypatch, probe_code):
    steps = []
    monkeypatch.setattr("applications.seerr.set_job", lambda *args: None)
    monkeypatch.setattr(
        "applications.seerr.subprocess.run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, probe_code),
    )
    monkeypatch.setattr(
        app, "_run_install_step", lambda command, env: steps.append((command, env))
    )
    env = {"CI": "true"}
    app._verify_sqlite("node", "pnpm", env)
    assert env == {"CI": "true"}
    if probe_code:
        assert steps[0] == (
            ["pnpm", "rebuild", "sqlite3"],
            {"CI": "true", "npm_config_build_from_source": "true"},
        )
        assert steps[1][0][:2] == ["node", "-e"]
        assert ":memory:" in steps[1][0][2]
        assert steps[1][1] == env
    else:
        assert steps == []


@pytest.mark.parametrize("failure_step", [1, 2])
def test_sqlite_rebuild_or_recheck_failure_aborts_installation(
    app, monkeypatch, failure_step
):
    monkeypatch.setattr("applications.seerr.set_job", lambda *args: None)
    monkeypatch.setattr(
        "applications.seerr.subprocess.run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 1),
    )
    steps = []

    def fail(command, env):
        steps.append(command)
        if len(steps) == failure_step:
            raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(app, "_run_install_step", fail)
    with pytest.raises(subprocess.CalledProcessError):
        app._verify_sqlite("node", "pnpm", {})


@pytest.mark.parametrize(
    ("existing_limit", "config_name"),
    [
        (None, "next.config.ts"),
        (256 * 1024 * 1024, "next.config.mjs"),
        (0, "next.config.mjs"),
        (-1, "next.config.ts"),
    ],
)
def test_build_memory_target_preserves_existing_positive_limit_and_config(
    tmp_path, existing_limit, config_name
):
    node = shutil.which("node")
    if not node:
        pytest.skip(
            "Node.js is required to execute Seerr's generated build configuration"
        )
    schema = tmp_path / "node_modules/next/dist/server/config-schema.js"
    schema.parent.mkdir(parents=True)
    schema.write_text("turbopackMemoryLimit: value, eslint: value")
    experimental = {"scrollRestoration": True}
    if existing_limit is not None:
        experimental["turbopackMemoryLimit"] = existing_limit
    config = tmp_path / config_name
    config.write_text(
        "const nextConfig = "
        + json.dumps({"experimental": experimental})
        + ";\nexport default nextConfig;\n"
    )
    _limit_build_memory(tmp_path)
    patched = config.read_text()
    _limit_build_memory(tmp_path)
    assert config.read_text() == patched
    result = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            patched + "\nconsole.log(JSON.stringify(nextConfig));",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    actual = json.loads(result.stdout)["experimental"]
    assert actual["scrollRestoration"] is True
    assert actual["turbopackMemoryLimit"] == (
        existing_limit if existing_limit and existing_limit > 0 else 512 * 1024 * 1024
    )


def test_build_memory_target_rejects_unrecognized_upstream_config(tmp_path):
    config = tmp_path / "next.config.ts"
    source = "export default {};\n"
    config.write_text(source)
    with pytest.raises(RuntimeError, match="unrecognized next.config.ts"):
        _limit_build_memory(tmp_path)
    assert config.read_text() == source


def test_build_config_skips_type_check_and_lint_for_released_tags(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip(
            "Node.js is required to execute Seerr's generated build configuration"
        )
    config = tmp_path / "next.config.ts"
    schema = tmp_path / "node_modules/next/dist/server/config-schema.js"
    schema.parent.mkdir(parents=True)
    schema.write_text("turbopackMemoryLimit: value, eslint: value")
    config.write_text(
        "const nextConfig = "
        + json.dumps(
            {"experimental": {}, "typescript": {"tsconfigPath": "tsconfig.json"}}
        )
        + ";\nexport default nextConfig;\n"
    )
    _limit_build_memory(tmp_path)
    result = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            config.read_text() + "\nconsole.log(JSON.stringify(nextConfig));",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    actual = json.loads(result.stdout)
    # Next.js would otherwise run tsc and ESLint over all of Seerr; the released tag already passed both.
    assert actual["typescript"] == {
        "tsconfigPath": "tsconfig.json",
        "ignoreBuildErrors": True,
    }
    assert actual["eslint"]["ignoreDuringBuilds"] is True


def test_current_next_config_removes_unsupported_options(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js required")
    schema = tmp_path / "node_modules/next/dist/server/config-schema.js"
    schema.parent.mkdir(parents=True)
    schema.write_text(
        "turbopackGc: value, turbopackFileSystemCacheForBuild: value, cpus: value"
    )
    config = tmp_path / "next.config.mjs"
    config.write_text(
        "const nextConfig = {experimental:{scrollRestoration:true,turbopackMemoryLimit:512},eslint:{ignoreDuringBuilds:true}};\nexport default nextConfig;\n"
    )
    _limit_build_memory(tmp_path)
    patched = config.read_text()
    _limit_build_memory(tmp_path)
    assert config.read_text() == patched
    result = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            patched + "\nconsole.log(JSON.stringify(nextConfig));",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    actual = json.loads(result.stdout)
    assert "eslint" not in actual
    assert "turbopackMemoryLimit" not in actual["experimental"]
    assert actual["experimental"]["scrollRestoration"] is True
    assert actual["experimental"]["turbopackGc"] is True
    assert actual["experimental"]["turbopackFileSystemCacheForBuild"] is True
    assert actual["experimental"]["cpus"] == 1
