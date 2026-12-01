"""Tests of builds and previews that depend on a step's parameters."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
from pytask import TaskOutcome

from tests.backend.file_helpers import run_child
from tests.frontend.conftest import ImportFrom
from tests.frontend.notebooks import write_source_notebook
from tests.frontend.pipelines import planned_step, stable_snapshot
from tests.frontend.simulations import (
    KNOB_VARIABLES,
    make_stub_env,
    write_branches,
    write_spec,
)
from tests.frontend.test_file_states import _PROJECT, _through_fake_jobmon
from tests.frontend.test_python_step_code_identity import _write
from vivarium.dagger.backend.build import PARAMETERS_KEY, to_pytask_task
from vivarium.dagger.backend.nodes import ParametersNode, saved_name
from vivarium.dagger.bridge.execute import PAYLOAD_SUFFIX
from vivarium.dagger.frontend.builder import Pipeline, freeze
from vivarium.dagger.frontend.execution import _preview, _run
from vivarium.dagger.harness import FakeJobmon

_RUN_NAME = "run1"
"""The run name of every pipeline here."""

_TABLE = "table.parquet"
"""The default output, and so the name, of the step that :func:`_one_step` adds."""

_SIMULATION = "sims/toy"
"""The outputs key of the simulation step, which is also its name."""

_STEPS = ("loaded.parquet", "copy", "report", _SIMULATION)
"""The steps of the pipeline that :data:`_DEFINITION` defines: a python step, a command
step, a notebook step and a simulation step."""

_ROOT_INPUTS = ("raw.csv", "other.csv", "third.csv")
"""The root inputs of the pipeline that :func:`_pipeline` returns, in ``data``."""

_RAW = {"raw": "raw.csv"}
"""The inputs of a step that reads only the root input 'raw.csv'."""

_STRAIGHT = {"left": "raw.csv", "right": "other.csv"}
"""The inputs of ``join`` in the pipeline of :func:`_one_step`."""

_EXCHANGED = {"left": "other.csv", "right": "raw.csv"}
"""The inputs of :data:`_STRAIGHT` with the file keys of the two arguments exchanged."""

_STEP_FUNCTIONS = """\
import pandas as pd


def load(raw: str, extra: str | None = None) -> pd.DataFrame:
    paths = [raw] if extra is None else [raw, extra]
    return pd.concat([pd.read_csv(path) for path in paths], ignore_index=True)


def join(left: str, right: str) -> pd.DataFrame:
    return pd.concat([pd.read_csv(left), pd.read_csv(right)], ignore_index=True)


def split(raw: str) -> dict[str, pd.DataFrame]:
    frame = pd.read_csv(raw)
    return {"x": frame, "y": frame * 2}
"""
"""A module of step functions that imports only installed code."""

_DEFINITION = """\
from pathlib import Path

import {prefix}_steps as steps
from vivarium.dagger.frontend import Pipeline

HERE = Path(__file__).resolve().parent


def pipeline(output_root, envs, notebook=None, artifact="artifact.hdf"):
    keys = ("raw.csv", "artifact.hdf", "second.hdf")
    roots = {{key: HERE / "data" / key for key in keys}}
    p = Pipeline(output_root, "run1", root_inputs=roots, repository_root=HERE)
    p.add_python_step(steps.load, inputs={{"raw": "raw.csv"}}, outputs="loaded.parquet")
    p.add_command_step(
        "cp {{raw}} {{out}}",
        inputs={{"raw": "raw.csv"}},
        outputs={{"out": "copied.csv"}},
        name="copy",
    )
    p.add_notebook_step(
        notebook or HERE / "report.ipynb",
        executed="executed/report.ipynb",
        env=str(Path(envs) / "notebook"),
        inputs={{"raw_path": "raw.csv"}},
        outputs={{"table_path": "tables/report.csv"}},
        parameters={{"location": "179", "draws": 3}},
        name="report",
    )
    p.add_simulation_step(
        spec=HERE / "model" / "toy_model.yaml",
        branches=HERE / "model" / "branches.yaml",
        outputs="sims/toy",
        env=str(Path(envs) / "simulation"),
        options={{"project": "proj_simscience", "no_slack": True}},
        artifact=artifact,
    )
    return p
