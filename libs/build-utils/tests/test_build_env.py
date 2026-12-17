"""Test the ``build-env`` target of the standard per-package ``Makefile``.

``build-env`` runs before any environment exists, so these tests run it with a
``PATH`` that has no ``python`` and no ``conda``. Tests of a build that would go
ahead pass ``-n``, so nothing is created or installed. Under ``-n`` make prints the
argument checks instead of running them, so tests of a refused build run without it.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from vivarium.build_utils.resources import get_makefiles_path

MAKE = shutil.which("make") or "make"
# The tools that build-env's recipe calls, apart from uv.
TOOLS = ["env", "grep", "rm", "sed", "sort", "tail", "tr"]


def _find_libs_dir() -> Path | None:
    """Return the monorepo's ``libs/`` directory, or None if not in a checkout."""
    for parent in Path(__file__).resolve().parents:
        libs = parent / "libs"
        if (libs / "build-utils" / "pyproject.toml").is_file():
            return libs
    return None


def _repo_libs_dir() -> Path:
    """Return the monorepo's ``libs/`` directory, or skip if not in a checkout."""
    libs = _find_libs_dir()
    if libs is None:
        pytest.skip("not running from a vivarium-suite checkout")
    return libs


_LIBS_DIR = _find_libs_dir()
# Outside a checkout this is empty, and pytest skips the tests it parametrizes.
LIB_MAKEFILES = sorted(_LIBS_DIR.glob("*/Makefile")) if _LIBS_DIR else []


def _python_versions_pattern(makefile: Path) -> str:
    """Return the grep pattern that ``makefile`` reads python_versions.json with."""
    matches: list[str] = re.findall(
        r"grep -oE '([^']+)' python_versions.json", makefile.read_text()
    )
    assert len(matches) == 1, f"expected one python_versions.json grep in {makefile}"
    return matches[0]


@pytest.fixture
def package_dir(tmp_path: Path) -> Path:
    """Return a package directory with the standard Makefile and python_versions.json."""
    directory = tmp_path / "libs" / "probe"
    directory.mkdir(parents=True)
    shutil.copy(_repo_libs_dir() / "config-tree" / "Makefile", directory / "Makefile")
    # Order of versions is not sorted (last item is not max)
    (directory / "python_versions.json").write_text('["3.9", "3.11", "3.10"]')
    return directory


@pytest.fixture
def bare_env(tmp_path: Path) -> dict[str, str]:
    """Return an environment whose ``PATH`` has a stub ``uv`` and no python or conda."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in TOOLS:
        path = shutil.which(tool)
        assert path is not None, f"{tool} is not on PATH"
        (bin_dir / tool).symlink_to(path)
    uv = bin_dir / "uv"
    uv.write_text("#!/bin/sh\nexit 0\n")
    uv.chmod(0o755)
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"JENKINS_URL", "MAKEFLAGS", "MAKELEVEL", "VIRTUAL_ENV"}
        and not k.startswith("CONDA")
    }
    env["PATH"] = str(bin_dir)
    return env


def _build_env(
    directory: Path, env: dict[str, str], *args: str, dry_run: bool = False
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [MAKE, *(["-n"] if dry_run else []), "build-env", *args],
        cwd=directory,
        env=env,
        capture_output=True,
        text=True,
    )


class TestPythonVersion:
    def test_uses_newest_version_without_python(
        self, package_dir: Path, bare_env: dict[str, str]
    ) -> None:
        result = _build_env(package_dir, bare_env, dry_run=True)
        assert result.returncode == 0, result.stderr
        # 3.11 is the newest, though "3.9" sorts last as a string and "3.10" is last in the file.
        assert "uv venv --clear --managed-python --python 3.11 .venv" in result.stdout

    def test_uses_requested_version(
        self, package_dir: Path, bare_env: dict[str, str]
    ) -> None:
        result = _build_env(package_dir, bare_env, "py=3.10", dry_run=True)
        assert result.returncode == 0, result.stderr
        assert "uv venv --clear --managed-python --python 3.10 .venv" in result.stdout

    @pytest.mark.parametrize("version", ["3.1", "3.12"])
    def test_rejects_unsupported_version(
        self, package_dir: Path, bare_env: dict[str, str], version: str
    ) -> None:
        result = _build_env(package_dir, bare_env, f"py={version}")
        assert result.returncode != 0
        assert f"Python version '{version}' is not supported" in result.stderr
        assert "Available: 3.9, 3.11, 3.10" in result.stderr

    @pytest.mark.parametrize("contents", [None, "[]"], ids=["missing", "empty"])
    def test_fails_without_python_versions(
        self, package_dir: Path, bare_env: dict[str, str], contents: str | None
    ) -> None:
        versions_file = package_dir / "python_versions.json"
        if contents is None:
            versions_file.unlink()
        else:
            versions_file.write_text(contents)
        result = _build_env(package_dir, bare_env)
        assert result.returncode != 0
        assert "could not read the Python versions" in result.stderr

    @pytest.mark.parametrize("makefile", LIB_MAKEFILES, ids=lambda path: path.parent.name)
    def test_makefile_reads_versions_like_base_mk(self, makefile: Path) -> None:
        """The grep that reads python_versions.json in each lib's Makefile agrees with base.mk."""
        base_mk = Path(get_makefiles_path()) / "base.mk"
        assert _python_versions_pattern(makefile) == _python_versions_pattern(base_mk)

    def test_python_versions_match_json(self, bare_env: dict[str, str]) -> None:
        """The grep that reads python_versions.json agrees with a JSON parser for every lib."""
        pattern = _python_versions_pattern(_repo_libs_dir() / "config-tree" / "Makefile")
        for versions_file in sorted(_repo_libs_dir().glob("*/python_versions.json")):
            expected = json.loads(versions_file.read_text())
            result = subprocess.run(
                ["grep", "-oE", pattern, str(versions_file)],
                env=bare_env,
                capture_output=True,
                text=True,
                check=True,
            )
            assert result.stdout.replace('"', "").split() == expected, versions_file


