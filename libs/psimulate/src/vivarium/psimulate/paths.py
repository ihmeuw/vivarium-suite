"""
====================
File Path Management
====================

"""

from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path
from typing import NamedTuple

from loguru import logger
from vivarium.cluster_tools import utilities as vct_utils
from vivarium.engine.interface.utilities import get_output_model_name_string

from vivarium.psimulate import COMMANDS

DEFAULT_LOAD_TESTS_DIR = "/mnt/team/simulation_science/priv/engineering/load_tests"
CENTRAL_PERFORMANCE_LOGS_DIRECTORY = Path(
    "/mnt/team/simulation_science/pub/performance_logs/"
)


def resolve_run_root(
    *,
    command: str,
    result_directory: Path,
    input_artifact_path: Path | None,
    input_model_spec_path: Path | None,
    launch_time: str,
) -> Path:
    """Return the timestamped root directory for a simulation run.

    ``run`` and ``load_test`` derive the root as a
    ``<name>/<launch_time>`` subdirectory of ``result_directory``;
    ``restart`` and ``expand`` are handed the root directly.

    Parameters
    ----------
    command
        The specific ``psimulate`` command being run.
    result_directory
        The path to the results directory.
    input_artifact_path
        The path to the data artifact.
    input_model_spec_path
        The path to the model specification file.
    launch_time
        Timestamp string (``YYYY_MM_DD_HH_MM_SS``) naming the run.

    Returns
    -------
        The root directory for the run's output.

    Raises
    ------
    ValueError
        If ``command`` is ``run`` and no model specification path is given.
    """
    if command == COMMANDS.run:
        if input_model_spec_path is None:
            raise ValueError("Model specification path must be provided for 'run' command.")
        model_name = get_output_model_name_string(input_artifact_path, input_model_spec_path)
        return result_directory / model_name / launch_time
    if command == COMMANDS.load_test:
        return result_directory / "load_test" / launch_time
    return result_directory


def build_perf_log_filename(
    task_id: str, array_job_id: str = "", array_task_id: str = ""
) -> str:
    """Return the worker perf-log filename ``perf.[<array_job_id>_<array_task_id>.]<task_id>.log``.

    The SLURM array id is inserted after ``perf.`` when both ids are set; otherwise this
    is the legacy ``perf.<task_id>.log``.
    """
    prefix = f"{array_job_id}_{array_task_id}." if array_job_id and array_task_id else ""
    return f"perf.{prefix}{task_id}.log"


def build_perf_log_path(
    worker_logging_root: Path,
    task_id: str,
    array_job_id: str = "",
    array_task_id: str = "",
) -> Path:
    """Return the path a worker writes its perf log to.

    When both SLURM array ids are set, the log goes in the ``<array_job_id>``
    subdirectory of ``worker_logging_root``. Jobmon writes the task's ``.o`` and
    ``.e`` logs to the same subdirectory. Otherwise the log goes directly in
    ``worker_logging_root``. The file name comes from
    :func:`build_perf_log_filename`.

    Parameters
    ----------
    worker_logging_root
        The root directory for worker logs.
    task_id
        The hash that identifies the simulation job.
    array_job_id
        The ``SLURM_ARRAY_JOB_ID`` of the worker, or an empty string.
    array_task_id
        The ``SLURM_ARRAY_TASK_ID`` of the worker, or an empty string.

    Returns
    -------
        The path of the worker's perf log.
    """
    filename = build_perf_log_filename(task_id, array_job_id, array_task_id)
    if array_job_id and array_task_id:
        return worker_logging_root / array_job_id / filename
    return worker_logging_root / filename


class InputPaths(NamedTuple):
    """Container class for input filepaths.

    In addition to the path attributes, this class provides a method to create
    the required directories.

    """

    model_specification: Path | None
    """The path to the model specification file."""
    branch_configuration: Path | None
    """The path to the branch configuration file."""
    artifact: Path | None
    """The path to the data artifact."""
    result_directory: Path
    """The path to the results directory."""

    @classmethod
    def from_entry_point_args(
        cls,
        *,  # No positional args allowed.
        result_directory: str | Path,
        input_model_specification_path: str | Path | None = None,
        input_branch_configuration_path: str | Path | None = None,
        input_artifact_path: str | Path | None = None,
    ) -> "InputPaths":
        """Create an instance of InputPaths from the arguments passed to the entry point.

        Parameters
        ----------
        result_directory
            The path to the results directory.
        input_model_specification_path
            The path to the model specification file.
        input_branch_configuration_path
            The path to the branch configuration file.
        input_artifact_path
            The path to the data artifact.

        Returns
        -------
            An instance of InputPaths.

        """

        results_directory_path = cls._coerce_path(result_directory)
        if results_directory_path is None:
            raise ValueError("Result directory must be provided.")

        return InputPaths(
            model_specification=cls._coerce_path(input_model_specification_path),
            branch_configuration=cls._coerce_path(input_branch_configuration_path),
            artifact=cls._coerce_path(input_artifact_path),
            result_directory=results_directory_path,
        )

    @staticmethod
    def _coerce_path(path: str | Path | None) -> Path | None:
        if path is not None:
            return Path(path) if not isinstance(path, Path) else path
        return None


