"""Tests for the pipeline verbs (``frontend.execution``)."""

import json
import os
import re
import subprocess
import sys
import traceback
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from pytask import ExitCode, NodeNotFoundError, PathNode, TaskOutcome

import vivarium.dagger.frontend.execution
from tests.backend.order_names import EIGHT, TEN
from tests.frontend.notebooks import broken_env, recorded_errors, write_source_notebook
from tests.frontend.pipelines import pipeline_of
from vivarium.dagger.backend.build import BRIDGE_PLUGIN, TaskExited
from vivarium.dagger.backend.nodes import file_node
from vivarium.dagger.backend.plan import Reason, StepPlan
from vivarium.dagger.backend.task import Task
from vivarium.dagger.backend.wiring import FileRegistry
from vivarium.dagger.bridge.plugin import BRIDGE_KEYS
from vivarium.dagger.frontend import PipelineError, StepExited, StepFailed, plan, run
from vivarium.dagger.frontend.builder import Pipeline, _PipelineSnapshot, freeze
from vivarium.dagger.frontend.execution import _plan, _run
from vivarium.dagger.frontend.python_step import python_step
from vivarium.dagger.harness import (
    Fixture,
    build_fixture,
    stable_code_id,
    with_stable_code_id,
)

_SAME_OUTPUT = "There are some tasks which produce the same output"
"""The start of pytask's message when two tasks claim one output."""


def _increment(source: Path) -> pd.DataFrame:
    """Read the source table and add one to its ``n`` column."""
    frame = pd.read_parquet(source)
    return pd.DataFrame({"n": frame["n"] + 1})


def _constant() -> pd.DataFrame:
    """Return a fixed one-column table."""
    return pd.DataFrame({"n": [1, 2, 3]})


def _explode() -> pd.DataFrame:
    """Raise a ValueError, as a step body that fails."""
    raise ValueError("the step broke")


def _explode_differently() -> pd.DataFrame:
    """Raise a RuntimeError, as a second step body that fails."""
    raise RuntimeError("another step broke")


_REFUSAL = "cannot run on a compute node, because its env is missing there."
"""A refusal message, as the bridge raises it, without its step prefix."""


def _refuse_as_x() -> pd.DataFrame:
    """Raise a ValueError whose message starts with the prefix of the step 'x'."""
    raise ValueError(f"Step 'x': {_REFUSAL}")


def _refuse_as_y() -> pd.DataFrame:
    """Raise a ValueError whose message starts with the prefix of another step, 'y'."""
    raise ValueError(f"Step 'y': {_REFUSAL}")


def _interrupt() -> pd.DataFrame:
    """Raise KeyboardInterrupt, as a step body stopped by the user."""
    raise KeyboardInterrupt


class _ReportedError(Exception):
    """Stand in for a failure reported from another process, which names the remote error."""

    def __init__(self, exc_type: str, exc_message: str) -> None:
        super().__init__("a step failed in another process")
        self.exc_type = exc_type
        self.exc_message = exc_message


def _pipeline(fixture: Fixture, *extra: Task, stable: bool = False) -> Pipeline:
    """Return the fixture's steps and ``extra`` as a pipeline; ``stable`` fixes code ids."""
    tasks = [*fixture.tasks, *extra]
    if stable:
        tasks = [with_stable_code_id(task) for task in tasks]
    return pipeline_of(tasks, fixture.state)


def _report_step(fixture: Fixture) -> Task:
    """Return a step 'report.parquet' that reads the fixture's 'final.parquet'."""
    return python_step(
        _increment,
        inputs={"source": "final.parquet"},
        outputs="report.parquet",
        registry=fixture.registry,
    )


def _side_step(fixture: Fixture) -> Task:
    """Return a step 'side.parquet' that reads the root input and shares no other step."""
    return python_step(
        _increment,
        inputs={"source": "raw"},
        outputs="side.parquet",
        registry=fixture.registry,
    )


def _failing_pipeline(tmp_path: Path) -> Pipeline:
    """Return a raising step with two descendants and one independent step as a pipeline."""
    p = Pipeline(tmp_path / "out", "run1", state=tmp_path / "state")
    p.add_python_step(_explode, inputs={}, outputs="broken.parquet")
    p.add_python_step(
        _increment, inputs={"source": "broken.parquet"}, outputs="child.parquet"
    )
    p.add_python_step(
        _increment, inputs={"source": "child.parquet"}, outputs="grandchild.parquet"
    )
    p.add_python_step(_constant, inputs={}, outputs="independent.parquet")
    return p


def _product(pipeline: Pipeline, key: str) -> Path:
    """Return the path of the output ``key`` of a step added with a step method."""
    return pipeline.output_root / pipeline.run_name / key


def _double_claimed(tmp_path: Path) -> _PipelineSnapshot:
    """Return a snapshot whose two command steps claim one output file.

    A Pipeline refuses the second step when it is added, so only a snapshot made directly
    reaches the private verbs with this fault.
    """
    out = tmp_path / "out.txt"
    tasks = [
        Task(
            name=name,
            run=f"touch {out}",
            inputs={},
            outputs={"out": file_node(out)},
            resources={},
            env=None,
        )
        for name in ("first", "second")
    ]
    return _PipelineSnapshot(tasks, tmp_path / "state")


def _duplicate_names(tmp_path: Path) -> _PipelineSnapshot:
    """Return a snapshot, which a Pipeline would refuse, of two steps named 'dup'."""
    tasks = [
        Task(name="dup", run="true", inputs={}, outputs={}, resources={}, env=None)
        for _ in range(2)
    ]
    return _PipelineSnapshot(tasks, tmp_path / "state")


def _errors_from_run_and_plan(pipeline: Pipeline) -> dict[str, PipelineError]:
    """Return the PipelineError run() and plan() raise for ``pipeline``, keyed by verb."""
    with pytest.raises(PipelineError) as ran:
        run(pipeline)
    with pytest.raises(PipelineError) as planned:
        plan(pipeline)
    return {"run": ran.value, "plan": planned.value}


def _errors_from_snapshot(snapshot: _PipelineSnapshot) -> dict[str, PipelineError]:
    """Return the PipelineError _run() and _plan() raise for ``snapshot``, keyed by verb."""
    with pytest.raises(PipelineError) as ran:
        _run(snapshot)
    with pytest.raises(PipelineError) as planned:
        _plan(snapshot)
    return {"run": ran.value, "plan": planned.value}


def _outcomes(plan: list[StepPlan]) -> dict[str, TaskOutcome]:
    """Map each planned step's name to its outcome."""
    return {step.name: step.outcome for step in plan}


def _reasons(plan: list[StepPlan]) -> dict[str, list[Reason]]:
    """Map each planned step's name to its reasons."""
    return {step.name: step.reasons for step in plan}


def _nodes(reasons: list[Reason]) -> set[str]:
    """Return the node each reason names."""
    return {reason.node for reason in reasons}


def _assert_no_path(plan: list[StepPlan], tmp_path: Path) -> None:
    """Assert that no reason in ``plan`` names its node by an absolute path."""
    for step in plan:
        for reason in step.reasons:
            assert not Path(reason.node).is_absolute(), reason
            assert str(tmp_path.resolve()) not in reason.node, reason


def _first_frame(error: BaseException) -> traceback.FrameSummary:
    """Return the first frame of ``error``'s traceback."""
    assert error.__traceback__ is not None
    return traceback.extract_tb(error.__traceback__)[0]


def test_run_builds_every_step_and_returns_each_outcome_by_step_name(
    tmp_path: Path,
) -> None:
    """run() with no selection runs every step and returns {step name: TaskOutcome}."""
    fixture = build_fixture(tmp_path)

    assert run(_pipeline(fixture)) == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)

    final = pd.read_parquet(fixture.registry.path_for("final.parquet"))
    assert final["n"].tolist() == [12, 14, 16]


def test_run_only_runs_the_named_step_and_its_ancestors_and_skips_the_rest(
    tmp_path: Path,
) -> None:
    """run(only=[s]) runs s and its ancestors; every other step reports SKIP."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, _report_step(fixture), _side_step(fixture))

    assert run(pipeline, only=["final.parquet"]) == {
        "mid.parquet": TaskOutcome.SUCCESS,
        "final.parquet": TaskOutcome.SUCCESS,
        "report.parquet": TaskOutcome.SKIP,
        "side.parquet": TaskOutcome.SKIP,
    }
    assert fixture.registry.path_for("final.parquet").exists()
    assert not fixture.registry.path_for("report.parquet").exists()
    assert not fixture.registry.path_for("side.parquet").exists()


def test_run_only_selects_exactly_so_a_parquet_does_not_run_data_parquet(
    tmp_path: Path,
) -> None:
    """With steps 'a.parquet' and 'data.parquet', only=['a.parquet'] never runs data.parquet."""
    registry = FileRegistry(tmp_path / "out", "run1")
    tasks = [
        python_step(_constant, inputs={}, outputs=key, registry=registry)
        for key in ("a.parquet", "data.parquet")
    ]
    pipeline = pipeline_of(tasks, tmp_path / "state")

    assert run(pipeline, only=["a.parquet"]) == {
        "a.parquet": TaskOutcome.SUCCESS,
        "data.parquet": TaskOutcome.SKIP,
    }
    assert registry.path_for("a.parquet").exists()
    assert not registry.path_for("data.parquet").exists()


def test_run_only_treats_a_bare_string_as_one_step_name(tmp_path: Path) -> None:
    """only='final.parquet' selects that one step, not its characters."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, _report_step(fixture))

    assert run(pipeline, only="final.parquet") == {
        "mid.parquet": TaskOutcome.SUCCESS,
        "final.parquet": TaskOutcome.SUCCESS,
        "report.parquet": TaskOutcome.SKIP,
    }


