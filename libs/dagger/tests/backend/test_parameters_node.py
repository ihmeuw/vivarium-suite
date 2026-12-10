"""Tests of the parameters node."""

import hashlib
import json
import re
import shlex
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from pytask import PNode, TaskOutcome

from tests.backend.file_helpers import run_child
from vivarium.dagger.backend.build import (
    PARAMETERS_KEY,
    SCRIPT_TOKEN,
    build,
    outcomes,
    to_pytask_task,
)
from vivarium.dagger.backend.nodes import (
    AlwaysStaleNode,
    ParametersNode,
    file_node,
    parameters_node,
    saved_names,
)
from vivarium.dagger.backend.task import Task

_STEP = "fit_model"
"""The step of every node here that is not given another one."""

_INPUTS = {"left": "a.csv", "right": "b.csv"}

_OUTPUTS = {"table": "t.parquet"}

_CHANGES: dict[str, dict[str, Mapping[str, str]]] = {
    "base": {},
    "arguments_exchanged": {"inputs": {"left": "b.csv", "right": "a.csv"}},
    "input_added": {"inputs": {**_INPUTS, "extra": "c.csv"}},
    "input_removed": {"inputs": {"left": "a.csv"}},
    "input_rekeyed": {"inputs": {"left": "a.csv", "right": "c.csv"}},
    "product_rekeyed": {"outputs": {"table": "u.parquet"}},
    "product_renamed": {"outputs": {"frame": "t.parquet"}},
}
"""The arguments of :func:`_state` that each change to a step's definition replaces."""

_CHILD = """\
import json
import sys

from vivarium.dagger.backend.nodes import parameters_node

step = sys.argv[1]
inputs, outputs = (json.loads(argument) for argument in sys.argv[2:4])
result = parameters_node(step, inputs=inputs, outputs=outputs).state()
"""
"""A child that builds the node of the step and the JSON mappings it is given, and whose
result is the node's state."""


def _state(inputs: Mapping[str, str] = _INPUTS, outputs: Mapping[str, str] = _OUTPUTS) -> str:
    """Return the state of the node of :data:`_STEP` with these parameters."""
    return parameters_node(_STEP, inputs=inputs, outputs=outputs).state()


def _backwards(mapping: Mapping[str, str]) -> dict[str, str]:
    """Return ``mapping``'s entries in reverse order."""
    return dict(reversed(list(mapping.items())))


def _task(name: str, product: Path, **fields: Any) -> Task:
    """Return a task that makes ``product`` with a command, with ``fields`` replaced."""
    arguments: dict[str, Any] = {
        "name": name,
        "run": f"touch {shlex.quote(str(product))}",
        "inputs": {},
        "outputs": {"out": file_node(product)},
        "resources": {},
        "env": None,
        **fields,
    }
    return Task(**arguments)


def test_the_text_is_canonical_json_of_inputs_and_outputs() -> None:
    """parameters_node returns a node named '<step>::parameters' whose text is JSON that parses to an object holding the inputs by argument name and the outputs by output name, has its keys sorted at every level, holds no white space outside strings and is ASCII only; mappings given in another key order give equal text."""
    inputs = {"right": "données brutes.csv", "left": "a.csv"}
    outputs = {"table": "t.parquet", "summary": "s.csv"}

    node = parameters_node(_STEP, inputs=inputs, outputs=outputs)
    backwards = parameters_node(_STEP, inputs=_backwards(inputs), outputs=_backwards(outputs))

    held = json.loads(node.text)
    assert node.name == f"{_STEP}::parameters"
    assert held == {"inputs": inputs, "outputs": outputs}
    assert node.text.isascii()
    assert node.text == json.dumps(held, sort_keys=True, separators=(",", ":"))
    assert backwards.text == node.text


def test_the_state_is_the_sha256_of_the_text() -> None:
    """state() is the sha256 hex digest of the node's text, is equal for two nodes built from equal arguments in this process and in a new process, and is a non-empty string."""
    node = parameters_node(_STEP, inputs=_INPUTS, outputs=_OUTPUTS)
    again = parameters_node(_STEP, inputs=dict(_INPUTS), outputs=dict(_OUTPUTS))
    in_a_child: str = run_child(_CHILD, _STEP, json.dumps(_INPUTS), json.dumps(_OUTPUTS))

    state = node.state()
    assert isinstance(state, str) and state
    assert state == hashlib.sha256(node.text.encode()).hexdigest()
    assert again.state() == state
    assert in_a_child == state


