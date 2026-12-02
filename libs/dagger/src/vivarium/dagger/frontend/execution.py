"""Run or preview a whole pipeline by step name, and report how a run ended.

The verbs here take the :class:`~vivarium.dagger.frontend.builder.Pipeline` that a
pipeline definition builds. Each first freezes it into a private snapshot of the steps
added so far, so that one call reads a fixed set of steps. :func:`run` builds the
pipeline, or only the named steps and their ancestors, and can force named steps to run
even when they are up to date. In this alpha no step that a step method adds is up to date,
because each gets a new code identity on every build, so every such step runs, or, with
``only``, every step it selects with its ancestors and the forced steps.
:func:`preview` returns the plan without running anything,
with each reason naming, where it can, a file key or a step instead of a file path or a
pytask node name. :func:`run` describes a failed command or notebook step without its
generated command and names a step that calls ``sys.exit``.

Step order is the order in which the steps were added to the pipeline. The outcomes that
:func:`run` returns, the plan that :func:`preview` returns, the failures, outcomes and
message entries of a :class:`StepFailed` that :func:`run` raises, and the outcomes of a
:class:`RunInterrupted` that it raises are in step order, whatever order the steps ran
or failed in. A step must be added after the steps it depends on. Both verbs check this
before any step runs and refuse a pipeline in which a step depends on a step added after
it, so step order is also an order in which the steps can run.

With ``jobmon=True``, :func:`run` runs the steps through the Jobmon bridge (see
:mod:`~vivarium.dagger.bridge.plugin`). It then gives every step its compute resources
in the layers that :mod:`~vivarium.dagger.constants` lists, refuses a pipeline in which
some step would have no project before anything is written, and reports a run that
another run's lock refused as :class:`RunRefused` and a run that was interrupted while
Jobmon ran it as :class:`RunInterrupted`.

This runs a pipeline definition through Jobmon, as ``dagger run -c pipeline.py -P
proj_example`` does::

    from vivarium.dagger.frontend import load_pipeline, run

    pipeline = load_pipeline("pipeline.py")
    run(pipeline, jobmon=True, jobmon_resources={"project": "proj_example"})

Like the command, it needs the ``cluster`` extra (``pip install
"vivarium-dagger[cluster]"``) and a compute node with ``/opt/slurm/bin`` on ``PATH``
(see :ref:`running_through_jobmon`).
"""

import difflib
import re
import subprocess
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from types import TracebackType
from typing import Any

from _pytask.lockfile import LockfileError, LockfileState
from pytask import ExitCode, PathNode, Session, TaskOutcome

from vivarium.dagger.backend._pickling import reduce_exception
from vivarium.dagger.backend.build import (
    COMMAND_KEY,
    TaskExited,
    build,
    check_bridge_registered,
    describe_exit,
    failure_message,
    outcomes,
    reports_in_task_order,
)
from vivarium.dagger.backend.lock import RUN_LOCK_NAME, RUN_REFUSED_KEY, RunLocked, run_lock
from vivarium.dagger.backend.nodes import RunDirectoryNode
from vivarium.dagger.backend.preview import PlanFailed, StepPreview
from vivarium.dagger.backend.preview import preview as backend_preview
from vivarium.dagger.backend.task import Task, check_unique_task_names
from vivarium.dagger.bridge.plugin import BRIDGE_KEYS, LOCAL_ONLY_MODES
from vivarium.dagger.bridge.state import RUN_STATE_KEY, RunState
from vivarium.dagger.constants import DEFAULT_RESOURCES
from vivarium.dagger.frontend.builder import Pipeline, _PipelineSnapshot, freeze
from vivarium.dagger.frontend.notebook_step import describe_notebook_failure
from vivarium.dagger.frontend.simulation_step import describe_simulation_failure

# TODO(MIC-7541): once iterate() fans a step out over coordinates, map each task name
# back to its step and coordinates; until then every task name is a step name.

_INTERNAL_PACKAGES = ("_pytask", "pluggy")
"""Top-level packages whose leading frames a failed step's traceback drops."""


