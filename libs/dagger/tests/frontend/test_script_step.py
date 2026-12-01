"""Tests of command steps that name their script."""

import hashlib
import json
import shlex
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from pytask import TaskOutcome

from tests.backend.script_helpers import (
    ENV_EDITABLE,
    ENV_MODULE,
    Environment,
    counting_python,
    make_environment,
    starts,
)
from tests.frontend.conftest import ImportFrom
from tests.frontend.pipelines import planned_step, would_run
from tests.frontend.test_cli import _EXAMPLE_STEPS, _copy_command_example
from tests.frontend.test_command_step import _make_env
from tests.frontend.test_file_states import (
    _PROJECT,
    _holding,
    _saved_strings,
    _through_fake_jobmon,
)
from tests.frontend.test_python_step_code_identity import _write
from tests.frontend.test_step_parameters import _assert_parameters_rerun
from tests.frontend.test_step_triggers import _code_reason, _line_of
from vivarium.dagger.backend.build import COMMAND_KEY, to_pytask_task
from vivarium.dagger.backend.code_identity import CONSTRUCTS, CodeIdentityNode
from vivarium.dagger.backend.nodes import ParametersNode
from vivarium.dagger.bridge.execute import PAYLOAD_SUFFIX
from vivarium.dagger.frontend import PipelineError, preview, run
from vivarium.dagger.frontend.builder import Pipeline, freeze
from vivarium.dagger.frontend.command_step import SCRIPT_TOKEN
from vivarium.dagger.harness import FakeJobmon, Perturbed

_RUN_NAME = "run1"
"""The run name of every pipeline here."""

_PYTHON = shlex.quote(sys.executable)
"""The Python of the tests, as a command template names it."""

_COMMAND = f"{_PYTHON} {{{SCRIPT_TOKEN}}} {{source}} {{out}}"
"""A template that runs the script with the Python of the tests, the input and the product."""

_ENV_COMMAND = f"python {{{SCRIPT_TOKEN}}} {{source}} {{out}}"
"""A template that runs the script with the python of the step's environment."""

_LOCATED = f"{_COMMAND} --location {{location}}"
"""The template of a step with the parameter 'location'."""

_SCRIPT = """\
import json
import sys


def main(arguments):
    with open(arguments[2], "w") as product:
        json.dump(arguments, product)


if __name__ == "__main__":
    main(sys.argv)
"""
"""A script that writes its ``sys.argv`` to its second argument as JSON."""

_QUOTED = 'Cote d\'Ivoire, the "west"  coast'
"""A parameter value with spaces, a single quote and a double quote."""

_SUCCESS = TaskOutcome.SUCCESS

_SKIPPED = TaskOutcome.SKIP_UNCHANGED

_PROCESS = 'import subprocess\n\nsubprocess.run([sys.executable, "-c", "pass"], check=True)\n'
"""Lines that start a process, to put after :data:`_SCRIPT`."""

_SYS_PATH = 'sys.path.insert(0, ".")\n'
"""A line that changes ``sys.path``, to put after :data:`_SCRIPT`."""


@dataclass(frozen=True)
class _Repository:
    """A repository with the root input 'data/raw.csv', whose scripts no other test names."""

    root: Path
    """The repository's resolved root."""
    prefix: str
    """The start of the name of each script."""

    def add(self, name: str, text: str = _SCRIPT) -> str:
        """Write ``text`` to the script ``name``; return its path relative to the root."""
        relative = f"scripts/{self.prefix}_{name}.py"
        _write(self.root, {relative: text})
        return relative


def _repository(root: Path, prefix: str) -> _Repository:
    """Write a repository at ``root`` whose scripts start with ``prefix``."""
    _write(root, {"data/raw.csv": "n\n1\n"})
    return _Repository(root.resolve(), prefix)


@pytest.fixture
def repo(tmp_path: Path, request: pytest.FixtureRequest) -> _Repository:
    """Write a repository in 'repo' whose script names hold a hash of the test's name."""
    digest = hashlib.sha1(request.node.name.encode()).hexdigest()[:8]
    return _repository(tmp_path / "repo", f"ss_{digest}")


@pytest.fixture(scope="module")
def environment(tmp_path_factory: pytest.TempPathFactory) -> Environment:
    """Make one second virtual environment for the tests of this module."""
    return make_environment(tmp_path_factory.mktemp("script_step"))