def test_run_after_a_run_only_continues_with_the_remaining_steps(tmp_path: Path) -> None:
    """With stable code ids, run(only=[s]) then run() runs only the rest; the prefix is SKIP_UNCHANGED."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, stable=True)

    assert run(pipeline, only=["mid.parquet"]) == {
        "mid.parquet": TaskOutcome.SUCCESS,
        "final.parquet": TaskOutcome.SKIP,
    }
    assert run(pipeline) == {
        "mid.parquet": TaskOutcome.SKIP_UNCHANGED,
        "final.parquet": TaskOutcome.SUCCESS,
    }


def test_run_force_reruns_a_current_step(tmp_path: Path) -> None:
    """With stable code ids, run(force=[s]) re-runs s even though nothing changed."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, stable=True)
    assert run(pipeline) == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)
    assert run(pipeline) == dict.fromkeys(fixture.steps, TaskOutcome.SKIP_UNCHANGED)

    assert run(pipeline, force=["final.parquet"]) == {
        "mid.parquet": TaskOutcome.SKIP_UNCHANGED,
        "final.parquet": TaskOutcome.SUCCESS,
    }


def test_run_force_leaves_a_descendant_with_identical_input_bytes_unchanged(
    tmp_path: Path,
) -> None:
    """A forced step that rewrites identical bytes leaves its descendant SKIP_UNCHANGED."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, stable=True)
    assert run(pipeline) == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)

    assert run(pipeline, force=["mid.parquet"]) == {
        "mid.parquet": TaskOutcome.SUCCESS,
        "final.parquet": TaskOutcome.SKIP_UNCHANGED,
    }


def test_run_force_on_a_fresh_root_runs_every_step(tmp_path: Path) -> None:
    """force before any build (no pytask.lock yet) does not fail, and every step runs."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, stable=True)
    assert not (fixture.state / "pytask.lock").exists()

    outcomes = run(pipeline, force=["mid.parquet"])

    assert outcomes == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)


@pytest.mark.parametrize(
    "selection",
    [
        {"only": ["mid.parqet"]},
        {"force": ["mid.parqet"]},
        {"only": ["final.parquet"], "force": ["mid.parqet"]},
        {"force": ["final.parquet", "mid.parqet"]},
    ],
    ids=["only", "force", "force_beside_valid_only", "force_beside_valid_force"],
)
def test_an_unknown_step_raises_before_any_state_is_written(
    tmp_path: Path, selection: dict[str, list[str]]
) -> None:
    """An unknown name in only or force raises PipelineError listing valid names and a did-you-mean; pytask.lock is unchanged."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture)
    assert run(pipeline) == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)
    lock = fixture.state / "pytask.lock"
    before = lock.read_bytes()

    with pytest.raises(PipelineError) as info:
        run(pipeline, **selection)

    message = str(info.value)
    assert "mid.parqet" in message
    assert all(step in message for step in fixture.steps), message
    assert re.search(r"(?i)did you mean\W+mid\.parquet", message), message
    assert lock.read_bytes() == before


def test_a_failing_step_raises_step_failed_naming_the_step(tmp_path: Path) -> None:
    """A python_step target that raises makes run() raise StepFailed, a PipelineError whose message names the step."""
    with pytest.raises(StepFailed) as info:
        run(_failing_pipeline(tmp_path))

    error = info.value
    assert isinstance(error, PipelineError)
    assert list(error.failures) == ["broken.parquet"]
    message = str(error)
    assert "broken.parquet" in message
    assert "ValueError" in message
    assert "the step broke" in message


def test_step_failed_chains_the_original_exception_with_a_traceback_starting_in_user_code(
    tmp_path: Path,
) -> None:
    """StepFailed.__cause__ is the original exception, and its traceback's first frame is in the user's module."""
    with pytest.raises(StepFailed) as info:
        run(_failing_pipeline(tmp_path))

    cause = info.value.__cause__
    assert isinstance(cause, ValueError)
    assert str(cause) == "the step broke"
    assert cause is info.value.failures["broken.parquet"]
    first = _first_frame(cause)
    assert Path(first.filename).resolve() == Path(__file__).resolve()
    assert first.name == _explode.__name__


def test_step_failed_outcomes_show_the_failure_and_skip_its_descendants(
    tmp_path: Path,
) -> None:
    """StepFailed.outcomes has FAIL for the failed step and SKIP_PREVIOUS_FAILED for its descendants."""
    with pytest.raises(StepFailed) as info:
        run(_failing_pipeline(tmp_path))

    outcomes = info.value.outcomes
    assert set(outcomes) == {
        "broken.parquet",
        "child.parquet",
        "grandchild.parquet",
        "independent.parquet",
    }
    assert outcomes["broken.parquet"] == TaskOutcome.FAIL
    assert outcomes["child.parquet"] == TaskOutcome.SKIP_PREVIOUS_FAILED
    assert outcomes["grandchild.parquet"] == TaskOutcome.SKIP_PREVIOUS_FAILED


def test_an_independent_step_still_completes_when_another_step_fails(
    tmp_path: Path,
) -> None:
    """A step on an independent branch reports SUCCESS in StepFailed.outcomes and writes its output."""
    pipeline = _failing_pipeline(tmp_path)

    with pytest.raises(StepFailed) as info:
        run(pipeline)

    assert info.value.outcomes["independent.parquet"] == TaskOutcome.SUCCESS
    frame = pd.read_parquet(_product(pipeline, "independent.parquet"))
    assert frame["n"].tolist() == [1, 2, 3]


def test_two_failing_steps_are_both_reported_and_the_first_is_the_cause(
    tmp_path: Path,
) -> None:
    """Two independent failures both appear in StepFailed.failures; __cause__ is the first in step order."""
    registry = FileRegistry(tmp_path / "out", "run1")
    tasks = [
        python_step(_explode, inputs={}, outputs="first.parquet", registry=registry),
        python_step(
            _explode_differently, inputs={}, outputs="second.parquet", registry=registry
        ),
    ]

    with pytest.raises(StepFailed) as info:
        run(pipeline_of(tasks, tmp_path / "state"))

    error = info.value
    assert set(error.failures) == {"first.parquet", "second.parquet"}
    assert isinstance(error.failures["first.parquet"], ValueError)
    assert isinstance(error.failures["second.parquet"], RuntimeError)
    failed_in_order = [
        name for name, outcome in error.outcomes.items() if outcome == TaskOutcome.FAIL
    ]
    assert list(error.failures) == failed_in_order
    assert error.__cause__ is error.failures[failed_in_order[0]]
    assert error.outcomes == {
        "first.parquet": TaskOutcome.FAIL,
        "second.parquet": TaskOutcome.FAIL,
    }
    message = str(error)
    for text in ("first.parquet", "ValueError", "the step broke"):
        assert text in message
    for text in ("second.parquet", "RuntimeError", "another step broke"):
        assert text in message


def test_a_failure_raised_by_pytask_keeps_the_full_traceback(tmp_path: Path) -> None:
    """A failure with no user frame (an input that is a plain pytask PathNode, deleted after definition, which pytask itself reports) is still StepFailed, with its full traceback."""
    fixture = build_fixture(tmp_path)
    # dagger fails a step for a missing declared file itself; pytask still does it for a
    # node of its own.
    mid, final = fixture.tasks
    mid = replace(mid, inputs={"raw": PathNode.from_path(fixture.inputs["raw"].resolve())})
    pipeline = pipeline_of([mid, final], fixture.state)
    assert run(pipeline) == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)
    fixture.inputs["raw"].unlink()

    with pytest.raises(StepFailed) as info:
        run(pipeline)

    error = info.value
    assert list(error.failures) == ["mid.parquet"]
    assert error.outcomes == {
        "mid.parquet": TaskOutcome.FAIL,
        "final.parquet": TaskOutcome.SKIP_PREVIOUS_FAILED,
    }
    cause = error.__cause__
    assert isinstance(cause, NodeNotFoundError)
    assert cause is error.failures["mid.parquet"]
    assert cause.__traceback__ is not None
    frames = traceback.extract_tb(cause.__traceback__)
    assert "_pytask" in Path(frames[0].filename).parts
    assert "_pytask" in Path(frames[-1].filename).parts
    # pluggy frames sit only mid-traceback, so one shows the traceback was not cut.
    assert any("pluggy" in Path(frame.filename).parts for frame in frames)


def test_a_failing_command_step_surfaces_its_called_process_error(tmp_path: Path) -> None:
    """A command step that exits nonzero raises StepFailed whose cause is a CalledProcessError naming the command."""
    command = "exit 3"
    task = Task(
        name="shout",
        run=command,
        inputs={},
        outputs={"out": file_node(tmp_path / "out.txt")},
        resources={},
        env=None,
    )

    with pytest.raises(StepFailed) as info:
        run(pipeline_of([task], tmp_path / "state"))

    assert "shout" in str(info.value)
    cause = info.value.__cause__
    assert isinstance(cause, subprocess.CalledProcessError)
    assert cause.cmd == command
    assert cause.returncode == 3
    assert command in str(cause)


def test_step_failed_message_reads_exc_type_and_exc_message_when_present() -> None:
    """An error carrying exc_type and exc_message attributes is described by them in StepFailed's message."""
    failures: dict[str, BaseException] = {
        "remote.parquet": _ReportedError("ZeroDivisionError", "worker divided by zero"),
        "local.parquet": ValueError("a local failure"),
    }
    outcomes = {"remote.parquet": TaskOutcome.FAIL, "local.parquet": TaskOutcome.FAIL}

    error = StepFailed(failures, outcomes)

    assert isinstance(error, PipelineError)
    assert error.failures == failures
    assert error.outcomes == outcomes
    message = str(error)
    for text in ("remote.parquet", "ZeroDivisionError", "worker divided by zero"):
        assert text in message
    for text in ("local.parquet", "ValueError", "a local failure"):
        assert text in message
    assert _ReportedError.__name__ not in message
    assert "a step failed in another process" not in message


