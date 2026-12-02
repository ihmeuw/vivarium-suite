"""Tests of builds and previews that depend on the states of declared files."""

import json
import os
import shlex
import shutil
import sqlite3
import tomllib
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from pytask import TaskOutcome

from tests.backend.file_helpers import (
    NOT_ROOT,
    replace_keeping_size_and_time,
    rewrite_keeping_time,
    run_child,
    touch,
)
from tests.bridge.helpers import (
    JOURNAL,
    LOCKFILE,
    LONG_RECORD_INTERVAL,
    SHORT_RECORD_INTERVAL,
    bound_names,
    journal_holds,
    lockfile_entries,
    wait_until,
)
from tests.frontend.conftest import ImportFrom
from tests.frontend.pipelines import planned_step, step_failed, would_run
from tests.frontend.simulations import (
    KNOB_VARIABLES,
    LOG_VARIABLE,
    make_stub_env,
    write_branches,
    write_spec,
)
from tests.frontend.test_python_step_code_identity import _write
from vivarium.dagger.backend.nodes import RunDirectoryNode
from vivarium.dagger.backend.preview import StepPreview
from vivarium.dagger.bridge import execute
from vivarium.dagger.bridge._jobmon_adapter import JobmonRun
from vivarium.dagger.frontend import StepFailed, preview, run
from vivarium.dagger.frontend.builder import STATE_DIR, Pipeline, freeze
from vivarium.dagger.harness import FakeJobmon

_CHAIN = ("a.parquet", "b.parquet")
"""The steps of the pipeline that :data:`_DEFINITION` defines, in order."""

_RUN_NAME = "run1"
"""The run name of every pipeline here."""

_PROJECT = {"project": "proj_test"}
"""The ``jobmon_resources`` that give every step a project."""

_FIRST = "n\n1\n2\n3\n"
"""The first content of a root input."""

_SECOND = "n\n4\n5\n6\n"
"""Other content of the size of :data:`_FIRST`."""

_EDITED = "n\n7\n8\n"
"""Other content of another size."""

_SQLITE = "pytask.sqlite3"
"""The name of the database file that pytask writes when its database is on disk."""

_SIMULATION = "sims/toy"
"""The outputs key of the simulation step, which is also its name."""

_STEPS = """\
import pandas as pd


def make() -> pd.DataFrame:
    return pd.DataFrame({"n": [1, 2, 3]})


def load(raw: str) -> pd.DataFrame:
    return pd.read_csv(raw)


def load_two(raw: str, extra: str) -> pd.DataFrame:
    return pd.concat([pd.read_csv(raw), pd.read_csv(extra)], ignore_index=True)


def double(source: str) -> pd.DataFrame:
    return pd.DataFrame({"n": pd.read_parquet(source)["n"] * 2})
"""
"""A module of step functions that imports only installed code."""

_DEFINITION = """\
from pathlib import Path

import {prefix}_steps as steps
from vivarium.dagger.frontend import Pipeline

HERE = Path(__file__).resolve().parent


def pipeline(output_root, extra=None):
    inputs = {{"raw.csv": HERE / "data" / "raw.csv"}}
    if extra is not None:
        inputs["extra.csv"] = extra
    p = Pipeline(output_root, "run1", root_inputs=inputs, repository_root=HERE)
    if extra is None:
        p.add_python_step(steps.load, inputs={{"raw": "raw.csv"}}, outputs="a.parquet")
    else:
        p.add_python_step(
            steps.load_two,
            inputs={{"raw": "raw.csv", "extra": "extra.csv"}},
            outputs="a.parquet",
        )
    p.add_python_step(steps.double, inputs={{"source": "a.parquet"}}, outputs="b.parquet")
    return p
"""
"""A definition, for the module ``<prefix>_definition`` of a repository, of the chain
'a.parquet' then 'b.parquet'. The first step reads the root input 'raw.csv', which is
``data/raw.csv`` in the repository, and with ``extra`` also the root input 'extra.csv' at
that path. The repository root is the definition's directory."""

