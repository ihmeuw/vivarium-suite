import contextlib
import os
import re
import signal
import subprocess
import tempfile
from collections.abc import Callable, Mapping
from importlib.metadata import entry_points
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytask
import pytest
from pytask import ExitCode, PickleNode, PNode, PythonNode, Session, TaskOutcome

from tests.backend.file_snapshot import changed_files, snapshot_files
from tests.backend.order_names import EIGHT
from vivarium.dagger.backend.build import (
    BRIDGE_PLUGIN,
    CODE_ID_KEY,
    COMMAND_KEY,
    TASK_KEY,
    TaskExited,
    build,
    check_task_order,
    describe_exit,
    failure_message,
    outcomes,
    reports_in_task_order,
    to_pytask_task,
)
from vivarium.dagger.backend.nodes import file_node
from vivarium.dagger.backend.plan import plan
from vivarium.dagger.backend.task import Task


class _VersionNode:
    """In-memory node whose state is its settable ``version``."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.attributes: dict[Any, Any] = {}
        self.version = "v1"

    @property
    def signature(self) -> str:
        return f"stub:{self.name}"

    def state(self) -> str | None:
        return self.version

    def load(self, is_product: bool = False) -> Any:
        return self.version

    def save(self, value: Any) -> None:
        raise NotImplementedError


def _write(path: Path, text: str) -> Path:
    """Write ``text`` to ``path`` and return the path."""
    path.write_text(text)
    return path


def _noop(**kwargs: Any) -> None:
    """Accept any keyword arguments and do nothing."""


def _task(
    name: str,
    run: Callable[..., Any] | str,
    inputs: Mapping[str, PNode] | None = None,
    outputs: Mapping[str, PNode] | None = None,
    code_id: PNode | None = None,
) -> Task:
    """Build a task with no resources or env, and its own code_id unless one is given."""
    return Task(
        name=name,
        run=run,
        inputs=inputs or {},
        outputs=outputs or {},
        resources={},
        env=None,
        code_id=code_id or _VersionNode(f"code:{name}"),
    )


def _copy(name: str, src: Path, dst: Path, code_id: PNode | None = None) -> Task:
    """Build a command task that copies ``src`` to ``dst``."""
    inputs, outputs = {"src": file_node(src)}, {"dst": file_node(dst)}
    return _task(name, f"cp {src} {dst}", inputs, outputs, code_id)


def _every(tasks: list[Task], outcome: TaskOutcome) -> dict[str, TaskOutcome]:
    """Map every task's name to ``outcome``."""
    return dict.fromkeys((task.name for task in tasks), outcome)


def test_to_pytask_task_maps_fields() -> None:
    """Map name, inputs plus code_id and command, outputs, and the task back-reference."""
    raw, clean, code_id = _VersionNode("raw"), _VersionNode("clean"), _VersionNode("code")
    task = _task("clean_data", "true", {"raw": raw}, {"out-file": clean}, code_id)

    pytask_task = to_pytask_task(task)

    assert pytask_task.name == "clean_data"
    assert pytask_task.depends_on.keys() == {"raw", CODE_ID_KEY, COMMAND_KEY}
    assert pytask_task.depends_on["raw"] is raw
    assert pytask_task.depends_on[CODE_ID_KEY] is code_id
    command = cast(PythonNode, pytask_task.depends_on[COMMAND_KEY])
    assert command.load() == "true"
    assert pytask_task.produces == {"out-file": clean}
    assert pytask_task.attributes[TASK_KEY] is task
    assert COMMAND_KEY not in to_pytask_task(_task("fn", _noop)).depends_on


@pytest.mark.parametrize(
    "run, inputs, outputs, name",
    [
        ("true", {CODE_ID_KEY: _VersionNode("code")}, {}, CODE_ID_KEY),
        ("true", {}, {CODE_ID_KEY: _VersionNode("out")}, CODE_ID_KEY),
        ("true", {COMMAND_KEY: _VersionNode("in")}, {}, COMMAND_KEY),
        ("true", {}, {COMMAND_KEY: _VersionNode("out")}, COMMAND_KEY),
        ("true", {}, {"return": _VersionNode("out")}, "return"),
        ("true", {"data": _VersionNode("in")}, {"data": _VersionNode("out")}, "data"),
        (_noop, {}, {"out-file": _VersionNode("out")}, "out-file"),
        (_noop, {}, {"class": _VersionNode("out")}, "class"),
    ],
    ids=[
        "input_code_id",
        "output_code_id",
        "input_command",
        "output_command",
        "output_return",
        "shared_key",
        "callable_dash",
        "callable_class",
    ],
)
def test_to_pytask_task_rejects_reserved_names(
    run: Callable[..., Any] | str,
    inputs: dict[str, PNode],
    outputs: dict[str, PNode],
    name: str,
) -> None:
    """Reject reserved or shared names, and a callable's non-parameter output names, in a message that starts with the step's name."""
    task = _task("clean_data", run, inputs, outputs)
    with pytest.raises(ValueError, match=rf"^Step 'clean_data': .*{re.escape(name)}"):
        to_pytask_task(task)


def test_pipeline_runs_then_skips_when_unchanged(tmp_path: Path) -> None:
    """Run a three-task callable-and-command pipeline, then skip every task on rebuild."""
    calls: list[str] = []

    def double(raw: Path, doubled: Path) -> None:
        calls.append("double")
        doubled.write_text(raw.read_text() * 2)

    def count(upper: Path, summary: Path) -> None:
        calls.append("count")
        summary.write_text(str(len(upper.read_text())))

    raw, log = _write(tmp_path / "raw", "ab"), tmp_path / "shout.log"
    doubled, upper, summary = tmp_path / "doubled", tmp_path / "upper", tmp_path / "summary"
    tasks = [
        _task("double", double, {"raw": file_node(raw)}, {"doubled": file_node(doubled)}),
        _task(
            "shout",
            f"tr a-z A-Z < {doubled} > {upper} && echo ran >> {log}",
            {"doubled": file_node(doubled)},
            {"upper": file_node(upper)},
        ),
        _task("count", count, {"upper": file_node(upper)}, {"summary": file_node(summary)}),
    ]

    assert outcomes(build(tasks, tmp_path)) == _every(tasks, TaskOutcome.SUCCESS)
    assert (upper.read_text(), summary.read_text()) == ("ABAB", "4")

    assert outcomes(build(tasks, tmp_path)) == _every(tasks, TaskOutcome.SKIP_UNCHANGED)
    assert calls == ["double", "count"]
    assert log.read_text() == "ran\n"


