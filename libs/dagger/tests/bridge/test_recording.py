"""Tests for recording the results of a bridged build (``bridge.execute``).

The builds here run through ``FakeJobmon``, which runs each plan entry's command, and so
the real node runner, in a child process. The bridge then records each step's result in
the build's process.
"""

import io
import json
import math
import os
import shlex
import socket
import subprocess
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from pytask import ExecutionReport, ExitCode, NodeNotFoundError, PTask, Session, TaskOutcome
from rich.console import Console
from rich.theme import Theme

from tests.bridge import step_targets
from tests.bridge.helpers import (
    LONG_RECORD_INTERVAL,
    PARAMETERS_SUFFIX,
    SHORT_RECORD_INTERVAL,
    always_stale,
    bound_names,
    comparable_lockfile_entries,
    constant_steps,
    failure_of,
    journal_holds,
    journal_ids,
    lockfile_entries,
    make_dir,
    registry,
    remote_failure,
    report_for,
    squashed,
    stable,
    stable_fixture,
    two_step_chain,
    wait_until,
)
from vivarium.dagger.backend.build import build, outcomes
from vivarium.dagger.backend.nodes import file_node
from vivarium.dagger.backend.plan import plan
from vivarium.dagger.backend.task import Task
from vivarium.dagger.backend.wiring import FileRegistry
from vivarium.dagger.bridge import execute
from vivarium.dagger.bridge._jobmon_adapter import JobmonRun
from vivarium.dagger.bridge.execute import RemoteTaskFailed, _record_available
from vivarium.dagger.bridge.runner import RESULT_SUFFIX, RunResult, read_result, write_result
from vivarium.dagger.frontend.python_step import python_step
from vivarium.dagger.harness import FakeJobmon, Perturbed, build_fixture

_FAILING = "failing_step"
"""Name of the step whose target raises on its node."""

_EXCEPTION_LINE = f"tests.bridge.step_targets.StepFailure: {step_targets.FAILURE_MESSAGE}"
"""The last line of the node's traceback for the step whose target raises."""

_NO_PRODUCT = "no_product_step"
"""Name of the command step that exits 0 without writing its output."""

_NOT_WRITTEN = " is missing"
"""What the failure message of a step says after the path of each declared output that
the step did not write."""

_WRITES_ONE = "writes_one_of_two"
"""Name of the command step that writes only one of its two declared outputs."""

_COPIES = "copies_the_written_product"
"""Name of the command step that copies the output that :data:`_WRITES_ONE` wrote."""


_WIDE = 1000
"""A console width at which no line of a rendered report wraps."""

_NODE_STDOUT = "what the node wrote to stdout"
"""The standard output of a result that a test writes in place of the runner's."""

_NODE_STDERR = "what the node wrote to stderr"
"""The standard error of a result that a test writes in place of the runner's."""

_SPOILED = [
    "not_json",
    "json_array",
    "missing_field",
    "success_as_text",
    "stdout_null",
    "directory",
]
"""The ways in which :func:`_spoil` makes a result file unreadable as a node result."""

_Recording = Callable[[Session, list[PTask], Path], list[PTask]]
"""What a test does in place of the bridge's recording: given the build's session, its
out-of-date tasks in plan order and the run directory, return the tasks left without a result."""


@pytest.fixture(autouse=True)
def _node_imports(node_pythonpath: None) -> None:
    """Let every node runner in this module import ``tests.bridge.step_targets``."""


def _steps_without_inputs(
    artifacts: FileRegistry, targets: Mapping[str, Callable[..., pd.DataFrame]]
) -> list[Task]:
    """Return one python step per output key in ``targets``, running its target."""
    return [
        python_step(target, inputs={}, outputs=outputs, registry=artifacts)
        for outputs, target in targets.items()
    ]


def _chain_missing_an_output(directory: Path) -> tuple[list[Task], Path]:
    """Return two command steps with stable code identities, and the second's output.

    The first step declares ``written.txt`` and ``missing.txt`` under ``directory`` but
    writes only ``written.txt``. The second step copies ``written.txt`` to ``copy.txt``.
    """
    written = directory / "written.txt"
    copy = directory / "copy.txt"
    writes_one = Task(
        name=_WRITES_ONE,
        run=f"echo written > {shlex.quote(str(written))}",
        inputs={},
        outputs={
            "written": file_node(written),
            "missing": file_node(directory / "missing.txt"),
        },
        resources={},
        env=None,
    )
    copies = Task(
        name=_COPIES,
        run=f"cp {shlex.quote(str(written))} {shlex.quote(str(copy))}",
        inputs={"source": file_node(written)},
        outputs={"copy": file_node(copy)},
        resources={},
        env=None,
    )
    return stable([writes_one, copies]), copy


def _rendered(report: ExecutionReport) -> str:
    """Return ``report`` as pytask's console prints it, as plain text."""
    buffer = io.StringIO()
    # pytask's console theme names each outcome's style; plain text needs only the names.
    theme = Theme({outcome.style: "none" for outcome in TaskOutcome})
    Console(file=buffer, width=_WIDE, color_system=None, theme=theme).print(report)
    return buffer.getvalue()