class PipelineError(Exception):
    """A verb named an unknown step or the pipeline cannot be built.

    A failed step raises the subclass :class:`StepFailed`.

    Parameters
    ----------
    message
        What went wrong.
    exit_code
        pytask's exit code when pytask ran and did not finish the build.
    """

    exit_code: ExitCode | None
    """pytask's exit code when pytask ran and did not finish the build, which is
    ``FAILED`` for :class:`StepFailed`. It is ``None`` when the verb rejected the pipeline
    before pytask ran, as for an unknown step, tasks the backend rejects, or a
    ``pytask.lock`` that ``force`` cannot read."""

    def __init__(self, message: str, *, exit_code: ExitCode | None = None) -> None:
        super().__init__(message)
        self.exit_code = exit_code


class StepFailed(PipelineError):
    """One or more steps failed during :func:`run`.

    The message has one entry per failed step, ``Step '<name>' failed: <description>``,
    each starting on a new line, in the order of ``failures``. A step's description is
    the one ``descriptions`` gives for it; otherwise it is its error's type and message,
    which takes more than one line when the message does. An error that carries
    ``exc_type`` and ``exc_message`` attributes, as a failure reported from another
    process does, is then described by those attributes instead of its own type and
    message. A message that starts with ``Step '<name>':`` for the same step is described
    without that prefix, so the entry names the step once.

    When :func:`run` raises this error, ``failures``, ``outcomes`` and the entries of the
    message are in step order (see :mod:`~vivarium.dagger.frontend.execution`), and the
    error's cause is the exception of the first failed step in step order. That step is
    not necessarily the first step that failed.

    Parameters
    ----------
    failures
        Each failed step's exception, keyed by step name, in step order when :func:`run`
        raises it.
    outcomes
        Every step's outcome from the run, keyed by step name, in step order when
        :func:`run` raises it.
    descriptions
        Text that replaces the error's type and message in the line of each step it
        names, keyed by step name. :func:`run` gives one for every failed step.
    """

    failures: dict[str, BaseException]
    """Each failed step's exception, keyed by step name, in step order."""
    outcomes: dict[str, TaskOutcome]
    """Every step's outcome from the run, keyed by step name, in step order."""

    def __init__(
        self,
        failures: dict[str, BaseException],
        outcomes: dict[str, TaskOutcome],
        *,
        descriptions: Mapping[str, str] | None = None,
    ) -> None:
        self.failures = failures
        self.outcomes = outcomes
        given: Mapping[str, str] = {} if descriptions is None else descriptions
        lines = (
            f"Step {step!r} failed: "
            f"{given[step] if step in given else _describe(step, error)}"
            for step, error in failures.items()
        )
        super().__init__("\n".join(lines), exit_code=ExitCode.FAILED)

    def __reduce__(self) -> tuple[Any, ...]:
        """Rebuild the error with its message and attributes when it is copied or pickled."""
        return reduce_exception(self)


class RunRefused(PipelineError):
    """Another run holds the run lock on the pipeline's root, so :func:`run` ran nothing.

    Only a run through Jobmon takes the lock. The message is that of the
    :class:`~vivarium.dagger.backend.lock.RunLocked` that refused the run, which names
    the lock file and the holder's user, pid, host and start time and says what to do;
    the error is chained from it. Its ``exit_code`` is ``ExitCode.FAILED``.
    """