def test_editing_an_input_reruns_its_consumer_cone(tmp_path: Path) -> None:
    """Plan with dry_run, then re-run exactly the tasks downstream of an edited input."""
    a, b = _write(tmp_path / "a", "a"), _write(tmp_path / "b", "b")
    left, right, joined = tmp_path / "left", tmp_path / "right", tmp_path / "joined"
    tasks = [
        _copy("left", a, left),
        _copy("right", b, right),
        _task(
            "join",
            f"cat {left} {right} > {joined}",
            {"left": file_node(left), "right": file_node(right)},
            {"joined": file_node(joined)},
        ),
    ]
    assert outcomes(build(tasks, tmp_path)) == _every(tasks, TaskOutcome.SUCCESS)

    a.write_text("A")

    assert outcomes(build(tasks, tmp_path, dry_run=True)) == {
        "left": TaskOutcome.WOULD_BE_EXECUTED,
        "right": TaskOutcome.SKIP_UNCHANGED,
        "join": TaskOutcome.WOULD_BE_EXECUTED,
    }
    assert joined.read_text() == "ab"

    assert outcomes(build(tasks, tmp_path)) == {
        "left": TaskOutcome.SUCCESS,
        "right": TaskOutcome.SKIP_UNCHANGED,
        "join": TaskOutcome.SUCCESS,
    }
    assert joined.read_text() == "Ab"


def test_code_changes_rerun_only_their_task(tmp_path: Path) -> None:
    """Re-run only the task whose code_id state or command changed."""
    src = _write(tmp_path / "src", "x")
    code_a, code_b = _VersionNode("code:a"), _VersionNode("code:b")
    tasks = [
        _copy("a", src, tmp_path / "a", code_a),
        _copy("b", src, tmp_path / "b", code_b),
    ]
    assert outcomes(build(tasks, tmp_path)) == _every(tasks, TaskOutcome.SUCCESS)

    code_a.version = "v2"

    assert outcomes(build(tasks, tmp_path)) == {
        "a": TaskOutcome.SUCCESS,
        "b": TaskOutcome.SKIP_UNCHANGED,
    }

    b = tasks[1]
    tasks[1] = _task("b", f"cat {src} > {tmp_path / 'b'}", b.inputs, b.outputs, code_b)

    assert outcomes(build(tasks, tmp_path)) == {
        "a": TaskOutcome.SKIP_UNCHANGED,
        "b": TaskOutcome.SUCCESS,
    }


def test_failed_task_is_reported_and_blocks_descendants(tmp_path: Path) -> None:
    """Report a failing command as FAIL with its exception, and its descendants as skipped."""
    out, child, grandchild = tmp_path / "out", tmp_path / "child", tmp_path / "grandchild"
    tasks = [
        _task("fail", "exit 3", outputs={"out": file_node(out)}),
        _copy("child", out, child),
        _copy("grandchild", child, grandchild),
    ]

    session = build(tasks, tmp_path)

    assert outcomes(session) == {
        "fail": TaskOutcome.FAIL,
        "child": TaskOutcome.SKIP_PREVIOUS_FAILED,
        "grandchild": TaskOutcome.SKIP_PREVIOUS_FAILED,
    }
    [report] = [r for r in session.execution_reports if r.task.name == "fail"]
    assert report.exc_info is not None
    error = report.exc_info[1]
    assert isinstance(error, subprocess.CalledProcessError)
    assert error.returncode == 3


def test_build_keeps_state_under_root_and_collects_no_task_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep pytask's state under a new root inside a git checkout; collect no task files."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    root = tmp_path / "state" / "root"
    tasks = [_copy("copy", _write(tmp_path / "in", "x"), tmp_path / "out")]

    assert outcomes(build(tasks, root)) == {"copy": TaskOutcome.SUCCESS}
    assert (root / ".pytask").is_dir()
    assert (root / "pytask.lock").is_file()
    assert not (tmp_path / ".pytask").exists()
    assert not (tmp_path / "pytask.lock").exists()

    config = '[tool.pytask.ini_options]\nshow_capture = "no"\n'
    (root / "pytask.toml").write_text(config)
    (root / "task_stray.py").write_text("def task_stray():\n    raise RuntimeError\n")

    assert outcomes(build(tasks, root)) == {"copy": TaskOutcome.SKIP_UNCHANGED}
    assert (root / "pytask.toml").read_text() == config


def test_default_code_id_reruns_on_every_build(tmp_path: Path) -> None:
    """A task that declares no code fingerprint is always out of date, even when nothing changed."""
    src, out = _write(tmp_path / "src", "x"), tmp_path / "out"
    task = Task(
        name="copy",
        run=f"cp {src} {out}",
        inputs={"src": file_node(src)},
        outputs={"dst": file_node(out)},
        resources={},
        env=None,
    )  # code_id omitted, so it defaults to an always-out-of-date node

    assert outcomes(build([task], tmp_path)) == {"copy": TaskOutcome.SUCCESS}

    # Nothing changed on disk, but with no fingerprint the code dimension is always out of date.
    assert outcomes(build([task], tmp_path, dry_run=True)) == {
        "copy": TaskOutcome.WOULD_BE_EXECUTED
    }


def test_build_rejects_duplicate_task_names(tmp_path: Path) -> None:
    """Raise before running anything when two tasks share a name."""
    calls: list[str] = []
    root = tmp_path / "root"
    tasks = [_task(name, lambda: calls.append("ran")) for name in ("first", "dup", "dup")]

    with pytest.raises(ValueError, match="'dup'"):
        build(tasks, root)

    assert calls == []
    assert not root.exists()