def _temporary_name(result: Path) -> Path:
    """Return the name that the node runner writes ``result`` under before moving it."""
    return result.with_name(f"{result.name}.{socket.gethostname()}.{os.getpid()}.tmp")


def _only_result(root: Path) -> RunResult:
    """Return the one node result in the run directories under ``root``."""
    [path] = (root / execute.RUNS_DIR).glob(f"*/*{RESULT_SUFFIX}")
    return read_result(path)


def _spoil(result: Path, how: str) -> None:
    """Make the node result file ``result`` unreadable in the way that ``how`` names."""
    if how == "directory":
        result.unlink()
        result.mkdir()
        return
    fields: dict[str, Any] = json.loads(result.read_text(encoding="utf-8"))
    if how == "not_json":
        text = "{ this is not JSON"
    elif how == "json_array":
        text = "[]"
    elif how == "missing_field":
        del fields["exc_type"]
        text = json.dumps(fields)
    elif how == "success_as_text":
        text = json.dumps({**fields, "success": "true"})
    elif how == "stdout_null":
        text = json.dumps({**fields, "stdout": None})
    else:
        raise ValueError(f"No way to spoil a result is called {how!r}.")
    result.write_text(text, encoding="utf-8")


def _build_a_failing_step(tmp_path: Path) -> ExecutionReport:
    """Build one step whose target raises on its node with jobmon=True; return its report."""
    task = python_step(
        step_targets.raise_step_failure,
        inputs={},
        outputs="failing.parquet",
        registry=registry(tmp_path),
        name=_FAILING,
    )
    session = build([task], tmp_path / "state", jobmon=True)
    return report_for(session, _FAILING)


def _build_a_step_without_its_output(tmp_path: Path) -> tuple[Session, Path]:
    """Build a command step that exits 0 without writing its output, with jobmon=True.

    Return the session and the output's path. The build's root is ``tmp_path / "state"``.
    """
    product = tmp_path / "never_written.txt"
    task = Task(
        name=_NO_PRODUCT,
        run="true",
        inputs={},
        outputs={"product": file_node(product)},
        resources={},
        env=None,
    )
    return build([task], tmp_path / "state", jobmon=True), product


def _build_recording_with(
    tasks: Sequence[Task], root: Path, monkeypatch: pytest.MonkeyPatch, recording: _Recording
) -> tuple[Session, list[PTask]]:
    """Build ``tasks`` with jobmon=True, calling ``recording`` where the bridge records.

    The build's hook calls ``recording`` in place of its own call to ``_record_available``,
    after the active FakeJobmon has run every entry, so ``recording`` can change the run
    directory and then call ``_record_available`` with the build's own session. The
    recording interval is long, so no step is recorded while the entries run and
    ``recording`` gets every out-of-date task. Return the session and what ``recording``
    returned.
    """
    returned: list[list[PTask]] = []

    def record(session: Session, stale: Sequence[PTask], workdir: Path) -> list[PTask]:
        """Call ``recording`` and keep what it returns."""
        unrecorded = recording(session, list(stale), workdir)
        returned.append(unrecorded)
        return unrecorded

    # pytask stops capturing output when a build ends, and replaying a step's teardown
    # needs that capture, so the results are recorded inside the build.
    monkeypatch.setattr(execute, "_record_available", record)
    monkeypatch.setattr(execute, "_RECORD_INTERVAL_SECONDS", LONG_RECORD_INTERVAL)
    session = build(tasks, root, jobmon=True)
    [unrecorded] = returned
    return session, unrecorded


@dataclass
class _LooksAtTheRoot(FakeJobmon):
    """Stand in for Jobmon, and wait for the first entry's journal entry before going on."""

    root: Path = Path()
    """The build's root."""
    seen: list[set[str]] = field(default_factory=list, init=False)
    """The task ids in the root's lockfile journal when each run's wait ended."""

    def run(self, jobmon_run: JobmonRun, *, seconds_until_timeout: int | None = None) -> None:
        """Run every entry in plan order, waiting after the first for its journal entry.

        The wait ends when the journal holds the first entry's step or a time limit passes.
        Every entry is run, also one that waits for an entry that failed.
        """
        first, *others = jobmon_run.plan
        statuses: dict[str, str | None] = {first.signature: self._run_entry(first.command)}
        wait_until(lambda: journal_holds(self.root, [first.name]))
        self.seen.append(journal_ids(self.root))
        for entry in others:
            statuses[entry.signature] = self._run_entry(entry.command)
        jobmon_run.task_statuses = statuses
        all_done = all(status == "D" for status in statuses.values())
        jobmon_run.status = "D" if all_done else "E"

    @staticmethod
    def _run_entry(command: str) -> str:
        """Run an entry's command as FakeJobmon does, and return its Jobmon task status."""
        finished = subprocess.run(["/bin/sh", "-c", command], check=False)
        return "D" if finished.returncode == 0 else "F"


# End to end