def test_run_raises_pipeline_error_when_pytask_cannot_plan(tmp_path: Path) -> None:
    """Two tasks producing one node make _run() raise PipelineError carrying pytask's message."""
    with pytest.raises(PipelineError) as info:
        _run(_double_claimed(tmp_path))

    assert not isinstance(info.value, StepFailed)
    assert _SAME_OUTPUT in str(info.value)


def test_run_raises_pipeline_error_when_the_backend_rejects_the_tasks(
    tmp_path: Path,
) -> None:
    """Two steps sharing a name make _run() raise PipelineError chained from the backend's ValueError."""
    with pytest.raises(PipelineError) as info:
        _run(_duplicate_names(tmp_path))

    cause = info.value.__cause__
    assert isinstance(cause, ValueError)
    assert "dup" in str(cause)


def test_run_passes_build_keyword_arguments_to_the_backend_build(tmp_path: Path) -> None:
    """A keyword argument given to run() reaches the backend build and pytask."""
    fixture = build_fixture(tmp_path)

    outcomes = run(_pipeline(fixture), dry_run=True)

    assert outcomes == dict.fromkeys(fixture.steps, TaskOutcome.WOULD_BE_EXECUTED)
    assert not any(fixture.registry.path_for(step).exists() for step in fixture.steps)


def test_plan_names_reasons_by_file_key_and_step_label(tmp_path: Path) -> None:
    """For steps added with the step methods, plan names reasons as file, code of, command of, or step labels, with no absolute path."""
    fixture = build_fixture(tmp_path)
    pipeline = Pipeline(
        tmp_path / "out", "run1", root_inputs=fixture.inputs, state=fixture.state
    )
    pipeline.add_python_step(_increment, inputs={"source": "raw"}, outputs="mid.parquet")
    pipeline.add_python_step(
        _increment, inputs={"source": "mid.parquet"}, outputs="final.parquet"
    )
    pipeline.add_command_step(
        "cp {src} {dst}",
        inputs={"src": "raw"},
        outputs={"dst": "raw_copy.parquet"},
        name="copy",
    )

    first = plan(pipeline)

    reasons = _reasons(first)
    expected = {"file 'raw'", "file 'mid.parquet'", "code of 'mid.parquet'"}
    assert expected <= _nodes(reasons["mid.parquet"])
    assert reasons["final.parquet"] == [Reason("step 'mid.parquet'", "cascade")]
    expected = {"file 'raw'", "command of 'copy'", "file 'raw_copy.parquet'"}
    assert expected <= _nodes(reasons["copy"])
    _assert_no_path(first, tmp_path)

    run(pipeline)
    pd.DataFrame({"n": [4, 5, 6]}).to_parquet(fixture.inputs["raw"])
    edited = plan(pipeline)

    assert Reason("file 'raw'", "changed") in _reasons(edited)["mid.parquet"]
    _assert_no_path(edited, tmp_path)


def _split() -> dict[str, pd.DataFrame]:
    """Return a population table and a deaths table by output name."""
    return {
        "population": pd.DataFrame({"n": [10, 20]}),
        "deaths": pd.DataFrame({"n": [1, 2]}),
    }


def _read_csv(source: Path) -> pd.DataFrame:
    """Read a CSV table."""
    return pd.read_csv(source)


def test_plan_names_each_output_of_a_python_step_with_several_outputs(
    tmp_path: Path,
) -> None:
    """Before the first run, plan names both outputs of a python step with several outputs by file key; after a run, deleting deaths.csv makes plan name "file 'deaths.csv'" for that step, and its consumer cascades."""
    pipeline = Pipeline(tmp_path / "out", "run1", state=tmp_path / "state")
    pipeline.add_python_step(
        _split,
        inputs={},
        outputs={"population": "population.parquet", "deaths": "deaths.csv"},
        name="split",
    )
    pipeline.add_python_step(_read_csv, inputs={"source": "deaths.csv"}, outputs="copy.csv")

    first = plan(pipeline)

    assert {"file 'population.parquet'", "file 'deaths.csv'"} <= _nodes(
        _reasons(first)["split"]
    )
    _assert_no_path(first, tmp_path)

    run(pipeline)
    _product(pipeline, "deaths.csv").unlink()
    after = plan(pipeline)

    reasons = _reasons(after)
    assert "file 'deaths.csv'" in _nodes(reasons["split"]), reasons["split"]
    assert Reason("step 'split'", "cascade") in reasons["copy.csv"], reasons["copy.csv"]
    _assert_no_path(after, tmp_path)


def test_plan_of_added_tasks_keeps_file_paths(tmp_path: Path) -> None:
    """For tasks added with add_task, whose keys the pipeline's registry does not know, plan does not fail and file reasons keep pytask's path names."""
    fixture = build_fixture(tmp_path)

    planned = plan(pipeline_of(fixture.tasks, fixture.state))

    raw = fixture.inputs["raw"].resolve().as_posix()
    mid = fixture.registry.path_for("mid.parquet").as_posix()
    assert {raw, mid} <= _nodes(_reasons(planned)["mid.parquet"])
    every = {reason.node for step in planned for reason in step.reasons}
    assert not any(node.startswith("artifact ") for node in every)


def test_plan_only_reports_unselected_steps_as_skip(tmp_path: Path) -> None:
    """plan(only=[s]) plans s and its ancestors; every other step is SKIP with no reasons."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, _report_step(fixture), _side_step(fixture))

    planned = plan(pipeline, only=["final.parquet"])

    assert _outcomes(planned) == {
        "mid.parquet": TaskOutcome.WOULD_BE_EXECUTED,
        "final.parquet": TaskOutcome.WOULD_BE_EXECUTED,
        "report.parquet": TaskOutcome.SKIP,
        "side.parquet": TaskOutcome.SKIP,
    }
    reasons = _reasons(planned)
    assert reasons["mid.parquet"] and reasons["final.parquet"]
    assert reasons["report.parquet"] == []
    assert reasons["side.parquet"] == []


def test_plan_raises_pipeline_error_when_pytask_cannot_plan(tmp_path: Path) -> None:
    """Two tasks producing one node make _plan() raise PipelineError carrying pytask's message."""
    with pytest.raises(PipelineError) as info:
        _plan(_double_claimed(tmp_path))

    assert _SAME_OUTPUT in str(info.value)


def test_plan_raises_pipeline_error_when_the_backend_rejects_the_tasks(
    tmp_path: Path,
) -> None:
    """Two steps sharing a name make _plan() raise PipelineError chained from the backend's ValueError."""
    with pytest.raises(PipelineError) as info:
        _plan(_duplicate_names(tmp_path))

    cause = info.value.__cause__
    assert isinstance(cause, ValueError)
    assert "dup" in str(cause)