def test_selected_runs_the_named_tasks_and_their_ancestors_and_skips_the_rest(
    tmp_path: Path,
) -> None:
    """build(selected=[name]) runs that task and its ancestors; every other task is SKIP."""
    src = _write(tmp_path / "src", "x")
    a, b, c, d = tmp_path / "a", tmp_path / "b", tmp_path / "c", tmp_path / "d"
    tasks = [_copy("a", src, a), _copy("b", a, b), _copy("c", b, c), _copy("d", src, d)]

    assert outcomes(build(tasks, tmp_path / "state", selected=["b"])) == {
        "a": TaskOutcome.SUCCESS,
        "b": TaskOutcome.SUCCESS,
        "c": TaskOutcome.SKIP,
        "d": TaskOutcome.SKIP,
    }
    assert b.read_text() == "x"
    assert not c.exists()
    assert not d.exists()


def test_an_empty_selection_runs_no_task(tmp_path: Path) -> None:
    """build(selected=[]) reports every task as SKIP and exits OK."""
    src = _write(tmp_path / "src", "x")
    a, b = tmp_path / "a", tmp_path / "b"
    tasks = [_copy("a", src, a), _copy("b", src, b)]

    session = build(tasks, tmp_path / "state", selected=[])

    assert session.exit_code == ExitCode.OK
    assert outcomes(session) == _every(tasks, TaskOutcome.SKIP)
    assert not a.exists()
    assert not b.exists()


def test_selected_rejects_a_name_that_is_not_a_task(tmp_path: Path) -> None:
    """build(selected=[...]) with a name that is not a task raises ValueError naming it."""
    tasks = [_copy("a", _write(tmp_path / "src", "x"), tmp_path / "a")]

    with pytest.raises(ValueError, match="no_such_task"):
        build(tasks, tmp_path / "state", selected=["a", "no_such_task"])


def test_a_selection_of_more_than_a_thousand_tasks_builds(tmp_path: Path) -> None:
    """Selecting over a thousand tasks builds without error, since one shared marker selects them all."""
    tasks = [_task(f"task_{index}", _noop) for index in range(1200)]
    chosen, rest = tasks[:1100], tasks[1100:]
    names = [task.name for task in chosen]

    session = build(tasks, tmp_path / "state", selected=names, dry_run=True)

    assert session.exit_code == ExitCode.OK
    expected = _every(chosen, TaskOutcome.WOULD_BE_EXECUTED)
    expected.update(_every(rest, TaskOutcome.SKIP))
    assert outcomes(session) == expected


def test_failure_message_names_the_exit_code_and_pytasks_error(tmp_path: Path) -> None:
    """failure_message of a session where two tasks produce one file names DAG_FAILED and pytask's message."""
    product = file_node(tmp_path / "out")
    tasks = [_task(name, "true", outputs={"out": product}) for name in ("a", "b")]

    session = build(tasks, tmp_path / "state")
    message = failure_message(session)

    assert session.exit_code == ExitCode.DAG_FAILED
    assert message.startswith(ExitCode.DAG_FAILED.name)
    assert "There are some tasks which produce the same output" in message
    assert "\nStep " not in message, message


def test_failure_message_without_an_error_or_a_failed_step_is_the_exit_code_name() -> None:
    """failure_message of a FAILED session with no collection or DAG error and no failed step is exactly the exit code's name."""
    session = SimpleNamespace(
        exit_code=ExitCode.FAILED,
        collection_reports=[],
        dag_report=None,
        execution_reports=[],
        tasks=[],
    )

    assert failure_message(cast(Any, session)) == ExitCode.FAILED.name


def test_failure_message_of_a_failed_step_names_the_exit_code_and_the_step(
    tmp_path: Path,
) -> None:
    """failure_message of a session that failed only because a step failed is the exit code's name followed by a line "Step 'fail': CalledProcessError: ..."."""
    tasks = [_task("fail", "exit 1", outputs={"out": file_node(tmp_path / "out")})]

    session = build(tasks, tmp_path / "state")

    assert session.exit_code == ExitCode.FAILED
    message = failure_message(session)
    assert message.startswith(session.exit_code.name), message
    assert "\nStep 'fail': CalledProcessError: " in message, message


# How a failed command's exit reads (MIC-7785)


@pytest.mark.parametrize(
    "returncode, expected",
    [
        (1, "the command exited with status 1"),
        (2, "the command exited with status 2"),
        (3, "the command exited with status 3"),
        (128, "the command exited with status 128"),
        (137, "the command exited with status 137 (signal SIGKILL)"),
        (143, "the command exited with status 143 (signal SIGTERM)"),
        (255, "the command exited with status 255"),
        (-9, "the command was stopped by signal SIGKILL"),
        (-15, "the command was stopped by signal SIGTERM"),
    ],
)
def test_describe_exit_wording(returncode: int, expected: str) -> None:
    """A code of 128+n names signal n after the status when Python has a name for it; a negative code names the signal that stopped the command."""
    assert describe_exit(returncode) == expected


def test_signal_127_has_no_name_so_status_255_is_the_status_alone() -> None:
    """Status 255 has no signal suffix because Python names no signal 127."""
    with pytest.raises(ValueError):
        signal.Signals(127)


def test_describe_exit_gives_the_number_of_a_signal_python_has_no_name_for() -> None:
    """describe_exit with a negative code that no signal Python knows has, such as -200, is 'the command was stopped by signal 200'."""
    with pytest.raises(ValueError):
        signal.Signals(200)

    assert describe_exit(-200) == "the command was stopped by signal 200"