_DRIVER = """\
import sys
from pathlib import Path

sys.dont_write_bytecode = True
repo, module, output_root, verb = sys.argv[1:5]
sys.path.insert(0, repo)
definition = __import__(module)

from vivarium.dagger.frontend import preview, run

pipeline = definition.pipeline(Path(output_root))
if verb == "run":
    result = {name: outcome.name for name, outcome in run(pipeline).items()}
else:
    result = {
        step.name: [str(reason) for reason in step.reasons]
        for step in preview(pipeline)
        if step.would_run
    }
"""
"""A child that imports the definition module (its second argument) from the repository
(its first), defines the pipeline on the output root (its third), and runs or previews
it (its fourth). Its result is each step's outcome, or the reasons of each step that
would run."""


def _repository(root: Path, prefix: str) -> Path:
    """Write the steps, the definition and data/raw.csv of a repository at ``root``."""
    files = {
        f"{prefix}_steps.py": _STEPS,
        f"{prefix}_definition.py": _DEFINITION.format(prefix=prefix),
        "data/raw.csv": _FIRST,
    }
    return _write(root, files)


def _defined(
    import_from: ImportFrom,
    repo: Path,
    prefix: str,
    output_root: Path,
    extra: Path | None = None,
) -> Pipeline:
    """Return the pipeline that ``repo``'s definition defines on ``output_root``."""
    pipeline = import_from(repo, f"{prefix}_definition").pipeline(output_root, extra)
    assert isinstance(pipeline, Pipeline)
    return pipeline


def _in_new_process(repo: Path, prefix: str, output_root: Path, verb: str) -> Any:
    """Run :data:`_DRIVER` in a new process and return what it prints."""
    arguments = [str(repo), f"{prefix}_definition", str(output_root), verb]
    return run_child(_DRIVER, *arguments, cwd=output_root.parent)


def _run_in_new_process(repo: Path, prefix: str, output_root: Path) -> dict[str, TaskOutcome]:
    """Build the pipeline of ``repo``'s definition in a new process; return the outcomes."""
    result: dict[str, str] = _in_new_process(repo, prefix, output_root, "run")
    return {name: TaskOutcome[outcome] for name, outcome in result.items()}


def _preview_in_new_process(
    repo: Path, prefix: str, output_root: Path
) -> dict[str, list[str]]:
    """Preview the pipeline of ``repo``'s definition in a new process.

    Returns the reasons, as text, of each step that would run, by step name.
    """
    result: dict[str, list[str]] = _in_new_process(repo, prefix, output_root, "preview")
    return result


def _reasons(plan: list[StepPreview], name: str) -> list[str]:
    """Return the text of each reason of the step ``name`` in ``plan``."""
    return [str(reason) for reason in planned_step(plan, name).reasons]