def test_plan_raises_pipeline_error_for_an_unknown_step(tmp_path: Path) -> None:
    """An unknown name in plan's only raises PipelineError listing the valid step names."""
    fixture = build_fixture(tmp_path)

    with pytest.raises(PipelineError) as info:
        plan(_pipeline(fixture), only=["mid.parqet"])

    message = str(info.value)
    assert "mid.parqet" in message
    assert all(step in message for step in fixture.steps), message


def test_an_operator_plans_runs_up_to_a_step_continues_and_forces_a_step(
    tmp_path: Path,
) -> None:
    """End to end: plan, run(only=) up to a step, run() to continue, then force a step, each with the expected outcomes."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, _report_step(fixture), stable=True)
    steps = ("mid.parquet", "final.parquet", "report.parquet")
    planned = dict.fromkeys(steps, TaskOutcome.WOULD_BE_EXECUTED)

    assert _outcomes(plan(pipeline)) == planned

    assert run(pipeline, only="final.parquet") == {
        "mid.parquet": TaskOutcome.SUCCESS,
        "final.parquet": TaskOutcome.SUCCESS,
        "report.parquet": TaskOutcome.SKIP,
    }
    assert _outcomes(plan(pipeline)) == {
        "mid.parquet": TaskOutcome.SKIP_UNCHANGED,
        "final.parquet": TaskOutcome.SKIP_UNCHANGED,
        "report.parquet": TaskOutcome.WOULD_BE_EXECUTED,
    }

    assert run(pipeline) == {
        "mid.parquet": TaskOutcome.SKIP_UNCHANGED,
        "final.parquet": TaskOutcome.SKIP_UNCHANGED,
        "report.parquet": TaskOutcome.SUCCESS,
    }
    report = pd.read_parquet(fixture.registry.path_for("report.parquet"))
    assert report["n"].tolist() == [13, 15, 17]

    assert run(pipeline, force="mid.parquet") == {
        "mid.parquet": TaskOutcome.SUCCESS,
        "final.parquet": TaskOutcome.SKIP_UNCHANGED,
        "report.parquet": TaskOutcome.SKIP_UNCHANGED,
    }


def test_run_force_adds_forced_steps_to_the_only_selection(tmp_path: Path) -> None:
    """With stable code ids, run(only=[a], force=[b]) for a b outside a's ancestry also runs b."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, _side_step(fixture), stable=True)
    steps = (*fixture.steps, "side.parquet")
    assert run(pipeline) == dict.fromkeys(steps, TaskOutcome.SUCCESS)

    assert run(pipeline, only="mid.parquet", force="final.parquet") == {
        "mid.parquet": TaskOutcome.SKIP_UNCHANGED,
        "final.parquet": TaskOutcome.SUCCESS,
        "side.parquet": TaskOutcome.SKIP,
    }


def test_run_force_with_an_unreadable_lockfile_raises_pipeline_error(
    tmp_path: Path,
) -> None:
    """With an invalid pytask.lock, run(force=[s]) raises PipelineError chained from pytask's error."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture)
    assert run(pipeline) == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)
    (fixture.state / "pytask.lock").write_text("this is not toml [\n")

    with pytest.raises(PipelineError) as info:
        run(pipeline, force="mid.parquet")

    assert not isinstance(info.value, StepFailed)
    cause = info.value.__cause__
    assert isinstance(cause, Exception)
    assert not isinstance(cause, PipelineError)


def test_an_interrupt_raised_in_a_step_propagates_as_itself(tmp_path: Path) -> None:
    """A python_step target that raises KeyboardInterrupt makes run() raise KeyboardInterrupt, not StepFailed."""
    registry = FileRegistry(tmp_path / "out", "run1")
    task = python_step(_interrupt, inputs={}, outputs="stop.parquet", registry=registry)

    with pytest.raises(KeyboardInterrupt):
        run(pipeline_of([task], tmp_path / "state"))


def test_pipeline_error_carries_pytasks_exit_code_when_pytask_stops(tmp_path: Path) -> None:
    """With a malformed pytask.toml under the root, run and plan raise PipelineError whose exit_code is ExitCode.CONFIGURATION_FAILED."""
    fixture = build_fixture(tmp_path)
    fixture.state.mkdir()
    (fixture.state / "pytask.toml").write_text("[[[ not toml\n")

    errors = _errors_from_run_and_plan(_pipeline(fixture))

    for verb, error in errors.items():
        assert not isinstance(error, StepFailed), verb
        assert error.exit_code == ExitCode.CONFIGURATION_FAILED, verb


def test_pipeline_error_exit_code_names_a_planning_failure(tmp_path: Path) -> None:
    """When two hand-built tasks claim one output, _run and _plan raise PipelineError whose exit_code is ExitCode.DAG_FAILED."""
    errors = _errors_from_snapshot(_double_claimed(tmp_path))

    for verb, error in errors.items():
        assert not isinstance(error, StepFailed), verb
        assert error.exit_code == ExitCode.DAG_FAILED, verb


def test_pipeline_error_exit_code_is_none_before_pytask_runs(tmp_path: Path) -> None:
    """An unknown step, and a backend rejection of a snapshot with two steps sharing a name, raise PipelineError whose exit_code is None."""
    pipeline = _pipeline(build_fixture(tmp_path))
    calls: dict[str, Callable[[], object]] = {
        "run, unknown step": lambda: run(pipeline, only="mid.parqet"),
        "run, unknown forced step": lambda: run(pipeline, force="mid.parqet"),
        "plan, unknown step": lambda: plan(pipeline, only="mid.parqet"),
        "run, shared name": lambda: _run(_duplicate_names(tmp_path)),
        "plan, shared name": lambda: _plan(_duplicate_names(tmp_path)),
    }

    for case, call in calls.items():
        with pytest.raises(PipelineError) as info:
            call()
        assert info.value.exit_code is None, case


def test_step_failed_exit_code_is_failed(tmp_path: Path) -> None:
    """A failing step raises StepFailed whose exit_code is ExitCode.FAILED."""
    with pytest.raises(StepFailed) as info:
        run(_failing_pipeline(tmp_path))

    assert info.value.exit_code == ExitCode.FAILED


# A failed step's message, in step terms (MIC-7785)

_RAISES_KEY_ERROR = "{}['no_such_column']"
"""A notebook body that raises KeyError('no_such_column')."""

_SUMMARY_KEY = "tables/summary.csv"

_EXECUTED_KEY = "executed/summarize.ipynb"

_REPORT = "its output is in pytask's report for the step."
"""The end of the description of a failed shell command."""


def _notebook_pipeline(
    tmp_path: Path, body: str = _RAISES_KEY_ERROR, env: str = sys.prefix
) -> Pipeline:
    """Return a pipeline of the notebook step 'summarize', which runs ``body``."""
    source = write_source_notebook(
        tmp_path / "notebooks" / "summarize.ipynb", "summary_path = 'unset'", body
    )
    p = Pipeline(tmp_path / "out", "run1", state=tmp_path / "state")
    p.add_notebook_step(
        source,
        executed=_EXECUTED_KEY,
        env=env,
        outputs={"summary_path": _SUMMARY_KEY},
        name="summarize",
    )
    return p


def _executed(pipeline: Pipeline) -> Path:
    """Return the path of the notebook step's executed notebook."""
    return _product(pipeline, _EXECUTED_KEY)


def _key_error_line(pipeline: Pipeline) -> str:
    """Return the StepFailed line for the notebook step that raised KeyError."""
    return (
        "Step 'summarize' failed: notebook summarize.ipynb raised KeyError: "
        "'no_such_column' in cell In [3]. The executed notebook, with the error, is at "
        f"{_executed(pipeline)}."
    )


def _fallback_line(pipeline: Pipeline) -> str:
    """Return the StepFailed line for the notebook step whose command exited 1 early."""
    return (
        "Step 'summarize' failed: notebook summarize.ipynb left no error in an executed "
        f"notebook at {_executed(pipeline)}, and the command exited with status 1; "
        f"{_REPORT}"
    )


def _step_failed(pipeline: Pipeline) -> StepFailed:
    """Run ``pipeline`` and return the StepFailed it raises."""
    with pytest.raises(StepFailed) as info:
        run(pipeline)
    return info.value


def _command_step(tmp_path: Path, name: str, command: str) -> Task:
    """Return a hand-built command step ``name`` that runs ``command``."""
    return Task(
        name=name,
        run=command,
        inputs={},
        outputs={"out": file_node(tmp_path / f"{name}.txt")},
        resources={},
        env=None,
    )


def _run_own_command() -> pd.DataFrame:
    """Raise CalledProcessError, as a step body whose own command failed."""
    raise subprocess.CalledProcessError(2, ["my-tool", "--input", "data.csv"])