def test_a_command_killed_by_a_signal_has_a_negative_return_code_that_describe_exit_names(
    tmp_path: Path,
) -> None:
    """A command task that kills its own shell with SIGKILL fails with a CalledProcessError whose return code describe_exit words as stopped by signal SIGKILL."""
    tasks = [_task("killed", "kill -9 $$", outputs={"out": file_node(tmp_path / "out")})]

    session = build(tasks, tmp_path / "state")

    assert outcomes(session) == {"killed": TaskOutcome.FAIL}
    [report] = session.execution_reports
    assert report.exc_info is not None
    error = report.exc_info[1]
    assert isinstance(error, subprocess.CalledProcessError)
    assert error.returncode == -signal.SIGKILL
    assert describe_exit(error.returncode) == "the command was stopped by signal SIGKILL"


def test_a_shell_whose_child_is_killed_exits_137_and_describe_exit_names_sigkill(
    tmp_path: Path,
) -> None:
    """A command whose child shell is killed with SIGKILL fails with return code 137, which describe_exit words with SIGKILL."""
    command = "sh -c 'kill -9 $$'; exit $?"
    tasks = [_task("child_killed", command, outputs={"out": file_node(tmp_path / "out")})]

    session = build(tasks, tmp_path / "state")

    assert outcomes(session) == {"child_killed": TaskOutcome.FAIL}
    [report] = session.execution_reports
    assert report.exc_info is not None
    error = report.exc_info[1]
    assert isinstance(error, subprocess.CalledProcessError)
    assert error.returncode == 128 + signal.SIGKILL
    assert "SIGKILL" in describe_exit(error.returncode)


# A task that exits (MIC-7785)


def _exit_three(**kwargs: Any) -> None:
    """End the process with code 3, as a task body that calls sys.exit does."""
    raise SystemExit(3)


def test_a_task_that_raises_system_exit_makes_build_raise_task_exited_naming_it(
    tmp_path: Path,
) -> None:
    """A callable task 'leave' that raises SystemExit(3) makes build raise TaskExited, a SystemExit whose task is 'leave' and code is 3, chained from the task's own SystemExit."""
    tasks = [_task("leave", _exit_three, outputs={"out": file_node(tmp_path / "out")})]

    with pytest.raises(TaskExited) as info:
        build(tasks, tmp_path / "state")

    exited = info.value
    assert isinstance(exited, SystemExit)
    assert exited.task == "leave"
    assert exited.code == 3
    cause = exited.__cause__
    assert type(cause) is SystemExit
    assert cause.code == 3


def test_bridge_plugin_names_the_module_of_the_bridge_entry_point() -> None:
    """BRIDGE_PLUGIN is the value of vivarium-dagger's ``pytask`` entry point for the bridge."""
    assert BRIDGE_PLUGIN in {point.value for point in entry_points(group="pytask")}


@pytest.mark.usefixtures("without_bridge_plugin")
@pytest.mark.parametrize(
    "verb, flags",
    [
        ("build", {}),
        ("build", {"jobmon": False}),
        ("build", {"jobmon": True}),
        ("build", {"dry_run": True}),
        ("build", {"explain": True}),
        ("build", {"jobmon": True, "dry_run": True}),
        ("plan", {}),
        ("plan", {"jobmon": True}),
    ],
    ids=[
        "build",
        "build_jobmon_false",
        "build_jobmon",
        "build_dry_run",
        "build_explain",
        "build_jobmon_dry_run",
        "plan",
        "plan_jobmon",
    ],
)
def test_without_the_plugin_a_build_or_plan_raises_and_writes_nothing(
    tmp_path: Path, verb: str, flags: dict[str, Any]
) -> None:
    """Without dagger's pytask plugin registered, build and plan, local or with jobmon, in a dry run or not, raise ValueError that names the plugin's module and the reinstall command before the root exists or a step runs."""
    src = _write(tmp_path / "src", "x")
    a = tmp_path / "a"
    tasks = [_copy("a", src, a)]

    with pytest.raises(ValueError) as excinfo:
        if verb == "build":
            build(tasks, tmp_path / "state", **flags)
        else:
            plan(tasks, tmp_path / "state", **flags)

    assert BRIDGE_PLUGIN in str(excinfo.value)
    assert "pip install -e" in str(excinfo.value)
    assert not (tmp_path / "state").exists()
    assert not a.exists()


class _PytaskStopped(Exception):
    """Stand in for an error that pytask.build raises."""


def _database_directory(url: str) -> Path:
    """Return the directory of the database file that the sqlite file URL ``url`` names."""
    assert url.startswith("sqlite:///"), url
    file = Path(url.removeprefix("sqlite:///"))
    assert file.is_absolute(), url
    return file.parent


@pytest.mark.parametrize("ending", ["returns", "raises"])
def test_build_gives_pytask_a_temporary_database_outside_the_root_and_removes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    """build passes pytask.build a database_url that is a sqlite:/// file URL in a directory that exists during the call and is not under the root, and the directory is gone after build returns and after pytask.build raises."""
    root = tmp_path / "state"
    session: Any = object()
    seen: dict[str, Any] = {}

    def fake_build(**kwargs: Any) -> Any:
        """Record the database and whether its directory exists; return or raise."""
        seen["url"] = kwargs.get("database_url")
        seen["existed"] = _database_directory(str(seen["url"])).is_dir()
        if ending == "raises":
            raise _PytaskStopped
        return session

    monkeypatch.setattr(pytask, "build", fake_build)
    tasks = [_copy("a", _write(tmp_path / "src", "x"), tmp_path / "a")]

    if ending == "returns":
        assert build(tasks, root) is session
    else:
        with pytest.raises(_PytaskStopped):
            build(tasks, root)

    directory = _database_directory(str(seen["url"])).resolve()
    assert seen["existed"]
    assert root.resolve() not in (directory, *directory.parents)
    assert not directory.exists()


def _open_files() -> set[str]:
    """Return the path that each open file descriptor of this process names."""
    names = set()
    for descriptor in Path("/proc/self/fd").iterdir():
        # A descriptor can close between the listing and the read.
        with contextlib.suppress(OSError):
            names.add(os.readlink(descriptor))
    return names