class OutputPaths(NamedTuple):
    """Container class for output filepaths.

    In addition to the path attributes, this class provides a method to create
    the required directories as well as a class method to create an instance
    from the arguments passed to the entry point.

    """

    # Directories
    root: Path
    """The timestamped root directory for the simulation output."""

    logging_root: Path
    """The parent directory for all logs."""
    worker_logging_root: Path
    """The root directory for worker logs."""

    metadata_dir: Path
    """The directory for task metadata JSON files."""

    # Files
    # Environment configuration
    environment_file: Path
    """The path to the requirements.txt environment file."""

    # Simulation configuration
    model_specification: Path
    """The path to the model specification file."""
    keyspace: Path
    """The path to the simulation keyspace file."""
    branches: Path
    """The path to the simulation branches file."""

    # outputs
    results_dir: Path
    """The path to the results directory."""
    backup_dir: Path
    """The path to the simulation backup directory."""
    backup_metadata_path: Path
    """The path to the backup metadata file."""

    # will not be reliable if we parallelized across artifacts
    @property
    def artifact_name(self) -> str:
        """Name of the artifact."""
        return self.root.parent.stem

    @property
    def run_date(self) -> str:
        """Date of the simulation run."""
        runtime_info = self.logging_root.stem
        run_date = runtime_info[: runtime_info.rindex("_")]
        return run_date

    @property
    def run_type(self) -> str:
        """Type of the simulation run."""
        runtime_info = self.logging_root.stem
        run_type = runtime_info[runtime_info.rindex("_") + 1 :]
        return run_type

    @property
    def original_run_date(self) -> str:
        """Date of the original simulation run."""
        return self.root.stem

    @property
    def project_name(self) -> str:
        """Name of the project."""
        if self.logging_to_central_results_directory:
            return self.root.parents[3].stem
        else:
            return self.root.parents[1].stem

    @property
    def root_path(self) -> str:
        """Path to the root directory."""
        return str(self.root.parent)

    @property
    def logging_to_central_results_directory(self) -> bool:
        """Whether the logs are being written to the central results directory."""
        return fnmatch(str(self.root), "/mnt/team/simulation_science/pub/models/*/results/*")

    @classmethod
    def from_entry_point_args(
        cls,
        *,  # No positional args allowed.
        command: str,
        input_artifact_path: Path | None,
        result_directory: Path,
        input_model_spec_path: Path | None,
        launch_time: str | None = None,
    ) -> "OutputPaths":
        """Create an instance of OutputPaths from the arguments passed to the entry point.

        Parameters
        ----------
        command
            The specific ``psimulate`` command being run.
        input_artifact_path
            The path to the data artifact.
        result_directory
            The path to the results directory.
        input_model_spec_path
            The path to the model specification file.
        launch_time
            Optional timestamp string (``YYYY_MM_DD_HH_MM_SS``). When provided,
            this timestamp names the run's directories instead of a fresh one
            from ``datetime.now()``, so that all steps in a workflow share the
            same timestamp and resume builds produce identical paths.

        Returns
        -------
            An instance of OutputPaths.

        """
        launch_time = launch_time or datetime.now().strftime("%Y_%m_%d_%H_%M_%S")

        output_directory = resolve_run_root(
            command=command,
            result_directory=result_directory,
            input_artifact_path=input_artifact_path,
            input_model_spec_path=input_model_spec_path,
            launch_time=launch_time,
        )
        logging_directory = output_directory / "logs" / f"{launch_time}_{command}"
        logging_dirs = {
            "logging_root": logging_directory,
            "worker_logging_root": logging_directory / "worker_logs",
        }

        output_paths = OutputPaths(
            root=output_directory,
            **logging_dirs,
            metadata_dir=output_directory / "metadata",
            environment_file=output_directory / "requirements.txt",
            model_specification=output_directory / "model_specification.yaml",
            keyspace=output_directory / "keyspace.yaml",
            branches=output_directory / "branches.yaml",
            results_dir=output_directory / "results",
            backup_dir=output_directory / "sim_backups",
            backup_metadata_path=output_directory / "sim_backups" / "backup_metadata.csv",
        )
        return output_paths

    def touch(self) -> None:
        """Create the required directories."""
        for dir in [
            self.root,
            self.results_dir,
            self.backup_dir,
            self.metadata_dir,
        ]:
            vct_utils.mkdir(dir, exists_ok=True, parents=True)
        for dir in [self.logging_root, self.worker_logging_root]:
            vct_utils.mkdir(dir, parents=True)


def resolve_output_paths(
    *,
    command: str,
    input_paths: InputPaths,
    launch_time: str | None = None,
) -> OutputPaths:
    """Lay out a run's output directory tree and create it.

    Parameters
    ----------
    command
        The specific ``psimulate`` command being run.
    input_paths
        The resolved input file paths.
    launch_time
        Optional timestamp (``YYYY_MM_DD_HH_MM_SS``) naming the run's
        directories. Defaults to the current time.

    Returns
    -------
        The run's output directory layout.
    """
    output_paths = OutputPaths.from_entry_point_args(
        command=command,
        input_artifact_path=input_paths.artifact,
        result_directory=input_paths.result_directory,
        input_model_spec_path=input_paths.model_specification,
        launch_time=launch_time,
    )
    logger.debug("Setting up output directory and all subdirectories.")
    output_paths.touch()
    return output_paths