def _missing_column() -> pd.DataFrame:
    """Raise KeyError, as a step body that reads a column that is not there."""
    raise KeyError("no_such_column")


@pytest.mark.usefixtures("jupyter_dirs")
def test_a_failing_notebook_step_message_names_the_step_notebook_cell_error_and_executed_path(
    tmp_path: Path,
) -> None:
    """A notebook step named 'summarize' whose body cell raises KeyError('no_such_column') makes run() raise StepFailed whose message line is "Step 'summarize' failed: notebook summarize.ipynb raised KeyError: 'no_such_column' in cell In [3]. The executed notebook, with the error, is at <path>.", and the executed notebook at that path holds the error."""
    pipeline = _notebook_pipeline(tmp_path)

    error = _step_failed(pipeline)

    assert str(error) == _key_error_line(pipeline)
    assert _executed(pipeline).is_absolute()
    assert ("KeyError", "'no_such_column'") in recorded_errors(_executed(pipeline))


@pytest.mark.usefixtures("jupyter_dirs")
def test_a_failing_notebook_step_message_does_not_contain_the_generated_command(
    tmp_path: Path,
) -> None:
    """The StepFailed message for a failing notebook step contains neither 'papermill', 'ipykernel', 'mkdir' nor 'CalledProcessError'."""
    message = str(_step_failed(_notebook_pipeline(tmp_path)))

    for text in ("papermill", "ipykernel", "mkdir", "CalledProcessError"):
        assert text not in message, message


@pytest.mark.usefixtures("jupyter_dirs")
def test_a_failing_notebook_step_keeps_its_called_process_error_as_failure_and_cause(
    tmp_path: Path,
) -> None:
    """For a failing notebook step, StepFailed.failures holds the step's CalledProcessError, which is also the cause, and its cmd is the step's command."""
    pipeline = _notebook_pipeline(tmp_path)

    error = _step_failed(pipeline)

    [task] = freeze(pipeline).tasks
    failure = error.failures["summarize"]
    assert isinstance(failure, subprocess.CalledProcessError)
    assert error.__cause__ is failure
    assert failure.cmd == task.run
    assert failure.returncode != 0


def test_a_notebook_step_that_fails_before_papermill_runs_gives_the_exit_status(
    tmp_path: Path,
) -> None:
    """A notebook step whose env's python exits 1 before papermill writes anything makes StepFailed's line name the step and the notebook, say it left no error in an executed notebook at its path, and give 'the command exited with status 1', without the generated command."""
    env = broken_env(tmp_path / "broken_env")
    pipeline = _notebook_pipeline(tmp_path, env=str(env))

    error = _step_failed(pipeline)

    message = str(error)
    assert message == _fallback_line(pipeline)
    assert not _executed(pipeline).exists()
    assert "papermill" not in message
    assert isinstance(error.failures["summarize"], subprocess.CalledProcessError)


@pytest.mark.usefixtures("jupyter_dirs")
def test_an_error_left_by_an_earlier_run_is_not_reported_as_this_runs(tmp_path: Path) -> None:
    """After a run in which the notebook raised KeyError, a second run whose env fails before papermill starts reports the exit-status fallback, not the earlier KeyError."""
    first = _notebook_pipeline(tmp_path)
    assert str(_step_failed(first)) == _key_error_line(first)
    assert recorded_errors(_executed(first))

    env = broken_env(tmp_path / "broken_env")
    second = _notebook_pipeline(tmp_path, env=str(env))
    message = str(_step_failed(second))

    assert _executed(second) == _executed(first)
    assert message == _fallback_line(second)
    assert "KeyError" not in message


@pytest.mark.usefixtures("jupyter_dirs")
def test_a_notebook_step_that_does_not_write_an_output_keeps_the_generic_description(
    tmp_path: Path,
) -> None:
    """A notebook that finishes without writing a declared output makes StepFailed's line give the NodeNotFoundError type and message, with the step named once."""
    pipeline = _notebook_pipeline(tmp_path, body="pass")

    error = _step_failed(pipeline)

    failure = error.failures["summarize"]
    assert isinstance(failure, NodeNotFoundError)
    described = str(failure).removeprefix("Step 'summarize': ")
    assert described != str(failure)
    assert str(error) == f"Step 'summarize' failed: NodeNotFoundError: {described}"
    assert recorded_errors(_executed(pipeline)) == []


def test_a_failing_command_step_message_gives_the_exit_status_and_not_the_command(
    tmp_path: Path,
) -> None:
    """A hand-built command step 'shout' running 'exit 3' makes StepFailed's message exactly "Step 'shout' failed: the command exited with status 3; its output is in pytask's report for the step.", while its cause is still the CalledProcessError naming the command."""
    task = _command_step(tmp_path, "shout", "exit 3")

    error = _step_failed(pipeline_of([task], tmp_path / "state"))

    assert str(error) == f"Step 'shout' failed: the command exited with status 3; {_REPORT}"
    cause = error.__cause__
    assert isinstance(cause, subprocess.CalledProcessError)
    assert cause is error.failures["shout"]
    assert cause.cmd == "exit 3"


def test_a_command_step_stopped_by_a_signal_is_described_by_the_signal(
    tmp_path: Path,
) -> None:
    """A command step whose shell is killed with SIGKILL makes StepFailed's line say 'the command was stopped by signal SIGKILL'."""
    task = _command_step(tmp_path, "killed", "kill -9 $$")

    error = _step_failed(pipeline_of([task], tmp_path / "state"))

    assert str(error) == (
        f"Step 'killed' failed: the command was stopped by signal SIGKILL; {_REPORT}"
    )


def test_a_python_step_that_raises_called_process_error_keeps_its_type_and_message(
    tmp_path: Path,
) -> None:
    """A python_step whose own code raises CalledProcessError is described as 'CalledProcessError: <its message>', with its command, since that command is the user's own."""
    registry = FileRegistry(tmp_path / "out", "run1")
    task = python_step(_run_own_command, inputs={}, outputs="tool.parquet", registry=registry)

    error = _step_failed(pipeline_of([task], tmp_path / "state"))

    failure = error.failures["tool.parquet"]
    assert isinstance(failure, subprocess.CalledProcessError)
    assert str(error) == f"Step 'tool.parquet' failed: CalledProcessError: {failure}"
    assert "my-tool" in str(error)
    assert "the command exited with status" not in str(error)


def test_a_python_step_failure_is_still_described_by_type_and_message(tmp_path: Path) -> None:
    """A python_step that raises KeyError('no_such_column') is still described as "KeyError: 'no_such_column'"."""
    registry = FileRegistry(tmp_path / "out", "run1")
    task = python_step(_missing_column, inputs={}, outputs="read.parquet", registry=registry)

    error = _step_failed(pipeline_of([task], tmp_path / "state"))

    assert str(error) == "Step 'read.parquet' failed: KeyError: 'no_such_column'"


def test_step_failed_uses_the_given_descriptions_and_defaults_the_rest() -> None:
    """StepFailed(failures, outcomes, descriptions={'a': 'text'}) gives "Step 'a' failed: text" and describes a step missing from descriptions by its error's type and message, or by exc_type and exc_message."""
    failures: dict[str, BaseException] = {
        "a": ValueError("a broke"),
        "b": ValueError("b broke"),
        "remote": _ReportedError("ZeroDivisionError", "worker divided by zero"),
    }
    outcomes = dict.fromkeys(failures, TaskOutcome.FAIL)

    error = StepFailed(failures, outcomes, descriptions={"a": "text"})

    assert str(error).splitlines() == [
        "Step 'a' failed: text",
        "Step 'b' failed: ValueError: b broke",
        "Step 'remote' failed: ZeroDivisionError: worker divided by zero",
    ]
    assert error.failures == failures
    assert error.outcomes == outcomes
    assert error.exit_code == ExitCode.FAILED


def test_several_failed_steps_each_get_their_own_description(tmp_path: Path) -> None:
    """A run in which a command step and a python step both fail gives one line per step, each described its own way, in step order."""
    registry = FileRegistry(tmp_path / "out", "run1")
    tasks = [
        _command_step(tmp_path, "shout", "exit 3"),
        python_step(_explode, inputs={}, outputs="broken.parquet", registry=registry),
    ]
    expected = {
        "shout": f"Step 'shout' failed: the command exited with status 3; {_REPORT}",
        "broken.parquet": "Step 'broken.parquet' failed: ValueError: the step broke",
    }

    error = _step_failed(pipeline_of(tasks, tmp_path / "state"))

    assert set(error.failures) == set(expected)
    failed_in_order = [
        name for name, outcome in error.outcomes.items() if outcome == TaskOutcome.FAIL
    ]
    assert list(error.failures) == failed_in_order
    assert str(error).splitlines() == [expected[step] for step in failed_in_order]


# Two steps with one name (MIC-7785)