class RunInterrupted(PipelineError):
    """A run through Jobmon was interrupted while Jobmon ran it.

    The bridge turns SIGTERM, SIGHUP, the alarm at half the settle margin before a Slurm
    allocation ends, or a ``KeyboardInterrupt`` from Jobmon, into an orderly stop: it
    records the steps whose results were already written and reports every other
    submitted step as failed or skipped. In this alpha, running the pipeline again
    runs every step that a step method added again, including the recorded ones. The
    bridge does not cancel the Jobmon workflow, so its jobs that had started on compute
    nodes can still be running.

    The message names the Jobmon workflow id, or says that the run was interrupted
    before its workflow was bound, and names the run directory. Its ``exit_code`` is
    pytask's exit code for the build.

    Parameters
    ----------
    message
        What happened.
    workflow_id
        Kept as :attr:`workflow_id`.
    run_directory
        Kept as :attr:`run_directory`.
    outcomes
        Kept as :attr:`outcomes`.
    exit_code
        pytask's exit code for the build.
    """

    workflow_id: int | None
    """The Jobmon workflow id of the interrupted run, or ``None`` if the run was
    interrupted before its workflow was bound."""
    run_directory: Path
    """The bridge's directory for the run, which holds its recipes, results and state
    file (see :mod:`~vivarium.dagger.bridge.state`)."""
    outcomes: dict[str, TaskOutcome]
    """Every step's outcome from the run, keyed by step name, in step order."""

    def __init__(
        self,
        message: str,
        *,
        workflow_id: int | None,
        run_directory: Path,
        outcomes: dict[str, TaskOutcome],
        exit_code: ExitCode | None = None,
    ) -> None:
        super().__init__(message, exit_code=exit_code)
        self.workflow_id = workflow_id
        self.run_directory = run_directory
        self.outcomes = outcomes

    def __reduce__(self) -> tuple[Any, ...]:
        """Rebuild the error with its message and attributes when it is copied or pickled."""
        return reduce_exception(self)


class StepExited(SystemExit):
    """A step raised :class:`SystemExit`, as ``sys.exit`` does, and stopped the build.

    It is a ``SystemExit`` with the step's exit code, so unless it is caught it ends the
    process with that code, as the step's own ``SystemExit`` would have. Its message
    names the step and the code, as in
    ``Step 'x' exited with code 3 before the build finished.``; its ``args`` hold only
    the code.

    Parameters
    ----------
    step
        The name of the step that exited.
    code
        The step's exit code, as its ``SystemExit`` held it.
    """

    step: str
    """The name of the step that exited."""

    def __init__(self, step: str, code: str | int | None) -> None:
        super().__init__(code)
        self.step = step

    def __reduce__(self) -> tuple[Any, ...]:
        """Rebuild the error with its step and exit code when it is copied or pickled."""
        return reduce_exception(self)

    def __str__(self) -> str:
        """Return a sentence that names the step and its exit code."""
        return f"Step {self.step!r} exited with code {self.code!r} before the build finished."


