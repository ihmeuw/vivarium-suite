import io
import json
from pathlib import Path
from time import time
from typing import cast

import dill
import pandas as pd
import pytest
from pytest_mock import MockerFixture

from tests.conftest import make_job_parameters
from vivarium.psimulate.jobs import JobParameters
from vivarium.psimulate.vipin.perf_counters import CounterSnapshot
from vivarium.psimulate.worker.vivarium_work_horse import (
    BackupLoadError,
    ParallelSimulation,
    do_sim_epilogue,
    get_backup,
    get_sim_from_backup,
    remove_backups,
    work_horse,
)

_MODULE = "vivarium.psimulate.worker.vivarium_work_horse"


@pytest.mark.parametrize(
    "make_dir, has_metadata_file, has_backup, multiple_backups, backup_freq",
    [
        (False, False, False, False, 300),
        (True, False, False, False, 300),
        (True, True, False, False, 300),
        (True, True, True, False, 300),
        (True, True, True, True, 300),
        # Skip backups
        (True, True, True, False, None),
    ],
)
def test_get_backup(
    tmp_path: Path,
    make_dir: bool,
    has_metadata_file: bool,
    has_backup: bool,
    multiple_backups: bool,
    backup_freq: int | None,
) -> None:
    task_id = "test_task_id"
    input_draw = 1
    random_seed = 2
    branch_configuration = {"branch_key": "branch_value"}
    job_id = "prev_job"
    job_parameters = make_job_parameters(
        model_specification="dummy",
        branch_configuration=branch_configuration,
        input_draw=input_draw,
        random_seed=random_seed,
        backup_configuration={
            "backup_freq": backup_freq,
            "backup_dir": tmp_path / "backups",
            "backup_metadata_path": tmp_path / "backups" / "backup_metadata.csv",
        },
    )
    if make_dir:
        (tmp_path / "backups").mkdir(exist_ok=False)
        if has_metadata_file:
            metadata_draw = input_draw if has_backup else 7
            metadata = pd.DataFrame(
                {
                    "input_draw": [metadata_draw],
                    "random_seed": [random_seed],
                    "job_id": job_id,
                    "branch_key": ["branch_value"],
                },
                {
                    "input_draw": [input_draw],
                    "random_seed": [random_seed + 5],
                    "job_id": "different_job",
                    "branch_key": ["branch_value"],
                },
            )
            if multiple_backups:
                new_row = pd.DataFrame(
                    {
                        "input_draw": [input_draw],
                        "random_seed": [random_seed],
                        "job_id": "stale_job",
                        "branch_key": ["branch_value"],
                    }
                )
                metadata = pd.concat([metadata, new_row])
            metadata.to_csv(tmp_path / "backups" / "backup_metadata.csv", index=False)

    if make_dir and has_metadata_file and has_backup:

        def write_pickle(filename: str, pickle: list[int]) -> None:
            pickle_path = tmp_path / "backups" / f"{filename}.pkl"
            with open(pickle_path, "wb") as f:
                dill.dump(pickle, f)

        if multiple_backups:
            write_pickle("stale_job", [9, 8, 7, 6, 5])
        write_pickle("different_job", [6, 7, 8, 9, 10])
        correct_pickle = [1, 2, 3, 4, 5]
        write_pickle(job_id, correct_pickle)

        backup = cast(list[int], get_backup(job_parameters))
        assert backup == correct_pickle
        assert not (tmp_path / "backups" / "stale_job.pkl").exists()
        assert (tmp_path / "backups" / "different_job.pkl").exists()
        if backup_freq is not None:
            assert not (tmp_path / "backups" / f"{job_id}.pkl").exists()
            assert (tmp_path / "backups" / f"{job_parameters.task_id}.pkl").exists()
        else:
            # No rename occurs, so the original pickle stays and no log is emitted.
            assert (tmp_path / "backups" / f"{job_id}.pkl").exists()
            assert not (tmp_path / "backups" / f"{job_parameters.task_id}.pkl").exists()
    else:
        backup = cast(list[int], get_backup(job_parameters))
        assert not backup


def test_get_backup_raises_when_backup_cannot_be_loaded(tmp_path: Path) -> None:
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    metadata_path = backup_dir / "backup_metadata.csv"
    job_parameters = make_job_parameters(
        model_specification="dummy",
        input_draw=1,
        random_seed=2,
        backup_configuration={
            "backup_freq": 300,
            "backup_dir": backup_dir,
            "backup_metadata_path": metadata_path,
        },
    )
    pd.DataFrame({"input_draw": [1], "random_seed": [2], "job_id": ["prev_job"]}).to_csv(
        metadata_path, index=False
    )
    backup_path = backup_dir / "prev_job.pkl"
    backup_path.write_bytes(b"not a pickle")

    with pytest.raises(BackupLoadError, match="prev_job.pkl exists but cannot be loaded"):
        get_backup(job_parameters)
    # The backup stays in place so that the user can inspect or delete it.
    assert backup_path.exists()


def test_get_backup_raises_when_metadata_does_not_match_job(tmp_path: Path) -> None:
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    metadata_path = backup_dir / "backup_metadata.csv"
    job_parameters = make_job_parameters(
        model_specification="dummy",
        backup_configuration={
            "backup_freq": 300,
            "backup_dir": backup_dir,
            "backup_metadata_path": metadata_path,
        },
    )
    # psimulate writes this file, so a missing column is a bug, not a missing backup.
    pd.DataFrame({"job_id": ["prev_job"]}).to_csv(metadata_path, index=False)

    with pytest.raises(pd.errors.UndefinedVariableError, match="input_draw"):
        get_backup(job_parameters)