def _strings(value: object, found: set[str]) -> None:
    """Add every string in ``value``, a key or a value at any depth, to ``found``."""
    if isinstance(value, str):
        found.add(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            _strings(key, found)
            _strings(item, found)
    elif isinstance(value, list):
        for item in value:
            _strings(item, found)


def _saved_strings(state: Path) -> set[str]:
    """Return every string, key or value, in ``state``'s pytask.lock and its journal."""
    found: set[str] = set()
    lockfile = state / LOCKFILE
    if lockfile.exists():
        _strings(tomllib.loads(lockfile.read_text(encoding="utf-8")), found)
    journal = state / JOURNAL
    if journal.exists():
        for line in journal.read_text(encoding="utf-8").splitlines():
            if line.strip():
                _strings(json.loads(line), found)
    return found


def _holding(strings: set[str], text: str) -> list[str]:
    """Return the strings that hold ``text``, sorted."""
    return sorted(string for string in strings if text in string)


def _through_fake_jobmon(
    monkeypatch: pytest.MonkeyPatch,
    repo: Path | None = None,
    record_interval: float = LONG_RECORD_INTERVAL,
) -> None:
    """Prepare a build through FakeJobmon whose node runners can import from ``repo``."""
    if repo is not None:
        paths = [str(repo), os.environ.get("PYTHONPATH", "")]
        monkeypatch.setenv("PYTHONPATH", os.pathsep.join(path for path in paths if path))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    # As the bridge tests' own fixtures do: no Slurm lookup, and by default no recording
    # mid-run.
    monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    monkeypatch.setattr(execute, "_RECORD_INTERVAL_SECONDS", record_interval)


@dataclass
class _ReadsTheJournal(FakeJobmon):
    """Stand in for Jobmon, and read what is saved under ``state`` before the run returns."""

    state: Path = Path()
    """The pipeline's state folder."""
    held: bool = False
    """Whether the journal held every step of :data:`_CHAIN` while the run was going."""
    strings: set[str] = field(default_factory=set)
    """Every string in pytask.lock and its journal, read while the run was going."""

    def run(self, jobmon_run: JobmonRun, *, seconds_until_timeout: int | None = None) -> None:
        """Run as FakeJobmon does, then wait for the journal and read it."""
        super().run(jobmon_run, seconds_until_timeout=seconds_until_timeout)
        self.held = wait_until(lambda: journal_holds(self.state, _CHAIN))
        self.strings = _saved_strings(self.state)


def _failure(pipeline: Pipeline, jobmon: bool) -> StepFailed:
    """Return the StepFailed of a build of ``pipeline``, through FakeJobmon with ``jobmon``."""
    if not jobmon:
        return step_failed(pipeline)
    with FakeJobmon():
        return step_failed(pipeline, jobmon=True, jobmon_resources=dict(_PROJECT))


def _built_around(
    change: Callable[[Path], None], tmp_path: Path, import_from: ImportFrom, prefix: str
) -> list[dict[str, TaskOutcome]]:
    """Build the chain twice, apply ``change`` to its root input, and build it again.

    Returns the outcomes of the three builds.
    """
    repo = _repository(tmp_path / "repo", prefix)
    pipeline = _defined(import_from, repo, prefix, tmp_path / "out")
    before = [run(pipeline), run(pipeline)]
    change(repo / "data" / "raw.csv")
    return [*before, run(pipeline)]


def test_a_replaced_input_reruns_its_step_and_the_steps_below(tmp_path: Path) -> None:
    """After a build, replacing a root input by os.replace with a file of equal size and modification time makes the next build, in a new process, run the step that reads it and the step below it."""
    repo = _repository(tmp_path / "repo", "fs_replaced")
    out = tmp_path / "out"
    first = _run_in_new_process(repo, "fs_replaced", out)
    unchanged = _run_in_new_process(repo, "fs_replaced", out)

    replace_keeping_size_and_time(repo / "data" / "raw.csv", _SECOND.encode())
    replaced = _run_in_new_process(repo, "fs_replaced", out)

    assert first == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert unchanged == dict.fromkeys(_CHAIN, TaskOutcome.SKIP_UNCHANGED)
    assert replaced == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)