def test_a_bridged_build_succeeds_and_writes_the_lockfile_entries_of_a_local_build(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """End to end: the harness fixture with stable code identities, built with jobmon=True through FakeJobmon and the real node runner, reports SUCCESS for both steps, and its pytask.lock entries equal those that a local build of an identical fixture writes, once each fixture's own directory is taken out of the root input's absolute saved name."""
    local = stable_fixture(make_dir(tmp_path / "local"))
    ran = dict.fromkeys(local.steps, TaskOutcome.SUCCESS)
    assert outcomes(build(local.tasks, local.state)) == ran
    bridged = stable_fixture(make_dir(tmp_path / "bridged"))

    session = build(bridged.tasks, bridged.state, jobmon=True)

    assert outcomes(session) == ran
    assert bound_names(fake_jobmon) == [list(bridged.steps)]
    entries = lockfile_entries(bridged.state)
    assert sorted(entries) == sorted(bridged.steps)
    # The comparison below leaves out the state of each parameters node, so check here
    # that each step has one.
    for step in bridged.steps:
        assert f"{step}{PARAMETERS_SUFFIX}" in str(entries[step]), entries[step]
    assert comparable_lockfile_entries(
        bridged.state, tmp_path / "bridged"
    ) == comparable_lockfile_entries(local.state, tmp_path / "local")


def test_a_second_bridged_build_reports_skip_unchanged_and_binds_nothing(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """End to end: after a bridged build of the harness fixture with stable code identities, a second build with jobmon=True reports SKIP_UNCHANGED for both steps and FakeJobmon binds no second plan."""
    fx = stable_fixture(tmp_path)
    ran = dict.fromkeys(fx.steps, TaskOutcome.SUCCESS)
    assert outcomes(build(fx.tasks, fx.state, jobmon=True)) == ran

    session = build(fx.tasks, fx.state, jobmon=True)

    assert outcomes(session) == dict.fromkeys(fx.steps, TaskOutcome.SKIP_UNCHANGED)
    assert bound_names(fake_jobmon) == [list(fx.steps)]


@pytest.mark.usefixtures("fake_jobmon")
def test_a_local_build_after_a_bridged_build_reports_skip_unchanged(tmp_path: Path) -> None:
    """After a bridged build of the harness fixture with stable code identities, a local build of the same tasks and root reports SKIP_UNCHANGED for both steps."""
    fx = stable_fixture(tmp_path)
    ran = dict.fromkeys(fx.steps, TaskOutcome.SUCCESS)
    assert outcomes(build(fx.tasks, fx.state, jobmon=True)) == ran

    session = build(fx.tasks, fx.state)

    assert outcomes(session) == dict.fromkeys(fx.steps, TaskOutcome.SKIP_UNCHANGED)


@pytest.mark.usefixtures("fake_jobmon")
def test_no_step_body_runs_in_the_build_process(tmp_path: Path) -> None:
    """In a bridged two-step chain whose targets record their process id, both steps report SUCCESS and no recorded process id is the test process's own."""
    artifacts = registry(tmp_path)
    first = python_step(
        step_targets.record_pid, inputs={}, outputs="first.parquet", registry=artifacts
    )
    second = python_step(
        step_targets.record_pid,
        inputs={"upstream": "first.parquet"},
        outputs="second.parquet",
        registry=artifacts,
    )

    session = build([first, second], tmp_path / "state", jobmon=True)

    ran = dict.fromkeys(["first.parquet", "second.parquet"], TaskOutcome.SUCCESS)
    assert outcomes(session) == ran
    pids = pd.read_parquet(artifacts.path_for("second.parquet"))["pid"].tolist()
    assert len(pids) == 2
    assert os.getpid() not in pids


@pytest.mark.usefixtures("fake_jobmon")
def test_each_step_has_one_report_although_the_live_table_lists_it_twice(
    tmp_path: Path,
) -> None:
    """A bridged build of the harness fixture leaves exactly one report per step in session.execution_reports, and counting their outcomes gives two SUCCESS and nothing else, although planning already logged each submitted step once in pytask's live table."""
    fx = build_fixture(tmp_path)

    session = build(fx.tasks, fx.state, jobmon=True)

    names = [report.task.name for report in session.execution_reports]
    counts = Counter(report.outcome for report in session.execution_reports)
    assert sorted(names) == sorted(fx.steps)
    assert counts == Counter({TaskOutcome.SUCCESS: 2})


def test_a_step_is_recorded_while_the_workflow_run_is_still_going(tmp_path: Path) -> None:
    """A FakeJobmon whose run, after it has run the first entry of the harness fixture's two-step chain, waits up to a time limit for the first step's lockfile journal entry finds that entry before it runs the second entry, and both steps have pytask.lock entries once the build returns."""
    fx = build_fixture(tmp_path)
    first, second = fx.steps
    jobmon = _LooksAtTheRoot(root=fx.state)

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(execute, "_RECORD_INTERVAL_SECONDS", SHORT_RECORD_INTERVAL)
        with jobmon:
            session = build(fx.tasks, fx.state, jobmon=True)

    [before_the_second_entry] = jobmon.seen
    assert before_the_second_entry == {first}, "The first step was not recorded in time."
    assert outcomes(session) == dict.fromkeys(fx.steps, TaskOutcome.SUCCESS)
    assert set(lockfile_entries(fx.state)) == {first, second}


# A step that fails on its node


@pytest.mark.usefixtures("fake_jobmon")
def test_a_step_that_raises_on_its_node_is_a_fail_with_remote_task_failed(
    tmp_path: Path,
) -> None:
    """A bridged step whose target raises StepFailure reports FAIL, its exc_info[1] is a RemoteTaskFailed, and the message names the step and contains the node's exception line 'tests.bridge.step_targets.StepFailure: the step failed on purpose'."""
    report = _build_a_failing_step(tmp_path)

    error = failure_of(report)
    assert isinstance(error, RemoteTaskFailed), repr(error)
    assert _FAILING in str(error)
    assert _EXCEPTION_LINE in str(error)


@pytest.mark.usefixtures("fake_jobmon")
def test_remote_task_failed_carries_the_node_exception_type_message_traceback_and_output(
    tmp_path: Path,
) -> None:
    """That step's RemoteTaskFailed has exc_type 'tests.bridge.step_targets.StepFailure', exc_message equal to step_targets.FAILURE_MESSAGE, a node_traceback whose last line is the exception line, a stdout that holds step_targets.STDOUT_BEFORE_FAILURE and a stderr that holds step_targets.STDERR_BEFORE_FAILURE; its exc_type, exc_message, stdout and stderr equal those fields of the step's result file, and its node_traceback equals the file's exc."""
    report = _build_a_failing_step(tmp_path)

    error = remote_failure(report)
    result = _only_result(tmp_path / "state")
    assert error.exc_type == "tests.bridge.step_targets.StepFailure"
    assert error.exc_message == step_targets.FAILURE_MESSAGE
    assert error.node_traceback is not None
    assert error.node_traceback.strip().splitlines()[-1] == _EXCEPTION_LINE
    assert step_targets.STDOUT_BEFORE_FAILURE in error.stdout
    assert step_targets.STDERR_BEFORE_FAILURE in error.stderr
    assert (error.exc_type, error.exc_message) == (result["exc_type"], result["exc_message"])
    assert error.node_traceback == result["exc"]
    assert (error.stdout, error.stderr) == (result["stdout"], result["stderr"])


@pytest.mark.usefixtures("fake_jobmon")
def test_a_node_failure_report_holds_the_steps_stderr_as_a_call_section(
    tmp_path: Path,
) -> None:
    """That step's report.sections holds ('call', 'stderr', text) with step_targets.STDERR_BEFORE_FAILURE in text, so pytask renders it under 'Captured stderr during call'."""
    report = _build_a_failing_step(tmp_path)

    call_stderr = [
        text for when, key, text in report.sections if (when, key) == ("call", "stderr")
    ]
    assert any(step_targets.STDERR_BEFORE_FAILURE in text for text in call_stderr)
    assert "Captured stderr during call" in _rendered(report)


@pytest.mark.usefixtures("fake_jobmon")
def test_a_node_failure_report_has_no_traceback_from_the_build_process(
    tmp_path: Path,
) -> None:
    """That step's report has exc_info[2] None, and the rendered report shows the node's exception line but no frame from bridge/execute.py, pytask or pluggy."""
    report = _build_a_failing_step(tmp_path)

    assert report.exc_info is not None
    assert report.exc_info[2] is None
    rendered = _rendered(report)
    assert _EXCEPTION_LINE in rendered
    for internal in ("execute.py", "_pytask", "pluggy"):
        assert internal not in rendered, rendered


@pytest.mark.usefixtures("fake_jobmon")
def test_a_failed_result_without_a_node_traceback_is_a_fail_naming_only_the_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_record_available, given a result with success False and exc, exc_type and exc_message None, reports FAIL with a RemoteTaskFailed whose message names the step and holds no traceback, whose exc_type, exc_message and node_traceback are None, and whose stdout and stderr are the result's."""
    name = "untold.parquet"
    tasks = constant_steps(registry(tmp_path), [name])

    def record_failed(session: Session, stale: list[PTask], workdir: Path) -> list[PTask]:
        """Replace the task's result with a failure that has no exception, then record."""
        [task] = stale
        failed = RunResult(
            task=task.name,
            success=False,
            exc=None,
            exc_type=None,
            exc_message=None,
            stdout=_NODE_STDOUT,
            stderr=_NODE_STDERR,
            duration=0.0,
        )
        write_result(failed, workdir / f"{task.signature}{RESULT_SUFFIX}")
        return _record_available(session, stale, workdir)

    root = tmp_path / "state"
    session, unrecorded = _build_recording_with(tasks, root, monkeypatch, record_failed)

    error = remote_failure(report_for(session, name))
    message = str(error)
    assert name in message
    assert "Traceback" not in message, message
    # A missing traceback must not appear in the message as the text "None".
    assert "None" not in message, message
    assert (error.exc_type, error.exc_message, error.node_traceback) == (None, None, None)
    assert (error.stdout, error.stderr) == (_NODE_STDOUT, _NODE_STDERR)
    assert unrecorded == []


def test_a_step_that_failed_on_its_node_has_no_lockfile_entry_and_its_descendant_is_marked(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """After a bridged build of a chain whose first step fails on its node, pytask.lock has no entry for the failed step, and the pytask task of the step after it carries a skip_ancestor_failed marker."""
    artifacts = registry(tmp_path)
    fails = python_step(
        step_targets.raise_step_failure,
        inputs={},
        outputs="fails.parquet",
        registry=artifacts,
    )
    after = python_step(
        step_targets.stack,
        inputs={"upstream": "fails.parquet"},
        outputs="after.parquet",
        registry=artifacts,
    )
    root = tmp_path / "state"

    session = build([fails, after], root, jobmon=True)

    assert bound_names(fake_jobmon) == [["fails.parquet", "after.parquet"]]
    assert outcomes(session)["fails.parquet"] == TaskOutcome.FAIL
    assert "fails.parquet" not in lockfile_entries(root)
    [after_task] = [task for task in session.tasks if task.name == "after.parquet"]
    assert "skip_ancestor_failed" in [mark.name for mark in after_task.markers]


def test_a_step_that_failed_on_its_node_is_planned_again_by_the_next_build(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """With stable code identities, after a bridged build in which one step failed on its node and an independent step succeeded, the next bridged build binds a plan holding the failed step and reports the other step SKIP_UNCHANGED."""
    targets = {
        "fails.parquet": step_targets.raise_step_failure,
        "succeeds.parquet": step_targets.constant,
    }
    tasks = stable(_steps_without_inputs(registry(tmp_path), targets))
    root = tmp_path / "state"
    assert outcomes(build(tasks, root, jobmon=True)) == {
        "fails.parquet": TaskOutcome.FAIL,
        "succeeds.parquet": TaskOutcome.SUCCESS,
    }

    session = build(tasks, root, jobmon=True)

    assert bound_names(fake_jobmon)[1:] == [["fails.parquet"]]
    assert outcomes(session)["succeeds.parquet"] == TaskOutcome.SKIP_UNCHANGED


def test_every_result_is_recorded_after_a_failure_with_stop_after_first_failure(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """With stop_after_first_failure=True, when the first out-of-date step in plan order fails on its node, an independent out-of-date step after it in plan order still reports SUCCESS and gets a pytask.lock entry."""
    targets = {
        "a_fails.parquet": step_targets.raise_step_failure,
        "b_succeeds.parquet": step_targets.constant,
    }
    tasks = _steps_without_inputs(registry(tmp_path), targets)
    root = tmp_path / "state"

    session = build(tasks, root, jobmon=True, stop_after_first_failure=True)

    assert bound_names(fake_jobmon) == [list(targets)]
    reported = outcomes(session)
    assert reported["a_fails.parquet"] == TaskOutcome.FAIL
    assert reported["b_succeeds.parquet"] == TaskOutcome.SUCCESS
    assert "b_succeeds.parquet" in lockfile_entries(root)


def test_remote_task_failed_keeps_its_message_and_each_keyword() -> None:
    """RemoteTaskFailed's str is its message and each keyword is kept as the attribute of the same name; a keyword left out gives None for exc_type, exc_message and node_traceback, and '' for stdout and stderr."""
    node_traceback = "Traceback (most recent call last):\npackage.module.StepError: it failed"
    full = RemoteTaskFailed(
        "Step 'x' failed on its compute node.",
        exc_type="package.module.StepError",
        exc_message="it failed",
        node_traceback=node_traceback,
        stdout="out",
        stderr="err",
    )
    bare = RemoteTaskFailed("Jobmon returned no result.")

    assert str(full) == "Step 'x' failed on its compute node."
    assert full.exc_type == "package.module.StepError"
    assert full.exc_message == "it failed"
    assert full.node_traceback == node_traceback
    assert (full.stdout, full.stderr) == ("out", "err")
    assert str(bare) == "Jobmon returned no result."
    assert (bare.exc_type, bare.exc_message, bare.node_traceback) == (None, None, None)
    assert (bare.stdout, bare.stderr) == ("", "")


# Outputs checked and hashed


@pytest.mark.usefixtures("fake_jobmon")
def test_a_command_step_that_exits_zero_without_its_output_is_a_fail_naming_the_file(
    tmp_path: Path,
) -> None:
    """A bridged command step whose command exits 0 but writes no declared output reports FAIL with an error whose message names the step and says '<file> is missing', and it has no pytask.lock entry."""
    session, product = _build_a_step_without_its_output(tmp_path)

    error = failure_of(report_for(session, _NO_PRODUCT))
    assert isinstance(error, NodeNotFoundError), repr(error)
    message = squashed(str(error))
    assert squashed(f"Step {_NO_PRODUCT!r}") in message, str(error)
    assert squashed(product.name + _NOT_WRITTEN) in message, str(error)
    assert _NO_PRODUCT not in lockfile_entries(tmp_path / "state")


@pytest.mark.usefixtures("fake_jobmon")
def test_a_missing_output_report_shows_only_the_missing_output_message(
    tmp_path: Path,
) -> None:
    """The rendered report of that step shows the message that names the step and says '<file> is missing', and no frame from bridge/execute.py or pluggy."""
    session, product = _build_a_step_without_its_output(tmp_path)

    rendered = _rendered(report_for(session, _NO_PRODUCT))

    assert squashed(f"Step {_NO_PRODUCT!r}") in squashed(rendered), rendered
    assert squashed(product.name + _NOT_WRITTEN) in squashed(rendered), rendered
    for internal in ("execute.py", "pluggy"):
        assert internal not in rendered, rendered


@pytest.mark.usefixtures("fake_jobmon")
def test_editing_a_bridged_output_makes_plan_report_its_step_would_be_executed(
    tmp_path: Path,
) -> None:
    """After a bridged build of the harness fixture with stable code identities, appending a byte to the final output makes plan() report the final step WOULD_BE_EXECUTED and its upstream step SKIP_UNCHANGED."""
    fx = stable_fixture(tmp_path)
    ran = dict.fromkeys(fx.steps, TaskOutcome.SUCCESS)
    assert outcomes(build(fx.tasks, fx.state, jobmon=True)) == ran
    upstream, final = fx.steps

    with Perturbed(fx.registry.path_for(final), b"\0"):
        planned = {step.name: step.outcome for step in plan(fx.tasks, fx.state)}

    assert planned == {
        upstream: TaskOutcome.SKIP_UNCHANGED,
        final: TaskOutcome.WOULD_BE_EXECUTED,
    }


# Captured output


@pytest.mark.usefixtures("fake_jobmon")
def test_a_successful_steps_output_is_kept_in_its_report_sections(tmp_path: Path) -> None:
    """A bridged step whose target writes to standard output and standard error and succeeds reports SUCCESS, and its report.sections holds ('call', 'stdout', ...) and ('call', 'stderr', ...) entries with those lines, as pytask keeps them for a local step without showing them."""
    task = python_step(
        step_targets.write_to_streams_and_descriptors,
        inputs={},
        outputs="talks.parquet",
        registry=registry(tmp_path),
    )

    session = build([task], tmp_path / "state", jobmon=True)

    report = report_for(session, "talks.parquet")
    assert report.outcome == TaskOutcome.SUCCESS
    call = {key: text for when, key, text in report.sections if when == "call"}
    assert step_targets.STDOUT_PRINT in call.get("stdout", "")
    assert step_targets.FD1_OUTPUT in call.get("stdout", "")
    assert step_targets.STDERR_PRINT in call.get("stderr", "")
    assert step_targets.FD2_OUTPUT in call.get("stderr", "")


@pytest.mark.usefixtures("fake_jobmon")
def test_a_result_with_empty_output_adds_no_report_sections(tmp_path: Path) -> None:
    """A bridged step whose target writes nothing to standard output or standard error reports SUCCESS with no 'call' entry in report.sections."""
    tasks = constant_steps(registry(tmp_path), ["quiet.parquet"])

    session = build(tasks, tmp_path / "state", jobmon=True)

    report = report_for(session, "quiet.parquet")
    assert report.outcome == TaskOutcome.SUCCESS
    assert [section for section in report.sections if section[0] == "call"] == []


# Code identities


def test_a_step_with_the_default_code_identity_is_submitted_on_every_bridged_build(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """With an always-out-of-date code identity, the default of a task that declares none, a second bridged build of the unchanged harness fixture binds a plan with both steps again and reports both SUCCESS."""
    fx = build_fixture(tmp_path)
    # A python step now gets a code identity from its imports, which can let the
    # harness's steps skip, so the always-stale default is set here explicitly.
    tasks = always_stale(fx.tasks)
    ran = dict.fromkeys(fx.steps, TaskOutcome.SUCCESS)
    assert outcomes(build(tasks, fx.state, jobmon=True)) == ran

    session = build(tasks, fx.state, jobmon=True)

    assert outcomes(session) == ran
    assert bound_names(fake_jobmon) == [list(fx.steps), list(fx.steps)]


# Recording what the run directory holds


@pytest.mark.usefixtures("fake_jobmon")
@pytest.mark.parametrize("reverse", [False, True], ids=["plan_order", "reverse_order"])
def test_results_are_recorded_in_the_order_of_the_out_of_date_tasks(
    tmp_path: Path, reverse: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_record_available, given two out-of-date tasks whose result files are both in the run directory, appends their reports to session.execution_reports in the order of the out of date list, whatever the order of the directory listing."""
    tasks = constant_steps(registry(tmp_path), ["first.parquet", "second.parquet"])
    given: list[str] = []

    def record_in_order(session: Session, stale: list[PTask], workdir: Path) -> list[PTask]:
        """Record with the out-of-date tasks in plan order, or in reverse plan order."""
        ordered = stale[::-1] if reverse else stale
        given.extend(task.name for task in ordered)
        return _record_available(session, ordered, workdir)

    root = tmp_path / "state"
    session, _ = _build_recording_with(tasks, root, monkeypatch, record_in_order)

    recorded = [(report.task.name, report.outcome) for report in session.execution_reports]
    assert len(given) == 2
    assert recorded == [(name, TaskOutcome.SUCCESS) for name in given]


@pytest.mark.usefixtures("fake_jobmon")
def test_a_result_still_being_written_is_not_recorded_and_its_task_is_returned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_record_available, given a run directory that holds only '<signature>.result.json.<host>.<pid>.tmp' for an out-of-date task, appends no report for it and returns it."""
    tasks = constant_steps(registry(tmp_path), ["pending.parquet"])
    appended: list[ExecutionReport] = []

    def record_pending(session: Session, stale: list[PTask], workdir: Path) -> list[PTask]:
        """Move each result back to the runner's temporary name, then record."""
        for task in stale:
            result = workdir / f"{task.signature}{RESULT_SUFFIX}"
            result.rename(_temporary_name(result))
        before = len(session.execution_reports)
        unrecorded = _record_available(session, stale, workdir)
        appended.extend(session.execution_reports[before:])
        return unrecorded

    # The build settles the returned task afterwards, so only this call's reports count.
    root = tmp_path / "state"
    _, unrecorded = _build_recording_with(tasks, root, monkeypatch, record_pending)

    assert appended == []
    assert [task.name for task in unrecorded] == ["pending.parquet"]


@pytest.mark.usefixtures("fake_jobmon")
def test_record_available_returns_the_tasks_without_a_result_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_record_available, given a result file for the first of three out-of-date tasks only, records the first and returns the other two in the order of the out of date list."""
    tasks = constant_steps(registry(tmp_path), ["a.parquet", "b.parquet", "c.parquet"])
    appended: list[ExecutionReport] = []

    def record_first_only(session: Session, stale: list[PTask], workdir: Path) -> list[PTask]:
        """Record the out-of-date tasks in reverse plan order, with a result for the first only."""
        ordered = stale[::-1]
        for task in ordered[1:]:
            (workdir / f"{task.signature}{RESULT_SUFFIX}").unlink()
        before = len(session.execution_reports)
        unrecorded = _record_available(session, ordered, workdir)
        appended.extend(session.execution_reports[before:])
        return unrecorded

    # The build settles the returned tasks afterwards, so only this call's reports count.
    root = tmp_path / "state"
    _, unrecorded = _build_recording_with(tasks, root, monkeypatch, record_first_only)

    recorded = [(report.task.name, report.outcome) for report in appended]
    assert recorded == [("c.parquet", TaskOutcome.SUCCESS)]
    assert [task.name for task in unrecorded] == ["b.parquet", "a.parquet"]


@pytest.mark.usefixtures("fake_jobmon")
@pytest.mark.parametrize("how", _SPOILED)
def test_an_unreadable_result_file_is_a_fail_naming_the_file(
    tmp_path: Path, how: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_record_available, given for one out-of-date task a result file that cannot be read as a node result (text that is not JSON, a JSON array, an object without exc_type, an object whose success is the string 'true' or whose stdout is null, or a directory at the result file's path) and a valid result for another, returns, reports the first FAIL with a RemoteTaskFailed whose message names the step and the file and whose exc_type, exc_message and node_traceback are None, and still records the second SUCCESS."""
    tasks = constant_steps(registry(tmp_path), ["broken.parquet", "fine.parquet"])
    broken: list[str] = []

    def record_broken(session: Session, stale: list[PTask], workdir: Path) -> list[PTask]:
        """Spoil the broken step's result as ``how`` names, then record it first."""
        # A crash on the broken result would leave every result after it unrecorded.
        ordered = sorted(stale, key=lambda task: task.name != "broken.parquet")
        result = workdir / f"{ordered[0].signature}{RESULT_SUFFIX}"
        _spoil(result, how)
        broken.append(result.name)
        return _record_available(session, ordered, workdir)

    root = tmp_path / "state"
    session, unrecorded = _build_recording_with(tasks, root, monkeypatch, record_broken)

    [file_name] = broken
    error = remote_failure(report_for(session, "broken.parquet"))
    assert "broken.parquet" in str(error)
    assert file_name in str(error)
    assert (error.exc_type, error.exc_message, error.node_traceback) == (None, None, None)
    assert report_for(session, "fine.parquet").outcome == TaskOutcome.SUCCESS
    assert unrecorded == []


# Jobmon raising during the run


def test_when_the_workflow_run_raises_the_finished_steps_are_recorded_and_the_rest_settled(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end: with FakeJobmon(error_after=1), a bridged build of a two-step chain records the first step SUCCESS with a pytask.lock entry, reports the second step FAIL with a RemoteTaskFailed whose message names RuntimeError and says that the step was not recorded, keeps a RuntimeError as the run's error, exits FAILED without raising, and prints pytask's summary."""
    tasks = two_step_chain(registry(tmp_path))
    root = tmp_path / "state"
    jobmon = FakeJobmon(error_after=1)
    capsys.readouterr()

    with jobmon:
        session = build(tasks, root, jobmon=True)

    captured = capsys.readouterr()
    output = squashed(captured.out + captured.err)
    assert report_for(session, "first.parquet").outcome == TaskOutcome.SUCCESS
    assert "first.parquet" in lockfile_entries(root)
    error = remote_failure(report_for(session, "second.parquet"))
    assert "RuntimeError" in str(error), str(error)
    assert "not recorded" in str(error), str(error)
    assert (error.exc_type, error.exc_message, error.node_traceback) == (None, None, None)
    [jobmon_run] = jobmon.runs
    assert isinstance(jobmon_run.error, RuntimeError), repr(jobmon_run.error)
    assert session.exit_code == ExitCode.FAILED
    # pytask sets execution_end only in pytask_execute_log_end, which a raising hook skips.
    assert math.isfinite(session.execution_end)
    assert "Summary" in output, output
    assert squashed("Collected tasks") in output, output


# A step after a step that failed at recording


def test_a_step_after_a_step_missing_its_output_is_skip_previous_failed_with_no_entry(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """A bridged chain of two command steps with stable code identities, where the first exits 0 without writing one of its two declared outputs and the second reads the output that was written, reports the first FAIL and the second SKIP_PREVIOUS_FAILED, and pytask.lock has an entry for neither, although the second ran on its node."""
    tasks, copy = _chain_missing_an_output(tmp_path)
    root = tmp_path / "state"

    session = build(tasks, root, jobmon=True)

    assert bound_names(fake_jobmon) == [[_WRITES_ONE, _COPIES]]
    assert outcomes(session) == {
        _WRITES_ONE: TaskOutcome.FAIL,
        _COPIES: TaskOutcome.SKIP_PREVIOUS_FAILED,
    }
    assert isinstance(failure_of(report_for(session, _WRITES_ONE)), NodeNotFoundError)
    entries = lockfile_entries(root)
    assert _WRITES_ONE not in entries
    assert _COPIES not in entries
    assert copy.exists()


def test_a_step_after_a_step_with_an_unreadable_result_is_skip_previous_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_record_available, given a two-step chain whose first step's result file is spoiled and whose second step has a valid successful result, reports the first FAIL with a RemoteTaskFailed naming the file and the second SKIP_PREVIOUS_FAILED with no pytask.lock entry, and returns no task."""
    artifacts = registry(tmp_path)
    tasks = two_step_chain(artifacts)
    spoiled: list[str] = []

    def record_spoiled(session: Session, stale: list[PTask], workdir: Path) -> list[PTask]:
        """Spoil the first step's result, then record both steps."""
        [first] = [task for task in stale if task.name == "first.parquet"]
        result = workdir / f"{first.signature}{RESULT_SUFFIX}"
        _spoil(result, "not_json")
        spoiled.append(result.name)
        return _record_available(session, stale, workdir)

    root = tmp_path / "state"
    with FakeJobmon():
        session, unrecorded = _build_recording_with(tasks, root, monkeypatch, record_spoiled)

    [file_name] = spoiled
    error = remote_failure(report_for(session, "first.parquet"))
    assert file_name in str(error), str(error)
    assert report_for(session, "second.parquet").outcome == TaskOutcome.SKIP_PREVIOUS_FAILED
    assert "second.parquet" not in lockfile_entries(root)
    assert artifacts.path_for("second.parquet").exists()
    assert unrecorded == []


def test_bridged_outcomes_match_a_local_build_when_a_step_fails_only_at_recording(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """For the chain whose first step does not write a declared output, the outcomes and pytask.lock entries of a bridged build equal those of a local build of the same steps in another directory."""
    local_tasks, _ = _chain_missing_an_output(make_dir(tmp_path / "local"))
    bridged_tasks, _ = _chain_missing_an_output(make_dir(tmp_path / "bridged"))
    local_root, bridged_root = tmp_path / "local" / "state", tmp_path / "bridged" / "state"
    local = build(local_tasks, local_root)

    bridged = build(bridged_tasks, bridged_root, jobmon=True)

    assert bound_names(fake_jobmon) == [[_WRITES_ONE, _COPIES]]
    assert outcomes(local) == {
        _WRITES_ONE: TaskOutcome.FAIL,
        _COPIES: TaskOutcome.SKIP_PREVIOUS_FAILED,
    }
    assert outcomes(bridged) == outcomes(local)
    assert lockfile_entries(bridged_root) == lockfile_entries(local_root)


def test_the_next_build_after_a_failure_at_recording_plans_both_steps_again(
    tmp_path: Path, fake_jobmon: FakeJobmon
) -> None:
    """After the bridged build of that chain, a second bridged build binds a plan holding both steps, because neither was recorded."""
    tasks, _ = _chain_missing_an_output(tmp_path)
    root = tmp_path / "state"
    build(tasks, root, jobmon=True)

    build(tasks, root, jobmon=True)

    assert bound_names(fake_jobmon) == [[_WRITES_ONE, _COPIES], [_WRITES_ONE, _COPIES]]
