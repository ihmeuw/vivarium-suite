**5.2.1 - 12/17/26**

- Require ``vivarium-build-utils`` 5, which builds environments in uv venvs
- Build the development environment in a uv venv with ``make build-env``

**5.2.0 - 12/02/26**

- Accept ``.venv`` as the project venv in the current directory in ``resolve_env_prefix``
- Read the psimulate Slack token from the team config file when
  ``PSIMULATE_SLACK_BOT_TOKEN`` is unset, since uv venvs never run the conda activation
  script that exports it

**5.0.1 - 11/17/26**

- Cap ``vivarium-dependencies`` below 3.0.0

**5.0.0 - 11/04/26**

- **Breaking change.** Move ``psimulate`` and ``vipin`` to the new ``vivarium-psimulate``
  package, importable as ``vivarium.psimulate``, along with the ``testing`` components
- **Breaking change.** Move ``with_sim_verbosity``, ``resolve_sim_verbosity``,
  ``MinutesOrNone``, ``MINUTES_OR_NONE``, ``load_run_config``, ``with_run_config`` and
  ``resolve_deprecated_positional`` from ``core.cli_tools`` to
  ``vivarium.psimulate.cli_options``, and ``NUM_ROWS_PER_CENTRAL_LOG_FILE`` from
  ``utilities`` to ``vivarium.psimulate.performance_logger``
- **Breaking change.** Move Dagger to the new ``vivarium-dagger`` package, importable as
  ``vivarium.dagger``. Remove ``with_workflow_config`` from ``core.cli_tools``,
  since only Dagger used it
- **Breaking change.** Remove the ``build_artifacts_in_parallel`` re-export from
  ``core.jobmon``. Import it from ``core.jobmon.artifact``
- Drop the dependencies that only psimulate, vipin and Dagger needed:
  ``vivarium-engine``, ``vivarium-config-tree``, ``dill``, ``psutil``, ``numpy``,
  ``pandas``, ``pyyaml``, ``tables`` and ``pyarrow``

**4.10.0 - 11/03/26**

- Name the environment in every environment-resolution error, including a failing
  conda lookup, output that is not JSON, and a path that cannot be checked. These
  failures now raise ``RuntimeError`` instead of the underlying error.
- Stop adding an empty ``PATH`` entry, which means the current directory, for a venv
  whose ``pyvenv.cfg`` has an empty ``home``.

**4.9.0 - 11/03/26**

- Prep for splitting of psimulate: make ``core``, ``utilities``, and the package
  ``__init__`` import nothing from ``psimulate``, ``dagger``, ``vipin``, or ``vivarium-engine``.

**4.8.0 - 10/28/26**

- Rename ``ParallelSimulationContext`` to ``ParallelSimulation`` and require
  ``vivarium-engine`` 6

**4.7.2 - 10/12/26**

- Tie the positional-argument deprecation test to the 5.0.0 release instead of a date

**4.7.1 - 09/22/26**

- Fail fast when ``make build-env`` fails and tear down the partially-built
  environment, unless ``keep_env=yes`` is passed.

**4.7.0 - 09/03/26**

- DRY up simulation-task creation shared by ``psimulate`` and ``dagger``. A ``dagger``
  simulation step now behaves like ``psimulate run``

**4.6.0 - 08/25/26**

- **Breaking change.** Drop support for Python 3.10

**4.5.0 - 08/20/26**

- Resolve dagger step environments that are venvs (e.g. shared-env venv overlays), not just conda envs

**4.4.0 - 08/07/26**

- Split worker logs by severity: ERROR and above go to the stderr log (``.e``),
  everything else to stdout (``.o``). Tooling that scraped ``.e`` for WARNINGs must read ``.o``.
- The performance-log record goes to neither worker log; it keeps its own dedicated
  file, which ``vipin`` consumes.
- ``psimulate -s`` now lowers the worker stdout log to DEBUG (previously inert), and
  is a flag rather than a count; ``-ss`` means the same as ``-s``.
- Report a failed worker task once, with a non-zero exit code, instead of a duplicated traceback.

**4.3.0 - 08/06/26**

- Support pandas 3 (MIC-6773): pin the NaN-dropping ``stack()`` behavior in the
  vipin performance report with explicit ``dropna()``

**4.2.14 - 07/23/26**

- Streamline package __init__.py docstring
- Add project.urls to pyproject.toml

**4.2.13 - 07/22/26**

- Include job id in performance log names