class TestVenvPath:
    def test_named_venv_goes_in_venvs(
        self, package_dir: Path, bare_env: dict[str, str]
    ) -> None:
        result = _build_env(package_dir, bare_env, "name=foo", dry_run=True)
        assert result.returncode == 0, result.stderr
        assert "uv venv --clear --managed-python --python 3.11 .venvs/foo" in result.stdout

    @pytest.mark.parametrize(
        "name", ["", ".", "..", "a/b", "../foo", "a b", "a\\b", "a@b", "a*b"]
    )
    def test_rejects_name_with_disallowed_characters(
        self, package_dir: Path, bare_env: dict[str, str], name: str
    ) -> None:
        result = _build_env(package_dir, bare_env, f"name={name}")
        assert result.returncode != 0
        assert "'name' may only contain letters, digits" in result.stderr

    def test_accepts_name_with_allowed_characters(
        self, package_dir: Path, bare_env: dict[str, str]
    ) -> None:
        result = _build_env(package_dir, bare_env, "name=Py3.11_test-1", dry_run=True)
        assert result.returncode == 0, result.stderr
        assert ".venvs/Py3.11_test-1" in result.stdout

    @pytest.mark.parametrize(
        "args, venv",
        [((), ".venv"), (("name=data",), ".venvs/data")],
        ids=["unnamed", "named"],
    )
    def test_refuses_directory_that_is_not_a_venv(
        self, package_dir: Path, bare_env: dict[str, str], args: tuple[str, ...], venv: str
    ) -> None:
        """Refuse an existing directory with no ``pyvenv.cfg``."""
        (package_dir / venv).mkdir(parents=True)
        result = _build_env(package_dir, bare_env, *args)
        assert result.returncode != 0
        assert f"'{venv}' exists but is not a venv" in result.stderr
        assert (package_dir / venv).is_dir()

    def test_dry_run_keeps_existing_venv(
        self, package_dir: Path, bare_env: dict[str, str]
    ) -> None:
        venv = package_dir / ".venv"
        venv.mkdir()
        (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
        result = _build_env(package_dir, bare_env, dry_run=True)
        assert result.returncode == 0, result.stderr
        assert (venv / "pyvenv.cfg").is_file()

    @pytest.mark.parametrize(
        "args, removed",
        [((), ".venv"), (("name=b",), ".venvs/b")],
        ids=["unnamed", "named"],
    )
    def test_failed_build_removes_only_its_own_venv(
        self, package_dir: Path, bare_env: dict[str, str], args: tuple[str, ...], removed: str
    ) -> None:
        """Tear down only the venv being built when the build fails."""
        venvs = [".venv", ".venvs/a", ".venvs/b"]
        for venv in venvs:
            (package_dir / venv).mkdir(parents=True)
            (package_dir / venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
        # Make the build fail by having uv exit nonzero.
        (Path(bare_env["PATH"]) / "uv").write_text("#!/bin/sh\nexit 1\n")
        result = _build_env(package_dir, bare_env, *args)
        assert result.returncode != 0
        assert "Removing it" in result.stderr
        for venv in venvs:
            assert (package_dir / venv).exists() is (venv != removed), venv


class TestArguments:
    # `venv` is the Makefile's own variable for the venv path, so accepting it would let
    # the command line override that path and skip the checks on `name`.
    @pytest.mark.parametrize("argument", ["venv", "foo"])
    def test_rejects_unknown_arguments(
        self, package_dir: Path, bare_env: dict[str, str], argument: str
    ) -> None:
        result = _build_env(package_dir, bare_env, f"{argument}=.venv-other")
        assert result.returncode != 0
        assert f"Invalid argument '{argument}'" in result.stderr

    def test_fails_clearly_without_uv(
        self, package_dir: Path, bare_env: dict[str, str]
    ) -> None:
        (Path(bare_env["PATH"]) / "uv").unlink()
        result = _build_env(package_dir, bare_env)
        assert result.returncode != 0
        assert "uv is not on PATH" in result.stderr