@pytest.fixture(scope="module")
def other_environment(tmp_path_factory: pytest.TempPathFactory) -> Environment:
    """Make one third virtual environment for the tests of this module."""
    return make_environment(tmp_path_factory.mktemp("script_step_other"))


def _pipeline(
    repo: _Repository, base: Path, out: str = "out", rooted: bool = True
) -> Pipeline:
    """Return a pipeline with no step on ``base / out``, with the root input 'raw.csv'."""
    return Pipeline(
        base / out,
        _RUN_NAME,
        root_inputs={"raw.csv": repo.root / "data" / "raw.csv"},
        repository_root=repo.root if rooted else None,
    )


def _add(
    pipeline: Pipeline,
    script: str | None,
    name: str = "run",
    command: str = _COMMAND,
    **arguments: Any,
) -> None:
    """Add the step ``name``, which reads 'raw.csv' as 'source' and writes '<name>.json'."""
    pipeline.add_command_step(
        command,
        script=script,
        inputs={"source": "raw.csv"},
        outputs={"out": f"{name}.json"},
        name=name,
        **arguments,
    )


def _one_step(
    repo: _Repository,
    base: Path,
    script: str | None,
    command: str = _COMMAND,
    out: str = "out",
    **arguments: Any,
) -> Pipeline:
    """Return a pipeline on ``base / out`` of the one step 'run'."""
    pipeline = _pipeline(repo, base, out)
    _add(pipeline, script, command=command, **arguments)
    return pipeline


def _two_steps(repo: _Repository, base: Path, first: str, second: str) -> Pipeline:
    """Return a pipeline of the steps 'first' and 'second', each with its own script."""
    pipeline = _pipeline(repo, base)
    _add(pipeline, first, "first")
    _add(pipeline, second, "second")
    return pipeline


def _located(repo: _Repository, base: Path, script: str, location: str) -> Pipeline:
    """Return a pipeline of 'first', with the location ``location``, and 'second'."""
    pipeline = _pipeline(repo, base)
    _add(pipeline, script, "first", _LOCATED, parameters={"location": location})
    _add(pipeline, script, "second", _LOCATED, parameters={"location": "Chad"})
    return pipeline


def _build(pipeline: Pipeline, jobmon: bool = False) -> dict[str, TaskOutcome]:
    """Build ``pipeline``, through FakeJobmon with ``jobmon``."""
    if not jobmon:
        return run(pipeline)
    with FakeJobmon():
        return run(pipeline, jobmon=True, jobmon_resources=dict(_PROJECT))


def _arguments(pipeline: Pipeline, name: str = "run") -> list[str]:
    """Return the ``sys.argv`` that the script of the step ``name`` wrote to its product."""
    product = pipeline.output_root / pipeline.run_name / f"{name}.json"
    arguments: list[str] = json.loads(product.read_text())
    return arguments


def _refused(
    pipeline: Pipeline, script: str | None, command: str, fragment: str, **arguments: Any
) -> None:
    """Assert that adding the step 'run' raises a ValueError that holds the step's name
    and ``fragment``."""
    with pytest.raises(ValueError) as info:
        _add(pipeline, script, command=command, **arguments)
    message = str(info.value)
    assert "'run'" in message, message
    assert fragment in message, message


def _states(pipeline: Pipeline) -> dict[str, tuple[str | None, str | None]]:
    """Return the parameters state and the code identity state of each step."""
    states: dict[str, tuple[str | None, str | None]] = {}
    for task in freeze(pipeline).tasks:
        assert task.parameters is not None and task.code_id is not None
        states[task.name] = (task.parameters.state(), task.code_id.state())
    return states