**4.2.12 - 07/14/26**

- Update stale references for monorepo libraries

**4.2.11 - 07/13/26**

- Add ``build_artifacts_in_parallel`` to run a model's per-location artifact builds as a single parallel Jobmon workflow

**4.2.10 - 07/07/26

- Scope pandas display options in ``print_stat_report`` to avoid mutating global state

**4.2.9 - 07/06/26**

- Add PyPI classifiers

**4.2.8 - 06/30/26**

- Isolate cluster-tools mkdir test with tmp_path

**4.2.7 - 06/30/26**

- Add support for 'make build-env' without access to the IHME Artifactory.

**4.2.6 - 06/23/26**

- Enforce a fixed schema for central performance logs
- Start a new central log file instead of appending when the most recent file predates the schema

**4.2.5 - 06/22/26**

- Pin vivarium-build-utils to v4.x and update Makefile to use ``vivarium.build_utils``

**4.2.4 - 06/17/26**

- Only log the renaming of backup files when a rename actually occurs

**4.2.3 - 06/17/26**

- Switch Jenkins ``vivarium_build_utils`` shared library loading from the ``epic/monorepo``
  branch to the version returned by ``get_vbu_version()``

**4.2.2 - 06/15/26**

- Update vivarium examples path in e2e test model specs

**4.2.1 - 06/11/26**

- Update vivarium_public_health import to vivarium.public_health in README

**4.2.0 - 06/11/26**

- Implement serial workflows via the dagger CLI group
- API for constructing Jobmon workflows and tasks directly from Python
- Add facade to interact with Jobmon SDK
- Reduce simulation task runtime resource during restart with backups
- Add ``--slack-channel`` and ``--slack-tag`` options to post completion notifications to a channel

**4.1.0 - 06/04/26**

- Standardize CLI logging verbosity on the shared ``vivarium.engine`` convention
- Per-simulation verbosity is now a ``-s`` count instead of choice
- Delegate terminal/sink logging to ``vivarium.engine.framework.logging`` rather
  than reimplementing it
- Emit the vipin performance report at WARNING so it stays visible under the
  new default verbosity

Breaking changes:

  - ``psimulate`` / ``vipin`` now default to the WARNING level (was INFO)
  - Per-simulation verbosity must be given as ``-s`` / ``-ss``; the value form
    ``-s 0|1|2`` no longer works. The long ``--sim-verbosity 0|1|2`` option still
    works but is deprecated and will be removed in a future release.

**4.0.1 - 06/04/26**

- Bugfix: Use ``np.random.default_rng`` instead of the global numpy random state when shuffling draws, seeds, and jobs
- Optimization: Compute keyspace length arithmetically instead of materializing the full product

**4.0.0 - 06/03/26**

First release from the vivarium-suite monorepo; the standalone
``ihmeuw/vivarium_cluster_tools`` GitHub repository has been archived.

Breaking changes:

- Import path changed from ``vivarium_cluster_tools`` to ``vivarium.cluster_tools``.
- ``jobmon_installer_ihme`` moved from a hard dependency into the ``cluster`` extra.

**3.1.5 - 05/20/26**

- Add tests covering the ``backup_freq=None`` (no-backup) code path

**3.1.4 - 05/18/26**

- Fix mypy error for generic ParamType in cli_tools

**3.1.3 - 05/07/26**

- Set VCT to run E2E tests on slurm weekly

**3.1.2 - 04/27/26**

- Dynamically determine jobmon workflow timeout from time remaining on runner node

**3.1.1 - 04/22/26**

- Remove hanging redis install in makefile

**3.1.0 - 04/16/26**

- Tighten vivarium_build_utils pin
- Add support for configuration file for psimulate run/restart/expand
- Positional arguments for psimulate run/restart/expand are now keyword arguments
- Write out requested resources and configuration details for psimulate commands


**3.0.0 - 04/15/26**
--------------------

This release migrates psimulate orchestration from redis/RQ/DRMAA to IHME's
Jobmon and introduces a new task execution and results writing flow.

Breaking changes
----------------

Orchestration backend migration
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- Replace redis, RQ, and DRMAA execution with Jobmon workflow/task execution.
- Remove redis runtime requirements and redis-backed queue management.
- Remove redis/batching CLI options from psimulate:

  - ``--redis``
  - ``--batch-size``
  - ``--output-file-size``
  - ``--no-batch``

- Add Jobmon retry control via new ``--max-attempts`` option.

