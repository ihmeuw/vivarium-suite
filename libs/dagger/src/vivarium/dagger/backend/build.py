"""Build shared-representation tasks with pytask."""

import contextlib
import inspect
import keyword
import signal
import tempfile
from collections.abc import Iterable
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

import pytask
from _pytask.database_utils import DatabaseSession

from vivarium.dagger.backend.env import resolve_env_bin_path, resolve_env_prefix
from vivarium.dagger.backend.task import Task, check_unique_task_names
from vivarium.dagger.runtime.command import (
    COLLECT_SIMULATION_SCRIPT,
    COLLECT_SIMULATION_VARIABLE,
    run_command_with_bin_path,
)

CODE_ID_KEY = "__code_id__"
"""Reserved ``depends_on`` key under which a task's ``code_id`` node is attached."""

COMMAND_KEY = "__command__"
"""Reserved ``depends_on`` key under which a command-string ``run`` is attached."""

PARAMETERS_KEY = "__parameters__"
"""The reserved dependency name under which a task's parameters node is attached."""

SCRIPT_TOKEN = "__script__"
"""The reserved placeholder that names a script step's script in its command template.
It is refused as the name of an input, an output or a parameter."""

TASK_KEY = "task"
"""Key under which a pytask task's attributes hold its shared-representation task."""

SELECTED_MARKER = "dagger_selected"
"""Marker :func:`build` attaches to each task named in its ``selected`` argument."""

BRIDGE_PLUGIN = "vivarium.dagger.bridge.plugin"
"""The module of dagger's pytask plugin, as its ``pytask`` entry point names it."""


class TaskExited(SystemExit):
    """A task raised :class:`SystemExit`, as ``sys.exit`` does, while :func:`build` ran it.

    pytask records a task's ``Exception`` or ``KeyboardInterrupt`` but lets a
    ``SystemExit`` end the build, so this error names the task. It keeps the task's exit
    code, so unless it is caught it ends the process as the task's own ``SystemExit``
    would have, and it is chained from that ``SystemExit``. Only a task that pytask runs
    in this process through :func:`to_pytask_task` raises it; the Jobmon bridge's node
    runner runs a step's body itself and does not.

    Parameters
    ----------
    task
        The name of the task that exited.
    code
        The task's exit code, as its ``SystemExit`` held it.
    """

    task: str
    """The name of the task that exited."""

    def __init__(self, task: str, code: str | int | None) -> None:
        super().__init__(code)
        self.task = task


def run_command(command: str, env: str | None) -> None:
    """Run ``command`` in a shell with ``env``'s ``bin`` directories first on ``PATH``.

    The directories are set on the child process's ``PATH``, so they apply to every part
    of a compound command such as ``a && b``. Output goes to this process's standard
    output and standard error.

    Parameters
    ----------
    command
        The shell command to run.
    env
        The environment to run it in: a name or a prefix path, as
        :func:`~vivarium.dagger.backend.env.resolve_env_prefix` accepts. ``None`` runs
        the command with the current ``PATH``.

    Raises
    ------
    RuntimeError
        If ``env`` does not resolve.
    subprocess.CalledProcessError
        If the command exits with a non-zero status.
    """
    bin_path = None if env is None else resolve_env_bin_path(resolve_env_prefix(env))
    run_command_with_bin_path(command, bin_path)


def describe_exit(returncode: int) -> str:
    """Return how a failed command's exit reads in a step's failure message.

    Parameters
    ----------
    returncode
        The return code of a command that failed, as
        :class:`subprocess.CalledProcessError` holds it: not zero, and negative when a
        signal stopped the command.

    Returns
    -------
        ``"the command exited with status <N>"`` for a positive code, or ``"the command
        was stopped by signal <NAME>"`` for a negative one, where ``<NAME>`` is the
        signal's name, such as ``SIGKILL``, or its number when Python has no name for it.
        A positive code ``128 + n``, which a shell gives when signal ``n`` stopped its
        child, also names the signal when Python has a name for it, as in ``"the command
        exited with status 137 (signal SIGKILL)"``.
    """
    if returncode >= 0:
        shell_signal = _signal_name(returncode - 128) if returncode > 128 else None
        named = f" (signal {shell_signal})" if shell_signal is not None else ""
        return f"the command exited with status {returncode}{named}"
    return f"the command was stopped by signal {_signal_name(-returncode) or -returncode}"


def _signal_name(number: int) -> str | None:
    """Return the name of signal ``number``, or None when Python has no name for it."""
    try:
        return signal.Signals(number).name
    except ValueError:
        return None


def _check_envs(tasks: Iterable[Task]) -> None:
    """Resolve each distinct declared env once; raise one ValueError listing the bad ones."""
    declarers: dict[str, list[str]] = {}
    for task in tasks:
        if task.env is not None:
            declarers.setdefault(task.env, []).append(task.name)
    failures: list[str] = []
    for env, names in declarers.items():
        try:
            resolve_env_prefix(env)
        except RuntimeError as error:
            quoted = ", ".join(repr(name) for name in names)
            steps = f"Step {quoted}" if len(names) == 1 else f"Steps {quoted}"
            failures.append(f"{steps}: {error}")
    if failures:
        raise ValueError(
            "Declared envs do not resolve, so no step was run:\n" + "\n".join(failures)
        )