def _named(tmp_path: Path, *names: str) -> _PipelineSnapshot:
    """Return a snapshot of command steps with ``names``, each writing its own file.

    A Pipeline refuses a second step of one name when it is added, so these tests reach
    the verbs' own check, which stays as a safety net, through a snapshot made directly.
    """
    tasks = [
        Task(
            name=name,
            run="true",
            inputs={},
            outputs={"out": file_node(tmp_path / f"out_{index}.txt")},
            resources={},
            env=None,
        )
        for index, name in enumerate(names)
    ]
    return _PipelineSnapshot(tasks, tmp_path / "state")


def _shared(name: str, count: str = "Two") -> str:
    """Return the line for ``count`` steps that share ``name``."""
    return (
        f"{count} steps are named {name!r}; give each a different name= to tell them "
        "apart."
    )


def test_two_steps_with_one_name_make_run_raise_a_pipeline_error_naming_it(
    tmp_path: Path,
) -> None:
    """Two steps named 'dup' make _run() raise PipelineError, not StepFailed, whose message is exactly "Two steps are named 'dup'; give each a different name= to tell them apart.", with exit_code None, chained from the backend's ValueError, and nothing written under the root."""
    with pytest.raises(PipelineError) as info:
        _run(_named(tmp_path, "dup", "dup"))

    error = info.value
    assert not isinstance(error, StepFailed)
    assert str(error) == _shared("dup")
    assert error.exit_code is None
    cause = error.__cause__
    assert isinstance(cause, ValueError)
    assert "Task names must be unique" in str(cause)
    assert not (tmp_path / "state").exists()


def test_two_steps_with_one_name_make_plan_raise_the_same_pipeline_error(
    tmp_path: Path,
) -> None:
    """_plan() on a snapshot with two steps named 'dup' raises the same PipelineError message as _run()."""
    errors = _errors_from_snapshot(_named(tmp_path, "dup", "dup"))

    assert str(errors["plan"]) == str(errors["run"]) == _shared("dup")
    assert errors["plan"].exit_code is None
    assert isinstance(errors["plan"].__cause__, ValueError)


def test_three_steps_with_one_name_are_counted_with_a_digit(tmp_path: Path) -> None:
    """Three steps named 'dup' are reported as "3 steps are named 'dup'; give each a different name= ..."."""
    with pytest.raises(PipelineError) as info:
        _run(_named(tmp_path, "dup", "dup", "dup"))

    assert str(info.value) == _shared("dup", count="3")


def test_each_shared_name_gets_its_own_line_in_sorted_order(tmp_path: Path) -> None:
    """Two pairs of steps sharing the names 'b' and 'a' give two lines, the one for 'a' first, and the message has no Python list."""
    with pytest.raises(PipelineError) as info:
        _run(_named(tmp_path, "b", "b", "a", "a", "c"))

    message = str(info.value)
    assert message.splitlines() == [_shared("a"), _shared("b")]
    assert "[" not in message


def test_a_shared_name_is_reported_before_an_unknown_step(tmp_path: Path) -> None:
    """_run() with only= naming an unknown step on a snapshot with a shared name reports the shared name."""
    with pytest.raises(PipelineError) as info:
        _run(_named(tmp_path, "dup", "dup"), only="no_such_step")

    assert str(info.value) == _shared("dup")


def test_a_shared_name_is_reported_before_force_touches_the_lockfile(tmp_path: Path) -> None:
    """_run() with force= on a snapshot with a shared name raises before pytask.lock under the root is read or changed."""
    lock = tmp_path / "state" / "pytask.lock"
    lock.parent.mkdir()
    lock.write_text("this is not toml [\n")
    before = lock.read_bytes()

    with pytest.raises(PipelineError) as info:
        _run(_named(tmp_path, "dup", "dup"), force="dup")

    assert str(info.value) == _shared("dup")
    assert isinstance(info.value.__cause__, ValueError)
    assert lock.read_bytes() == before


# A step that exits (MIC-7785)


def _leave() -> pd.DataFrame:
    """End the process with code 0, as a step body that calls sys.exit does."""
    sys.exit(0)


def _leave_with_a_message() -> pd.DataFrame:
    """End the process with the code 'bye'."""
    sys.exit("bye")


def _exiting(tmp_path: Path, target: Callable[[], pd.DataFrame]) -> Pipeline:
    """Return a pipeline of one python step 'leave' that runs ``target``."""
    registry = FileRegistry(tmp_path / "out", "run1")
    task = python_step(
        target, inputs={}, outputs="leave.parquet", registry=registry, name="leave"
    )
    return pipeline_of([task], tmp_path / "state")


def test_a_step_that_calls_sys_exit_makes_run_raise_step_exited_naming_it(
    tmp_path: Path,
) -> None:
    """A step 'leave' that calls sys.exit(0) makes run() raise StepExited, which is a SystemExit whose step is 'leave' and whose code is 0, chained from the backend's TaskExited, which is chained from the step's own SystemExit."""
    with pytest.raises(StepExited) as info:
        run(_exiting(tmp_path, _leave))

    exited = info.value
    assert isinstance(exited, SystemExit)
    assert exited.step == "leave"
    assert exited.code == 0
    cause = exited.__cause__
    assert isinstance(cause, TaskExited)
    assert cause.task == "leave"
    original = cause.__cause__
    assert type(original) is SystemExit
    assert original.code == 0


def test_step_exited_keeps_a_non_integer_exit_code(tmp_path: Path) -> None:
    """A step that calls sys.exit('bye') makes run() raise StepExited whose code and args hold 'bye' and whose message names the step and the code."""
    with pytest.raises(StepExited) as info:
        run(_exiting(tmp_path, _leave_with_a_message))

    assert info.value.step == "leave"
    assert info.value.code == "bye"
    assert info.value.args == ("bye",)
    assert str(info.value) == "Step 'leave' exited with code 'bye' before the build finished."


@pytest.mark.parametrize(
    "code, status, stderr", [(3, 3, ""), ("bye", 1, "bye\n")], ids=["int", "str"]
)
def test_an_uncaught_step_exited_ends_the_process_as_the_steps_own_exit_would(
    code: int | str, status: int, stderr: str
) -> None:
    """A StepExited that no code catches ends the Python process with the status and standard error that a SystemExit with the same code gives, not its message that names the step."""
    script = (
        "from vivarium.dagger.frontend import StepExited\n"
        f"raise StepExited('leave', {code!r})\n"
    )

    process = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )

    assert (process.returncode, process.stderr) == (status, stderr)


def test_step_exited_is_caught_by_an_except_system_exit_clause(tmp_path: Path) -> None:
    """Code that calls run() inside 'except SystemExit' catches a step's exit, as it did before StepExited existed."""
    pipeline = _exiting(tmp_path, _leave)
    caught: SystemExit | None = None

    try:
        run(pipeline)
    except SystemExit as error:
        caught = error

    assert caught is not None
    assert caught.code == 0


def _write_first(first: Path) -> None:
    """Write the first step's output."""
    first.write_text("first")


def _read_and_leave(first: Path, leave: Path) -> None:
    """Read the first step's output, then end the process with code 3."""
    first.read_text()
    sys.exit(3)


def _read_leave(leave: Path, after: Path) -> None:
    """Read the exiting step's output and write the last output."""
    after.write_text(leave.read_text())


def test_a_middle_step_that_exits_stops_the_build_after_its_upstream_step(
    tmp_path: Path,
) -> None:
    """In a chain first -> leave -> after where 'leave' calls sys.exit(3), run() raises StepExited for 'leave' with code 3; 'first' wrote its output and 'after' did not."""
    out = tmp_path / "out"
    first, leave, after = out / "first.txt", out / "leave.txt", out / "after.txt"

    def _step(name: str, run: Callable[..., None], inputs: dict[str, Path]) -> Task:
        return Task(
            name=name,
            run=run,
            inputs={key: file_node(path) for key, path in inputs.items()},
            outputs={name: file_node(out / f"{name}.txt")},
            resources={},
            env=None,
            code_id=stable_code_id(f"{name}::code"),
        )

    out.mkdir()
    pipeline = pipeline_of(
        [
            _step("first", _write_first, {}),
            _step("leave", _read_and_leave, {"first": first}),
            _step("after", _read_leave, {"leave": leave}),
        ],
        tmp_path / "state",
    )

    with pytest.raises(StepExited) as info:
        run(pipeline)

    assert info.value.step == "leave"
    assert info.value.code == 3
    assert first.read_text() == "first"
    assert not after.exists()


# The frontend's exports (MIC-7785)


def test_step_exited_is_exported_from_the_frontend() -> None:
    """vivarium.dagger.frontend.StepExited is the execution module's StepExited, and 'StepExited' is in vivarium.dagger.frontend.__all__."""
    frontend = vivarium.dagger.frontend

    assert frontend.StepExited is vivarium.dagger.frontend.execution.StepExited
    assert "StepExited" in frontend.__all__