Major changes
-------------

- Add Jobmon workflow builder and psimulate task runner implementation.
- Write per-task metadata JSON and per-metric parquet outputs directly from each task.
- Use deterministic task IDs (hash of draw/seed/branch configuration) to improve
  restart/resume behavior.
- Update restart behavior to rely on discovered completed outputs with Jobmon
  workflow resume.

Other changes
-------------

Results and logging
~~~~~~~~~~~~~~~~~~~

- Simplify results handling by removing centralized redis-based processing.
- Clean up worker and cluster logging for the Jobmon execution model.

Tooling and documentation
~~~~~~~~~~~~~~~~~~~~~~~~~

- Remove redis installation/documentation references.
- Add/refresh tests for Jobmon workflow construction, task execution, restart,
  and end-to-end behavior.
- Refactor and clean up dead code from legacy worker/redis modules.
- Update vivarium_build_utils pin

**2.3.5 - 03/25/26**

 - Remove upstream_repos from Jenkinsfile

**2.3.4 - 03/16/26**

  - Validate version prior to deploying
  - Bugfix: Update intersphinx mapping for python and pandas

**2.3.3 - 02/25/26**

  - Bugfix: read performance log length regardless of column changes

**2.3.2 - 02/24/26**

  - Fix name of deaths directory in end-to-end test

**2.3.1 - 02/23/26**

  - Add End-to-end tests
  - Make results writing clear queues one at a time

**2.3.0 - 02/20/26**

  - Feature: Add support for python versions 3.12 and 3.13

**2.2.2 - 01/06/26**

 - Fail deployment if changelog date does not match current date

**2.2.1 - 01/06/26**

  - Fix noisy psimulate output error

**2.2.0 - 01/02/26**

  - Add output data file splitting

**2.1.26 - 12/24/25**

  - Fix build failure due to unsafe import of private psutil types

**2.1.25 - 11/25/25**

  - Select from 250 instead of 500 draws when generating input draws 

**2.1.24 - 11/20/25**

  - Improve 'make build-env': better handle args and make the env name optional

**2.1.23 - 10/27/25**

  - Bugfix: Deep copy branch_configuration when making sim_config property

**2.1.22 - 10/22/25**

  - Bugfix: Move model spec missing error to only raise for run command

**2.1.21 - 10/03/25**

  - Stop logging redis job fetching and deserializing

**2.1.20 - 09/24/25**

  - Bugfix: do not overwrite randomness and input_data simulation configuration details

**2.1.19 - 09/23/25**

  - Bugfix: do not raise if artifact path is not provided via command line

**2.1.18 - 08/22/25**

  - Type-hint entire repository

**2.1.17 - 08/01/25**

  - Use vivarium_dependencies for common setup constraints

**2.1.16 - 07/25/25**

  - Feature: Support new environment creation via 'make build-env'

**2.1.15 - 07/16/25**

  - Support pinning of vivarium_build_utils; pin vivarium_build_utils>=1.1.0,<2.0.0

**2.1.14 - 06/16/25**

  - Type-hinting: Fix mypy errors in psimulate/cluster/cli_options.py

**2.1.13 - 06/11/25**

  - Type-hinting: Fix mypy errors in utilities.py

**2.1.12 - 06/11/25**

  - Move deprecated rtd for redis

**2.1.11 - 06/11/25**

  - Type-hinting: Fix mypy errors in perf_report.py

**2.1.10 - 06/09/25**

  - Type-hinting: Fix mypy errors in logs.py
  - Type-hinting: Fix mypy errors in cli_tools.py

**2.1.9 - 05/30/25**

  - Type-hinting: Fix mypy errors in conftest.py

**2.1.8 - 05/28/25**

  - CI: Enable running mypy

**2.1.7 - 05/27/25**

  - Feature: Remove duplicate log messages to main simulation log file

**2.1.6 - 05/01/25**

  - Bugfix: Add sim verbosity click option to restart and expand commands
  - Refactor: Refactor vivarium_work_horse into smaller units

**2.1.5 - 04/15/25**

  - Make logging verbosity for individiual simulations configurable

**2.1.4 - 02/05/25**

  - Get python versions from python_versions.json
  
**2.1.3 - 02/03/25**

  - Revert change caused by isort version

**2.1.2 - 01/31/25**

  - Linting  

**2.1.1 - 12/16/24**

  - Defer defining randomness additional seed to RandomnessManager