def to_pytask_task(task: Task) -> pytask.TaskWithoutPath:
    """Convert a shared-representation task into a pytask task.

    The pytask task depends on ``task.inputs``, on ``task.code_id`` under ``CODE_ID_KEY``,
    on ``task.parameters``, when it is not ``None``, under ``PARAMETERS_KEY``, and on a
    command-string ``run`` under ``COMMAND_KEY`` unless ``task.compare_command`` is
    ``False``. It produces ``task.outputs``
    and keeps ``task`` in its attributes under ``TASK_KEY``. Running it calls a callable
    ``run`` with each loaded input and output by name, or runs a command-string ``run``
    through :func:`run_command` under the task's ``env``. A ``SystemExit`` from either
    is raised again as :class:`TaskExited`.

    Parameters
    ----------
    task
        Task to convert.

    Returns
    -------
        The equivalent pytask task.

    Raises
    ------
    ValueError
        If an input or output is named ``CODE_ID_KEY``, ``COMMAND_KEY``,
        ``PARAMETERS_KEY`` or ``SCRIPT_TOKEN``, an output is named ``"return"``, an input and an output share
        a name, or a callable ``run`` has an output name that is not a valid parameter
        name. The message starts with ``Step '<name>':``.
    """
    for side, names in (("input", task.inputs), ("output", task.outputs)):
        for key in (CODE_ID_KEY, COMMAND_KEY, PARAMETERS_KEY, SCRIPT_TOKEN):
            if key in names:
                raise ValueError(f"Step {task.name!r}: {side} name {key!r} is reserved.")
    if "return" in task.outputs:
        raise ValueError(f"Step {task.name!r}: output name 'return' is reserved by pytask.")
    shared = sorted(set(task.inputs) & set(task.outputs))
    if shared:
        raise ValueError(f"Step {task.name!r}: names {shared} are both inputs and outputs.")

    def _run(**kwargs: Any) -> None:
        """Run ``task`` with its loaded inputs and outputs; raise TaskExited on SystemExit."""
        __tracebackhide__ = True
        kwargs.pop(CODE_ID_KEY, None)
        kwargs.pop(PARAMETERS_KEY, None)
        try:
            if isinstance(task.run, str):
                run_command(task.run, task.env)
            else:
                task.run(**kwargs)
        except SystemExit as error:
            raise TaskExited(task.name, error.code) from error

    if callable(task.run):
        for key in task.outputs:
            if not key.isidentifier() or keyword.iskeyword(key):
                raise ValueError(
                    f"Step {task.name!r}: output name {key!r} is not a valid parameter name."
                )
        parameters = [
            inspect.Parameter(key, inspect.Parameter.KEYWORD_ONLY) for key in task.outputs
        ]
        setattr(_run, "__signature__", inspect.Signature(parameters))
    assert task.code_id is not None  # Task.__post_init__ guarantees a code_id node.
    depends_on: dict[str, pytask.PNode] = {**task.inputs, CODE_ID_KEY: task.code_id}
    if task.parameters is not None:
        depends_on[PARAMETERS_KEY] = task.parameters
    if isinstance(task.run, str) and task.compare_command:
        depends_on[COMMAND_KEY] = pytask.PythonNode(
            name=f"{task.name}::{COMMAND_KEY}",
            value=task.run,
            hash=True,
            node_info=pytask.NodeInfo(
                arg_name=COMMAND_KEY,
                path=(),
                task_path=None,
                task_name=task.name,
                value=task.run,
            ),
        )
    return pytask.TaskWithoutPath(
        name=task.name,
        function=_run,
        depends_on=depends_on,
        produces=dict(task.outputs),
        attributes={TASK_KEY: task},
    )