@pytest.mark.skipif(not Path("/proc/self/fd").is_dir(), reason="needs /proc/self/fd")
def test_build_closes_its_temporary_database_before_it_removes_the_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a real build, no open file descriptor of the process names the temporary database file, including a deleted one; NFS keeps a file that is still open in its directory, which then cannot be removed."""
    seen: dict[str, Any] = {}
    real_build = pytask.build

    def recording_build(**kwargs: Any) -> Any:
        """Record the database, then build as pytask does."""
        seen["url"] = kwargs.get("database_url")
        return real_build(**kwargs)

    monkeypatch.setattr(pytask, "build", recording_build)
    tasks = [_copy("a", _write(tmp_path / "src", "x"), tmp_path / "a")]

    session = build(tasks, tmp_path / "state")

    assert session.exit_code == pytask.ExitCode.OK
    database = str(seen["url"]).removeprefix("sqlite:///")
    assert not [name for name in _open_files() if name.startswith(database)]


def test_build_passes_a_given_database_url_unchanged_and_makes_no_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """build(database_url=...) passes that value to pytask.build unchanged, and no temporary directory exists in Python's temporary directory during the call."""
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    # A directory that tempfile makes with its default location would be in here.
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    seen: dict[str, Any] = {}

    def fake_build(**kwargs: Any) -> Any:
        """Record the database and what the temporary directory holds."""
        seen["url"] = kwargs.get("database_url")
        seen["made"] = sorted(scratch.iterdir())
        return object()

    monkeypatch.setattr(pytask, "build", fake_build)
    tasks = [_copy("a", _write(tmp_path / "src", "x"), tmp_path / "a")]

    build(tasks, tmp_path / "state", database_url="sqlite://")

    assert seen == {"url": "sqlite://", "made": []}


@pytest.mark.parametrize("mode", ["dry_run", "explain"])
def test_a_deleted_input_fails_its_step_in_a_build_and_not_in_a_dry_run_or_explanation(
    tmp_path: Path, mode: str
) -> None:
    """With a FileNode input deleted, build(dry_run=True) reports the step WOULD_BE_EXECUTED and build(explain=True) does not report it FAIL, and a build with neither reports it FAIL with a message that names the step and says '<file> is missing', and does not run its body (a marker file the body would write does not exist)."""
    src = _write(tmp_path / "src", "x")
    a, marker = tmp_path / "a", tmp_path / "the_body_ran"
    command = f"touch {marker}; cp {src} {a}"
    tasks = [_task("a", command, {"src": file_node(src)}, {"dst": file_node(a)})]
    src.unlink()
    flags: dict[str, Any] = {mode: True}

    planned = outcomes(build(tasks, tmp_path / "planned_state", **flags))
    session = build(tasks, tmp_path / "state")

    assert planned["a"] != TaskOutcome.FAIL
    if mode == "dry_run":
        assert planned == {"a": TaskOutcome.WOULD_BE_EXECUTED}
    assert outcomes(session) == {"a": TaskOutcome.FAIL}
    [report] = session.execution_reports
    assert report.exc_info is not None
    message = str(report.exc_info[1])
    assert "Step 'a'" in message, message
    assert "src is missing" in message, message
    assert not marker.exists()
    assert not a.exists()


# The order of the tasks given


def _make(name: str, dst: Path) -> Task:
    """Build a command task that writes ``dst`` and reads no file."""
    return _task(name, f"echo {name} > {dst}", outputs={"dst": file_node(dst)})


def _chain(folder: Path) -> tuple[Task, Task, Task]:
    """Build first -> middle -> last, each of which reads the file the one before it writes."""
    a, b, c = folder / "a", folder / "b", folder / "c"
    return _make("first", a), _copy("middle", a, b), _copy("last", b, c)


def _built_eight(tmp_path: Path, failing: tuple[str, ...] = ()) -> Session:
    """Build the independent tasks of ``EIGHT`` locally, then reverse the session's reports in place."""
    tasks = [
        _task(name, "exit 1", outputs={"dst": file_node(tmp_path / name)})
        if name in failing
        else _make(name, tmp_path / name)
        for name in EIGHT
    ]
    session = build(tasks, tmp_path / "state")
    session.execution_reports.reverse()
    return session


def _capture(captured: PythonNode) -> None:
    """Save a value to the output node ``captured``."""
    captured.save(1)


def test_build_refuses_a_consumer_given_before_its_producer(tmp_path: Path) -> None:
    """build([consumer, producer], root), where the command task 'consumer' reads the file that the command task 'producer' writes, raises ValueError whose message is exactly "Step 'consumer' depends on step 'producer', which comes after it; add step 'producer' before step 'consumer'." Nothing is written: root is not created and neither task's output exists."""
    root = tmp_path / "state"
    made, copied = tmp_path / "made", tmp_path / "copied"
    tasks = [_copy("consumer", made, copied), _make("producer", made)]

    with pytest.raises(ValueError) as info:
        build(tasks, root)

    assert str(info.value) == (
        "Step 'consumer' depends on step 'producer', which comes after it; add step "
        "'producer' before step 'consumer'."
    )
    assert not root.exists()
    assert not made.exists()
    assert not copied.exists()


def test_build_reports_the_first_task_that_is_out_of_order(tmp_path: Path) -> None:
    """For tasks given as [reads_b, reads_a, makes_a, makes_b], where reads_b reads the file makes_b writes and reads_a reads the file makes_a writes, build raises ValueError whose message names 'reads_b' and then 'makes_b' and names neither 'reads_a' nor 'makes_a'."""
    a, b = tmp_path / "a", tmp_path / "b"
    tasks = [
        _copy("reads_b", b, tmp_path / "b_copy"),
        _copy("reads_a", a, tmp_path / "a_copy"),
        _make("makes_a", a),
        _make("makes_b", b),
    ]

    with pytest.raises(ValueError, match="'reads_b'.*'makes_b'") as info:
        build(tasks, tmp_path / "state")

    message = str(info.value)
    assert "reads_a" not in message, message
    assert "makes_a" not in message, message


