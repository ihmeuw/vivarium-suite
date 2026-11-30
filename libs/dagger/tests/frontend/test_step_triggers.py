"""Tests of builds and previews of steps whose code cannot be followed."""

import os
import sys
from pathlib import Path
from types import ModuleType

import pytest
from click.testing import CliRunner
from pytask import TaskOutcome

from tests.bridge.helpers import LONG_RECORD_INTERVAL, bound_names
from tests.frontend.conftest import ImportFrom
from tests.frontend.test_python_step_code_identity import _write
from vivarium.dagger.backend.code_identity import CONSTRUCTS, code_part
from vivarium.dagger.backend.preview import Reason, StepPreview
from vivarium.dagger.bridge import execute
from vivarium.dagger.cli import dagger
from vivarium.dagger.frontend import preview, run
from vivarium.dagger.frontend.builder import Pipeline
from vivarium.dagger.harness import FakeJobmon

_PROJECT = {"project": "proj_test"}
"""The ``jobmon_resources`` that give every step a project."""

_STEPS = """\
import pandas as pd


def make() -> pd.DataFrame:
    return pd.DataFrame({"n": [1, 2, 3]})


def double(source: str) -> pd.DataFrame:
    return pd.DataFrame({"n": pd.read_parquet(source)["n"] * 2})
"""
"""A module of step functions that imports only installed code."""

_PROCESS_STEPS = """\
import subprocess
import sys

import pandas as pd


def make() -> pd.DataFrame:
    subprocess.run([sys.executable, "-c", "pass"], check=True)
    return pd.DataFrame({"n": [1, 2, 3]})
"""
"""A module whose step function starts a process."""

_PROCESS_CALL = "subprocess.run("
"""The text of the line that holds the construct of :data:`_PROCESS_STEPS`."""

_BROKEN = "def broken(:\n    pass\n"
"""A file that no interpreter can parse."""

_UNPARSED_STEPS = f"def load() -> None:\n    import trg_unparsed_broken\n\n\n{_STEPS}"
"""A module of step functions with a function, which nothing calls, that imports
``trg_unparsed_broken``."""

_DEFINITION = """\
from pathlib import Path

import trg_cli_steps
from vivarium.dagger.frontend import Pipeline

HERE = Path(__file__).resolve().parent


def pipeline():
    p = Pipeline(HERE / "out", "run1", state=HERE / "state", repository_root=HERE)
    p.add_python_step(trg_cli_steps.make, inputs={}, outputs="a.parquet", name="a")
    return p
"""
"""A definition of one python step whose module starts a process."""


def _line_of(source: str, text: str) -> int:
    """Return the number, from 1, of the one line of ``source`` that holds ``text``."""
    [line] = [n for n, held in enumerate(source.splitlines(), 1) if text in held]
    return line


def _one_step(module: ModuleType, tmp_path: Path, repository_root: Path | None) -> Pipeline:
    """Return a pipeline of the one step 'a.parquet', which calls ``module.make``."""
    pipeline = Pipeline(tmp_path / "out", "run1", repository_root=repository_root)
    pipeline.add_python_step(module.make, inputs={}, outputs="a.parquet")
    return pipeline


def _step(plan: list[StepPreview], name: str) -> StepPreview:
    """Return the entry of the step ``name`` in ``plan``."""
    [entry] = [step for step in plan if step.name == name]
    return entry


def _code_reason(plan: list[StepPreview], name: str) -> Reason:
    """Return the one reason of the step ``name`` that is about the step's code."""
    entry = _step(plan, name)
    reasons = [reason for reason in entry.reasons if reason.node == f"code of {name!r}"]
    assert len(reasons) == 1, entry.reasons
    return reasons[0]


