"""Turn pytask's dry-run into a structured, in-memory plan.

The staleness engine is pytask's, so this module is thin: it runs a dry-run and
reads one ``(name, outcome, reasons)`` entry per step off the session, so the
wrapper can render the plan in step-name terms and feed the same plan to the
visualization overlay and the id-to-step translation, instead of parsing
pytask's printed table.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytask

from vivarium.dagger.backend.build import CODE_ID_KEY, build, failure_message
from vivarium.dagger.backend.task import Task


@dataclass(frozen=True)
class Reason:
    """One reason pytask gave for a step being stale.

    ``str(reason)`` is a short phrase. The phrases are ``"<node> changed"``, ``"<node> is
    missing"``, ``"<node> has no recorded state"`` (``not_in_db``), ``"first run"``,
    ``"forced"``, and ``"<node> would run first"`` (``cascade``). Any other kind reads
    ``"<node>: <kind>"``. When ``detail`` is not empty, the phrase ends with
    ``" (<detail>; <detail>)"``.
    """

    node: str
    """The node pytask compared. The backend preview names it as pytask does, which is an
    absolute path for a file, the code identity's name (``'<step>::code'`` by default),
    ``'<step>::__command__'`` for a command, a step name, or ``''`` for ``forced``.
    :func:`vivarium.dagger.frontend.execution.preview` replaces it with a label."""
    kind: str
    """pytask's reason, one of ``changed``, ``missing``, ``not_in_db``, ``first_run``,
    ``forced``, or ``cascade``."""
    detail: tuple[str, ...] = ()
    """What the step's code identity returns from its ``explain`` method, when ``node`` is
    that identity: why the step runs on every build."""

    def __str__(self) -> str:
        """Return the reason as a short phrase."""
        phrases = {
            "changed": f"{self.node} changed",
            "missing": f"{self.node} is missing",
            "not_in_db": f"{self.node} has no recorded state",
            "first_run": "first run",
            "forced": "forced",
            "cascade": f"{self.node} would run first",
        }
        phrase = phrases.get(self.kind, f"{self.node}: {self.kind}")
        return f"{phrase} ({'; '.join(self.detail)})" if self.detail else phrase


@dataclass
class StepPreview:
    """One step's entry in a run preview."""

    name: str
    """The task name, which is the step name the frontend gave it."""
    outcome: pytask.TaskOutcome
    """pytask's dry-run outcome for the step."""
    reasons: list[Reason] = field(default_factory=list)
    """Why the step would run, from pytask's ``--explain``; empty for a skip."""

    @property
    def would_run(self) -> bool:
        """Whether the step would execute, as opposed to being skipped."""
        return self.outcome == pytask.TaskOutcome.WOULD_BE_EXECUTED


class PlanFailed(RuntimeError):
    """pytask could not build the plan for a preview.

    Parameters
    ----------
    message
        Why the plan could not be built.
    exit_code
        The exit code of pytask's dry run.
    """

    exit_code: pytask.ExitCode
    """The exit code of pytask's dry run."""

    def __init__(self, message: str, *, exit_code: pytask.ExitCode) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def preview(tasks: Iterable[Task], root: Path, **kwargs: Any) -> list[StepPreview]:
    """Return a structured plan for ``tasks`` without running anything.

    Runs pytask with execution off (``dry_run=True, explain=True``) and reads one
    entry per step off the session's execution reports. A preview reads
    ``pytask.lock`` and the ``.pytask`` store but writes no declared output.

    Parameters
    ----------
    tasks
        The compiled task set.
    root
        Directory holding pytask's config, state, and lockfile (see
        :func:`~vivarium.dagger.backend.build.build`).
    kwargs
        Extra keyword arguments forwarded to
        :func:`~vivarium.dagger.backend.build.build`.

    Returns
    -------
        One :class:`StepPreview` per step, in the session's report order.

    Raises
    ------
    PlanFailed
        If the build does not complete (for example a collection or DAG failure), since
        the session's reports are then empty or partial and would misreport as an
        all-skip plan. The message carries pytask's reason, as
        :func:`~vivarium.dagger.backend.build.failure_message` gives it, and
        ``exit_code`` is pytask's exit code. It is a ``RuntimeError``.
    ValueError
        For any of the reasons :func:`~vivarium.dagger.backend.build.build` raises it,
        including a declared env that does not resolve.
    """
    session = build(tasks, root, dry_run=True, explain=True, **kwargs)
    if session.exit_code != pytask.ExitCode.OK:
        raise PlanFailed(
            f"preview could not build the plan: {failure_message(session)}",
            exit_code=session.exit_code,
        )
    return [_step_preview(report) for report in session.execution_reports]


def _step_preview(report: pytask.ExecutionReport) -> StepPreview:
    """Read a single step's preview off its execution report."""
    return StepPreview(
        name=report.task.name,
        outcome=report.outcome,
        reasons=_reasons(
            report.task.attributes.get("explanation"),
            report.task.depends_on.get(CODE_ID_KEY),
        ),
    )


def _reasons(explanation: Any, code_id: Any) -> list[Reason]:
    """Read the reasons off a pytask explanation, with the code identity's own detail."""
    reasons = [
        Reason(node=reason.node_name, kind=reason.reason)
        for reason in getattr(explanation, "reasons", ())
    ]
    name = getattr(code_id, "name", None)
    # CodeIdentityNode has explain; other identities need not.
    explain = getattr(code_id, "explain", None)
    if explain is None or all(reason.node != name for reason in reasons):
        return reasons
    detail = tuple(explain())
    return [
        replace(reason, detail=detail) if reason.node == name else reason
        for reason in reasons
    ]