def test_build_names_the_first_of_several_later_producers(tmp_path: Path) -> None:
    """For tasks given as [consumer, zulu, alpha], where 'consumer' reads the file that 'zulu' writes and the file that 'alpha' writes, with the input that 'alpha' produces declared first in consumer's inputs, build raises ValueError whose message is exactly "Step 'consumer' depends on step 'zulu', which comes after it; add step 'zulu' before step 'consumer'." For [consumer, alpha, zulu] the message names 'alpha' in place of 'zulu'."""
    a, z, joined = tmp_path / "a", tmp_path / "z", tmp_path / "joined"
    consumer = _task(
        "consumer",
        f"cat {a} {z} > {joined}",
        {"from_alpha": file_node(a), "from_zulu": file_node(z)},
        {"joined": file_node(joined)},
    )
    zulu, alpha = _make("zulu", z), _make("alpha", a)

    for index, (tasks, producer) in enumerate(
        (([consumer, zulu, alpha], "zulu"), ([consumer, alpha, zulu], "alpha"))
    ):
        with pytest.raises(ValueError) as info:
            build(tasks, tmp_path / f"state{index}")

        assert str(info.value) == (
            f"Step 'consumer' depends on step '{producer}', which comes after it; add step "
            f"'{producer}' before step 'consumer'."
        )


def test_build_refuses_a_chain_given_out_of_order(tmp_path: Path) -> None:
    """For the chain first -> middle -> last, in which each task reads the file the one before it writes, build([first, last, middle], root) raises ValueError that names 'last' and then 'middle', and build([middle, last, first], root) raises ValueError that names 'middle' and then 'first'."""
    first, middle, last = _chain(tmp_path)

    with pytest.raises(ValueError, match="'last'.*'middle'"):
        build([first, last, middle], tmp_path / "state0")

    with pytest.raises(ValueError, match="'middle'.*'first'"):
        build([middle, last, first], tmp_path / "state1")


def test_build_refuses_a_consumer_before_a_producer_linked_by_a_pickle_node(
    tmp_path: Path,
) -> None:
    """build([consumer, producer], root), where 'consumer' has the input pytask.PickleNode(path=p) and 'producer', given second, has an output node at the same path p, raises ValueError that names 'consumer' and then 'producer', both when the producer's node is a PickleNode and when it is file_node(p)."""
    p = tmp_path / "value.pkl"
    produced: dict[str, PNode] = {"pickle": PickleNode(path=p), "file": file_node(p)}

    for kind, node in produced.items():
        consumer = _task("consumer", _noop, {"value": PickleNode(path=p)})
        producer = _task("producer", _noop, outputs={"out": node})

        with pytest.raises(ValueError, match="'consumer'.*'producer'"):
            build([consumer, producer], tmp_path / f"state_{kind}")


def test_build_refuses_a_consumer_whose_list_input_holds_a_later_tasks_output(
    tmp_path: Path,
) -> None:
    """build([consumer, producer], root), where one input of 'consumer' is a list of two file nodes and 'producer', given second, writes the second file of that list, raises ValueError that names 'consumer' and then 'producer'."""
    a, b = _write(tmp_path / "a", "a"), tmp_path / "b"
    files = cast(PNode, [file_node(a), file_node(b)])
    tasks = [_task("consumer", "true", {"files": files}), _make("producer", b)]

    with pytest.raises(ValueError, match="'consumer'.*'producer'"):
        build(tasks, tmp_path / "state")


def test_a_two_task_cycle_is_left_to_pytask(tmp_path: Path) -> None:
    """build([a, b], root), where a reads y.txt and writes x.txt and b reads x.txt and writes y.txt, raises nothing: the session's exit_code is DAG_FAILED and failure_message(session) contains 'contains cycles'. The same holds for build([b, a], root)."""
    x, y = tmp_path / "x.txt", tmp_path / "y.txt"
    a, b = _copy("a", y, x), _copy("b", x, y)

    for index, tasks in enumerate(([a, b], [b, a])):
        session = build(tasks, tmp_path / f"state{index}")

        assert session.exit_code == ExitCode.DAG_FAILED
        assert "contains cycles" in failure_message(session)


def test_a_three_task_cycle_is_left_to_pytask(tmp_path: Path) -> None:
    """build([c1, c2, c3], root), where c1 reads 3.txt and writes 1.txt, c2 reads 1.txt and writes 2.txt, and c3 reads 2.txt and writes 3.txt, raises nothing: the session's exit_code is DAG_FAILED and failure_message(session) contains 'contains cycles'. The same holds for build([c3, c2, c1], root) and for build([c2, c1, c3], root)."""
    one, two, three = tmp_path / "1.txt", tmp_path / "2.txt", tmp_path / "3.txt"
    c1, c2, c3 = _copy("c1", three, one), _copy("c2", one, two), _copy("c3", two, three)

    for index, tasks in enumerate(([c1, c2, c3], [c3, c2, c1], [c2, c1, c3])):
        session = build(tasks, tmp_path / f"state{index}")

        assert session.exit_code == ExitCode.DAG_FAILED
        assert "contains cycles" in failure_message(session)


def test_a_task_that_reads_its_own_output_is_left_to_pytask(tmp_path: Path) -> None:
    """build([loop], root), where the one task reads and writes the same file, raises nothing: the session's exit_code is DAG_FAILED and failure_message(session) contains 'contains cycles'."""
    file = tmp_path / "loop.txt"

    session = build([_copy("loop", file, file)], tmp_path / "state")

    assert session.exit_code == ExitCode.DAG_FAILED
    assert "contains cycles" in failure_message(session)