def test_a_python_step_that_starts_a_process_runs_in_two_consecutive_builds(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """A python step whose module calls subprocess.run reports SUCCESS in each of two in-process builds with nothing changed, and a sibling step without a construct reports SKIP_UNCHANGED in the second."""
    repo = _write(
        tmp_path / "repo",
        {"trg_two_process.py": _PROCESS_STEPS, "trg_two_plain.py": _STEPS},
    )
    pipeline = Pipeline(tmp_path / "out", "run1", repository_root=repo)
    pipeline.add_python_step(
        import_from(repo, "trg_two_process").make, inputs={}, outputs="process.parquet"
    )
    pipeline.add_python_step(
        import_from(repo, "trg_two_plain").make, inputs={}, outputs="plain.parquet"
    )

    first = run(pipeline)
    second = run(pipeline)

    assert first == {
        "process.parquet": TaskOutcome.SUCCESS,
        "plain.parquet": TaskOutcome.SUCCESS,
    }
    assert second == {
        "process.parquet": TaskOutcome.SUCCESS,
        "plain.parquet": TaskOutcome.SKIP_UNCHANGED,
    }


def test_a_python_step_with_a_construct_is_submitted_again_through_the_bridge(
    tmp_path: Path, import_from: ImportFrom, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through FakeJobmon, the step with the construct is bound in both of two consecutive builds and the sibling step only in the first."""
    repo = _write(
        tmp_path / "repo",
        {"trg_bridge_process.py": _PROCESS_STEPS, "trg_bridge_plain.py": _STEPS},
    )
    pipeline = Pipeline(tmp_path / "out", "run1", repository_root=repo)
    pipeline.add_python_step(
        import_from(repo, "trg_bridge_process").make, inputs={}, outputs="process.parquet"
    )
    pipeline.add_python_step(
        import_from(repo, "trg_bridge_plain").make, inputs={}, outputs="plain.parquet"
    )
    # The node runners are child processes, which import the steps by reference.
    paths = [str(repo), os.environ.get("PYTHONPATH", "")]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(path for path in paths if path))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    # As the bridge tests' own fixtures do: no Slurm lookup, and no recording mid-run.
    monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    monkeypatch.setattr(execute, "_RECORD_INTERVAL_SECONDS", LONG_RECORD_INTERVAL)

    with FakeJobmon() as jobmon:
        first = run(pipeline, jobmon=True, jobmon_resources=dict(_PROJECT))
        run(pipeline, jobmon=True, jobmon_resources=dict(_PROJECT))

    assert first == {
        "process.parquet": TaskOutcome.SUCCESS,
        "plain.parquet": TaskOutcome.SUCCESS,
    }
    assert [sorted(plan) for plan in bound_names(jobmon)] == [
        ["plain.parquet", "process.parquet"],
        ["process.parquet"],
    ]


def test_a_construct_in_an_editable_library_lets_the_step_skip(
    tmp_path: Path, import_from: ImportFrom, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A python step whose module imports a library that is installed editable outside the repository root, and that starts a process, reports SKIP_UNCHANGED in a second build with nothing changed and SUCCESS in a build after a code edit to the library's file."""
    library = 'import subprocess\n\n\ndef shell() -> None:\n    subprocess.run("{}")\n'
    source = _write(tmp_path / "editable" / "src", {"trg_edlib.py": library.format("true")})
    site = tmp_path / "env" / "lib" / "python3" / "site-packages"
    site.mkdir(parents=True)
    (site / "__editable__.trg_edlib-0.1.pth").write_text(f"{source}\n")
    monkeypatch.syspath_prepend(str(site))
    import_from(source, "trg_edlib")
    repo = _write(tmp_path / "repo", {"trg_ed_steps.py": f"import trg_edlib\n{_STEPS}"})
    pipeline = _one_step(import_from(repo, "trg_ed_steps"), tmp_path, repo)

    first = run(pipeline)
    unchanged = run(pipeline)
    (source / "trg_edlib.py").write_text(library.format("false"))
    edited = run(pipeline)

    assert first == {"a.parquet": TaskOutcome.SUCCESS}
    assert unchanged == {"a.parquet": TaskOutcome.SKIP_UNCHANGED}
    assert edited == {"a.parquet": TaskOutcome.SUCCESS}


def test_the_preview_shows_the_file_the_line_and_the_construct(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """After one build, the preview of a python step with subprocess.run at a known line has a reason whose node is "code of '<step>'", whose detail holds the file relative to the repository root, that line and the 'process' phrase, and str(reason) contains the detail."""
    repo = _write(
        tmp_path / "repo",
        {"trg_shown_pkg/__init__.py": "", "trg_shown_pkg/steps.py": _PROCESS_STEPS},
    )
    pipeline = _one_step(import_from(repo, "trg_shown_pkg.steps"), tmp_path, repo)
    line = _line_of(_PROCESS_STEPS, _PROCESS_CALL)
    assert run(pipeline) == {"a.parquet": TaskOutcome.SUCCESS}

    plan = preview(pipeline)

    assert _step(plan, "a.parquet").would_run
    reason = _code_reason(plan, "a.parquet")
    expected = f"trg_shown_pkg/steps.py:{line}: {CONSTRUCTS['process']}"
    assert any(expected in detail for detail in reason.detail), reason.detail
    assert str(reason).endswith(f"({'; '.join(reason.detail)})"), str(reason)


def test_the_preview_marks_every_step_below_as_would_run(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """In a chain of three python steps whose first has a construct, after one build the preview shows the first with the code reason and detail, and the other two as would run with a 'would run first' reason."""
    repo = _write(
        tmp_path / "repo",
        {"trg_chain_first.py": _PROCESS_STEPS, "trg_chain_rest.py": _STEPS},
    )
    first = import_from(repo, "trg_chain_first")
    rest = import_from(repo, "trg_chain_rest")
    pipeline = _one_step(first, tmp_path, repo)
    pipeline.add_python_step(rest.double, inputs={"source": "a.parquet"}, outputs="b.parquet")
    pipeline.add_python_step(rest.double, inputs={"source": "b.parquet"}, outputs="c.parquet")
    steps = ("a.parquet", "b.parquet", "c.parquet")
    line = _line_of(_PROCESS_STEPS, _PROCESS_CALL)
    assert run(pipeline) == dict.fromkeys(steps, TaskOutcome.SUCCESS)

    plan = preview(pipeline)

    assert [step.name for step in plan if step.would_run] == list(steps)
    reason = _code_reason(plan, "a.parquet")
    expected = f"trg_chain_first.py:{line}: {CONSTRUCTS['process']}"
    assert any(expected in detail for detail in reason.detail), reason.detail
    for name in ("b.parquet", "c.parquet"):
        reasons = _step(plan, name).reasons
        assert any(
            below.kind == "cascade" and "would run first" in str(below) for below in reasons
        ), reasons


def test_removing_the_construct_lets_the_step_skip(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """After the construct is removed from the step's file, the next build runs the step, and the build after that reports SKIP_UNCHANGED and a preview with no reason for it."""
    repo = _write(tmp_path / "repo", {"trg_removed_steps.py": _PROCESS_STEPS})
    pipeline = _one_step(import_from(repo, "trg_removed_steps"), tmp_path, repo)
    assert run(pipeline) == {"a.parquet": TaskOutcome.SUCCESS}

    (repo / "trg_removed_steps.py").write_text(_STEPS)
    after_removal = run(pipeline)
    unchanged = run(pipeline)
    plan = preview(pipeline)

    assert after_removal == {"a.parquet": TaskOutcome.SUCCESS}
    assert unchanged == {"a.parquet": TaskOutcome.SKIP_UNCHANGED}
    assert not _step(plan, "a.parquet").would_run
    assert _step(plan, "a.parquet").reasons == []


def test_the_preview_shows_an_earlier_kind_of_reason_too(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """A python step whose code part is not established because the pipeline has no repository root has that reason as its preview detail."""
    plain = _write(tmp_path / "plain", {"trg_rootless_steps.py": _PROCESS_STEPS})
    module = import_from(plain, "trg_rootless_steps")
    assert module.__file__ is not None
    pipeline = _one_step(module, tmp_path, None)
    start = Path(module.__file__).resolve()

    plan = preview(pipeline)

    earlier = code_part(start, None, list(sys.path), module=module.__name__).reason
    assert earlier is not None
    assert "trg_rootless_steps.py" in earlier, earlier
    for phrase in CONSTRUCTS.values():
        assert phrase not in earlier, earlier
    assert _step(plan, "a.parquet").would_run
    assert _code_reason(plan, "a.parquet").detail == (earlier,)


def test_a_step_with_an_established_code_part_has_no_detail(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """A python step with no construct, previewed before its first build and after a code edit, has reasons with an empty detail."""
    repo = _write(tmp_path / "repo", {"trg_followed_steps.py": _STEPS})
    pipeline = _one_step(import_from(repo, "trg_followed_steps"), tmp_path, repo)

    before = preview(pipeline)
    assert run(pipeline) == {"a.parquet": TaskOutcome.SUCCESS}
    (repo / "trg_followed_steps.py").write_text(_STEPS.replace("[1, 2, 3]", "[4, 5, 6, 7]"))
    edited = preview(pipeline)

    for plan in (before, edited):
        entry = _step(plan, "a.parquet")
        assert entry.would_run
        assert entry.reasons
        assert [reason.detail for reason in entry.reasons] == [()] * len(entry.reasons)
    assert _code_reason(edited, "a.parquet").kind == "changed"


def test_the_cli_preview_line_includes_the_detail(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """The line that `dagger run --dry-run` (or the CLI's preview command) prints for a step with a construct contains the file, the line and the phrase."""
    repo = _write(
        tmp_path / "repo",
        {"trg_cli_steps.py": _PROCESS_STEPS, "trg_cli_definition.py": _DEFINITION},
    )
    import_from(repo, "trg_cli_steps")
    line = _line_of(_PROCESS_STEPS, _PROCESS_CALL)

    definition = repo / "trg_cli_definition.py"

    result = CliRunner().invoke(dagger, ["preview", "-c", str(definition)])

    assert result.exit_code == 0, result.output
    [printed] = [text for text in result.output.splitlines() if text.startswith("run  a")]
    assert f"trg_cli_steps.py:{line}: {CONSTRUCTS['process']}" in printed, printed


def test_a_preview_does_not_fail_for_a_file_that_does_not_parse(
    tmp_path: Path, import_from: ImportFrom
) -> None:
    """The preview, before any build, of a pipeline whose python step imports a first-party file with a syntax error returns normally, the detail of the step's code reason holds the 'parse' phrase and that file, and no other reason of the step has a detail."""
    repo = _write(
        tmp_path / "repo",
        {"trg_unparsed_steps.py": _UNPARSED_STEPS, "trg_unparsed_broken.py": _BROKEN},
    )
    pipeline = _one_step(import_from(repo, "trg_unparsed_steps"), tmp_path, repo)

    plan = preview(pipeline)

    entry = _step(plan, "a.parquet")
    assert entry.would_run
    code = _code_reason(plan, "a.parquet")
    assert any(
        "trg_unparsed_broken.py" in reason and CONSTRUCTS["parse"] in reason
        for reason in code.detail
    ), code.detail
    others = [reason for reason in entry.reasons if reason is not code]
    assert [reason.detail for reason in others] == [()] * len(others), others