def test_remove_backups(tmp_path: Path) -> None:
    # Ensure deleting non-existent file does not raise an error
    remove_backups(tmp_path / "job_id.pkl")
    # touch a file
    (tmp_path / "job_id.pkl").touch()
    assert (tmp_path / "job_id.pkl").exists()
    # remove the file
    remove_backups(tmp_path / "job_id.pkl")
    assert not (tmp_path / "job_id.pkl").exists()


def test_work_horse_does_not_report_its_own_failure(
    mocker: MockerFixture, captured_logs: io.StringIO
) -> None:
    """A failing simulation propagates out of the work horse unreported, leaving
    ``main()`` as the single place a task failure is logged."""
    job_parameters = make_job_parameters()
    mocker.patch(f"{_MODULE}.ENV_VARIABLES")
    mocker.patch(f"{_MODULE}.get_backup", return_value=None)
    mocker.patch(f"{_MODULE}.initialize_new_sim", side_effect=RuntimeError("sim-boom"))

    with pytest.raises(RuntimeError, match="sim-boom"):
        work_horse(job_parameters)

    # Non-empty because the work horse still logs its start and exit; an empty
    # buffer would make the assertion below pass for the wrong reason.
    assert captured_logs.getvalue() != ""
    assert "Unhandled exception in worker" not in captured_logs.getvalue()


def test_get_sim_from_backup() -> None:
    backup = ParallelSimulation()  # returned by get_backup
    event = {"start": time()}
    sim, exec_time = get_sim_from_backup(event, backup)
    assert isinstance(sim, ParallelSimulation)
    assert isinstance(exec_time, dict)
    assert "setup_minutes" in exec_time.keys()
    assert backup == sim


def _run_epilogue(worker_logs: Path) -> JobParameters:
    """Call ``do_sim_epilogue`` for a job whose worker logs root is ``worker_logs``."""
    job_parameters = make_job_parameters(
        input_draw=3,
        random_seed=7,
        branch_configuration={"intervention": "base"},
        worker_logging_root=str(worker_logs),
    )
    now = time()
    event = {"start": now - 120.0, "results_start": now - 30.0, "end": now}
    exec_time = {"setup_minutes": 0.5, "main_loop_minutes": 1.0}
    start = CounterSnapshot()
    end = CounterSnapshot()
    do_sim_epilogue(start, end, event, exec_time, job_parameters)
    return job_parameters


def _assert_single_perf_record(perf_log: Path, job_parameters: JobParameters) -> None:
    """The file holds one serialized loguru record whose message is this job's perf data."""
    lines = perf_log.read_text().splitlines()
    assert len(lines) == 1
    message = json.loads(lines[0])["record"]["message"]
    perf = json.loads(message)
    assert perf["job_hash"] == job_parameters.task_id
    assert perf["draw"] == job_parameters.input_draw
    assert perf["seed"] == job_parameters.random_seed


@pytest.fixture()
def jobmon_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Set the Jobmon env vars the epilogue requires."""
    monkeypatch.setenv("JOBMON_TASK_ID", "42")
    monkeypatch.setenv("JOBMON_WORKFLOW_RUN_ID", "1001")
    return monkeypatch


def test_do_sim_epilogue_writes_perf_log_into_array_job_dir(
    tmp_path: Path, jobmon_env: pytest.MonkeyPatch
) -> None:
    """With SLURM array env vars set, the perf record lands in worker_logs/<A>/perf.<A>_<a>.<hash>.log, even when <A>/ does not exist yet."""
    jobmon_env.setenv("SLURM_ARRAY_JOB_ID", "525")
    jobmon_env.setenv("SLURM_ARRAY_TASK_ID", "3")
    worker_logs = tmp_path / "worker_logs"
    worker_logs.mkdir()
    assert not (worker_logs / "525").exists()

    job_parameters = _run_epilogue(worker_logs)

    perf_log = worker_logs / "525" / f"perf.525_3.{job_parameters.task_id}.log"
    assert perf_log.is_file()
    _assert_single_perf_record(perf_log, job_parameters)
    # Nothing is written to the flat layout.
    assert [p for p in worker_logs.iterdir() if p.is_file()] == []


def test_do_sim_epilogue_writes_flat_perf_log_without_array_ids(
    tmp_path: Path, jobmon_env: pytest.MonkeyPatch
) -> None:
    """Without SLURM array env vars, the perf record lands in worker_logs/perf.<hash>.log."""
    jobmon_env.delenv("SLURM_ARRAY_JOB_ID", raising=False)
    jobmon_env.delenv("SLURM_ARRAY_TASK_ID", raising=False)
    worker_logs = tmp_path / "worker_logs"
    worker_logs.mkdir()

    job_parameters = _run_epilogue(worker_logs)

    perf_log = worker_logs / f"perf.{job_parameters.task_id}.log"
    assert perf_log.is_file()
    _assert_single_perf_record(perf_log, job_parameters)
    # No job subdirectory is created.
    assert list(worker_logs.iterdir()) == [perf_log]