@pytest.mark.parametrize("flags", [{}, {"jobmon": True}], ids=["local", "jobmon"])
def test_run_without_the_plugin_raises_before_force_touches_the_lockfile(
    tmp_path: Path, request: pytest.FixtureRequest, flags: dict[str, Any]
) -> None:
    """run(force=...), local or with jobmon=True, without dagger's pytask plugin raises PipelineError that names the plugin's module and the reinstall command, chained from the backend's ValueError, and leaves pytask.lock byte-identical."""
    fixture = build_fixture(tmp_path)
    pipeline = _pipeline(fixture, stable=True)
    run(pipeline)
    lockfile = fixture.state / "pytask.lock"
    before = lockfile.read_bytes()
    # The first build needs the plugin, so it is taken away only now.
    request.getfixturevalue("without_bridge_plugin")

    with pytest.raises(PipelineError) as excinfo:
        run(pipeline, force=["mid.parquet"], **flags)

    assert BRIDGE_PLUGIN in str(excinfo.value)
    assert "pip install -e" in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, ValueError)
    assert excinfo.value.exit_code is None
    assert lockfile.read_bytes() == before


# Pipeline resources (MIC-7752)


def test_run_without_jobmon_ignores_pipeline_resources_and_needs_no_project(
    tmp_path: Path,
) -> None:
    """run(pipeline) on a Pipeline with resources={'memory': 4} and no project anywhere runs every step locally and returns SUCCESS for each."""
    fixture = build_fixture(tmp_path)
    pipeline = pipeline_of(fixture.tasks, fixture.state, resources={"memory": 4})

    assert run(pipeline) == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)
    assert fixture.registry.path_for("final.parquet").exists()


def test_run_refused_and_run_interrupted_are_exported_pipeline_errors() -> None:
    """RunRefused and RunInterrupted are subclasses of PipelineError, are importable from vivarium.dagger.frontend, and are in its __all__."""
    frontend = vivarium.dagger.frontend
    module = vivarium.dagger.frontend.execution

    assert frontend.RunRefused is module.RunRefused
    assert frontend.RunInterrupted is module.RunInterrupted
    assert issubclass(frontend.RunRefused, PipelineError)
    assert issubclass(frontend.RunInterrupted, PipelineError)
    assert {"RunRefused", "RunInterrupted"} <= set(frontend.__all__)


def test_run_interrupted_keeps_its_workflow_id_run_directory_outcomes_and_exit_code(
    tmp_path: Path,
) -> None:
    """RunInterrupted('msg', workflow_id=7, run_directory=path, outcomes={...}, exit_code=ExitCode.FAILED) has those attributes and str() equal to 'msg'."""
    run_directory = tmp_path / "run"
    reported = {"a": TaskOutcome.SUCCESS, "b": TaskOutcome.FAIL}

    error = vivarium.dagger.frontend.RunInterrupted(
        "msg",
        workflow_id=7,
        run_directory=run_directory,
        outcomes=reported,
        exit_code=ExitCode.FAILED,
    )

    assert error.workflow_id == 7
    assert error.run_directory == run_directory
    assert error.outcomes == reported
    assert error.exit_code == ExitCode.FAILED
    assert str(error) == "msg"


# --- Messages (MIC-7848) ---


def test_step_failed_names_a_step_whose_error_repeats_its_name_once(tmp_path: Path) -> None:
    """When a step 'x' fails with an exception whose message starts "Step 'x': ", str(StepFailed) contains "Step 'x'" exactly once and keeps the rest of the message."""
    p = Pipeline(tmp_path / "out", "run1", state=tmp_path / "state")
    p.add_python_step(_refuse_as_x, inputs={}, outputs="x.parquet", name="x")

    with pytest.raises(StepFailed) as info:
        run(p)

    message = str(info.value)
    assert message.count("Step 'x'") == 1, message
    assert _REFUSAL in message, message


def test_step_failed_keeps_a_prefix_that_names_another_step(tmp_path: Path) -> None:
    """When a step 'x' fails with an exception whose message starts "Step 'y': ", str(StepFailed) keeps "Step 'y': " in its description."""
    p = Pipeline(tmp_path / "out", "run1", state=tmp_path / "state")
    p.add_python_step(_refuse_as_y, inputs={}, outputs="x.parquet", name="x")

    with pytest.raises(StepFailed) as info:
        run(p)

    message = str(info.value)
    assert f"Step 'y': {_REFUSAL}" in message, message


class _BrokenNode:
    """In-memory node whose state cannot be read, so a plan fails the step that needs it."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.attributes: dict[Any, Any] = {}

    @property
    def signature(self) -> str:
        return f"broken:{self.name}"

    def state(self) -> str | None:
        raise RuntimeError(f"cannot read the state of {self.name}")

    def load(self, is_product: bool = False) -> Any:
        return self

    def save(self, value: Any) -> None:
        raise NotImplementedError


def test_a_plan_that_fails_names_the_step_and_its_error(tmp_path: Path) -> None:
    """plan() of a pipeline with a hand-built step that depends on a node whose state cannot be read raises PipelineError whose message names that step and gives the node's error."""
    p = Pipeline(tmp_path / "out", "run1", state=tmp_path / "state")
    p.add_task(
        Task(
            name="reader",
            run="true",
            inputs={"source": _BrokenNode("broken:reader")},
            outputs={"more": file_node(tmp_path / "out" / "run1" / "more.txt")},
            resources={},
            env=None,
        )
    )

    with pytest.raises(PipelineError) as info:
        plan(p)

    message = str(info.value)
    assert "Step 'reader'" in message, message
    assert "cannot read the state of broken:reader" in message, message


# Step order


_OUT_OF_ORDER = (
    "Step 'consumer' depends on step 'producer', which comes after it; add step "
    "'producer' before step 'consumer'."
)
"""The message for the step 'consumer' that is added before the step 'producer' it depends on."""

_FOUR_FAILING = ("alpha", "mike", "yankee", "delta")

_TEN_STEPS_SCRIPT = """
import json
import sys

from vivarium.dagger.frontend import Pipeline, StepFailed, plan, run

verb, output_root, eight, failing = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
p = Pipeline(output_root, "run1")
for name in eight.split():
    command = "exit 1" if name in failing.split() else "touch {out}"
    p.add_command_step(command, outputs={"out": f"{name}.txt"}, name=name)
for source in ("mike", "zeta"):
    p.add_command_step(
        "cp {src} {out}",
        inputs={"src": f"{source}.txt"},
        outputs={"out": f"after_{source}.txt"},
        name=f"after_{source}",
    )
if verb == "plan":
    result = [step.name for step in plan(p)]
else:
    try:
        run(p)
    except StepFailed as error:
        lines = [line for line in str(error).splitlines() if line.startswith("Step '")]
        result = {
            "outcomes": list(error.outcomes),
            "failures": list(error.failures),
            "lines": [line.split("'")[1] for line in lines],
            "cause_is_alpha": error.__cause__ is error.failures["alpha"],
        }
print()
print(json.dumps(result))
"""
"""Build the ten-step pipeline of :func:`_ten_steps` under the output root given, with the
steps named as failing running 'exit 1', and print as the last line, as JSON, the step
names of ``plan`` or what the ``StepFailed`` that ``run`` raises reports."""


def _ten_steps(tmp_path: Path) -> Pipeline:
    """Return the independent command steps of ``EIGHT``, then after_mike and after_zeta, which read mike's and zeta's outputs."""
    p = Pipeline(tmp_path / "out", "run1")
    for name in EIGHT:
        p.add_command_step("touch {out}", outputs={"out": f"{name}.txt"}, name=name)
    for source in ("mike", "zeta"):
        p.add_command_step(
            "cp {src} {out}",
            inputs={"src": f"{source}.txt"},
            outputs={"out": f"after_{source}.txt"},
            name=f"after_{source}",
        )
    return p


def _ten_steps_with_hash_seed(tmp_path: Path, seed: int, verb: str) -> object:
    """Return what ``_TEN_STEPS_SCRIPT`` prints for ``verb`` in a process with hash seed ``seed``."""
    failing = _FOUR_FAILING if verb == "run" else ()
    output_root = str(tmp_path / f"seed{seed}")
    arguments = [verb, output_root, " ".join(EIGHT), " ".join(failing)]
    result = subprocess.run(
        [sys.executable, "-c", _TEN_STEPS_SCRIPT, *arguments],
        env={**os.environ, "PYTHONHASHSEED": str(seed)},
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout.splitlines()[-1])