def test_each_definition_change_changes_the_state() -> None:
    """The state changes when two arguments exchange their file keys, when an input is added, when an input is removed, when an input is given another file key, and when a product is given another file key or another output name; each case differs from the base state and from every other case."""
    states = {case: _state(**change) for case, change in _CHANGES.items()}

    cases_of: dict[str, list[str]] = {}
    for case, state in states.items():
        cases_of.setdefault(state, []).append(case)
    assert states["base"] == _state()
    assert sorted(cases_of.values()) == [[case] for case in sorted(_CHANGES)]


def test_saved_names_gives_each_nodes_saved_name_or_its_name(tmp_path: Path) -> None:
    """saved_names maps each argument name to its node's saved_name, and to the node's name for a node whose saved_name is None and for a node without that attribute."""
    repo = tmp_path / "repo"
    saved = file_node(repo / "data" / "a.csv", repository_root=repo)
    unsaved = file_node(tmp_path / "b.csv")
    code = AlwaysStaleNode(name="step::code")

    names = saved_names({"left": saved, "right": unsaved, "code": code})

    assert unsaved.saved_name is None and not hasattr(code, "saved_name")
    assert names == {"left": "repo:data/a.csv", "right": unsaved.name, "code": "step::code"}


def test_two_steps_with_equal_parameters_have_different_nodes() -> None:
    """Two nodes built with equal inputs and outputs for two step names have different names and different signatures, and equal states."""
    one = parameters_node("one", inputs=_INPUTS, outputs=_OUTPUTS)
    two = parameters_node("two", inputs=_INPUTS, outputs=_OUTPUTS)

    assert one.name != two.name
    assert one.signature != two.signature
    assert one.state() == two.state()


def test_the_node_is_read_only_and_loads_itself() -> None:
    """load() returns the node itself and save() raises; the node satisfies pytask's node protocol (name, signature, state, load, save, attributes)."""
    node = parameters_node(_STEP, inputs=_INPUTS, outputs=_OUTPUTS)

    assert node.load() is node
    with pytest.raises(Exception):
        node.save("value")
    assert isinstance(node, PNode)
    assert isinstance(node.name, str) and node.name
    assert isinstance(node.signature, str) and node.signature
    assert isinstance(node.state(), str)
    assert isinstance(node.attributes, dict)


def test_a_task_without_parameters_builds_and_has_no_such_dependency(tmp_path: Path) -> None:
    """A backend Task built with no parameters node builds, and its pytask task has no dependency under PARAMETERS_KEY; a Task with one has exactly that node under PARAMETERS_KEY."""
    plain = _task("plain", tmp_path / "plain.txt")
    node = parameters_node("with_node", inputs={}, outputs={"out": "with_node.txt"})
    with_node = _task("with_node", tmp_path / "with_node.txt", parameters=node)

    built = outcomes(build([plain], tmp_path / "state"))
    dependencies = to_pytask_task(with_node).depends_on

    assert plain.parameters is None
    assert built == {"plain": TaskOutcome.SUCCESS}
    assert PARAMETERS_KEY not in to_pytask_task(plain).depends_on
    assert dependencies[PARAMETERS_KEY] is node
    held = [found for found in dependencies.values() if isinstance(found, ParametersNode)]
    assert held == [node]


@pytest.mark.parametrize("name", [PARAMETERS_KEY, SCRIPT_TOKEN])
@pytest.mark.parametrize("side", ["inputs", "outputs"])
def test_the_reserved_name_is_refused_as_an_input_or_output(
    tmp_path: Path, side: str, name: str
) -> None:
    """to_pytask_task raises ValueError for a task with an input or an output named PARAMETERS_KEY or SCRIPT_TOKEN, as it does for the other reserved names."""
    reserved = {name: file_node(tmp_path / "reserved.txt")}
    task = _task("clean_data", tmp_path / "out.txt", **{side: reserved})

    with pytest.raises(ValueError, match=rf"^Step 'clean_data': .*{re.escape(name)}"):
        to_pytask_task(task)
