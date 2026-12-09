import json
from pathlib import Path

import pandas as pd
import pytest
from loguru import logger

from vivarium.psimulate.paths import build_perf_log_filename, build_perf_log_path
from vivarium.psimulate.vipin.perf_report import (
    PERF_LOG_PATTERN,
    PerformanceSummary,
    print_stat_report,
    report_performance,
)

TASK_ID = "0123456789abcdef"


def test_print_stat_report_emits_at_warning() -> None:
    """The end-of-run performance report is emitted at WARNING so it stays
    visible under psimulate's default (WARNING) terminal verbosity."""
    levels: list[str] = []
    sink_id = logger.add(
        lambda message: levels.append(message.record["level"].name), level="DEBUG"
    )
    try:
        # Minimal performance frame: one exec_time_ column, no scenario columns.
        perf_df = pd.DataFrame({"exec_time_total_minutes": [1.0, 2.0, 3.0]})
        print_stat_report(perf_df, scenario_cols=[])
    finally:
        logger.remove(sink_id)

    # The report must be logged, and at WARNING (not INFO, which would be hidden
    # under the default verbosity).
    assert levels == ["WARNING"]


def test_clean_perf_logs_discovers_prefixed_and_legacy(tmp_path: Path) -> None:
    """clean_perf_logs finds both the SLURM-prefixed and legacy perf-log names,
    and leaves everything else (e.g. the summary) alone."""
    (tmp_path / f"perf.525_3.{TASK_ID}.log").write_text("{}")
    (tmp_path / f"perf.{TASK_ID}.log").write_text("{}")
    (tmp_path / "log_summary.csv").write_text("keep me")

    PerformanceSummary(tmp_path).clean_perf_logs()

    assert {p.name for p in tmp_path.iterdir()} == {"log_summary.csv"}


def test_reader_discovers_name_the_worker_writes(tmp_path: Path) -> None:
    """The name the worker builds on the cluster is discovered by the reader -
    guards the writer<->reader contract end to end."""
    (tmp_path / build_perf_log_filename(TASK_ID, "525", "3")).write_text("{}")

    PerformanceSummary(tmp_path).clean_perf_logs()

    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "name",
    [
        f"perf.525_3.{TASK_ID}.log",  # prefixed
        f"perf.525_31.{TASK_ID}.log",  # multi-digit array task id
        f"perf.{TASK_ID}.log",  # legacy, unprefixed
    ],
)
def test_perf_log_pattern_accepts_valid_names(name: str) -> None:
    assert PERF_LOG_PATTERN.fullmatch(name)


@pytest.mark.parametrize(
    "name",
    [
        "log_summary.csv",
        "main.log",
        f"perf.525_3{TASK_ID}.log",  # missing the '.' delimiter after the array id
        "perf.0123456789abcde.log",  # 15-char hash, too short
    ],
)
def test_perf_log_pattern_rejects_non_perf_names(name: str) -> None:
    assert PERF_LOG_PATTERN.fullmatch(name) is None


def _task_id(n: int) -> str:
    """A distinct 16-hex task-id hash."""
    return f"{n:016x}"


def _touch(path: Path, text: str = "{}") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _perf_log_line(task_id: str, draw: int, seed: int, task_number: str) -> str:
    """One line in the shape loguru writes with ``serialize=True`` for a worker perf record."""
    message = json.dumps(
        {
            "host": "node-1",
            "job_number": "1001",
            "task_number": task_number,
            "job_hash": task_id,
            "draw": draw,
            "seed": seed,
            "scenario": {"intervention": "base"},
            "event": {"start": 1.0e9, "results_start": 1.0e9 + 90, "end": 1.0e9 + 120},
            "exec_time": {"results_minutes": 0.5, "total_minutes": 2.0},
        }
    )
    return json.dumps({"text": message + "\n", "record": {"message": message}}) + "\n"


def test_find_perf_logs_finds_logs_in_job_subdirs(tmp_path: Path) -> None:
    """Perf logs in several <array_job_id> subdirectories are all found."""
    expected = {
        _touch(tmp_path / "525" / f"perf.525_1.{_task_id(1)}.log"),
        _touch(tmp_path / "525" / f"perf.525_2.{_task_id(2)}.log"),
        _touch(tmp_path / "600" / f"perf.600_1.{_task_id(3)}.log"),
        _touch(tmp_path / "601" / f"perf.601_14.{_task_id(4)}.log"),
    }

    assert set(PerformanceSummary(tmp_path).find_perf_logs()) == expected


