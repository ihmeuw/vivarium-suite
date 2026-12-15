"""Tests for ``bootstrap/resources/scripts/get_vbu_version.py``.

Jenkins runs the script as a standalone file, so these tests load it by path. No uv
command is run: tests replace the dry run or ``subprocess.run`` with a stub.
"""
import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = (
    Path(__file__).parents[1] / "bootstrap" / "resources" / "scripts" / "get_vbu_version.py"
)

GIT_SHA = "047f6b6322436c129750689618ff365ec21f82cf"

# Lock fragments copied from real `uv lock` output. The first package names vbu as a
# dependency, which the scan must not mistake for vbu's own entry.
LOCK_HEAD = """\
version = 1
revision = 3
requires-python = ">=3.11"

[[package]]
name = "probe"
version = "0.0.0"
source = { virtual = "." }
dependencies = [
    { name = "vivarium-build-utils" },
]

[package.metadata]
requires-dist = [{ name = "vivarium-build-utils" }]
"""

REGISTRY_ENTRY = """
[[package]]
name = "vivarium-build-utils"
version = "4.11.2"
source = { registry = "https://pypi.org/simple" }
dependencies = [
    { name = "packaging" },
]
sdist = { url = "https://files.pythonhosted.org/vivarium_build_utils-4.11.2.tar.gz", hash = "sha256:00" }
"""

GIT_ENTRY = f"""
[[package]]
name = "vivarium-build-utils"
version = "4.11.3.dev1+g047f6b632"
source = {{ git = "https://github.com/ihmeuw/vivarium-suite.git?subdirectory=libs%2Fbuild-utils&rev=047f6b632#{GIT_SHA}" }}
dependencies = [
    {{ name = "packaging" }},
]
"""

PATH_ENTRY = """
[[package]]
name = "vivarium-build-utils"
version = "4.11.2"
source = { editable = "../vivarium-suite/libs/build-utils" }
"""

OTHER_ENTRY = """
[[package]]
name = "packaging"
version = "25.0"
source = { registry = "https://pypi.org/simple" }
"""

# A made-up line of uv dry-run output, not the real vivarium-build-utils version.
DRY_RUN_REPORT = " + vivarium-build-utils==1.2.3\n"


def _load_script() -> ModuleType:
    """Load a fresh copy of the script."""
    spec = importlib.util.spec_from_file_location("get_vbu_version", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """Load the script fresh, run it in ``tmp_path``, and stub out the dry-run."""
    module = _load_script()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("JOB_NAME", raising=False)
    (tmp_path / "python_versions.json").write_text('["3.11"]')
    monkeypatch.setattr(
        module, "_run_pip_dry_run", lambda _: " + vivarium-build-utils==4.9.1\n"
    )
    return module


@pytest.mark.parametrize(
    "lock, expected",
    [
        (LOCK_HEAD + REGISTRY_ENTRY + OTHER_ENTRY, "vivarium-build-utils-v4.11.2"),
        (LOCK_HEAD + GIT_ENTRY + OTHER_ENTRY, GIT_SHA),
        (LOCK_HEAD + OTHER_ENTRY, None),
        (LOCK_HEAD + PATH_ENTRY, None),
    ],
    ids=["registry", "git", "no-vbu-entry", "path-source"],
)
def test_get_locked_vbu_version(
    script: ModuleType, tmp_path: Path, lock: str, expected: str | None
) -> None:
    (tmp_path / "uv.lock").write_text(lock)
    assert script._get_locked_vbu_version() == expected


def test_get_locked_vbu_version_without_lock(script: ModuleType) -> None:
    assert script._get_locked_vbu_version() is None


@pytest.mark.parametrize(
    "lock, expected",
    [
        (LOCK_HEAD + REGISTRY_ENTRY, "vivarium-build-utils-v4.11.2"),
        (LOCK_HEAD + GIT_ENTRY, GIT_SHA),
        (LOCK_HEAD + OTHER_ENTRY, "vivarium-build-utils-v4.9.1"),
        (None, "vivarium-build-utils-v4.9.1"),
    ],
    ids=["registry", "git", "no-vbu-entry", "no-lock"],
)
def test_main_standalone(
    script: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    lock: str | None,
    expected: str,
) -> None:
    if lock is not None:
        (tmp_path / "uv.lock").write_text(lock)
    assert script.main() == expected
    # Jenkins reads the version from stdout, so nothing else may be printed there.
    assert capsys.readouterr().out == f"{expected}\n"


def test_main_monorepo_ignores_lock(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A lock in a monorepo lib's directory must not change what it resolves.
    lib = tmp_path / "libs" / "engine"
    lib.mkdir(parents=True)
    (lib / "python_versions.json").write_text('["3.11"]')
    (lib / "uv.lock").write_text(LOCK_HEAD + GIT_ENTRY)
    (tmp_path / "uv.lock").write_text(LOCK_HEAD + GIT_ENTRY)
    monkeypatch.setenv("JOB_NAME", "vivarium-suite/libs/engine/main")
    assert script.main() == "vivarium-build-utils-v4.9.1"


def _fake_uv(monkeypatch: pytest.MonkeyPatch, outputs: list[str]) -> list[list[str]]:
    """Patch ``subprocess.run`` to answer each uv call with the next of ``outputs``."""
    commands: list[list[str]] = []
    replies = iter(outputs)

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", next(replies))

    monkeypatch.setattr(subprocess, "run", fake_run)
    return commands


class TestRunUv:
    """Check the uv dry run, with ``subprocess.run`` stubbed."""

    def test_returns_dry_run_report(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The report is the dry run's stderr, not the output of the `uv venv` call.
        _fake_uv(monkeypatch, ["", DRY_RUN_REPORT])
        output = _load_script()._run_pip_dry_run("3.12")
        assert output == DRY_RUN_REPORT

    def test_build_utils_resolves_without_itself(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # In build-utils' own directory, `.` resolves vbu to the checkout, so the dry
        # run is repeated without `.` to find the published version.
        commands = _fake_uv(
            monkeypatch, ["", " + vivarium-build-utils @ file:///repo\n", DRY_RUN_REPORT]
        )
        output = _load_script()._run_pip_dry_run("3.12")

        assert output == DRY_RUN_REPORT
        assert len(commands) == 3
        assert "." not in commands[2]

    @pytest.mark.parametrize(
        "error, message",
        [
            (FileNotFoundError(), "Could not run"),
            (subprocess.CalledProcessError(2, ["uv"], stderr="boom"), "STDERR: boom"),
        ],
        ids=["no-uv", "uv-fails"],
    )
    def test_uv_error_exits(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        error: Exception,
        message: str,
    ) -> None:
        def fake_run(command: list[str], **kwargs: Any) -> None:
            raise error

        monkeypatch.setattr(subprocess, "run", fake_run)
        with pytest.raises(SystemExit) as exit_info:
            _load_script()._run_uv(["uv", "venv"])
        assert exit_info.value.code == 1
        captured = capsys.readouterr()
        assert message in captured.err
        assert captured.out == ""