def run(
    pipeline: Pipeline,
    *,
    only: str | Iterable[str] | None = None,
    force: str | Iterable[str] | None = None,
    **build_kwargs: Any,
) -> dict[str, TaskOutcome]:
    """Build ``pipeline`` and return each step's outcome, keyed by step name.

    The run reads the steps that ``pipeline`` has when it is called: it first freezes
    ``pipeline`` into a snapshot of the steps added so far, and every check and the build
    use that snapshot. A step added to ``pipeline`` afterwards is in the next run, not
    this one.

    Parameters
    ----------
    pipeline
        The pipeline to build.
    only
        Names of the steps to run. pytask runs each named step and its ancestors and
        reports every other step as ``SKIP``. A string is one step name. ``None`` runs
        every step.
    force
        Names of steps to run even if they are up to date. Their entries are removed from
        ``pytask.lock`` under ``pipeline.state`` before the build starts, and stay removed
        if the build is a dry run or is rejected, so those steps run on the next build.
        When ``only`` is given, the forced steps are added to it. In a local build, a
        forced step's descendants run again only if one of their inputs changed, so a
        forced step that writes identical bytes leaves them ``SKIP_UNCHANGED``. A string
        is one step name. In this alpha every step that a step method adds is out of date on
        every build, so without ``only`` forcing such a step adds nothing to what runs;
        with ``only``, the forced steps are added to the selection as above.
    build_kwargs
        Extra keyword arguments passed to
        :func:`~vivarium.dagger.backend.build.build`, and from there to
        ``pytask.build``. ``jobmon=True`` runs the steps through the Jobmon bridge,
        unless one of the bridge's
        :data:`~vivarium.dagger.bridge.plugin.LOCAL_ONLY_MODES`, such as ``dry_run``, is
        also set. Such a run passes ``jobmon_resources`` to the build as
        :data:`~vivarium.dagger.constants.DEFAULT_RESOURCES`, overridden key by key by
        ``pipeline.resources`` and then by the ``jobmon_resources`` given here, if any.
        The bridge then lets each step's own
        :attr:`~vivarium.dagger.backend.task.Task.resources` override that key by key.
        The other bridge keys, such as ``jobmon_max_attempts``, pass through unchanged.
        A keyword that starts with ``jobmon`` must be one of the bridge's keys
        (:data:`~vivarium.dagger.bridge.plugin.BRIDGE_KEYS`); other keywords go to pytask
        unchecked.

    Returns
    -------
        Each step's outcome, keyed by step name, in step order.

    Raises
    ------
    RunRefused
        If the run goes through Jobmon and another process holds the run lock on
        ``pipeline.state``. Nothing is planned or run. With ``force``, the forced steps'
        entries in ``pytask.lock`` are removed only while this call holds the lock, so a
        run refused before that leaves ``pytask.lock`` as it was. The build takes the
        lock again; if another run takes it in between, the build is refused and the
        forced entries stay removed, as for a rejected build.
    RunInterrupted
        If the run goes through Jobmon and is interrupted while Jobmon runs it (the
        bridge leaves a run state whose status is ``"interrupted"``). It is raised
        instead of :class:`StepFailed`, although the steps that had not finished are
        reported as failed.
    PipelineError
        If ``jobmon=True`` is given but the bridge's pytask plugin is not registered,
        ``only`` or ``force`` names a step that is not in the pipeline, the run goes
        through Jobmon and some step would have no project, ``force`` is given and
        ``pytask.lock`` is not a lockfile pytask accepts, the backend rejects the tasks
        (for example, a declared env does not resolve, or a step depends on a step added
        after it), or pytask stops before any step fails. A missing bridge plugin, an
        unknown step and a step without a project are reported in that order, before
        anything is built or written. A step that depends on a step added after it is
        reported before pytask starts, so no step runs, and the message names that step
        and then the step it depends on. The order check ignores steps that depend on
        each other in a cycle; if no other step is out of order, pytask stops for the
        cycle. With ``force``, the forced steps' entries are removed from ``pytask.lock``
        before the pipeline is built, so they are already removed when the pipeline is
        refused for an env or for step order. A step has no project when neither
        ``jobmon_resources`` as described under ``build_kwargs`` nor the step's own
        resources give a non-empty ``"project"``. Every step of the pipeline is checked
        for a project, not only the steps that would run, and the message names
        each step without a project and the three ways to set one: the ``dagger``
        command's ``-P/--project`` (``jobmon_resources={"project": ...}`` when calling
        this function), the definition's ``Pipeline(resources={"project": ...})``, and
        the step's own ``resources=``. An unknown step is reported with the valid step
        names and the closest match. A rejection by the
        backend is chained from its ``ValueError``, and an invalid lockfile from
        pytask's lockfile error. When pytask stops, the message is
        :func:`~vivarium.dagger.backend.build.failure_message`'s; for a cause pytask
        does not record, such as an error in a pytask plugin, that is only the exit
        code's name, and pytask's printed output shows the cause. The error's
        ``exit_code`` is then pytask's exit code; otherwise it is ``None``.
    StepFailed
        If one or more steps fail. Each failure's traceback starts at its first frame
        outside pytask and pluggy that is not marked with ``__tracebackhide__``, which
        for a step body is the first frame of the step's own code; when no frame
        qualifies, the full traceback is kept. ``failures`` holds each step's own
        exception, in step order, and the first of them is the cause. That step is not
        necessarily the first step that failed, and in a run through Jobmon it can be a
        step that has no result because the Jobmon run stopped. Each step's entry in the
        message describes its failure in step terms. A notebook step is described by
        :func:`~vivarium.dagger.frontend.notebook_step.describe_notebook_failure` when
        that returns a description, and a simulation step by
        :func:`~vivarium.dagger.frontend.simulation_step.describe_simulation_failure`
        when that returns one, which gives the check's message or says that the
        step's command failed before writing one, with where psimulate's logs are and
        whether the previous complete run was kept. Any other step whose ``run`` is a
        shell command and that failed with :class:`subprocess.CalledProcessError`, in this
        process or on a compute node, is described as ``<exit>; its output is in pytask's
        report for the step.``, where ``<exit>`` is
        :func:`~vivarium.dagger.backend.build.describe_exit` of the return code, so the
        generated command stays out of the message; it is still in the cause and in
        pytask's report. Every other failure, including a ``CalledProcessError`` that a
        python step's own code raised, is described by its type and message, as
        :class:`StepFailed` describes it by default.
    StepExited
        If a step raises ``SystemExit``, for example by calling ``sys.exit``. It names
        the step, keeps the step's exit code, and is chained from the backend's
        :class:`~vivarium.dagger.backend.build.TaskExited`, which is chained from the
        step's own ``SystemExit``. A ``KeyboardInterrupt`` raised in a step is
        re-raised as itself. Either is raised instead of :class:`StepFailed`.
    TypeError
        If ``pipeline`` is not a :class:`~vivarium.dagger.frontend.builder.Pipeline`,
        before anything is checked or written; or if a keyword in ``build_kwargs``
        starts with ``jobmon`` and is not one of the bridge's keys, before anything is
        reset, planned or written. The message names the keyword and lists the bridge's
        keys.
    """
    return _run(freeze(pipeline), only=only, force=force, **build_kwargs)