def test_two_producers_of_one_node_with_a_reader_between_are_left_to_pytask(
    tmp_path: Path,
) -> None:
    """build([first_writer, reader, second_writer], root), where both writers have an output node at one path p and 'reader', given between them, has an input node at p, raises nothing: the session's exit_code is DAG_FAILED and failure_message(session) contains 'produce the same output'. This holds both when every node is a pytask.PickleNode(path=p) and when every node is file_node(p)."""
    p = tmp_path / "value.pkl"
    kinds: dict[str, Callable[[], PNode]] = {
        "pickle": lambda: PickleNode(path=p),
        "file": lambda: file_node(p),
    }

    for kind, node in kinds.items():
        tasks = [
            _task("first_writer", _noop, outputs={"out": node()}),
            _task("reader", _noop, {"value": node()}),
            _task("second_writer", _noop, outputs={"out": node()}),
        ]

        session = build(tasks, tmp_path / f"state_{kind}")

        assert session.exit_code == ExitCode.DAG_FAILED, kind
        assert "produce the same output" in failure_message(session), kind


def test_build_takes_bare_python_nodes_of_unrelated_tasks_for_one_node(
    tmp_path: Path,
) -> None:
    """For the callable task 'uses_constant', whose one input is PythonNode(name='n', value=3), and the callable task 'captures', whose one output is PythonNode(name='captured') and whose function saves a value to that node, build([uses_constant, captures], root) raises ValueError that names 'uses_constant' and then 'captures', although the two nodes have different names, and build([captures, uses_constant], root) raises nothing and both outcomes are SUCCESS."""
    uses_constant = _task("uses_constant", _noop, {"n": PythonNode(name="n", value=3)})
    captures = _task("captures", _capture, outputs={"captured": PythonNode(name="captured")})

    with pytest.raises(ValueError, match="'uses_constant'.*'captures'"):
        build([uses_constant, captures], tmp_path / "state0")

    tasks = [captures, uses_constant]
    assert outcomes(build(tasks, tmp_path / "state1")) == _every(tasks, TaskOutcome.SUCCESS)


def test_build_accepts_independent_tasks_in_any_order(tmp_path: Path) -> None:
    """Three command tasks that share no file build with every outcome SUCCESS in each of their six orders, each order under its own root."""
    for index, order in enumerate(permutations(("a", "b", "c"))):
        folder = tmp_path / str(index)
        folder.mkdir()
        tasks = [_make(name, folder / name) for name in order]

        result = outcomes(build(tasks, folder / "state"))

        assert result == _every(tasks, TaskOutcome.SUCCESS), order


def test_build_accepts_a_chain_in_dependency_order_with_an_independent_task_between(
    tmp_path: Path,
) -> None:
    """build([first, other, middle, last], root), the chain first -> middle -> last given in dependency order with the independent task 'other' between its links, raises nothing and every outcome is SUCCESS."""
    first, middle, last = _chain(tmp_path)
    tasks = [first, _make("other", tmp_path / "other"), middle, last]

    assert outcomes(build(tasks, tmp_path / "state")) == _every(tasks, TaskOutcome.SUCCESS)


def test_build_accepts_a_task_that_reads_a_file_no_task_produces(tmp_path: Path) -> None:
    """build([reader, other], root), where 'reader', given first, reads an existing file that no task writes and 'other' is independent, raises nothing and both outcomes are SUCCESS."""
    raw = _write(tmp_path / "raw", "x")
    tasks = [_copy("reader", raw, tmp_path / "copy"), _make("other", tmp_path / "other")]

    assert outcomes(build(tasks, tmp_path / "state")) == _every(tasks, TaskOutcome.SUCCESS)


def test_reports_in_task_order_sorts_the_reports_and_leaves_the_session_as_it_was(
    tmp_path: Path,
) -> None:
    """After a local build of the independent command tasks zeta, alpha, mike, bravo, yankee, charlie, xray, delta, given in that order, with session.execution_reports then reversed in place, [report.task.name for report in reports_in_task_order(session)] is that order of names; the result is a new list, and session.execution_reports still holds the same reports in the reversed order."""
    session = _built_eight(tmp_path)
    before = list(session.execution_reports)

    ordered = reports_in_task_order(session)

    assert [report.task.name for report in ordered] == list(EIGHT)
    assert ordered is not session.execution_reports
    assert len(session.execution_reports) == len(before)
    assert all(now is was for now, was in zip(session.execution_reports, before))


def test_reports_in_task_order_has_no_entry_for_a_task_without_a_report(
    tmp_path: Path,
) -> None:
    """After a local build of the independent command tasks zeta, alpha, mike, given in that order, with the report of 'alpha' removed from session.execution_reports, reports_in_task_order(session) names zeta and then mike."""
    tasks = [_make(name, tmp_path / name) for name in ("zeta", "alpha", "mike")]
    session = build(tasks, tmp_path / "state")
    session.execution_reports[:] = [
        report for report in session.execution_reports if report.task.name != "alpha"
    ]

    ordered = reports_in_task_order(session)

    assert [report.task.name for report in ordered] == ["zeta", "mike"]


def test_outcomes_are_in_task_order(tmp_path: Path) -> None:
    """After a local build of the independent command tasks zeta, alpha, mike, bravo, yankee, charlie, xray, delta, given in that order, with session.execution_reports then reversed in place, list(outcomes(session)) is that order of names."""
    session = _built_eight(tmp_path)

    assert list(outcomes(session)) == list(EIGHT)


def test_failure_message_lists_failed_steps_in_task_order(tmp_path: Path) -> None:
    """After a local build of the independent command tasks zeta, alpha, mike, bravo, yankee, charlie, xray, delta, given in that order, in which alpha, mike, yankee and delta run 'exit 1', with session.execution_reports then reversed in place, the lines of failure_message(session) that start with 'Step ' name alpha, mike, yankee, delta in that order."""
    failing = ("alpha", "mike", "yankee", "delta")
    session = _built_eight(tmp_path, failing)

    lines = [
        line for line in failure_message(session).splitlines() if line.startswith("Step ")
    ]

    assert [line.split("'")[1] for line in lines] == list(failing), lines


