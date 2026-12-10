"""Tests of the backend state of a script step: interpreter paths, the template in the parameters node, and the command dependency."""

import json
import os
import shlex
import site
import subprocess
import sys
import sysconfig
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

from tests.backend.script_helpers import (
    ENV_EDITABLE,
    ENV_MODULE,
    Environment,
    counting_python,
    make_environment,
    starts,
)
from tests.backend.test_code_identity import _write
from vivarium.dagger.backend.build import COMMAND_KEY, to_pytask_task
from vivarium.dagger.backend.code_identity import (
    CodeIdentityNode,
    code_part,
    interpreter_paths,
)
from vivarium.dagger.backend.nodes import file_node, parameters_node
from vivarium.dagger.backend.task import Task
from vivarium.dagger.harness import Perturbed

_TEMPLATE = "python {__script__} {source} {out} --location {location}"
"""The command template of the parameters tests."""

_INPUTS = {"source": "repo:raw.csv"}
"""The saved names of the inputs of the step of the parameters tests."""

_OUTPUTS = {"out": "out:run1/result.txt"}
"""The saved names of the products of the step of the parameters tests."""

_Value = str | int | float | bool | None


def _parameters_state(template: str, value: _Value) -> str:
    """Return the parameters state of a step with ``template`` and the one ``value``."""
    node = parameters_node(
        "run",
        inputs=_INPUTS,
        outputs=_OUTPUTS,
        template=template,
        values={"location": value},
    )
    return node.state()


@pytest.fixture(scope="module")
def environment(tmp_path_factory: pytest.TempPathFactory) -> Environment:
    """Make one second virtual environment for the tests of this module."""
    return make_environment(tmp_path_factory.mktemp("script_state"))


def _resolved(directories: Iterable[str]) -> set[str]:
    """Return each of ``directories`` with its symlinks resolved."""
    return {os.path.realpath(directory) for directory in directories}


def _script_node(script: Path, repo: Path, interpreter: Path | None) -> CodeIdentityNode:
    """Return the code identity node of a step that runs ``script`` with ``interpreter``."""
    return CodeIdentityNode(
        name="run::code",
        start=script,
        repository_root=repo,
        search_first=script.parent,
        interpreter=interpreter,
    )


@pytest.mark.parametrize("safe_path", [False, True], ids=["plain", "safe_path"])
def test_interpreter_paths_of_this_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, safe_path: bool
) -> None:
    """interpreter_paths(sys.executable) returns the search path that this Python reports as sys.path without its first entry, and installed directories that hold this Python's resolved standard library directory and each of its site-packages directories. With PYTHONSAFEPATH=1 the search path is this Python's whole sys.path when its first entry is not the empty string."""
    python: Path | str = sys.executable
    if safe_path:
        monkeypatch.setenv("PYTHONSAFEPATH", "1")
        # A path that no test has asked, since an answer is kept for the process.
        python = counting_python(tmp_path / "bin" / "python", tmp_path / "starts.log")
    reported = subprocess.run(
        [sys.executable, "-c", "import json, sys; print(json.dumps(sys.path))"],
        capture_output=True,
        text=True,
        check=True,
    )
    whole: list[str] = json.loads(reported.stdout)

    paths = interpreter_paths(python)

    assert paths is not None
    assert list(paths.search_path) == (whole if safe_path and whole[0] else whole[1:])
    expected = _resolved([sysconfig.get_paths()["stdlib"], *site.getsitepackages()])
    assert expected <= _resolved(paths.installed), paths.installed


def test_interpreter_paths_of_another_environment(environment: Environment) -> None:
    """For a virtual environment made in tmp_path, interpreter_paths of its python returns that environment's site-packages directory among the installed directories and on the search path."""
    paths = interpreter_paths(environment.python)

    assert paths is not None
    [site_packages] = _resolved([str(environment.site)])
    assert site_packages in _resolved(paths.installed), paths.installed
    assert site_packages in _resolved(paths.search_path), paths.search_path


def test_interpreter_paths_asks_once_for_each_python(tmp_path: Path) -> None:
    """Two calls of interpreter_paths with one python start that python once (counted through a wrapper script that appends a line to a file each time it runs) and return equal results."""
    log = tmp_path / "starts.log"
    python = counting_python(tmp_path / "bin" / "python", log)

    first = interpreter_paths(python)
    second = interpreter_paths(python)

    assert first is not None
    assert second == first
    assert starts(log) == 1