def _consumer_then_producer(tmp_path: Path) -> Pipeline:
    """Return a pipeline to which add_task added 'consumer', which reads a.txt, and then 'producer', which writes it."""
    a = tmp_path / "a.txt"
    consumer = Task(
        name="consumer",
        run=f"cp {a} {tmp_path / 'b.txt'}",
        inputs={"source": file_node(a)},
        outputs={"out": file_node(tmp_path / "b.txt")},
        resources={},
        env=None,
    )
    producer = Task(
        name="producer",
        run=f"touch {a}",
        inputs={},
        outputs={"out": file_node(a)},
        resources={},
        env=None,
    )
    return pipeline_of([consumer, producer], tmp_path / "state")


def test_run_refuses_a_step_added_before_the_step_it_depends_on(tmp_path: Path) -> None:
    """For a Pipeline to which add_task added the command task 'consumer' (reads tmp_path/a.txt) and then 'producer' (writes tmp_path/a.txt), run(p) raises PipelineError whose message is exactly "Step 'consumer' depends on step 'producer', which comes after it; add step 'producer' before step 'consumer'." Its exit_code is None, its __cause__ is a ValueError, no step ran (a.txt does not exist) and p.state was not created."""
    p = _consumer_then_producer(tmp_path)

    with pytest.raises(PipelineError) as info:
        run(p)

    error = info.value
    assert str(error) == _OUT_OF_ORDER
    assert error.exit_code is None
    assert isinstance(error.__cause__, ValueError), repr(error.__cause__)
    assert not (tmp_path / "a.txt").exists()
    assert not p.state.exists()


def test_plan_refuses_a_step_added_before_the_step_it_depends_on(tmp_path: Path) -> None:
    """For a Pipeline to which add_task added the command task 'consumer' (reads tmp_path/a.txt) and then 'producer' (writes tmp_path/a.txt), plan(p) raises PipelineError whose message is exactly "Step 'consumer' depends on step 'producer', which comes after it; add step 'producer' before step 'consumer'." Its exit_code is None, its __cause__ is a ValueError, and p.state was not created."""
    p = _consumer_then_producer(tmp_path)

    with pytest.raises(PipelineError) as info:
        plan(p)

    error = info.value
    assert str(error) == _OUT_OF_ORDER
    assert error.exit_code is None
    assert isinstance(error.__cause__, ValueError), repr(error.__cause__)
    assert not p.state.exists()


def test_a_notebook_step_whose_notebook_a_later_step_writes_is_refused(
    tmp_path: Path,
) -> None:
    """For a Pipeline whose notebook step 'report', declared with env=sys.prefix, an env that resolves, reads the source notebook at <output root>/<run name>/nb.ipynb, written before the step is added, and whose later command step 'make_nb' has the output key 'nb.ipynb', adding both steps raises nothing, and run(p) and plan(p) each raise PipelineError whose message names 'report' and then 'make_nb'; the notebook file is unchanged and no executed notebook is written."""
    p = Pipeline(tmp_path / "out", "run1", state=tmp_path / "state")
    source = write_source_notebook(_product(p, "nb.ipynb"))
    before = source.read_bytes()
    p.add_notebook_step(source, executed="executed.ipynb", env=sys.prefix, name="report")
    p.add_command_step("touch {out}", outputs={"out": "nb.ipynb"}, name="make_nb")

    for verb in (plan, run):
        with pytest.raises(PipelineError, match="'report'.*'make_nb'"):
            verb(p)

    assert source.read_bytes() == before
    assert not _product(p, "executed.ipynb").exists()


def test_a_step_that_reads_a_root_input_can_be_added_first(tmp_path: Path) -> None:
    """For Pipeline(..., root_inputs={'raw.csv': <an existing file>}) with the step 'reader', which reads 'raw.csv', added first and the independent step 'other' added second, plan(p) raises nothing and returns the two steps in that order."""
    raw = tmp_path / "raw.csv"
    raw.write_text("n\n1\n")
    p = Pipeline(tmp_path / "out", "run1", root_inputs={"raw.csv": raw})
    p.add_command_step(
        "cp {src} {out}",
        inputs={"src": "raw.csv"},
        outputs={"out": "copy.csv"},
        name="reader",
    )
    p.add_command_step("touch {out}", outputs={"out": "other.txt"}, name="other")

    assert [step.name for step in plan(p)] == ["reader", "other"]


def test_plan_lists_steps_in_step_order_under_any_hash_seed(tmp_path: Path) -> None:
    """A script, run with sys.executable once each under PYTHONHASHSEED=0, 1 and 2, builds a Pipeline with the independent command steps zeta, alpha, mike, bravo, yankee, charlie, xray, delta, then after_mike (reads mike's output) and after_zeta (reads zeta's output), and prints [step.name for step in plan(p)]; every run prints those ten names in that order."""
    for seed in (0, 1, 2):
        assert _ten_steps_with_hash_seed(tmp_path, seed, "plan") == list(TEN), seed


def test_run_reports_outcomes_failures_and_the_cause_in_step_order_under_any_hash_seed(
    tmp_path: Path,
) -> None:
    """A script, run with sys.executable once each under PYTHONHASHSEED=0, 1 and 2, builds a Pipeline with the independent command steps zeta, alpha, mike, bravo, yankee, charlie, xray, delta, then after_mike (reads mike's output) and after_zeta (reads zeta's output), in which alpha, mike, yankee and delta run 'exit 1', calls run(p) in its own process and catches StepFailed; in every run list(error.outcomes) is the ten names in that order, list(error.failures) is alpha, mike, yankee, delta, the lines of str(error) name those four steps in that order, and error.__cause__ is error.failures['alpha']."""
    expected = {
        "outcomes": list(TEN),
        "failures": list(_FOUR_FAILING),
        "lines": list(_FOUR_FAILING),
        "cause_is_alpha": True,
    }

    for seed in (0, 1, 2):
        assert _ten_steps_with_hash_seed(tmp_path, seed, "run") == expected, seed


def test_run_returns_outcomes_in_step_order(tmp_path: Path) -> None:
    """run(p) of a Pipeline with the independent command steps zeta, alpha, mike, bravo, yankee, charlie, xray, delta, then after_mike (reads mike's output) and after_zeta (reads zeta's output), none of which fails, returns a dict whose keys are those ten names in that order."""
    result = run(_ten_steps(tmp_path))

    assert list(result) == list(TEN)


def test_plan_with_only_keeps_step_order_with_the_skipped_steps_in_place(
    tmp_path: Path,
) -> None:
    """plan(p, only='after_zeta') of a Pipeline with the independent command steps zeta, alpha, mike, bravo, yankee, charlie, xray, delta, then after_mike (reads mike's output) and after_zeta (reads zeta's output), returns the ten names in that order; zeta and after_zeta are WOULD_BE_EXECUTED and every other step is SKIP, in its place."""
    planned = plan(_ten_steps(tmp_path), only="after_zeta")

    would_run, skip = TaskOutcome.WOULD_BE_EXECUTED, TaskOutcome.SKIP
    assert [(step.name, step.outcome) for step in planned] == [
        (name, would_run if name in ("zeta", "after_zeta") else skip) for name in TEN
    ]


# --- Unknown jobmon keywords (MIC-7878) ---


def test_run_refuses_a_mistyped_jobmon_keyword_before_anything_is_written(
    tmp_path: Path,
) -> None:
    """run(pipeline, jobmon_max_atempts=1) raises TypeError whose message names the keyword and lists the bridge's keys, runs no step and writes nothing under the pipeline's root or output directory."""
    p = Pipeline(tmp_path / "out", "run1")
    p.add_python_step(_constant, inputs={}, outputs="constant.parquet")
    before = sorted(tmp_path.rglob("*"))

    with pytest.raises(TypeError) as info:
        run(p, jobmon_max_atempts=1)

    message = str(info.value)
    assert "jobmon_max_atempts" in message, message
    for key in BRIDGE_KEYS:
        assert key in message, message
    assert not _product(p, "constant.parquet").exists()  # no step ran
    assert not p.state.exists()
    assert sorted(tmp_path.rglob("*")) == before


def test_run_accepts_every_bridge_key_and_other_pytask_keywords(tmp_path: Path) -> None:
    """run() with every bridge key that the bridge documents (with jobmon=False, so the run stays local) and an ordinary pytask keyword raises no TypeError and runs the pipeline."""
    fixture = build_fixture(tmp_path)
    bridge: dict[str, Any] = {
        "jobmon": False,
        "jobmon_cluster": "multiprocess",
        "jobmon_resources": {"memory": 1},
        "jobmon_max_attempts": 1,
        "jobmon_resource_scales": {"memory": 0.5},
        "jobmon_timeout": 60,
        "jobmon_settle_margin": 30,
    }
    assert set(bridge) == set(BRIDGE_KEYS)

    outcomes = run(_pipeline(fixture), show_locals=True, **bridge)

    assert outcomes == dict.fromkeys(fixture.steps, TaskOutcome.SUCCESS)
    final = pd.read_parquet(fixture.registry.path_for("final.parquet"))
    assert final["n"].tolist() == [12, 14, 16]
