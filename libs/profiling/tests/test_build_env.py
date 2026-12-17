"""Test profiling's ``build-env``, which adds ``include_timestamp`` to the standard one.

The standard ``build-env`` is tested in vivarium-build-utils. Nothing is built: the
timestamp test runs ``make -n``, and the others put a ``uv`` that always fails first on
``PATH``.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

MAKEFILE = Path(__file__).resolve().parents[1] / "Makefile"


@pytest.fixture
def package_dir(tmp_path: Path) -> Path:
    """Return a ``profiling`` directory with profiling's Makefile and python_versions.json."""
    directory = tmp_path / "profiling"
    directory.mkdir()
    shutil.copy(MAKEFILE, directory / "Makefile")
    (directory / "python_versions.json").write_text('["3.11", "3.12"]')
    return directory


@pytest.fixture
def make_env(tmp_path: Path) -> dict[str, str]:
    """Return an environment whose ``PATH`` starts with a ``uv`` that always fails."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    uv = bin_dir / "uv"
    uv.write_text("#!/bin/sh\nexit 1\n")
    uv.chmod(0o755)
    # JENKINS_URL would make the Makefile include a base.mk from the working directory.
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"JENKINS_URL", "MAKEFLAGS", "MAKELEVEL"}
    }
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    return env


def _build_env(
    package_dir: Path, env: dict[str, str], *args: str, dry_run: bool = False
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [shutil.which("make") or "make", *(["-n"] if dry_run else []), "build-env", *args],
        cwd=package_dir,
        env=env,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "args, base",
    [((), "profiling"), (("name=foo",), "foo")],
    ids=["unnamed", "named"],
)
def test_timestamp_goes_in_venvs(
    package_dir: Path, make_env: dict[str, str], args: tuple[str, ...], base: str
) -> None:
    result = _build_env(package_dir, make_env, "include_timestamp=yes", *args, dry_run=True)
    assert result.returncode == 0, result.stderr
    # The Makefile appends `date +%Y%m%d_%H%M%S`.
    assert re.search(rf"--python 3\.12 \.venvs/{base}_\d{{8}}_\d{{6}}$", result.stdout, re.M)


# Profiling's build-env is a copy of the standard one that the parity test in
# vivarium-build-utils does not cover, so the shared checks are repeated here.
def test_rejects_venv_argument(package_dir: Path, make_env: dict[str, str]) -> None:
    # A command-line venv= would override the venv path that a failed build removes.
    result = _build_env(package_dir, make_env, "venv=foo")
    assert result.returncode != 0
    assert "Invalid argument 'venv'" in result.stderr


def test_rejects_bad_timestamp_value(package_dir: Path, make_env: dict[str, str]) -> None:
    result = _build_env(package_dir, make_env, "include_timestamp=maybe")
    assert result.returncode != 0
    assert "'include_timestamp' must be one of: yes no, got 'maybe'" in result.stderr


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a b", "a\\b", "a@b"])
def test_rejects_bad_names(package_dir: Path, make_env: dict[str, str], name: str) -> None:
    result = _build_env(package_dir, make_env, f"name={name}")
    assert result.returncode != 0
    assert "'name' may only contain letters, digits" in result.stderr


def test_refuses_directory_that_is_not_a_venv(
    package_dir: Path, make_env: dict[str, str]
) -> None:
    (package_dir / ".venvs" / "foo").mkdir(parents=True)
    result = _build_env(package_dir, make_env, "name=foo")
    assert result.returncode != 0
    assert "'.venvs/foo' exists but is not a venv" in result.stderr
    assert (package_dir / ".venvs" / "foo").is_dir()