def test_an_input_rewritten_in_place_with_its_time_restored_reruns_its_step(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """After a build, rewriting a root input in place and restoring its modification time makes the next build run the step that reads it."""

    def rewrite(raw: Path) -> None:
        """Rewrite the root input with other bytes of its size."""
        rewrite_keeping_time(raw, _SECOND.encode())

    first, unchanged, rewritten = _built_around(
        rewrite, tmp_path, import_from, "fs_rewritten"
    )

    assert first == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert unchanged == dict.fromkeys(_CHAIN, TaskOutcome.SKIP_UNCHANGED)
    assert rewritten["a.parquet"] == TaskOutcome.SUCCESS


def test_a_touched_input_reruns_nothing(tmp_path: Path, import_from: ImportFrom) -> None:
    """After a build, os.utime and os.chmod of an unchanged root input make the next build skip every step."""
    first, unchanged, touched = _built_around(touch, tmp_path, import_from, "fs_touched")

    assert first == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert unchanged == touched == dict.fromkeys(_CHAIN, TaskOutcome.SKIP_UNCHANGED)


def test_a_replaced_input_reruns_its_step_through_the_bridge(
    tmp_path: Path, import_from: ImportFrom, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through FakeJobmon, replacing a root input with size and modification time kept makes the next build bind the step that reads it."""
    repo = _repository(tmp_path / "repo", "fs_bridged")
    pipeline = _defined(import_from, repo, "fs_bridged", tmp_path / "out")
    _through_fake_jobmon(monkeypatch, repo)

    with FakeJobmon() as jobmon:
        first = run(pipeline, jobmon=True, jobmon_resources=dict(_PROJECT))
        replace_keeping_size_and_time(repo / "data" / "raw.csv", _SECOND.encode())
        run(pipeline, jobmon=True, jobmon_resources=dict(_PROJECT))

    assert first == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    plans = bound_names(jobmon)
    assert plans[0] == list(_CHAIN)
    assert len(plans) == 2, plans
    assert "a.parquet" in plans[1]


def test_no_sqlite_file_is_written(tmp_path: Path, import_from: ImportFrom) -> None:
    """After a build and a preview, no pytask.sqlite3 exists anywhere under the pipeline's state folder; a state folder that already holds one from an older build still builds and skips correctly."""
    repo = _repository(tmp_path / "repo", "fs_sqlite")
    pipeline = _defined(import_from, repo, "fs_sqlite", tmp_path / "out")
    older = _defined(import_from, repo, "fs_sqlite", tmp_path / "older_out")
    database_file = older.state / ".pytask" / _SQLITE
    database_file.parent.mkdir(parents=True)
    with closing(sqlite3.connect(database_file)) as database:
        database.execute(
            "CREATE TABLE state (task TEXT, node TEXT, hash_ TEXT, PRIMARY KEY (task, node))"
        )
        database.execute("INSERT INTO state VALUES ('a.parquet', 'a.parquet', 'older')")
        database.commit()
    older_bytes = database_file.read_bytes()

    built = run(pipeline)
    preview(pipeline)
    first = run(older)
    second = run(older)

    assert built == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert list(pipeline.state.rglob("*.sqlite*")) == []
    assert first == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert second == dict.fromkeys(_CHAIN, TaskOutcome.SKIP_UNCHANGED)
    assert list(older.state.rglob("*.sqlite*")) == [database_file]
    assert database_file.read_bytes() == older_bytes


def test_without_the_lockfile_every_step_would_run(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """After a build, with pytask.lock and its journal deleted, a preview says every step would run."""
    repo = _repository(tmp_path / "repo", "fs_unlocked")
    pipeline = _defined(import_from, repo, "fs_unlocked", tmp_path / "out")
    assert run(pipeline) == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert would_run(preview(pipeline)) == set()

    (pipeline.state / LOCKFILE).unlink()
    (pipeline.state / JOURNAL).unlink(missing_ok=True)
    plan = preview(pipeline)

    assert would_run(plan) == set(_CHAIN)


def test_without_the_hash_cache_nothing_reruns(tmp_path: Path) -> None:
    """After a build, with .pytask/file_hashes.json deleted, the next build skips every step."""
    repo = _repository(tmp_path / "repo", "fs_uncached")
    out = tmp_path / "out"
    cache = out / STATE_DIR / _RUN_NAME / ".pytask" / "file_hashes.json"
    first = _run_in_new_process(repo, "fs_uncached", out)
    assert cache.is_file()

    cache.unlink()
    second = _run_in_new_process(repo, "fs_uncached", out)

    assert first == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert second == dict.fromkeys(_CHAIN, TaskOutcome.SKIP_UNCHANGED)


def test_a_second_checkout_previews_nothing_to_run(tmp_path: Path) -> None:
    """With two copies of a repository at different paths, equal files, and one output root: after a build from the first, a preview from the second, in a new process, lists no step that would run."""
    one = _repository(tmp_path / "analyst_one", "fs_twin")
    two = _repository(tmp_path / "analyst_two", "fs_twin")
    out = tmp_path / "out"

    built = _run_in_new_process(one, "fs_twin", out)
    from_the_second = _preview_in_new_process(two, "fs_twin", out)

    assert built == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert from_the_second == {}


@pytest.mark.parametrize("jobmon", [False, True], ids=["local", "bridged"])
def test_no_saved_name_holds_a_checkout_path(
    tmp_path: Path, import_from: ImportFrom, monkeypatch: pytest.MonkeyPatch, jobmon: bool
) -> None:
    """After a build of a pipeline with a repository root, an input in the repository, an input outside both roots and products, no entry name in pytask.lock holds the repository's path; the repository input is saved as 'repo:<relative>', each product as 'out:<relative>', and the outside input under its absolute path. Through FakeJobmon the same holds for pytask.lock and for its journal, read while the run is going."""
    base = tmp_path.resolve()
    prefix = "fs_named_bridged" if jobmon else "fs_named_local"
    repo = _repository(base / "analyst_one", prefix)
    outside = _write(base / "elsewhere", {"extra.csv": _SECOND}) / "extra.csv"
    pipeline = _defined(import_from, repo, prefix, base / "out", outside)
    during_the_run: set[str] = set()

    if jobmon:
        _through_fake_jobmon(monkeypatch, repo, SHORT_RECORD_INTERVAL)
        with _ReadsTheJournal(state=pipeline.state) as fake:
            built = run(pipeline, jobmon=True, jobmon_resources=dict(_PROJECT))
        assert isinstance(fake, _ReadsTheJournal)
        assert fake.held, "The journal did not hold every step while the run was going."
        during_the_run = fake.strings
    else:
        built = run(pipeline)

    assert built == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    strings = _saved_strings(pipeline.state) | during_the_run
    assert _holding(strings, repo.as_posix()) == []
    # pytask's own name of a file is its path relative to the state folder, which holds
    # the checkout's directory name and not its whole path.
    assert _holding(strings, repo.name) == []
    for name in (
        "repo:data/raw.csv",
        f"out:{_RUN_NAME}/a.parquet",
        f"out:{_RUN_NAME}/b.parquet",
        outside.as_posix(),
    ):
        assert _holding(strings, name), (name, sorted(strings))


def test_an_edit_in_the_second_checkout_reruns_its_step_there(tmp_path: Path) -> None:
    """After a build from the first checkout, a changed repository input in the second checkout makes a preview from the second list the step that reads it, and a preview from the first still lists nothing."""
    one = _repository(tmp_path / "analyst_one", "fs_edited_twin")
    two = _repository(tmp_path / "analyst_two", "fs_edited_twin")
    out = tmp_path / "out"
    built = _run_in_new_process(one, "fs_edited_twin", out)

    (two / "data" / "raw.csv").write_text(_EDITED)
    from_the_second = _preview_in_new_process(two, "fs_edited_twin", out)
    from_the_first = _preview_in_new_process(one, "fs_edited_twin", out)

    assert built == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    assert "a.parquet" in from_the_second
    assert from_the_first == {}


def test_an_outside_input_survives_a_deeper_output_root(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """After a build, with the output root copied one folder deeper with times kept and the pipeline defined on the copy, a preview lists no step that would run and gives no reason that names the input outside both roots."""
    repo = _repository(tmp_path / "repo", "fs_deeper")
    outside = _write(tmp_path / "elsewhere", {"extra.csv": _SECOND}) / "extra.csv"
    out = tmp_path / "out"
    pipeline = _defined(import_from, repo, "fs_deeper", out, outside)
    assert run(pipeline) == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)

    deeper = tmp_path / "deeper" / "out"
    # copytree copies each file with shutil.copy2, which keeps its times.
    shutil.copytree(out, deeper)
    plan = preview(_defined(import_from, repo, "fs_deeper", deeper, outside))

    reasons = [str(reason) for step in plan for reason in step.reasons]
    assert [reason for reason in reasons if "extra.csv" in reason] == []
    assert would_run(plan) == set(), reasons


@pytest.mark.parametrize("steps", ["one_step", "two_steps"])
def test_a_checkout_file_and_a_product_with_one_relative_path_are_tracked_apart(
    tmp_path: Path, import_from: ImportFrom, steps: str
) -> None:
    """A repository file and a product whose paths relative to their roots are equal, as inputs and outputs of one step and of two steps, build without a refusal, and an edit to the repository file re-runs only the step that reads it."""
    prefix = f"fs_same_{steps}"
    repo = _repository(tmp_path / "repo", prefix)
    # The product 'table.csv' is <output root>/run1/table.csv.
    source = _write(repo, {f"{_RUN_NAME}/table.csv": _FIRST}) / _RUN_NAME / "table.csv"
    module = import_from(repo, f"{prefix}_steps")
    reader, other = (
        ("table.csv", "other.parquet") if steps == "one_step" else ("x.parquet", "table.csv")
    )
    pipeline = Pipeline(
        tmp_path / "out", _RUN_NAME, root_inputs={"source.csv": source}, repository_root=repo
    )
    pipeline.add_python_step(module.load, inputs={"raw": "source.csv"}, outputs=reader)
    pipeline.add_python_step(module.make, inputs={}, outputs=other)

    first = run(pipeline)
    source.write_text(_EDITED)
    edited = run(pipeline)

    assert (tmp_path / "out" / _RUN_NAME / "table.csv").is_file()
    assert first == {reader: TaskOutcome.SUCCESS, other: TaskOutcome.SUCCESS}
    assert edited == {reader: TaskOutcome.SUCCESS, other: TaskOutcome.SKIP_UNCHANGED}


def test_a_pipeline_without_a_repository_root_saves_absolute_names(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """With no repository root, a root input outside the output root is saved in pytask.lock under its absolute path."""
    base = tmp_path.resolve()
    plain = _write(base / "plain", {"fs_rootless_steps.py": _STEPS, "data/raw.csv": _FIRST})
    raw = plain / "data" / "raw.csv"
    pipeline = Pipeline(base / "out", _RUN_NAME, root_inputs={"raw.csv": raw})
    pipeline.add_python_step(
        import_from(plain, "fs_rootless_steps").load,
        inputs={"raw": "raw.csv"},
        outputs="a.parquet",
    )

    assert run(pipeline) == {"a.parquet": TaskOutcome.SUCCESS}

    strings = _saved_strings(pipeline.state)
    assert _holding(strings, raw.as_posix()), sorted(strings)


def test_a_preview_with_a_deleted_input_completes(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """After a build, with a root input deleted, a preview completes, lists the step that reads it as would run with a reason that reads: file '<key>' is missing; and lists the step below."""
    repo = _repository(tmp_path / "repo", "fs_deleted")
    pipeline = _defined(import_from, repo, "fs_deleted", tmp_path / "out")
    assert run(pipeline) == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)

    (repo / "data" / "raw.csv").unlink()
    plan = preview(pipeline)

    assert would_run(plan) == set(_CHAIN)
    assert "file 'raw.csv' is missing" in _reasons(plan, "a.parquet")


@pytest.mark.parametrize("kind", ["directory", pytest.param("unreadable", marks=NOT_ROOT)])
def test_a_preview_with_an_unreadable_input_completes(
    tmp_path: Path, import_from: ImportFrom, kind: str
) -> None:
    """With a root input replaced by a directory, and with one without read permission, a preview completes and the reading step's reason reads: file '<key>' cannot be read."""
    prefix = f"fs_unread_{kind}"
    repo = _repository(tmp_path / "repo", prefix)
    pipeline = _defined(import_from, repo, prefix, tmp_path / "out")
    assert run(pipeline) == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    raw = repo / "data" / "raw.csv"

    if kind == "directory":
        raw.unlink()
        raw.mkdir()
    else:
        raw.chmod(0)
    plan = preview(pipeline)

    assert planned_step(plan, "a.parquet").would_run
    assert "file 'raw.csv' cannot be read" in _reasons(plan, "a.parquet")


@pytest.mark.parametrize("jobmon", [False, True], ids=["local", "bridged"])
@pytest.mark.parametrize(
    "fault, phrase", [("deleted", "is missing"), ("directory", "cannot be read")]
)
def test_a_build_with_a_deleted_input_fails_its_reader_before_the_body(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, jobmon: bool, fault: str, phrase: str
) -> None:
    """A build with a deleted root input reports the step that reads it as failed without running its body (a marker file the body would write does not exist), with a message that names the input ('<name> is missing'), and reports the step below as skipped because a previous step failed; the same through FakeJobmon, and the same for a root input replaced by a directory ('<name> cannot be read')."""
    raw = _write(tmp_path / "data", {"raw.csv": _FIRST}) / "raw.csv"
    marker = tmp_path / "the_body_ran"
    pipeline = Pipeline(tmp_path / "out", _RUN_NAME, root_inputs={"raw.csv": raw})
    pipeline.add_command_step(
        f"touch {shlex.quote(str(marker))} && cp {{raw}} {{out}}",
        inputs={"raw": "raw.csv"},
        outputs={"out": "a.csv"},
        name="reader",
    )
    pipeline.add_command_step(
        "cp {a} {out}", inputs={"a": "a.csv"}, outputs={"out": "b.csv"}, name="below"
    )
    if jobmon:
        _through_fake_jobmon(monkeypatch)

    raw.unlink()
    if fault == "directory":
        raw.mkdir()
    error = _failure(pipeline, jobmon)

    assert error.outcomes == {
        "reader": TaskOutcome.FAIL,
        "below": TaskOutcome.SKIP_PREVIOUS_FAILED,
    }
    assert list(error.failures) == ["reader"]
    assert f"raw.csv {phrase}" in str(error), str(error)
    assert not marker.exists()


@pytest.mark.parametrize("jobmon", [False, True], ids=["local", "bridged"])
@pytest.mark.parametrize(
    "leaves, phrase", [("nothing", "is missing"), ("directory", "cannot be read")]
)
def test_a_step_that_writes_no_product_fails_after_its_body(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, jobmon: bool, leaves: str, phrase: str
) -> None:
    """A step whose body returns without writing its declared product is reported as failed after the body ran, with a message that names the product ('<name> is missing'), in a local build and through FakeJobmon; a body that leaves a directory where the product file should be fails the same way with '<name> cannot be read'."""
    marker = tmp_path / "the_body_ran"
    pipeline = Pipeline(tmp_path / "out", _RUN_NAME)
    body = f"touch {shlex.quote(str(marker))}"
    if leaves == "directory":
        body += " && mkdir -p {out}"
    pipeline.add_command_step(body, outputs={"out": "never.txt"}, name="step")
    if jobmon:
        _through_fake_jobmon(monkeypatch)

    error = _failure(pipeline, jobmon)

    assert error.outcomes == {"step": TaskOutcome.FAIL}
    assert f"never.txt {phrase}" in str(error), str(error)
    assert marker.exists()
    assert not (tmp_path / "out" / _RUN_NAME / "never.txt").is_file()


def test_no_missing_or_unreadable_state_is_saved(tmp_path: Path) -> None:
    """After builds in which a step failed for a missing input and for an unwritten product, no state in pytask.lock or its journal starts with 'missing-' or 'unreadable-'."""
    raw = _write(tmp_path / "data", {"raw.csv": _FIRST}) / "raw.csv"
    pipeline = Pipeline(tmp_path / "out", _RUN_NAME, root_inputs={"raw.csv": raw})
    pipeline.add_command_step("touch {out}", outputs={"out": "made.txt"}, name="succeeds")
    pipeline.add_command_step(
        "cp {raw} {out}", inputs={"raw": "raw.csv"}, outputs={"out": "a.csv"}, name="reader"
    )
    pipeline.add_command_step("true", outputs={"out": "never.txt"}, name="writes_nothing")
    raw.unlink()

    for _ in range(2):
        error = _failure(pipeline, jobmon=False)

        assert set(error.failures) == {"reader", "writes_nothing"}
        assert "succeeds" in lockfile_entries(pipeline.state)
        strings = _saved_strings(pipeline.state)
        assert _holding(strings, "missing-") == []
        assert _holding(strings, "unreadable-") == []


@NOT_ROOT
def test_a_product_made_unreadable_after_a_build_reruns_its_step(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """After a build, a product whose read permission is removed makes a preview list its step as would run with a 'cannot be read' reason."""
    repo = _repository(tmp_path / "repo", "fs_product")
    pipeline = _defined(import_from, repo, "fs_product", tmp_path / "out")
    assert run(pipeline) == dict.fromkeys(_CHAIN, TaskOutcome.SUCCESS)
    product = tmp_path / "out" / _RUN_NAME / "a.parquet"
    assert product.is_file()

    product.chmod(0)
    plan = preview(pipeline)

    assert planned_step(plan, "a.parquet").would_run
    reasons = _reasons(plan, "a.parquet")
    assert [reason for reason in reasons if "cannot be read" in reason], reasons


def test_a_run_directory_without_its_sentinel_reruns_its_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A simulation step whose run directory lost its sentinel file is listed by a preview as would run with a reason that reads: run directory '<key>' is missing."""
    base = tmp_path.resolve()
    monkeypatch.setenv(LOG_VARIABLE, str(base / "psimulate_calls.jsonl"))
    for variable in KNOB_VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    pipeline = Pipeline(base / "out", _RUN_NAME)
    pipeline.add_simulation_step(
        spec=write_spec(base / "model" / "toy_model.yaml"),
        branches=write_branches(base / "model" / "branches.yaml"),
        outputs=_SIMULATION,
        env=str(make_stub_env(base / "env")),
        options={"project": "proj_simscience", "no_slack": True},
    )
    assert run(pipeline) == {_SIMULATION: TaskOutcome.SUCCESS}
    [task] = freeze(pipeline).tasks
    [directory] = [
        output for output in task.outputs.values() if isinstance(output, RunDirectoryNode)
    ]
    sentinel = directory.path / directory.sentinel
    assert sentinel.is_file()
    saved = _saved_strings(pipeline.state)
    assert _holding(saved, f"out:{_RUN_NAME}/{_SIMULATION}"), sorted(saved)

    sentinel.unlink()
    plan = preview(pipeline)

    assert planned_step(plan, _SIMULATION).would_run
    assert f"run directory {_SIMULATION!r} is missing" in _reasons(plan, _SIMULATION)
