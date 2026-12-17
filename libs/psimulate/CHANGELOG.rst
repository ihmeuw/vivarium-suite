**1.2.2 - 12/17/26**

- Require ``vivarium-build-utils`` 5, which builds environments in uv venvs
- Build the development environment in a uv venv with ``make build-env``

**1.2.1 - 12/14/26**

- Write each worker's perf log to its SLURM array job's subdirectory of
  ``worker_logs``, next to the task's ``.o`` and ``.e`` logs. ``vipin`` reads and
  cleans perf logs only in these subdirectories. Remove
  ``build_perf_log_filename`` from ``vivarium.psimulate.paths``. Use
  ``build_perf_log_path`` instead

**1.2.0 - 12/07/26**

- Remove the deprecated ``--sim-verbosity 0|1|2`` option from ``psimulate run``,
  ``restart`` and ``expand``. Use ``-s`` instead. Remove ``resolve_sim_verbosity``
  from ``vivarium.psimulate.cli_options``

**1.1.6 - 12/02/26**

- Read the installed packages with ``importlib.metadata`` in ``pip_env.validate``, so
  psimulate runs from a venv without ``pip``. Names are compared in normalized form, so
  a ``requirements.txt`` that ``pip`` wrote still matches on restart

**1.1.5 - 11/24/26**

- Fix the Read the Docs build, which read cluster-tools' version together with the date
  on its CHANGELOG line

**1.1.4 - 11/24/26**

- Fix ``psimulate run`` crashing when an artifact path is passed on the command line
  and the model specification has no ``input_data`` section

**1.1.3 - 11/23/26**

- Support ``str`` dtypes when appending ``vipin`` performance data to central logs
- Record the correct central log file in ``runner_data.csv`` when the most recent
  central log file is already full

**1.1.2 - 11/19/26**

- Raise ``BackupLoadError`` when a backup exists but cannot be loaded, instead of
  restarting the simulation from the beginning
- Start from the beginning only when there is no backup metadata or no backup file
  for the job. Other errors while looking for a backup now fail the job instead of
  restarting it
- Require ``vivarium-engine`` 6.1.1 or later, which fixes loading backups

**1.1.1 - 11/18/26**

- Released and then deleted from PyPI. Do not use this version

**1.1.0 - 11/17/26**

- Require ``vivarium-dependencies>=2.0.0``, which raises the floors of this library's
  dependencies to ``click>=8.4.0``, ``loguru>=0.7.2``, ``numpy>=2.1.0``,
  ``pandas>=3.0.0``, ``pyarrow>=18.0.0``, ``tables>=3.10.1``

**1.0.0 - 11/04/26**

- Initial release: ``psimulate`` and ``vipin`` split out of ``vivarium-cluster-tools`` into their own package