def build(
    tasks: Iterable[Task],
    root: Path,
    *,
    selected: Iterable[str] | None = None,
    **kwargs: Any,
) -> pytask.Session:
    """Build ``tasks`` with pytask, keeping its state under ``root``.

    Parameters
    ----------
    tasks
        Tasks to build.
    root
        Directory for pytask's configuration, lockfile and file-hash cache; created if
        missing.
    selected
        Names of the tasks to run. Each named task gets the ``SELECTED_MARKER`` mark and
        pytask is given that marker as its marker expression, so it runs the named tasks
        and their ancestors and reports every other task as ``SKIP``. The expression is
        the same however many tasks are named. An empty selection runs no task. ``None``
        runs every task.
    kwargs
        Extra keyword arguments passed to ``pytask.build``, including the Jobmon
        bridge's options, which :mod:`~vivarium.dagger.bridge.plugin` lists. Unless
        ``database_url`` is among them, pytask gets a new, empty database file in a
        temporary directory outside ``root``, which is closed and removed when the build
        returns or raises. pytask then writes no ``pytask.sqlite3``, and the lockfile alone decides
        which steps are skipped.

    Returns
    -------
        The pytask session. Build failures are not raised; check its ``exit_code``.

    Raises
    ------
    ValueError
        If two tasks share a name, a task cannot be converted, a declared env does not
        resolve, ``selected`` names a task that is not in ``tasks``, or dagger's pytask
        plugin is not registered (see :func:`check_bridge_registered`). Envs are checked
        before any task runs. The error has one line per env that does not resolve, which
        starts with
        ``Step '<name>':``, or ``Steps '<name>', '<name>':`` when several tasks declare
        the env, and then names the env once and says why. Nothing is written under
        ``root`` for any of these.
    TaskExited
        If a task raises ``SystemExit``, which stops the build.
    """
    check_bridge_registered()
    tasks = list(tasks)
    check_unique_task_names(tasks)
    _check_envs(tasks)
    pytask_tasks = [to_pytask_task(task) for task in tasks]
    selection: dict[str, Any] = {}
    if selected is not None:
        _mark_selected(pytask_tasks, selected)
        selection["marker_expression"] = SELECTED_MARKER
    root.mkdir(parents=True, exist_ok=True)
    # pytasks uses whatever .git repo is upstream of root by default,
    # but will use the true root dir if you pass a pytask.toml config file.
    config = root / "pytask.toml"
    if not config.exists():
        config.write_text("[tool.pytask.ini_options]\n")
    # An in-memory database belongs to one thread, and the bridge records from a second.
    with contextlib.ExitStack() as stack:
        if "database_url" not in kwargs:
            tmp = stack.enter_context(tempfile.TemporaryDirectory(prefix="dagger-pytask-"))
            kwargs["database_url"] = f"sqlite:///{tmp}/state.sqlite3"
            # NFS keeps a deleted file that is still open in its directory, which then
            # cannot be removed.
            stack.callback(_close_database)
        return pytask.build(
            tasks=pytask_tasks, config=config, task_files=(), **selection, **kwargs
        )


def _close_database() -> None:
    """Close the connections of the database engine that pytask bound for the build."""
    engine = DatabaseSession.kw.get("bind")
    if engine is not None:
        engine.dispose()


def check_bridge_registered() -> None:
    """Raise if dagger's pytask plugin is not registered.

    pytask loads :mod:`~vivarium.dagger.bridge.plugin` only through vivarium-dagger's
    ``pytask`` entry point. Without it a build does not fail a step whose input or output
    is missing, saves files under pytask's own names, and ignores ``jobmon=True``. An
    editable install made before the plugin existed has no such entry point.

    Raises
    ------
    ValueError
        If no ``pytask`` entry point names :data:`BRIDGE_PLUGIN`.
    """
    if any(point.value == BRIDGE_PLUGIN for point in entry_points(group="pytask")):
        return
    raise ValueError(
        "vivarium-dagger cannot build or preview, because its pytask plugin is not "
        f"registered in this environment: no 'pytask' entry point names {BRIDGE_PLUGIN}, "
        "so no step's files would be checked and jobmon=True would be ignored. Reinstall "
        "vivarium-dagger; for an editable install, run `pip install -e` on libs/dagger "
        "again, because one made before the plugin existed lacks the entry point."
    )


def _mark_selected(
    pytask_tasks: list[pytask.TaskWithoutPath], selected: Iterable[str]
) -> None:
    """Attach ``SELECTED_MARKER`` to each task in ``selected``; reject unknown names."""
    names = set(selected)
    unknown = sorted(names.difference(task.name for task in pytask_tasks))
    if unknown:
        raise ValueError(f"Selected names are not task names: {unknown}.")
    for task in pytask_tasks:
        if task.name in names:
            task.markers.append(pytask.Mark(SELECTED_MARKER, (), {}))


def outcomes(session: pytask.Session) -> dict[str, pytask.TaskOutcome]:
    """Return the outcome of each executed task, keyed by task name."""
    return {report.task.name: report.outcome for report in session.execution_reports}


def failure_message(session: pytask.Session) -> str:
    """Return why ``session``'s build did not finish, in pytask's words.

    Parameters
    ----------
    session
        A session whose ``exit_code`` is not ``OK``.

    Returns
    -------
        The name of the session's exit code, followed by the message of each collection
        or DAG error pytask recorded, for example ``"DAG_FAILED: There are some tasks
        which produce the same output. ..."``. A session that failed only because steps
        failed gives the exit code's name alone.
    """
    errors = [
        report.exc_info[1]
        for report in session.collection_reports
        if report.exc_info is not None
    ]
    if session.dag_report is not None and session.dag_report.exc_info is not None:
        errors.append(session.dag_report.exc_info[1])
    messages = [str(error) for error in errors if error is not None]
    if not messages:
        return session.exit_code.name
    return f"{session.exit_code.name}: " + "\n".join(messages)