def _run(
    pipeline: _PipelineSnapshot,
    *,
    only: str | Iterable[str] | None = None,
    force: str | Iterable[str] | None = None,
    **build_kwargs: Any,
) -> dict[str, TaskOutcome]:
    """Build the snapshot ``pipeline``, as :func:`run` describes."""
    _check_bridge_keywords(build_kwargs)
    _check_unique_steps(pipeline)
    try:
        check_bridge_registered(build_kwargs)
    except ValueError as error:
        raise PipelineError(str(error)) from error
    selected = None if only is None else _resolve(pipeline, only)
    forced: set[str] = set() if force is None else _resolve(pipeline, force)
    if selected is not None:
        selected |= forced
    bridged = _through_bridge(build_kwargs)
    if bridged:
        build_kwargs = {
            **build_kwargs,
            "jobmon_resources": _bridge_resources(
                pipeline, build_kwargs.get("jobmon_resources")
            ),
        }
        _check_projects(pipeline, build_kwargs["jobmon_resources"])
        _reset_under_lock(pipeline.root, forced)
    else:
        _reset(pipeline.root, forced)
    try:
        session = build(pipeline.tasks, pipeline.root, selected=selected, **build_kwargs)
    except ValueError as error:
        raise PipelineError(str(error)) from error
    except TaskExited as error:
        raise StepExited(error.task, error.code) from error
    result = outcomes(session)
    if bridged:
        _raise_for_bridge_stop(session, result)
    failures = _failures(session)
    for failure in failures.values():
        if isinstance(failure, KeyboardInterrupt):
            raise failure
    if failures:
        tasks = {task.name: task for task in pipeline.tasks}
        descriptions = {
            step: _step_description(tasks[step], error) for step, error in failures.items()
        }
        raise StepFailed(failures, result, descriptions=descriptions) from next(
            iter(failures.values())
        )
    if session.exit_code != ExitCode.OK:
        raise PipelineError(failure_message(session), exit_code=session.exit_code)
    return result