@pytest.mark.parametrize(
    "content, mode",
    [
        (None, 0),
        ("#!/bin/sh\nexit 0\n", 0o644),
        ("#!/bin/sh\nexit 1\n", 0o755),
        ("#!/bin/sh\necho not the answer\n", 0o755),
    ],
    ids=["missing", "not_executable", "exits_with_one", "other_text"],
)
def test_interpreter_paths_of_a_python_that_cannot_be_asked_is_none(
    tmp_path: Path, content: str | None, mode: int
) -> None:
    """interpreter_paths returns None, and does not raise, for a path that does not exist, a file that is not executable, an executable that exits with status 1, and one that prints text that is not the expected answer. The failure is not kept: after a working python is put at that path, the next call returns its paths."""
    python = tmp_path / "bin" / "python"
    if content is not None:
        python.parent.mkdir()
        python.write_text(content)
        python.chmod(mode)

    failed = interpreter_paths(python)
    counting_python(python, tmp_path / "starts.log")
    answered = interpreter_paths(python)

    assert failed is None
    assert answered is not None
    assert answered.search_path


def test_interpreter_paths_of_a_python_that_does_not_answer_in_time_is_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With subprocess.run in code_identity raising subprocess.TimeoutExpired, interpreter_paths returns None and does not raise."""
    python = counting_python(tmp_path / "bin" / "python", tmp_path / "starts.log")

    def expire(*args: Any, **kwargs: Any) -> None:
        """Raise as subprocess.run does when the process does not end in time."""
        raise subprocess.TimeoutExpired(cmd=str(python), timeout=1)

    monkeypatch.setattr("vivarium.dagger.backend.code_identity.subprocess.run", expire)

    assert interpreter_paths(python) is None


def test_interpreter_paths_runs_no_module_of_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Called in a current directory that holds json.py, site.py and sysconfig.py, each of which writes a marker file when it is imported, interpreter_paths of a python that no call has asked returns paths and no marker file is written."""
    python = counting_python(tmp_path / "bin" / "python", tmp_path / "starts.log")
    names = ("json", "site", "sysconfig")
    markers = {name: tmp_path / f"{name}_was_imported" for name in names}
    modules = {
        f"{name}.py": f"open({str(marker)!r}, 'w').close()\n"
        for name, marker in markers.items()
    }
    monkeypatch.chdir(_write(tmp_path / "current", modules))

    paths = interpreter_paths(python)

    assert paths is not None
    assert paths.search_path
    assert [name for name, marker in markers.items() if marker.exists()] == []


@pytest.mark.parametrize("where", ["outside", "inside"])
def test_code_part_takes_installed_directories(tmp_path: Path, where: str) -> None:
    """With a search path that holds a directory outside the repository root, code_part of a file that imports a module from that directory is not established; with that directory given in `installed`, the part is established and does not list that module's file. A directory inside the repository root that is given in `installed` is installed code too: without it the part lists the module, and with it the part does not."""
    repo = _write(tmp_path / "repo", {"ss_taken_main.py": "import ss_taken_other\n"})
    base = tmp_path / "outside" if where == "outside" else repo / "vendored"
    directory = _write(base, {"ss_taken_other.py": "VALUE = 1\n"})
    start, search_path = repo / "ss_taken_main.py", [str(repo), str(directory)]

    plain = code_part(start, repo, search_path)
    with_installed = code_part(start, repo, search_path, installed=[str(directory)])

    if where == "outside":
        assert not plain.established
    else:
        assert set(plain.files) == {"ss_taken_main.py", "vendored/ss_taken_other.py"}
    assert with_installed.established, with_installed.reason
    assert set(with_installed.files) == {"ss_taken_main.py"}


def test_a_script_is_followed_with_its_directory_first(tmp_path: Path) -> None:
    """A CodeIdentityNode whose start is a script in a directory with no __init__.py and whose search_first is that directory has an established state that changes when a module the script imports by bare name from that directory changes, and does not change when an unrelated file in the repository changes."""
    repo = _write(
        tmp_path / "repo",
        {
            "scripts/ss_first_run.py": "import ss_first_helper\n",
            "scripts/ss_first_helper.py": "VALUE = 1\n",
            "ss_first_unrelated.py": "VALUE = 1\n",
        },
    ).resolve()
    node = _script_node(repo / "scripts" / "ss_first_run.py", repo, None)

    first, again = node.state(), node.state()
    (repo / "ss_first_unrelated.py").write_text("VALUE = 2\n")
    after_unrelated = node.state()
    (repo / "scripts" / "ss_first_helper.py").write_text("VALUE = 2\n")
    after_helper, after_helper_again = node.state(), node.state()

    assert again == first
    assert after_unrelated == first
    assert after_helper != first
    assert after_helper_again == after_helper