**2.1.0 - 11/06/24**

  - Drop support for Python 3.9
  - Modernize type hinting

**2.0.4 - 10/07/24**

  - Update how vivarium work horse gets number of simulation steps

**2.0.3 - 09/10/24**

 - Bugfix for job_parameters with simulation backups

**2.0.2 - 08/30/24**

 - Strengthen the API documentation
 - Update existing documentation to include new psimulate options

**2.0.1 - 08/21/24**

 - Use script to install dependencies in CI

**2.0.0 - 08/13/24**

Breaking changes:
 - Implement Vivarium's new results processing

Major changes:
 - Add ability to back up simulations periodically during runs, and to restart from these backups

Other changes:
 - Use external layered-config-tree package instead of Vivarium ConfigTree class
 - Raise instead of log when there are more jobs than expected from a previous run
 - Stop installing vivarium inside the package directory during github actions
 - Automatically run Jenkins builds on push or pull request

**1.6.1 - 06/17/24**

 - Hotfix pin numpy below 2.0

**1.6.0 - 03/12/24**

 - Limit max number of draws to 500.

**1.5.6 - 02/27/24**

 - Give user option to continue psimulate restart if environment has changed

**1.5.5 - 02/12/24**

 - Add central performance logging and testing

**1.5.4 - 01/29/24**

 - Fix broken readthedocs build

**1.5.3 - 01/04/24**

 - Hard-code psimulate test cluster requirements
 - Implement hardware constraint option for psimulate commands
 - Make -P/--project a psimulate required option

**1.5.2 - 12/29/23**

 - Automatically remove duplicative perf logs after log_summary.csv is created

**1.5.1 - 12/15/23**

 - Add logging documentation for psimulate

**1.5.0 - 10/27/23**

 - Remove default results directory for 'psimulate run'
 - Modify default output directory for 'psimulate test'
 - Add --max-workers default of 8000

**1.4.3 - 10/25/23**

 - Bugfix implement --max-workers option for psimulate restart, expand, and test
 - Bugfix update default output directory
 - Update runtime error message if env is different on restart or expand

**1.4.2 - 10/13/23**

 - Bugfix checking for max_workers arg

**1.4.1 - 10/13/23**

 - Bugfix checking for max_workers arg

**1.4.0 - 10/09/23**

 - Drop support for Python 3.8
 - Add priorities for draw/seed/branch job groups

**1.3.13 - 10/02/23**

 - Bugfixes for psimulate introduced by previous bugfix

**1.3.12 - 09/22/23**

 - Bugfixes for psimulate

**1.3.11 - 09/07/23**

 - Made job failures more prominent in end of jobs logging

**1.3.10 - 07/12/23**

 - Allow for specifying random seeds and draws in branches file
 - Bugfixes for make_artifacts -l all
 - Changes version metadata to use setuptools_scm
 - Increments version of Vivarium required

**1.3.9 - 06/01/23**

 - Increments version of Vivarium required
 - Prevent sorting of model specification keys


**1.3.8 - 12/27/22**

 - Updates CI and setup to build python 3.7-3.10
 - Updates codeowners

**1.3.7 - 10/28/22**

 - Adds a test `psimulate test large_results` for scale testing
 - Sets the default project to `proj_simscience_prod`

**1.3.6 - 10/04/22**

 - Increments version of Vivarium required 

**1.3.5 - 09/20/22**

 - Standardize results directories
 - Adds ability to run without artifact
 - Specify correct permissions when creating directories and files

**1.3.4 - 07/01/22**

 - Mend key mismatch for random_seed and input_draw columns
 - Make draw and seed generation deterministic in parallel simulations
 - Add CODEOWNERS to repo

**1.3.3 - 05/16/22**

 - Add results directory to model specification in psimulate runs.

**1.3.2 - 05/05/22**

 - Fix pandas json deprecation.
 - Fix new slurm atexit error.
 - Update black version used in CI.

**1.3.1 - 03/30/22**

 - Fix output directory naming based on location.

**1.3.0 - 02/28/22**

 - Refactor and reorganize codebase.
 - Add load testing capabilities.
 - Switch from UGE to SLURM.
 - Fix failure accounting in the registry.
 - Fail earlier from bad arguments.

**1.2.13 - 02/15/22**

 - Autoformat code with black and isort.
 - Add black and isort checks to CI.

**1.2.12 - 02/11/22**

 - Update pip freeze behavior to be more robust
 - Add logging and error handling when the node with the main process can't view the filesystem.