def preview(
    pipeline: Pipeline, *, only: str | Iterable[str] | None = None
) -> list[StepPreview]:
    """Return the plan for ``pipeline``, with each reason's node named in pipeline terms.

    Like the backend :func:`~vivarium.dagger.backend.preview.preview`, this runs nothing
    and writes nothing under the pipeline's state root once the pipeline has run, not
    even pytask's file-hash cache, so it is safe while a run of the same pipeline holds
    its lock. On a pipeline that never ran, it creates the state root, its
    ``pytask.toml``, pytask's ``.pytask`` folder and the run's output folder, which
    stays empty, and no other file. Like
    :func:`run`, it first freezes ``pipeline`` and plans
    that snapshot, so a step added to ``pipeline`` afterwards is not in this plan. Each
    reason's ``node`` is relabeled. A file the pipeline's registry knows reads
    ``file '<key>'`` (``run directory '<key>'`` for a simulation's run directory), a
    step's code identity reads ``code of '<step>'``, a step's command reads
    ``command of '<step>'``, and a step name reads ``step '<step>'``. Any other node
    keeps pytask's name, which for a file is its path. The registry knows only the
    pipeline's root inputs and the outputs of steps added with the step methods, so
    each output of a step added with
    :meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task`, and each of its inputs
    whose key the pipeline does not know, is named by path.

    Parameters
    ----------
    pipeline
        The pipeline to plan.
    only
        Names of the steps to plan, as for :func:`run`. Every other step reports
        ``SKIP`` with no reasons.

    Returns
    -------
        One :class:`~vivarium.dagger.backend.preview.StepPreview` per step, in step
        order.

    Raises
    ------
    PipelineError
        If ``only`` names a step that is not in the pipeline, the backend rejects the
        tasks, as it does when a step depends on a step added after it, or pytask cannot
        collect or plan them, as for :func:`run`. When the backend raises
        :class:`~vivarium.dagger.backend.preview.PlanFailed`, the error's ``exit_code``
        is that error's; otherwise it is ``None``.
    TypeError
        If ``pipeline`` is not a :class:`~vivarium.dagger.frontend.builder.Pipeline`,
        as for :func:`run`.
    """
    return _preview(freeze(pipeline), only=only)


def _preview(
    pipeline: _PipelineSnapshot, *, only: str | Iterable[str] | None = None
) -> list[StepPreview]:
    """Return the plan for the snapshot ``pipeline``, as :func:`preview` describes."""
    _check_unique_steps(pipeline)
    selected = None if only is None else _resolve(pipeline, only)
    try:
        plan = backend_preview(pipeline.tasks, pipeline.root, selected=selected)
    except (ValueError, RuntimeError) as error:
        exit_code = error.exit_code if isinstance(error, PlanFailed) else None
        raise PipelineError(str(error), exit_code=exit_code) from error
    labels = _labels(pipeline)
    for step in plan:
        step.reasons = [
            replace(reason, node=labels.get(reason.node, reason.node))
            for reason in step.reasons
        ]
    return plan


def _check_unique_steps(pipeline: _PipelineSnapshot) -> None:
    """Raise PipelineError, chained from the backend's ValueError, if steps share a name."""
    # A Pipeline refuses a second step of one name when it is added, so this only guards
    # against a snapshot built some other way.
    try:
        check_unique_task_names(pipeline.tasks)
    except ValueError as error:
        counts = Counter(task.name for task in pipeline.tasks)
        lines = [
            f"{'Two' if count == 2 else count} steps are named {name!r}; give each a "
            "different name= to tell them apart."
            for name, count in sorted(counts.items())
            if count > 1
        ]
        raise PipelineError("\n".join(lines)) from error


def _resolve(pipeline: _PipelineSnapshot, steps: str | Iterable[str]) -> set[str]:
    """Return ``steps`` as a set of step names; raise PipelineError for an unknown one."""
    names = {steps} if isinstance(steps, str) else set(steps)
    valid = sorted(task.name for task in pipeline.tasks)
    unknown = sorted(names.difference(valid))
    if not unknown:
        return names
    hints: list[str] = []
    for name in unknown:
        closest = difflib.get_close_matches(name, valid, n=1)
        if closest:
            subject = "" if len(unknown) == 1 else f" for {name!r}"
            hints.append(f" Did you mean {closest[0]!r}{subject}?")
    listed = ", ".join(repr(name) for name in unknown)
    choices = ", ".join(repr(name) for name in valid) or "none"
    raise PipelineError(f"No step named {listed}.{''.join(hints)} Valid steps: {choices}.")