def test_failure_message_of_a_built_session_with_no_failed_step_is_the_exit_code_name(
    tmp_path: Path,
) -> None:
    """For the session of a local build of two tasks that both succeed, whose exit_code is then set to ExitCode.FAILED, failure_message(session) is exactly 'FAILED'."""
    tasks = [_make(name, tmp_path / name) for name in ("a", "b")]
    session = build(tasks, tmp_path / "state")
    assert outcomes(session) == _every(tasks, TaskOutcome.SUCCESS)

    session.exit_code = ExitCode.FAILED

    assert failure_message(session) == "FAILED"


# check_task_order (MIC-7818)

_CYCLE_START = "The DAG contains cycles"
"""How pytask's description of a cycle starts."""


def _checked(tasks: list[Task], folder: Path) -> ValueError | None:
    """Return the ValueError check_task_order raises for ``tasks``, or ``None``.

    The check runs with ``folder`` as the working directory, and the function asserts
    that nothing under ``folder`` changed.
    """
    before = snapshot_files(folder)
    error: ValueError | None = None
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(folder)
        try:
            check_task_order(tasks)
        except ValueError as raised:
            error = raised
    assert changed_files(before, snapshot_files(folder)) == [], [t.name for t in tasks]
    return error


def _two_task_cycle(folder: Path) -> tuple[Task, Task]:
    """Build cycle_alpha, which reads y.txt and writes x.txt, and cycle_bravo, the reverse."""
    x, y = folder / "x.txt", folder / "y.txt"
    return _copy("cycle_alpha", y, x), _copy("cycle_bravo", x, y)


def test_check_task_order_accepts_tasks_in_dependency_order(tmp_path: Path) -> None:
    """Tasks in dependency order, and tasks that do not depend on each other in any order, raise nothing, and nothing is written under tmp_path."""
    first, middle, last = _chain(tmp_path)
    other = _make("other", tmp_path / "other")
    raw = _write(tmp_path / "raw", "x")
    orders: list[list[Task]] = [
        [first, middle, last],
        [first, other, middle, last],
        [_copy("reader", raw, tmp_path / "copy"), other],
    ]
    orders.extend(
        [_make(name, tmp_path / name) for name in order]
        for order in permutations(("a", "b", "c"))
    )

    for tasks in orders:
        assert _checked(tasks, tmp_path) is None, [task.name for task in tasks]


def test_check_task_order_refuses_a_task_before_its_producer_with_builds_message(
    tmp_path: Path,
) -> None:
    """A consumer listed before its producer raises ValueError with exactly the message build gives for the same tasks, and nothing is written."""
    made, copied = tmp_path / "made", tmp_path / "copied"
    first, middle, last = _chain(tmp_path / "chain")
    a, b = tmp_path / "a", tmp_path / "b"
    cases: list[list[Task]] = [
        [_copy("consumer", made, copied), _make("producer", made)],
        [first, last, middle],
        [middle, last, first],
        [
            _copy("reads_b", b, tmp_path / "b_copy"),
            _copy("reads_a", a, tmp_path / "a_copy"),
            _make("makes_a", a),
            _make("makes_b", b),
        ],
    ]

    errors = [_checked(tasks, tmp_path) for tasks in cases]

    assert str(errors[0]) == (
        "Step 'consumer' depends on step 'producer', which comes after it; add step "
        "'producer' before step 'consumer'."
    )
    for index, (tasks, error) in enumerate(zip(cases, errors)):
        names = [task.name for task in tasks]
        assert error is not None, names
        with pytest.raises(ValueError) as built:
            build(tasks, tmp_path / f"state{index}")
        assert str(error) == str(built.value), names


def test_check_task_order_refuses_a_cycle_with_pytasks_description(tmp_path: Path) -> None:
    """Two tasks that each read the other's output, and a task that reads its own output, raise ValueError whose message starts 'The DAG contains cycles' and names each task in the cycle; nothing is written."""
    alpha, bravo = _two_task_cycle(tmp_path)
    looped = tmp_path / "loop.txt"
    pair = ("cycle_alpha", "cycle_bravo", "x.txt", "y.txt")
    cases: list[tuple[list[Task], tuple[str, ...]]] = [
        ([alpha, bravo], pair),
        ([bravo, alpha], pair),
        ([_copy("self_loop", looped, looped)], ("self_loop", "loop.txt")),
    ]

    for tasks, named in cases:
        error = _checked(tasks, tmp_path)

        assert error is not None, [task.name for task in tasks]
        message = str(error)
        assert message.startswith(_CYCLE_START), message
        for name in named:
            assert name in message, (name, message)


def test_check_task_order_reports_an_order_error_before_a_cycle(tmp_path: Path) -> None:
    """With a cycle and, elsewhere, a consumer listed before its producer, the error is the order error for 'consumer', as build gives it, and nothing is written."""
    alpha, bravo = _two_task_cycle(tmp_path)
    made = tmp_path / "made"
    consumer = _copy("consumer", made, tmp_path / "copied")
    producer = _make("producer", made)

    for tasks in ([consumer, producer, alpha, bravo], [alpha, consumer, bravo, producer]):
        error = _checked(tasks, tmp_path)

        assert str(error) == (
            "Step 'consumer' depends on step 'producer', which comes after it; add step "
            "'producer' before step 'consumer'."
        ), [task.name for task in tasks]


class _UnsignedNode(_VersionNode):
    """In-memory node whose ``signature`` raises, so pytask cannot build a graph with it."""

    @property
    def signature(self) -> str:
        raise RuntimeError("this node has no signature")


def test_check_task_order_accepts_tasks_pytask_cannot_build_a_graph_of(
    tmp_path: Path,
) -> None:
    """check_task_order returns without error, and writes nothing, for tasks of which pytask cannot build a graph: a task whose input node's signature raises, alone and with a consumer listed before its producer."""
    unsigned = _task("unsigned", _noop, {"value": _UnsignedNode("value")})
    made = tmp_path / "made"
    consumer = _copy("consumer", made, tmp_path / "copied")
    producer = _make("producer", made)

    for tasks in ([unsigned], [unsigned, consumer, producer]):
        assert _checked(tasks, tmp_path) is None, [task.name for task in tasks]