**1.2.11 - 02/11/22**

 - CI configuration updates.

**1.2.10 - 10/28/21**

 - Add Zenodo metadata and update license to BSD 3-clause

**1.2.9 - 10/14/21**

 - Set log-level to debug for both redis server and workers
 - Create separate redis logs for each redis server
 - Fix bug inherited from rq hiding worker processes from scheduler
 - Fix incorrect help text for psimulate max-runtime flag

**1.2.8 - 08/16/21**

 - Don't write sim results in worker logs.

**1.2.6 - 08/10/21**

 - Standardize CI scripts
 - Upgrade readthedocs
 - Add API documentation
 - Allow psimulate to create result root directories

**1.2.5 - 06/08/21**

 - Unpin redis and rq dependencies

**1.2.4 - 05/12/21**

 - Add artifact path as an argument to psimulate
 - Fix redis connection bug
 - Add no_cleanup option to prevent auto-deletion on a failure
 - Add additional timing messages in the worker logs
 - Add JSON telemetry logging for each job run
 - Add vipin tool which logs job stats and outputs them to a csv or hdf file
 - Remove vparse functionality which is superseded by vipin
 - Remove references to deprecated DataFrame's msgpack functionality

**1.2.3 - 01/05/21**

 - Fix deploy script

**1.2.2 - 01/05/21**

 - Github actions replaces Travis for CI
 - Unpin pandas and numpy

**1.2.1 - 10/02/20**

 - Pin rq to 1.2.2

**1.2.0 - 08/31/20**

 - Update output.hdf to remove duplicate draw and random seed from the index.
 - Adds option for choosing scheduling queue.
 - Adds typing to internal functions.
 - Removed references to old IHME cluster.
 - Separated run configuration from cluster configuration.
 - Added utility function to make directories with consistent permissions.
 - Added functionality to serialize unwritten in-memory results on exit.
 - Added functionality to clean up directories if psimulate fails to produce results.

**1.1.2 - 01/03/20**

 - Set cluster queue dynamically based on max runtime argument.

**1.1.1 - 12/08/19**

 - Fix bug in random seed generation so that seeds are unique.

**1.1.0 - 11/18/19**

 - Move artifact from vivarium_public_health to vivarium proper. Remove the
   package dependency.
 - Clean up context interface and simulation creation.
 - Switch all logging to loguru.

**1.0.15 - 09/11/2019**

 - Add max runtime option
 - Set output directory permissions to 775
 - Prohibit launching from submit host

**1.0.14 - 06/20/19**

 - Bugfix in job enqueuing.

**1.0.12 - 06/20/19**

 - Bugfix in worker invocation

**1.0.11 - 06/19/19**

 - Namespace bugfix.

**1.0.10 - 06/18/19**

 - Added option to not batch results.
 - Updated yaml api usage.
 - Bugfix in dtypes when writing results.
 - Allow the usage of branch files without parameter variations.
 - Don't use ``ResultsWriter`` directly.
 - Switch to consistent pathlib usage.
 - Enable restart when no parameter variations present.
 - Setup log rotations.
 - Forward vivarium logs to worker logs.
 - New ``vparse`` command for parsing worker logs.

**1.0.9 - 04/22/19**

 - Bugfix in restart with string columns in outputs.
 - Extract common cli options.
 - Add verbosity levels to logging.
 - Add command to add draws/seeds to previous runs.

**1.0.8 - 04/16/19**

 - Switch to loguru for logging and cleanup usage.
 - Log cluster and node information from the workers.
 - Add serialized logs.
 - Client side sharding of redis instances.
 - More robustness in failure handling.
 - Tutorial documentation for yaml syntax.
 - Tutorial documentation for branches files.
 - Tutorial documentation for psimulate.
 - Readthedocs integration.
 - Extraction of shared CLI options

**1.0.7 - 04/02/19**

 - Be defensive about retrieving jobs.

**1.0.6 - 03/29/19**

 - Bugfix in tests.

**1.0.5 - 03/29/19**

 - Migrate to github.

**1.0.4 - 03/28/19**

 - Add debugger to cli.

**1.0.3 - 03/20/19**

 - Reduce requirements for simulation jobs.

**1.0.2 - 03/19/19**

 - Hack around hard to reproduce drmaa error.

**1.0.1 - 03/15/19**

 - Add additional project options.

**1.0.0 - 02/22/19**

 - Initial release.