"""
"""A definition, for the module ``<prefix>_definition`` of a repository, of the steps of
:data:`_STEPS`. The environments of the notebook step and of the simulation step are the
directories ``notebook`` and ``simulation`` of ``envs``. The source notebook is
``notebook``, or ``report.ipynb`` in the repository, and ``artifact`` is the file key of
the simulation's artifact. The repository root is the definition's directory."""

_DRIVER = """\
import dataclasses
import sys
from pathlib import Path

sys.dont_write_bytecode = True
repo, module, output_root, envs, verb = sys.argv[1:6]
sys.path.insert(0, repo)
pipeline = __import__(module).pipeline(Path(output_root), envs)

from vivarium.dagger.frontend.builder import freeze
from vivarium.dagger.frontend.execution import _run
from vivarium.dagger.harness import with_stable_code_id

snapshot = freeze(pipeline)
if verb == "states":
    result = {task.name: task.parameters.state() for task in snapshot.tasks}
else:
    stable = [with_stable_code_id(task) for task in snapshot.tasks]
    built = _run(dataclasses.replace(snapshot, tasks=stable))
    result = {name: outcome.name for name, outcome in built.items()}
"""
"""A child that defines the pipeline of the definition module (its second argument) of
the repository (its first) on the output root (its third) with the environments under
its fourth. With the verb ``states`` its result is the state of each step's parameters
node, and otherwise each step's outcome in a build with stable code identities, as
:func:`~tests.frontend.pipelines.stable_snapshot` gives them."""

_NOTEBOOK_PYTHON = """\
#!/bin/sh
[ "$2" = papermill ] || exit 0
cp "$3" "$4" || exit 1
while [ $# -gt 2 ]; do
    if [ "$1" = -r ] && [ "$2" = table_path ]; then : > "$3"; fi
    shift
done
"""
"""A ``python`` that, called as ``python -m papermill <source> <executed> ...``, copies
the source notebook to the executed path and writes an empty file at the path given for
``table_path``, and that does nothing when called in another way."""


@pytest.fixture(autouse=True)
def _plain_stub_psimulate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unset every knob of the stub psimulate, so it writes one complete run."""
    for variable in KNOB_VARIABLES:
        monkeypatch.delenv(variable, raising=False)


def _notebook(path: Path) -> Path:
    """Write a source notebook that assigns each name the notebook step passes."""
    names = ("raw_path", "table_path", "location", "draws")
    return write_source_notebook(path, "".join(f"{name} = None\n" for name in names))


def _repository(root: Path, prefix: str) -> Path:
    """Write the steps, the definition and the files they read to a repository at ``root``."""
    files = {
        f"{prefix}_steps.py": _STEP_FUNCTIONS,
        f"{prefix}_definition.py": _DEFINITION.format(prefix=prefix),
        "data/raw.csv": "n\n1\n2\n3\n",
        "data/other.csv": "n\n4\n5\n6\n",
        "data/third.csv": "n\n7\n8\n9\n",
        "data/artifact.hdf": "not read\n",
        "data/second.hdf": "not read\n",
    }
    _notebook(root / "report.ipynb")
    write_spec(root / "model" / "toy_model.yaml")
    write_branches(root / "model" / "branches.yaml")
    return _write(root, files)


def _envs(base: Path) -> Path:
    """Create the stub environments of the notebook and simulation steps under ``base``.

    The notebook environment's ``python`` is :data:`_NOTEBOOK_PYTHON`, so a build starts
    no kernel.
    """
    python = base / "notebook" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(_NOTEBOOK_PYTHON)
    python.chmod(0o755)
    make_stub_env(base / "simulation")
    return base


def _defined(
    import_from: ImportFrom, repo: Path, prefix: str, base: Path, **changes: Any
) -> Pipeline:
    """Return the pipeline of ``repo``'s definition on ``base / "out"``, with ``changes``."""
    definition = import_from(repo, f"{prefix}_definition")
    pipeline = definition.pipeline(base / "out", base / "envs", **changes)
    assert isinstance(pipeline, Pipeline)
    return pipeline


def _pipeline(repo: Path, base: Path, roots: Mapping[str, Path] | None = None) -> Pipeline:
    """Return a pipeline with no step on ``base / "out"``.

    Its root inputs are ``roots``, or each of :data:`_ROOT_INPUTS` in ``repo``'s ``data``.
    """
    if roots is None:
        roots = {key: repo / "data" / key for key in _ROOT_INPUTS}
    return Pipeline(base / "out", _RUN_NAME, root_inputs=roots, repository_root=repo)


def _one_step(
    import_from: ImportFrom,
    repo: Path,
    prefix: str,
    base: Path,
    target: str,
    inputs: Mapping[str, str],
    outputs: str | Mapping[str, str] = _TABLE,
    roots: Mapping[str, Path] | None = None,
) -> Pipeline:
    """Return a pipeline of one python step, which calls ``target`` of ``repo``'s steps.

    The step is named by ``outputs`` when that is a string, and ``target`` otherwise.
    """
    pipeline = _pipeline(repo, base, roots)
    function = getattr(import_from(repo, f"{prefix}_steps"), target)
    name = None if isinstance(outputs, str) else target
    pipeline.add_python_step(function, inputs=inputs, outputs=outputs, name=name)
    return pipeline


def _build(pipeline: Pipeline, jobmon: bool = False) -> dict[str, TaskOutcome]:
    """Build ``pipeline`` with a stable code identity on every step, through FakeJobmon
    with ``jobmon``."""
    snapshot = stable_snapshot(pipeline)
    if not jobmon:
        return _run(snapshot)
    with FakeJobmon():
        return _run(snapshot, jobmon=True, jobmon_resources=dict(_PROJECT))


def _reasons(pipeline: Pipeline, step: str) -> list[str]:
    """Return the text of each reason of ``step`` in a preview with stable code identities."""
    plan = _preview(stable_snapshot(pipeline))
    return [str(reason) for reason in planned_step(plan, step).reasons]


def _assert_parameters_rerun(original: Pipeline, changed: Pipeline, step: str) -> None:
    """Assert that ``changed``, built after ``original``, runs ``step`` for its parameters,
    and that the build after that skips it."""
    first, unchanged = _build(original), _build(original)
    reasons = _reasons(changed, step)
    rebuilt, after = _build(changed), _build(changed)

    assert first == {step: TaskOutcome.SUCCESS}
    assert unchanged == {step: TaskOutcome.SKIP_UNCHANGED}
    assert f"parameters of {step!r} changed" in reasons, reasons
    assert rebuilt == {step: TaskOutcome.SUCCESS}
    assert after == {step: TaskOutcome.SKIP_UNCHANGED}


def _nodes(pipeline: Pipeline) -> dict[str, ParametersNode]:
    """Return the parameters node of each step of ``pipeline``, by step name."""
    nodes: dict[str, ParametersNode] = {}
    for task in freeze(pipeline).tasks:
        assert isinstance(task.parameters, ParametersNode), (task.name, task.parameters)
        nodes[task.name] = task.parameters
    return nodes


def _held(pipeline: Pipeline) -> dict[str, Any]:
    """Return what the text of each step's parameters node holds, by step name."""
    return {name: json.loads(node.text) for name, node in _nodes(pipeline).items()}


def _saved(pipeline: Pipeline, path: Path) -> str:
    """Return the name under which ``pipeline`` saves the file at ``path``."""
    roots = {"repository_root": pipeline.repository_root, "output_root": pipeline.output_root}
    return saved_name(path.resolve(), **roots)


def _product(pipeline: Pipeline, key: str) -> str:
    """Return the name under which ``pipeline`` saves its product ``key``."""
    return _saved(pipeline, pipeline.output_root / pipeline.run_name / key)


def _in_new_process(repo: Path, prefix: str, base: Path, out: str, verb: str) -> Any:
    """Run :data:`_DRIVER` on ``base / out`` in a new process and return its result."""
    arguments = [str(repo), f"{prefix}_definition", str(base / out), str(base / "envs"), verb]
    return run_child(_DRIVER, *arguments, cwd=base)


def test_every_step_method_gives_its_step_one_parameters_node(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """A pipeline with one step from each of add_python_step, add_command_step, add_notebook_step and add_simulation_step has, on each frozen task, a parameters node named '<step>::parameters'; the four nodes have four different signatures; each node's text holds the saved name of each of that step's inputs by argument name and of each of its products by output name, 'repo:<path>' for a file in the repository and 'out:<run name>/<key>' for a product: '__output__' for a python step with one output and each output name for one with two, the placeholder names for a command step, '__notebook__', '__executed__' and each declared name for a notebook step, and '__spec__', '__branches__', '__artifact__' and '__run__' for a simulation step."""
    repo = _repository(tmp_path / "repo", "sp_nodes")
    pipeline = _defined(import_from, repo, "sp_nodes", tmp_path)
    raw = _saved(pipeline, repo / "data" / "raw.csv")
    products = {"x": "x.parquet", "y": "y.parquet"}

    nodes = _nodes(pipeline)
    split = _held(_one_step(import_from, repo, "sp_nodes", tmp_path, "split", _RAW, products))

    assert {name: node.name for name, node in nodes.items()} == {
        name: f"{name}::parameters" for name in _STEPS
    }
    assert len({node.signature for node in nodes.values()}) == len(_STEPS)
    assert (raw, _product(pipeline, "copied.csv")) == (
        "repo:data/raw.csv",
        f"out:{_RUN_NAME}/copied.csv",
    )
    held = {name: json.loads(node.text) for name, node in nodes.items()}
    assert held["loaded.parquet"] == {
        "inputs": {"raw": raw},
        "outputs": {"__output__": _product(pipeline, "loaded.parquet")},
    }
    assert split["split"] == {
        "inputs": {"raw": raw},
        "outputs": {name: _product(pipeline, key) for name, key in products.items()},
    }
    assert held["copy"] == {
        "inputs": {"raw": raw},
        "outputs": {"out": _product(pipeline, "copied.csv")},
    }
    assert held["report"] == {
        "inputs": {"__notebook__": _saved(pipeline, repo / "report.ipynb"), "raw_path": raw},
        "outputs": {
            "__executed__": _product(pipeline, "executed/report.ipynb"),
            "table_path": _product(pipeline, "tables/report.csv"),
        },
    }
    assert held[_SIMULATION] == {
        "inputs": {
            "__spec__": _saved(pipeline, repo / "model" / "toy_model.yaml"),
            "__branches__": _saved(pipeline, repo / "model" / "branches.yaml"),
            "__artifact__": _saved(pipeline, repo / "data" / "artifact.hdf"),
        },
        "outputs": {"__run__": _product(pipeline, _SIMULATION)},
    }


def test_a_source_notebook_outside_both_roots_is_in_the_inputs_under_its_path(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """A notebook step whose source notebook is under neither the repository root nor the output root has that notebook in its parameters node's inputs under '__notebook__', with the notebook's absolute path as the value."""
    repo = _repository(tmp_path / "repo", "sp_outside")
    outside = _notebook(tmp_path / "shared" / "report.ipynb")
    pipeline = _defined(import_from, repo, "sp_outside", tmp_path, notebook=outside)

    inputs = _held(pipeline)["report"]["inputs"]

    assert inputs == {
        "__notebook__": outside.resolve().as_posix(),
        "raw_path": _saved(pipeline, repo / "data" / "raw.csv"),
    }


def test_another_artifact_key_changes_the_simulation_steps_state(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """A simulation step defined with a second artifact key has a parameters node with another state, and the other steps keep theirs."""
    repo = _repository(tmp_path / "repo", "sp_artifact")

    def states(artifact: str) -> dict[str, str]:
        """Return each step's parameters state in a pipeline with ``artifact``."""
        pipeline = _defined(import_from, repo, "sp_artifact", tmp_path, artifact=artifact)
        return {name: node.state() for name, node in _nodes(pipeline).items()}

    first, second = states("artifact.hdf"), states("second.hdf")

    changed = {name for name in _STEPS if first[name] != second[name]}
    assert changed == {_SIMULATION}


def test_a_path_given_as_an_output_key_is_accepted(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """add_python_step accepts a pathlib.Path as its output key: the step builds, and its parameters node holds the product's saved name."""
    repo = _repository(tmp_path / "repo", "sp_path_key")
    # The declared type of an output key is ``str``.
    key = cast(str, Path("t.parquet"))

    pipeline = _one_step(import_from, repo, "sp_path_key", tmp_path, "load", _RAW, key)

    assert _build(pipeline) == {"load": TaskOutcome.SUCCESS}
    assert _held(pipeline)["load"]["outputs"] == {
        "__output__": _product(pipeline, "t.parquet"),
    }


@pytest.mark.parametrize("jobmon", [False, True], ids=["local", "bridged"])
def test_exchanged_inputs_rerun_the_step(
    tmp_path: Path, import_from: ImportFrom, monkeypatch: pytest.MonkeyPatch, jobmon: bool
) -> None:
    """With a fixed code identity on every step, a python step whose two arguments exchange their file keys reports SUCCESS on the next build, in process and through FakeJobmon, and SKIP_UNCHANGED on the build after that."""
    prefix = "sp_exchanged_bridged" if jobmon else "sp_exchanged_local"
    repo = _repository(tmp_path / "repo", prefix)
    if jobmon:
        _through_fake_jobmon(monkeypatch, repo)

    def built(inputs: Mapping[str, str]) -> dict[str, TaskOutcome]:
        """Define the step with ``inputs`` and build it."""
        return _build(_one_step(import_from, repo, prefix, tmp_path, "join", inputs), jobmon)

    first, exchanged, unchanged = built(_STRAIGHT), built(_EXCHANGED), built(_EXCHANGED)

    assert first == {_TABLE: TaskOutcome.SUCCESS}
    assert exchanged == {_TABLE: TaskOutcome.SUCCESS}
    assert unchanged == {_TABLE: TaskOutcome.SKIP_UNCHANGED}


def test_a_removed_input_reruns_the_step(tmp_path: Path, import_from: ImportFrom) -> None:
    """With fixed code identities, a python step whose function has a default for one argument re-runs when that input is removed from the step, and when it is added back."""
    repo = _repository(tmp_path / "repo", "sp_removed")
    both, one = {"raw": "raw.csv", "extra": "other.csv"}, {"raw": "raw.csv"}

    builds = [
        _build(_one_step(import_from, repo, "sp_removed", tmp_path, "load", inputs))
        for inputs in (both, both, one, one, both)
    ]

    assert [outcomes[_TABLE] for outcomes in builds] == [
        TaskOutcome.SUCCESS,
        TaskOutcome.SKIP_UNCHANGED,
        TaskOutcome.SUCCESS,
        TaskOutcome.SKIP_UNCHANGED,
        TaskOutcome.SUCCESS,
    ]


@pytest.mark.parametrize(
    "changed",
    [{"a": "raw.csv"}, {"a": "raw.csv", "b": "third.csv"}],
    ids=["removed", "given_another_key"],
)
def test_a_changed_input_that_the_command_does_not_name_reruns_the_step(
    tmp_path: Path, changed: Mapping[str, str]
) -> None:
    """With fixed code identities, a command step with an input that its command text does not name re-runs when that input is removed and when it is given another file key, and the preview's reason for the step reads: parameters of '<step>' changed."""
    repo = _repository(tmp_path / "repo", "sp_unnamed")

    def defined(inputs: Mapping[str, str]) -> Pipeline:
        """Return a pipeline of the command step 'copy' with ``inputs``."""
        pipeline = _pipeline(repo, tmp_path)
        pipeline.add_command_step(
            "cp {a} {out}", inputs=inputs, outputs={"out": "copied.csv"}, name="copy"
        )
        return pipeline

    original = defined({"a": "raw.csv", "b": "other.csv"})

    _assert_parameters_rerun(original, defined(changed), "copy")


def test_exchanged_output_names_rerun_the_step(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """With fixed code identities, a python step with two products re-runs when the two output names exchange their file keys, and the preview's reason for the step reads: parameters of '<step>' changed."""
    repo = _repository(tmp_path / "repo", "sp_products")

    def defined(outputs: Mapping[str, str]) -> Pipeline:
        """Return a pipeline of the python step 'split' with ``outputs``."""
        return _one_step(import_from, repo, "sp_products", tmp_path, "split", _RAW, outputs)

    original = defined({"x": "x.parquet", "y": "y.parquet"})

    _assert_parameters_rerun(original, defined({"x": "y.parquet", "y": "x.parquet"}), "split")


def test_remapped_root_inputs_rerun_the_step(tmp_path: Path, import_from: ImportFrom) -> None:
    """With fixed code identities, a python step with the inputs 'a' and 'b' re-runs when the pipeline's root inputs are remapped so that the two keys exchange their files, with the preview's reason: parameters of '<step>' changed; and the build after that skips it."""
    repo = _repository(tmp_path / "repo", "sp_remapped")
    one, two = repo / "data" / "raw.csv", repo / "data" / "other.csv"
    inputs = {"left": "a", "right": "b"}

    def defined(roots: Mapping[str, Path]) -> Pipeline:
        """Return a pipeline of the step :data:`_TABLE` with the root inputs ``roots``."""
        return _one_step(
            import_from, repo, "sp_remapped", tmp_path, "join", inputs, roots=roots
        )

    original = defined({"a": one, "b": two})

    _assert_parameters_rerun(original, defined({"a": two, "b": one}), _TABLE)


def test_a_second_build_with_no_change_skips_every_step(tmp_path: Path) -> None:
    """With fixed code identities, a second build of an unchanged four-step pipeline, in a new process, reports SKIP_UNCHANGED for every step."""
    repo = _repository(tmp_path / "repo", "sp_second")
    _envs(tmp_path / "envs")

    first = _in_new_process(repo, "sp_second", tmp_path, "out", "run")
    second = _in_new_process(repo, "sp_second", tmp_path, "out", "run")

    assert first == dict.fromkeys(_STEPS, TaskOutcome.SUCCESS.name)
    assert second == dict.fromkeys(_STEPS, TaskOutcome.SKIP_UNCHANGED.name)


def test_the_state_does_not_depend_on_the_checkout_or_the_output_root(tmp_path: Path) -> None:
    """The parameters states of a pipeline defined in two copies of a repository at different paths, and into two output roots, are equal step by step."""
    one = _repository(tmp_path / "analyst_one", "sp_twin")
    two = _repository(tmp_path / "analyst_two", "sp_twin")

    from_the_first = _in_new_process(one, "sp_twin", tmp_path, "out_one", "states")
    from_the_second = _in_new_process(two, "sp_twin", tmp_path, "out_two", "states")

    assert set(from_the_first) == set(_STEPS)
    assert all(isinstance(state, str) and state for state in from_the_first.values())
    assert from_the_second == from_the_first


def test_a_changed_input_file_does_not_change_the_parameters_state(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """After the bytes of a root input change, the step's parameters node has the state it had before, and the preview's reason for the step names the file and not the parameters."""
    repo = _repository(tmp_path / "repo", "sp_edited")
    pipeline = _one_step(import_from, repo, "sp_edited", tmp_path, "join", _STRAIGHT)
    assert _build(pipeline) == {_TABLE: TaskOutcome.SUCCESS}
    before = _nodes(pipeline)[_TABLE].state()

    (repo / "data" / "raw.csv").write_text("n\n7\n8\n")
    redefined = _one_step(import_from, repo, "sp_edited", tmp_path, "join", _STRAIGHT)
    reasons = _reasons(redefined, _TABLE)

    assert _nodes(pipeline)[_TABLE].state() == before
    assert _nodes(redefined)[_TABLE].state() == before
    assert "file 'raw.csv' changed" in reasons, reasons
    assert [reason for reason in reasons if "parameters" in reason] == []


def test_the_parameters_node_is_not_sent_to_a_compute_node(
    tmp_path: Path, import_from: ImportFrom, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The payload that the bridge writes for a python step has no argument named PARAMETERS_KEY, and the step's function is called with only its declared arguments, through FakeJobmon."""
    repo = _repository(tmp_path / "repo", "sp_payload")
    _through_fake_jobmon(monkeypatch, repo)
    pipeline = _one_step(import_from, repo, "sp_payload", tmp_path, "join", _STRAIGHT)
    [task] = freeze(pipeline).tasks

    built = _build(pipeline, jobmon=True)

    # ``join`` takes no other argument, so it fails if it is called with one more.
    assert built == {_TABLE: TaskOutcome.SUCCESS}
    assert PARAMETERS_KEY in to_pytask_task(task).depends_on
    [written] = pipeline.state.rglob(f"*{PAYLOAD_SUFFIX}")
    arguments = json.loads(written.read_text(encoding="utf-8"))["kwargs"]
    assert set(_STRAIGHT) <= set(arguments), arguments
    assert PARAMETERS_KEY not in arguments