def test_a_node_with_an_interpreter_uses_that_interpreters_paths(
    tmp_path: Path, environment: Environment
) -> None:
    """A CodeIdentityNode with interpreter set to the python of a second virtual environment, for a script that imports a package installed only in that environment, has an established state, which changes with the module that the environment installs editable; the same node with no interpreter finds neither module, so its state is established and does not change with that module."""
    imports = f"import {ENV_EDITABLE}\nimport {ENV_MODULE}\n"
    repo = _write(tmp_path / "repo", {"scripts/ss_env_run.py": imports}).resolve()
    script = repo / "scripts" / "ss_env_run.py"
    with_interpreter = _script_node(script, repo, environment.python)
    plain = _script_node(script, repo, None)

    first, again = with_interpreter.state(), with_interpreter.state()
    plain_first, plain_again = plain.state(), plain.state()
    with Perturbed(environment.editable, b"VALUE = 2\n"):
        edited, edited_again = with_interpreter.state(), with_interpreter.state()
        plain_edited = plain.state()

    assert again == first
    # The module that the environment installs editable is first-party code there.
    assert edited != first
    assert edited_again == edited
    assert plain_again == plain_first
    assert plain_edited == plain_first


def test_a_node_whose_interpreter_cannot_be_asked_is_not_established(tmp_path: Path) -> None:
    """A CodeIdentityNode whose interpreter is a path that does not exist returns a new state on every call, and explain() names the interpreter. The reason also gives a cause: it is another text when a file that exits with status 1 is at that path."""
    repo = _write(tmp_path / "repo", {"scripts/ss_unasked_run.py": "VALUE = 1\n"}).resolve()
    interpreter = tmp_path.resolve() / "no_env" / "bin" / "python"
    node = _script_node(repo / "scripts" / "ss_unasked_run.py", repo, interpreter)

    first, second = node.state(), node.state()
    missing = node.explain()
    _write(interpreter.parent, {interpreter.name: "#!/bin/sh\nexit 1\n"})
    interpreter.chmod(0o755)
    failing = node.explain()

    assert first and second
    assert first != second
    for reasons in (missing, failing):
        assert any(str(interpreter) in reason for reason in reasons), reasons
    assert missing != failing


def test_the_parameters_text_holds_the_template_and_the_values() -> None:
    """parameters_node with a template and values returns text whose JSON holds 'template' equal to the template and 'values' equal to the values and 'env' equal to the env as written (null when none), beside 'inputs' and 'outputs'; with template None the text has only 'inputs' and 'outputs'."""
    values: dict[str, _Value] = {"location": "Kenya", "draws": 3, "dry": False, "seed": None}
    files = {"inputs": _INPUTS, "outputs": _OUTPUTS}

    scripted = parameters_node(
        "run", inputs=_INPUTS, outputs=_OUTPUTS, template=_TEMPLATE, values=values
    )
    in_an_env = parameters_node(
        "run",
        inputs=_INPUTS,
        outputs=_OUTPUTS,
        template=_TEMPLATE,
        values=values,
        env="model",
    )
    plain = parameters_node("run", inputs=_INPUTS, outputs=_OUTPUTS)

    held = {**files, "template": _TEMPLATE, "values": values}
    assert json.loads(scripted.text) == {**held, "env": None}
    assert json.loads(in_an_env.text) == {**held, "env": "model"}
    assert json.loads(plain.text) == files


def test_values_of_different_types_give_different_states() -> None:
    """The values 1, 1.0, True, '1' and None under one name give five different parameters states, and a changed template gives another state."""
    values: list[_Value] = [1, 1.0, True, "1", None]

    states = [_parameters_state(_TEMPLATE, value) for value in values]
    changed = _parameters_state(f"{_TEMPLATE} --verbose", 1)

    assert len(set(states)) == len(values)
    assert changed not in states


@pytest.mark.parametrize(
    "compare, compared",
    [(None, True), (True, True), (False, False)],
    ids=["default", "compared", "not_compared"],
)
def test_a_task_that_does_not_compare_its_command_has_no_command_dependency(
    tmp_path: Path, compare: bool | None, compared: bool
) -> None:
    """to_pytask_task of a command task with compare_command False gives a pytask task with no dependency under COMMAND_KEY, and with compare_command True (the default) gives one; in both cases the task runs the command."""
    product = tmp_path / "product.txt"
    task = Task(
        name="run",
        run=f"printf ran > {shlex.quote(str(product))}",
        inputs={},
        outputs={"out": file_node(product)},
        resources={},
        env=None,
    )
    if compare is not None:
        task.compare_command = compare

    converted = to_pytask_task(task)
    converted.function()

    assert (COMMAND_KEY in converted.depends_on) == compared
    assert product.read_text() == "ran"