@pytest.mark.parametrize(
    "directory, name", [("repo", "run"), ("the repo", "it's run")], ids=["plain", "spaced"]
)
def test_the_command_that_runs_holds_the_scripts_absolute_path_and_each_value(
    tmp_path: Path, repo: _Repository, directory: str, name: str
) -> None:
    """A script step whose template is 'python {__script__} {source} {out} --location {location} --draws {draws}' runs its script with the script's absolute path, and a script that writes its arguments to its product shows each parameter value where the template names it; also for a repository directory whose name holds a space and a script whose name holds a space and a single quote."""
    repo = _repository(tmp_path / directory, repo.prefix)
    script = repo.add(name)
    command = f"{_LOCATED} --draws {{draws}}"
    values = {"location": "Kenya", "draws": 3}
    pipeline = _one_step(repo, tmp_path, script, command, parameters=values)

    built = run(pipeline)

    assert built == {"run": _SUCCESS}
    assert _arguments(pipeline) == [
        str(repo.root / script),
        str(repo.root / "data" / "raw.csv"),
        str(pipeline.output_root / _RUN_NAME / "run.json"),
        "--location",
        "Kenya",
        "--draws",
        "3",
    ]


@pytest.mark.parametrize(
    "value, received",
    [
        (_QUOTED, _QUOTED),
        (True, "True"),
        (False, "False"),
        (0, "0"),
        (1.5, "1.5"),
        (None, "None"),
        ("", ""),
    ],
    ids=["quoted", "true", "false", "zero", "float", "none", "empty"],
)
def test_a_value_with_spaces_and_quotes_reaches_the_script_as_one_argument(
    tmp_path: Path, repo: _Repository, value: str | int | float | bool | None, received: str
) -> None:
    """A parameter value that holds spaces, a single quote and a double quote reaches the script as exactly one argument with those characters; True, False, 0, 1.5 and None reach it as 'True', 'False', '0', '1.5' and 'None', and the empty string as one empty argument."""
    pipeline = _one_step(
        repo, tmp_path, repo.add("run"), _LOCATED, parameters={"location": value}
    )

    built = run(pipeline)

    assert built == {"run": _SUCCESS}
    assert _arguments(pipeline)[3:] == ["--location", received]


@pytest.mark.parametrize("jobmon", [False, True], ids=["local", "bridged"])
def test_a_second_build_with_no_change_runs_no_script_step(
    tmp_path: Path, repo: _Repository, monkeypatch: pytest.MonkeyPatch, jobmon: bool
) -> None:
    """Two builds of a pipeline with a script step, with nothing changed between them: the second reports SKIP_UNCHANGED for the step, in process and through FakeJobmon."""
    pipeline = _one_step(repo, tmp_path, repo.add("run"))
    if jobmon:
        _through_fake_jobmon(monkeypatch)

    first = _build(pipeline, jobmon)
    second = _build(pipeline, jobmon)

    assert first == {"run": _SUCCESS}
    assert second == {"run": _SKIPPED}


@pytest.mark.parametrize("linked", [False, True], ids=["direct", "through_a_link"])
def test_an_edit_to_the_script_reruns_its_step_and_a_comment_does_not(
    tmp_path: Path, repo: _Repository, linked: bool
) -> None:
    """After a code edit in the script the next build runs its step; after only a comment is added to the script the next build skips it. The same holds for a script given as a link inside the repository root to a file inside it, when the link's target is edited."""
    script = repo.add("run")
    if linked:
        target, script = script, f"scripts/{repo.prefix}_link.py"
        (repo.root / script).symlink_to(repo.root / target)
    pipeline = _one_step(repo, tmp_path, script)

    built = run(pipeline)
    repo.add("run", f"{_SCRIPT}\nEDITED = True\n")
    edited = run(pipeline)
    repo.add("run", f"{_SCRIPT}\nEDITED = True\n# A comment.\n")
    commented = run(pipeline)

    assert built == {"run": _SUCCESS}
    assert edited == {"run": _SUCCESS}
    assert commented == {"run": _SKIPPED}


def test_an_edit_to_a_helper_reruns_only_the_steps_whose_script_imports_it(
    tmp_path: Path, repo: _Repository
) -> None:
    """With two script steps whose scripts are in one directory, an edit to a module that the first script imports by bare name re-runs the first step and not the second, and an edit to a file that neither script imports re-runs nothing."""
    first = repo.add("first", f"import {repo.prefix}_helper\n{_SCRIPT}")
    second = repo.add("second")
    repo.add("helper", "VALUE = 1\n")
    repo.add("unused", "VALUE = 1\n")
    pipeline = _two_steps(repo, tmp_path, first, second)

    built = run(pipeline)
    repo.add("helper", "VALUE = 2\n")
    after_helper = run(pipeline)
    repo.add("unused", "VALUE = 2\n")
    after_unused = run(pipeline)

    assert built == {"first": _SUCCESS, "second": _SUCCESS}
    assert after_helper == {"first": _SUCCESS, "second": _SKIPPED}
    assert after_unused == {"first": _SKIPPED, "second": _SKIPPED}