def test_find_perf_logs_finds_flat_and_subdir_logs_together(tmp_path: Path) -> None:
    """A mix of flat (legacy) perf logs and subdirectory perf logs is found in full."""
    expected = {
        _touch(tmp_path / f"perf.{_task_id(1)}.log"),
        _touch(tmp_path / f"perf.{_task_id(2)}.log"),
        _touch(tmp_path / "525" / f"perf.525_1.{_task_id(3)}.log"),
        _touch(tmp_path / "600" / f"perf.600_2.{_task_id(4)}.log"),
    }

    assert set(PerformanceSummary(tmp_path).find_perf_logs()) == expected


def test_find_perf_logs_skips_non_perf_files_in_subdirs(tmp_path: Path) -> None:
    """.o, .e, and other non-perf files in a job subdirectory are not returned."""
    job_dir = tmp_path / "525"
    perf_log = _touch(job_dir / f"perf.525_3.{_task_id(1)}.log")
    _touch(job_dir / "psimulate_task_3.o525_3", "stdout")
    _touch(job_dir / "psimulate_task_3.e525_3", "stderr")
    _touch(job_dir / "notes.txt", "other")
    _touch(job_dir / "log_summary.csv", "other")

    assert set(PerformanceSummary(tmp_path).find_perf_logs()) == {perf_log}


def test_find_perf_logs_ignores_logs_nested_two_levels_deep(tmp_path: Path) -> None:
    """A perf log two directory levels below log_dir is not returned."""
    one_level = _touch(tmp_path / "525" / f"perf.525_3.{_task_id(1)}.log")
    _touch(tmp_path / "525" / "nested" / f"perf.525_4.{_task_id(2)}.log")

    assert set(PerformanceSummary(tmp_path).find_perf_logs()) == {one_level}


def test_clean_perf_logs_removes_subdir_logs_and_keeps_jobmon_logs(tmp_path: Path) -> None:
    """Cleanup deletes subdirectory perf logs but keeps the .o/.e logs and the job subdirectories."""
    perf_logs = []
    jobmon_logs = []
    for n, job_id in enumerate(["525", "600"]):
        job_dir = tmp_path / job_id
        perf_logs.append(_touch(job_dir / f"perf.{job_id}_1.{_task_id(n)}.log"))
        jobmon_logs.append(_touch(job_dir / f"psimulate_task_1.o{job_id}_1", "stdout"))
        jobmon_logs.append(_touch(job_dir / f"psimulate_task_1.e{job_id}_1", "stderr"))

    PerformanceSummary(tmp_path).clean_perf_logs()

    assert not any(p.exists() for p in perf_logs)
    assert all(p.is_file() for p in jobmon_logs)
    assert (tmp_path / "525").is_dir()
    assert (tmp_path / "600").is_dir()


def test_reader_discovers_path_the_worker_builds(tmp_path: Path) -> None:
    """A perf log written at the path build_perf_log_path gives for an array task is found and cleaned by vipin."""
    perf_log = _touch(build_perf_log_path(tmp_path, TASK_ID, "525", "3"))
    summary = PerformanceSummary(tmp_path)

    assert set(summary.find_perf_logs()) == {perf_log}

    summary.clean_perf_logs()

    assert not perf_log.exists()


def test_report_performance_summarizes_logs_across_job_dirs(tmp_path: Path) -> None:
    """End to end: perf logs spread across job subdirectories and the flat layout give one summary row each, log_summary.csv is written, and the perf logs are removed."""
    worker_logs = tmp_path / "worker_logs"
    worker_logs.mkdir()
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    # (task_id, draw, seed, array_job_id, array_task_id); the last one is flat.
    tasks = [
        (_task_id(1), 0, 0, "525", "1"),
        (_task_id(2), 0, 1, "525", "2"),
        (_task_id(3), 1, 0, "600", "1"),
        (_task_id(4), 1, 1, "", ""),
    ]
    perf_logs = []
    for task_id, draw, seed, array_job_id, array_task_id in tasks:
        path = build_perf_log_path(worker_logs, task_id, array_job_id, array_task_id)
        perf_logs.append(
            _touch(path, _perf_log_line(task_id, draw, seed, task_number=task_id[-2:]))
        )
    jobmon_log = _touch(worker_logs / "525" / "psimulate_task_1.o525_1", "stdout")

    report_performance(
        input_directory=worker_logs,
        output_directory=output_dir,
        output_hdf=False,
        verbose=0,
    )

    summary_path = output_dir / "log_summary.csv"
    assert summary_path.is_file()
    summary = pd.read_csv(summary_path, dtype=str)
    assert len(summary) == len(tasks)
    assert set(summary["job_hash"]) == {task_id for task_id, *_ in tasks}
    assert not any(p.exists() for p in perf_logs)
    assert jobmon_log.is_file()
