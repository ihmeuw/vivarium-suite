"""Fixtures shared by the bridge tests."""

import json
import os
import signal
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.bridge.helpers import LONG_RECORD_INTERVAL
from vivarium.dagger.backend.build import CODE_ID_KEY, COMMAND_KEY
from vivarium.dagger.backend.task import Task
from vivarium.dagger.bridge import execute
from vivarium.dagger.harness import FakeJobmon

_WORKFLOW_DIR = Path(__file__).resolve().parents[2]
"""The ``libs/dagger`` directory, from which a subprocess imports ``tests.bridge``."""

_PROBE_TOOL = "vivarium_dagger_bridge_probe"
"""A tool that exists only in the fake env bin directories these tests make."""


@pytest.fixture(autouse=True)
def _outside_slurm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unset SLURM_JOB_ID and SLURM_JOB_END_TIME, so no bridged build is in an allocation."""
    monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    # Set in every step of a Slurm job, so also when the tests themselves run in one.
    monkeypatch.delenv("SLURM_JOB_END_TIME", raising=False)


@pytest.fixture(autouse=True)
def _sighup_not_ignored() -> Iterator[None]:
    """Give each test, and the processes it starts, the default handling of SIGHUP."""
    # Jenkins and nohup start a process with SIGHUP ignored, and the bridge leaves an
    # ignored signal alone, so a test that sends SIGHUP would see no interrupt there.
    earlier = signal.getsignal(signal.SIGHUP)
    if earlier is signal.SIG_IGN:
        signal.signal(signal.SIGHUP, signal.SIG_DFL)
    yield
    if earlier is signal.SIG_IGN:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)


@pytest.fixture(autouse=True)
def long_record_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the recording interval long, so a bridged build records no step during its run.

    A test that needs a step recorded during the run sets a short interval itself.
    """
    monkeypatch.setattr(execute, "_RECORD_INTERVAL_SECONDS", LONG_RECORD_INTERVAL)


@pytest.fixture
def fake_jobmon() -> Iterator[FakeJobmon]:
    """Stand in for Jobmon for the test, so a build with jobmon=True runs with no server."""
    with FakeJobmon() as jobmon:
        yield jobmon


@pytest.fixture
def sighup_and_alarm_kept() -> Iterator[None]:
    """Cancel any alarm and restore SIGHUP's and SIGALRM's handlers after the test."""
    kept = {signum: signal.getsignal(signum) for signum in (signal.SIGHUP, signal.SIGALRM)}
    yield
    signal.setitimer(signal.ITIMER_REAL, 0)
    for signum, handler in kept.items():
        if handler is not None:
            signal.signal(signum, handler)


@pytest.fixture
def node_pythonpath(monkeypatch: pytest.MonkeyPatch) -> None:
    """Put ``libs/dagger`` first on PYTHONPATH, so a node runner imports ``tests.bridge``."""
    paths = [str(_WORKFLOW_DIR), os.environ.get("PYTHONPATH", "")]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(path for path in paths if path))


@pytest.fixture
def fake_conda(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """Return a function that points CONDA_EXE at a script listing the given prefixes.

    The function returns a file that gets one line each time the script runs, so a test
    can count conda lookups.
    """

    def point_conda_at(*prefixes: Path) -> Path:
        listing = tmp_path / "conda_envs.json"
        listing.write_text(json.dumps({"envs": [str(prefix) for prefix in prefixes]}))
        calls = tmp_path / "conda_calls.log"
        calls.touch()
        conda = tmp_path / "fake_conda"
        conda.write_text(f"#!/bin/sh\necho \"$*\" >> '{calls}'\ncat '{listing}'\n")
        conda.chmod(0o755)
        monkeypatch.setenv("CONDA_EXE", str(conda))
        return calls

    return point_conda_at


@pytest.fixture
def probe_tool() -> str:
    """Return the name of the tool that ``make_tool_dir`` puts in a bin directory."""
    return _PROBE_TOOL


@pytest.fixture
def make_tool_dir() -> Callable[[Path], Path]:
    """Return a function that creates a bin directory holding only the probe tool.

    The tool is a shell script that prints ``<tool> says <its first argument>``. The
    directory has no ``python``.
    """

    def make(bin_dir: Path) -> Path:
        bin_dir.mkdir(parents=True)
        tool = bin_dir / _PROBE_TOOL
        tool.write_text(f'#!/bin/sh\necho "{_PROBE_TOOL} says $1"\n')
        tool.chmod(0o755)
        return bin_dir

    return make


@pytest.fixture
def pytask_kwargs() -> Callable[[Task], dict[str, Any]]:
    """Return a function giving the keyword arguments pytask passes to a task's function."""

    def kwargs_for(task: Task) -> dict[str, Any]:
        kwargs = {name: node.load() for name, node in task.inputs.items()}
        kwargs.update(
            {name: node.load(is_product=True) for name, node in task.outputs.items()}
        )
        assert task.code_id is not None
        kwargs[CODE_ID_KEY] = task.code_id.load()
        if isinstance(task.run, str):
            kwargs[COMMAND_KEY] = task.run
        return kwargs

    return kwargs_for