def _check_bridge_keywords(build_kwargs: Mapping[str, Any]) -> None:
    """Raise TypeError for a keyword that starts with ``jobmon`` and is not a bridge key."""
    unknown = sorted(
        key for key in build_kwargs if key.startswith("jobmon") and key not in BRIDGE_KEYS
    )
    if not unknown:
        return
    quoted = [repr(key) for key in unknown]
    if len(quoted) == 1:
        names = f"keyword {quoted[0]}"
    else:
        names = f"keywords {', '.join(quoted[:-1])} and {quoted[-1]}"
    raise TypeError(
        f"run() got an unknown Jobmon {names}. The Jobmon keywords are "
        f"{', '.join(BRIDGE_KEYS)}."
    )


def _through_bridge(build_kwargs: Mapping[str, Any]) -> bool:
    """Return whether a build with ``build_kwargs`` runs its steps through the bridge."""
    if not build_kwargs.get("jobmon"):
        return False
    return not any(build_kwargs.get(mode) for mode in LOCAL_ONLY_MODES)


def _bridge_resources(
    pipeline: _PipelineSnapshot, given: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Return the default resources, then ``pipeline.resources``, then ``given``, merged."""
    merged = {**DEFAULT_RESOURCES, **pipeline.resources}
    if given is not None:
        merged.update(given)
    return merged


def _check_projects(pipeline: _PipelineSnapshot, resources: Mapping[str, Any]) -> None:
    """Raise PipelineError naming each step with no project in ``resources`` or its own."""
    # The bridge merges each step's own resources over jobmon_resources key by key.
    missing = [
        task.name
        for task in pipeline.tasks
        if not {**resources, **task.resources}.get("project")
    ]
    if not missing:
        return
    noun = "step" if len(missing) == 1 else "steps"
    raise PipelineError(
        "A run through Jobmon needs a project for every step, but none is set for the "
        f"{noun} {', '.join(repr(name) for name in missing)}. Set one with the dagger "
        "command's -P/--project (jobmon_resources={'project': ...} when calling run()), "
        "with Pipeline(resources={'project': ...}) in the definition, or with the step's "
        "own resources={'project': ...}."
    )


def _reset_under_lock(root: Path, steps: set[str]) -> None:
    """Reset ``steps`` while holding ``root``'s run lock; do nothing if ``steps`` is empty."""
    if not steps:
        return
    # run_lock needs the lock file's directory; the build would create it anyway.
    root.mkdir(parents=True, exist_ok=True)
    try:
        with run_lock(root / RUN_LOCK_NAME):
            _reset(root, steps)
    except RunLocked as error:
        raise RunRefused(str(error), exit_code=ExitCode.FAILED) from error


def _raise_for_bridge_stop(session: Session, result: dict[str, TaskOutcome]) -> None:
    """Raise RunRefused or RunInterrupted if the bridge refused the run or it was interrupted."""
    refused = session.config.get(RUN_REFUSED_KEY)
    if isinstance(refused, RunLocked):
        raise RunRefused(str(refused), exit_code=ExitCode.FAILED) from refused
    state = session.config.get(RUN_STATE_KEY)
    if not isinstance(state, RunState) or state.status != "interrupted":
        return
    if state.workflow_id is None:
        stopped = "before its workflow was bound"
    else:
        stopped = f"while Jobmon ran its workflow {state.workflow_id}"
    raise RunInterrupted(
        f"The run through Jobmon was interrupted {stopped}. Its run directory is "
        f"{state.workdir}. Run the pipeline again to run it again.",
        workflow_id=state.workflow_id,
        run_directory=state.workdir,
        outcomes=result,
        exit_code=session.exit_code,
    )


def _reset(root: Path, steps: set[str]) -> None:
    """Remove ``steps``' entries from ``root``'s ``pytask.lock`` so pytask re-runs them."""
    if not steps:
        return
    path = root / "pytask.lock"
    try:
        state = LockfileState.from_path(path, root)
    except LockfileError as error:
        raise PipelineError(f"Cannot read {path} to force steps: {error}") from error
    state.remove_task_entries(steps)
    state.flush()


def _failures(session: Session) -> dict[str, BaseException]:
    """Return each failed step's trimmed exception by step name, in step order."""
    failures: dict[str, BaseException] = {}
    for report in reports_in_task_order(session):
        error = None if report.exc_info is None else report.exc_info[1]
        if report.outcome == TaskOutcome.FAIL and error is not None:
            failures[report.task.name] = _trimmed(error)
    return failures


def _trimmed(error: BaseException) -> BaseException:
    """Return ``error`` with its traceback starting at its first frame that is not hidden."""
    full = error.__traceback__
    start = full
    while start is not None and _is_hidden(start):
        start = start.tb_next
    return error.with_traceback(full if start is None else start)


def _is_hidden(entry: TracebackType) -> bool:
    """Return whether ``entry`` is in pytask or pluggy or sets ``__tracebackhide__``."""
    frame = entry.tb_frame
    if frame.f_locals.get("__tracebackhide__", False):
        return True
    module = str(frame.f_globals.get("__name__", ""))
    return module.partition(".")[0] in _INTERNAL_PACKAGES


def _step_description(task: Task, error: BaseException) -> str:
    """Return the text after ``Step '<name>' failed:`` for ``task``'s ``error``."""
    if isinstance(task.run, str):
        notebook = describe_notebook_failure(task, error)
        if notebook is not None:
            return notebook
        simulation = describe_simulation_failure(task, error)
        if simulation is not None:
            return simulation
        returncode = _command_returncode(error)
        if returncode is not None:
            return (
                f"{describe_exit(returncode)}; its output is in pytask's report for the step."
            )
    return _describe(task.name, error)


def _command_returncode(error: BaseException) -> int | None:
    """Return a failed command's return code, here or as a compute node reported it."""
    if isinstance(error, subprocess.CalledProcessError):
        return error.returncode
    if getattr(error, "exc_type", None) != "subprocess.CalledProcessError":
        return None
    # A node reports CalledProcessError's own text, which ends with the status or signal.
    message = str(getattr(error, "exc_message", None) or "")
    for pattern, sign in (
        (r"returned non-zero exit status (\d+)\.$", 1),
        (r"died with <Signals\.\w+: (\d+)>\.$", -1),
        (r"died with unknown signal (\d+)\.$", -1),
    ):
        found = re.search(pattern, message)
        if found:
            return sign * int(found.group(1))
    return None


def _describe(step: str, error: BaseException) -> str:
    """Return ``error``'s type and message, without a leading ``Step '<step>': ``."""
    exc_type = getattr(error, "exc_type", None)
    exc_message = getattr(error, "exc_message", None)
    kind = type(error).__name__ if exc_type is None else str(exc_type)
    message = str(error) if exc_message is None else str(exc_message)
    message = message.removeprefix(f"Step {step!r}: ")
    return f"{kind}: {message}" if message else kind


def _labels(pipeline: _PipelineSnapshot) -> dict[str, str]:
    """Map the node names in pytask's reasons to the labels :func:`preview` shows."""
    registry = pipeline.registry
    labels: dict[str, str] = {}
    for task in pipeline.tasks:
        labels[task.name] = f"step {task.name!r}"
        if task.code_id is not None:
            labels[task.code_id.name] = f"code of {task.name!r}"
        if isinstance(task.run, str):
            labels[f"{task.name}::{COMMAND_KEY}"] = f"command of {task.name!r}"
        if registry is None:
            continue
        for node in (*task.inputs.values(), *task.outputs.values()):
            if isinstance(node, PathNode) and isinstance(node.path, Path):
                key = registry.key_for(node.path)
                if key is not None:
                    kind = "run directory" if isinstance(node, RunDirectoryNode) else "file"
                    labels[node.name] = f"{kind} {key!r}"
    return labels