def test_a_changed_parameter_value_reruns_only_its_step(
    tmp_path: Path, repo: _Repository
) -> None:
    """With two script steps, changing one parameter value of the first re-runs the first and not the second, and the preview's reason for the first reads: parameters of '<step>' changed."""
    script = repo.add("run")
    original = _located(repo, tmp_path, script, "Kenya")
    changed = _located(repo, tmp_path, script, "Mali")

    built, unchanged = run(original), run(original)
    plan = preview(changed)
    rebuilt = run(changed)

    assert built == {"first": _SUCCESS, "second": _SUCCESS}
    assert unchanged == {"first": _SKIPPED, "second": _SKIPPED}
    reasons = [str(reason) for reason in planned_step(plan, "first").reasons]
    assert "parameters of 'first' changed" in reasons, reasons
    assert would_run(plan) == {"first"}
    assert rebuilt == {"first": _SUCCESS, "second": _SKIPPED}


@pytest.mark.parametrize("change", ["template", "env"])
def test_a_changed_template_reruns_the_step(
    tmp_path: Path,
    repo: _Repository,
    environment: Environment,
    other_environment: Environment,
    change: str,
) -> None:
    """Adding a flag to a script step's command template re-runs the step, with the preview reason: parameters of '<step>' changed. So does changing the step's env from one environment to another, and the parameters node holds the env as written under 'env'."""
    script = repo.add("run")
    env = str(environment.prefix)
    command = f"{_ENV_COMMAND} --verbose" if change == "template" else _ENV_COMMAND
    other = env if change == "template" else str(other_environment.prefix)
    original = _one_step(repo, tmp_path, script, _ENV_COMMAND, env=env)
    changed = _one_step(repo, tmp_path, script, command, env=other)
    [task] = freeze(original).tasks

    _assert_parameters_rerun(original, changed, "run")

    assert isinstance(task.parameters, ParametersNode)
    assert json.loads(task.parameters.text)["env"] == env


def test_the_state_is_equal_from_two_checkouts_into_two_output_roots(
    tmp_path: Path, repo: _Repository
) -> None:
    """The same definition with a script step, in two copies of a repository at different paths and into two output roots, gives equal parameters states and equal code identity states."""
    twin = _repository(tmp_path / "analyst_two", repo.prefix)
    for checkout in (repo, twin):
        script = checkout.add("run", f"import {repo.prefix}_helper\n{_SCRIPT}")
        checkout.add("helper", "VALUE = 1\n")
    values = {"location": "Kenya"}

    from_the_first = _states(
        _one_step(repo, tmp_path, script, _LOCATED, "out_one", parameters=values)
    )
    from_the_second = _states(
        _one_step(twin, tmp_path, script, _LOCATED, "out_two", parameters=values)
    )

    assert set(from_the_first) == {"run"}
    assert from_the_second == from_the_first


def test_the_rendered_command_is_not_compared_and_is_still_sent_to_the_node(
    tmp_path: Path, repo: _Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A script step's frozen task has no command dependency, a second checkout at another path with equal files previews nothing to run after a build from the first, and the payload that the bridge writes for the step holds the rendered command with the script's absolute path."""
    twin = _repository(tmp_path / "analyst_two", repo.prefix)
    script = repo.add("run")
    twin.add("run")
    pipeline = _one_step(repo, tmp_path, script)
    [task] = freeze(pipeline).tasks
    _through_fake_jobmon(monkeypatch)

    built = _build(pipeline, jobmon=True)
    from_the_second = preview(_one_step(twin, tmp_path, script))

    assert COMMAND_KEY not in to_pytask_task(task).depends_on
    assert built == {"run": _SUCCESS}
    assert would_run(from_the_second) == set()
    [written] = pipeline.state.rglob(f"*{PAYLOAD_SUFFIX}")
    command = json.loads(written.read_text(encoding="utf-8"))["command"]
    assert command == task.run
    assert str(repo.root / script) in command


def test_the_script_is_not_a_file_input(tmp_path: Path, repo: _Repository) -> None:
    """The script of a script step is not among the step's inputs and has no entry of its own in pytask.lock."""
    script = repo.add("run")
    pipeline = _one_step(repo, tmp_path, script)
    [task] = freeze(pipeline).tasks

    built = run(pipeline)

    assert built == {"run": _SUCCESS}
    assert set(task.inputs) == {"source"}
    saved = _saved_strings(pipeline.state)
    assert _holding(saved, "repo:data/raw.csv"), sorted(saved)
    assert _holding(saved, f"repo:{script}") == []
    assert _holding(saved, (repo.root / script).as_posix()) == []


def test_a_command_step_without_a_script_runs_on_every_build(
    tmp_path: Path, repo: _Repository
) -> None:
    """A command step with no script reports SUCCESS on each of two builds with nothing changed, and its task compares its command."""
    pipeline = _pipeline(repo, tmp_path)
    pipeline.add_command_step(
        "cp {source} {out}",
        inputs={"source": "raw.csv"},
        outputs={"out": "copied.csv"},
        name="copy",
    )
    [task] = freeze(pipeline).tasks

    first, second = run(pipeline), run(pipeline)

    assert first == {"copy": _SUCCESS}
    assert second == {"copy": _SUCCESS}
    assert task.compare_command
    assert COMMAND_KEY in to_pytask_task(task).depends_on


@pytest.mark.parametrize(
    "where, value",
    [("inputs", "raw.csv"), ("outputs", "other.json"), ("parameters", "Kenya")],
)
def test_the_reserved_token_is_refused_as_a_name(
    tmp_path: Path, repo: _Repository, where: str, value: str
) -> None:
    """'__script__' as the name of an input, an output or a parameter is refused when the step is added, with a message that names the step; 'script' as an input name is still accepted."""
    script = repo.add("run")
    declared: dict[str, Any] = {
        "inputs": {"source": "raw.csv"},
        "outputs": {"out": "run.json"},
        "parameters": {},
    }
    declared[where] = {**declared[where], SCRIPT_TOKEN: value}
    accepted = _pipeline(repo, tmp_path)

    with pytest.raises(ValueError) as info:
        _pipeline(repo, tmp_path).add_command_step(
            _COMMAND, script=script, name="run", **declared
        )
    accepted.add_command_step(
        f"{_PYTHON} {{{SCRIPT_TOKEN}}} {{script}} {{out}}",
        script=script,
        inputs={"script": "raw.csv"},
        outputs={"out": "run.json"},
        name="run",
    )

    message = str(info.value)
    assert "'run'" in message, message
    assert SCRIPT_TOKEN in message and "reserved" in message, message
    assert [task.name for task in freeze(accepted).tasks] == ["run"]


@pytest.mark.parametrize(
    "case, fragment",
    [
        ("no_root", "repository_root"),
        ("absolute", "absolute"),
        ("outside", "outside"),
        ("link_outside", "outside"),
        ("missing", "does not exist"),
    ],
)
def test_a_script_that_cannot_be_used_is_refused(
    tmp_path: Path, repo: _Repository, case: str, fragment: str
) -> None:
    """script= is refused when the step is added, with a message that names the step, when the pipeline declares no repository root, when the path is absolute, when it leads outside the repository root, when it is a link inside the root to a file outside it, and when the file does not exist."""
    script = repo.add("run")
    outside = f"{repo.prefix}_outside.py"
    _write(repo.root.parent, {outside: _SCRIPT})
    link = f"scripts/{repo.prefix}_link.py"
    (repo.root / link).symlink_to(repo.root.parent / outside)
    given = {
        "no_root": script,
        "absolute": str(repo.root / script),
        "outside": f"../{outside}",
        "link_outside": link,
        "missing": f"scripts/{repo.prefix}_missing.py",
    }[case]
    pipeline = _pipeline(repo, tmp_path, rooted=case != "no_root")

    _refused(pipeline, given, _COMMAND, fragment)


@pytest.mark.parametrize("named", ["token", "script"])
def test_the_token_and_the_script_must_come_together(
    tmp_path: Path, repo: _Repository, named: str
) -> None:
    """A template with {__script__} and no script=, and script= with no {__script__} in the template, are each refused when the step is added."""
    script = repo.add("run")
    pipeline = _pipeline(repo, tmp_path)

    if named == "token":
        _refused(pipeline, None, _COMMAND, "names no script")
    else:
        _refused(pipeline, script, f"{_PYTHON} {{source}} {{out}}", "does not name")


@pytest.mark.parametrize(
    "command, parameters, scripted, fragment",
    [
        (_COMMAND, {"location": "Kenya"}, True, "does not name 'location'"),
        (f"{_LOCATED} --draws {{draws}}", {"location": "Kenya"}, True, "{draws}"),
        (_COMMAND, {"source": "Kenya"}, True, "also the name of an input or output"),
        (_COMMAND, {"out": "Kenya"}, True, "also the name of an input or output"),
        ("printf %s {location} > {out}", {"location": "Kenya"}, False, "without script="),
    ],
    ids=["not_named", "not_given", "an_input_name", "an_output_name", "no_script"],
)
def test_parameters_and_placeholders_must_match(
    tmp_path: Path,
    repo: _Repository,
    command: str,
    parameters: dict[str, str],
    scripted: bool,
    fragment: str,
) -> None:
    """A parameter given and not named in the template, a placeholder that is neither an input, an output, a parameter nor the token, and a parameter whose name is also an input or output name are each refused when the step is added; parameters= without script= is refused."""
    script = repo.add("run") if scripted else None
    pipeline = _pipeline(repo, tmp_path)

    _refused(pipeline, script, command, fragment, parameters=parameters)


@pytest.mark.parametrize(
    "value",
    [["Kenya", "Mali"], {"name": "Kenya"}, object()],
    ids=["list", "mapping", "object"],
)
def test_a_value_of_another_type_is_refused(
    tmp_path: Path, repo: _Repository, value: Any
) -> None:
    """A list, a mapping and an object as a parameter value are each refused when the step is added, with a message that names the step and the parameter."""
    script = repo.add("run")
    pipeline = _pipeline(repo, tmp_path)

    with pytest.raises((ValueError, TypeError)) as info:
        _add(pipeline, script, command=_LOCATED, parameters={"location": value})

    message = str(info.value)
    assert "'run'" in message, message
    assert f"parameter 'location' has a value of type {type(value).__name__}" in message


@pytest.mark.parametrize(
    "construct, marker, phrase",
    [
        (_PROCESS, "subprocess.run(", CONSTRUCTS["process"]),
        (_SYS_PATH, "sys.path.insert(", CONSTRUCTS["sys_path"]),
    ],
    ids=["process", "sys_path"],
)
def test_a_script_with_a_construct_runs_every_build_and_the_preview_says_why(
    tmp_path: Path, repo: _Repository, construct: str, marker: str, phrase: str
) -> None:
    """A script step whose script calls subprocess.run, and one whose script changes sys.path, each run on both of two builds, and the preview's code reason holds the script's file, the line and the construct's phrase."""
    text = f"{_SCRIPT}\n{construct}"
    script = repo.add("run", text)
    pipeline = _one_step(repo, tmp_path, script)

    first, second = run(pipeline), run(pipeline)
    reason = _code_reason(preview(pipeline), "run")

    assert first == {"run": _SUCCESS}
    assert second == {"run": _SUCCESS}
    expected = f"{script}:{_line_of(text, marker)}: {phrase}"
    assert any(expected in detail for detail in reason.detail), reason.detail


def test_a_script_step_in_its_own_environment_can_skip(
    tmp_path: Path, repo: _Repository, environment: Environment
) -> None:
    """A script step whose env is a second virtual environment, and whose script imports a package installed only there, is skipped on a second build with nothing changed, and re-runs after an edit to the script."""
    text = f"import {ENV_EDITABLE}\nimport {ENV_MODULE}\n{_SCRIPT}"
    script = repo.add("run", text)
    pipeline = _one_step(repo, tmp_path, script, _ENV_COMMAND, env=str(environment.prefix))

    first, second = run(pipeline), run(pipeline)
    repo.add("run", f"{text}\nEDITED = True\n")
    edited = run(pipeline)
    # The module that the environment installs editable is first-party code there, so
    # only an analysis with the environment's own paths sees this edit.
    with Perturbed(environment.editable, b"VALUE = 2\n"):
        after_library = run(pipeline)

    assert first == {"run": _SUCCESS}
    assert second == {"run": _SKIPPED}
    assert edited == {"run": _SUCCESS}
    assert after_library == {"run": _SUCCESS}


def test_a_script_step_whose_environment_cannot_be_asked_runs_every_build(
    tmp_path: Path, repo: _Repository
) -> None:
    """A script step whose env has no python that can be started runs on each of two builds, and the preview's code reason names the interpreter. After a working python is put in the env, the next build runs the step and the build after that skips it."""
    env = _make_env(tmp_path.resolve() / "env")
    pipeline = _one_step(repo, tmp_path, repo.add("run"), env=str(env))

    first, second = run(pipeline), run(pipeline)
    reason = _code_reason(preview(pipeline), "run")
    counting_python(env / "bin" / "python", tmp_path / "starts.log")
    repaired, unchanged = run(pipeline), run(pipeline)

    assert first == {"run": _SUCCESS}
    assert second == {"run": _SUCCESS}
    interpreter = str(env / "bin" / "python")
    assert any(interpreter in detail for detail in reason.detail), reason.detail
    assert repaired == {"run": _SUCCESS}
    assert unchanged == {"run": _SKIPPED}


def test_a_script_step_whose_env_does_not_resolve_fails_the_build_and_runs_nothing(
    tmp_path: Path, repo: _Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A script step whose env is a name that resolves to nothing is added without an error; its code identity is not established, with a reason that holds the env's name; a build and a preview fail with a PipelineError that names the env; and a bin/python in a directory of that name under the current directory is never started."""
    name, marker = f"{repo.prefix}_no_env", tmp_path / "a_guessed_python_ran"
    guessed = tmp_path / "current" / name / "bin" / "python"
    _write(guessed.parent, {guessed.name: f"#!/bin/sh\ntouch {shlex.quote(str(marker))}\n"})
    guessed.chmod(0o755)
    monkeypatch.chdir(tmp_path / "current")

    pipeline = _one_step(repo, tmp_path, repo.add("run"), _ENV_COMMAND, env=name)
    added = marker.exists()
    [task] = freeze(pipeline).tasks
    assert isinstance(task.code_id, CodeIdentityNode)
    states = (task.code_id.state(), task.code_id.state())
    reasons = task.code_id.explain()
    explained = marker.exists()
    failures: list[str] = []
    verbs: list[Callable[[], object]] = [lambda: preview(pipeline), lambda: run(pipeline)]
    for verb in verbs:
        with pytest.raises(PipelineError) as info:
            verb()
        failures.append(str(info.value))

    assert states[0] != states[1]
    assert any(name in reason for reason in reasons), reasons
    assert [message for message in failures if name not in message] == []
    assert (added, explained, marker.exists()) == (False, False, False)
    assert not (pipeline.output_root / _RUN_NAME / "run.json").exists()


def test_two_steps_in_one_environment_ask_its_python_once(
    tmp_path: Path, repo: _Repository
) -> None:
    """A build of two script steps with the same env starts that environment's python once to ask for its paths (counted through a wrapper python in the environment's bin directory)."""
    env, log = tmp_path.resolve() / "env", tmp_path / "starts.log"
    counting_python(env / "bin" / "python", log)
    pipeline = _pipeline(repo, tmp_path)
    for name in ("first", "second"):
        _add(pipeline, repo.add(name), name, env=str(env))

    built = run(pipeline)

    assert built == {"first": _SUCCESS, "second": _SUCCESS}
    assert starts(log) == 1


def test_the_command_example_names_its_script(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """The pipeline in tests/frontend/command_example passes select_adults.py as script= and not as a root input, builds, and skips its script step on a second build."""
    definition = _copy_command_example(tmp_path)
    pipeline = import_from(tmp_path, definition.stem).pipeline()
    assert isinstance(pipeline, Pipeline)
    [adults] = [task for task in freeze(pipeline).tasks if task.name == "adults"]

    first, second = run(pipeline), run(pipeline)

    assert set(adults.inputs) == {"population"}
    assert isinstance(adults.code_id, CodeIdentityNode)
    assert adults.code_id.start == (tmp_path / "select_adults.py").resolve()
    assert first == dict.fromkeys(_EXAMPLE_STEPS, _SUCCESS)
    assert second["adults"] == _SKIPPED
