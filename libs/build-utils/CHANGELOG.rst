**5.0.0 - 12/17/26**

- **Breaking change.** Build Jenkins environments in a uv venv instead of a conda
  environment. ``base.mk`` loses the ``create-env`` and ``setup-slack`` targets and the
  ``CONDA_ENV_NAME`` variable, and ``make install`` no longer installs pip and
  setuptools. Jenkins sets ``VENV_PATH`` in place of ``CONDA_ENV_PATH`` and no longer
  sets ``CONDA_ENV_NAME``
- Build the development environment in a uv venv with ``make build-env``
- Run the ``get_vbu_version`` bootstrap with the shared uv and a uv-managed Python
  instead of a miniconda environment
- Set ``PYTHON_VERSION`` to the newest version in ``python_versions.json``, not the last
  entry, and read it without ``python``

**4.18.0 - 12/11/26**

- **Breaking change.** Remove the Jenkins deploy path, which no repo uses since the
  internal libs moved to ``vivarium-internal``. ``reusable_pipeline`` loses the
  ``deployable`` and ``github_credentials_id`` options and the ``FORCE_DEPLOY``
  parameter. ``base.mk`` loses the ``deploy-docs``, ``check-release-tag``, and
  ``manual-deploy-artifactory`` targets

**4.17.0 - 12/09/26**

- Use one uv, installed by hand in a shared directory, instead of downloading a pinned
  uv in every build.
  Replace the ``install_uv`` step with ``require_uv``, which fails the build with the
  install command if uv is missing

**4.16.0 - 12/02/26**

- Build standalone repos that commit a ``uv.lock`` from that lock. ``reusable_pipeline``
  gets ``uv_lock`` and ``uv_git_credentials_id`` options, and ``get_vbu_version`` loads
  the build-utils version the lock pins
- In those repos, make ``make install`` refuse outside Jenkins and point to
  ``make build-env``, and make ``make help`` list the uv build steps
- Install uv without pip. Jenkins uses a new ``install_uv`` step, and ``make install``
  needs ``uv`` on ``PATH``
- Build and publish packages with ``uv build`` and ``uv publish`` instead of ``build``
  and ``twine``

**4.14.5 - 12/02/26**

- Retire the nightly shared environment job. ``vivarium_gates_mncnh``,
  ``vivarium_gates_lsff_2026`` and ``vivarium_gates_nutrition_optimization`` now build
  their own environments from ``uv.lock``, and no model repo gets a shared environment

**4.14.4 - 11/30/26**

- Find a monorepo's ``libs/`` directory from the git repository root instead of
  from a ``libs/build-utils`` directory

**4.14.3 - 11/24/26**

- Build one environment for vivarium_gates_nutrition_optimization instead of two
  (one for simulations and one for artifact-building)

**4.14.2 - 11/13/26**

- Build one ``<model>_current`` shared environment for each model repo in
  ``ACTIVE_MODELS``, and one environment per type for each repo in the new
  ``TYPE_SPECIFIC_ACTIVE_MODELS``. LSFF moves to a single environment, and the other
  three models stay type-specific

**4.14.1 - 11/10/26**

- Log the uv cache size on each Jenkins build node every day in the cleanup job, and
  clean the cache fully every Sunday

**4.14.0 - 11/10/26**

- Reject a beta of a version below the newest final release, so a beta line that a later
  final overtook is renumbered rather than continued
- Document releasing betas from ``beta/**`` branches and finals from ``main``

**4.13.0 - 11/04/26**

- Add a ``weekly_tests`` option to ``reusable_pipeline`` that passes ``RUNWEEKLY=1`` on
  Sunday cron builds and ``RUN_WEEKLY`` builds, and label those builds ``[weekly]`` in
  the Jenkins build name. ``requires_slurm: "weekly"`` implies ``weekly_tests``

**4.12.0 - 11/03/26**

- Support beta releases (``X.Y.ZbN``) in ``PACKAGE_VERSION``, the Jenkins changelog
  check, and ``make validate-tag``
- Replace ``validate_tag_version.sh`` with the ``vivarium.build_utils.release_version``
  module, which checks the beta version steps
- Leave the ``current`` docs link on the last final when ``make deploy-docs``
  publishes a beta
- Run ``make validate-tag`` in the Jenkins deploy before tagging. Without a release
  tag set, it checks the tag ``make tag-version`` would create

**4.11.2 - 10/29/26**

- Fetch the git tags in the Jenkins checkout itself, with the job's credentials, instead of
  in a separate ``git fetch`` that fails for private repos

**4.11.1 - 10/29/26**

- Fetch git tags after the Jenkins checkout, so setuptools_scm computes the real
  version of the lib under test instead of ``0.0.1.dev``

**4.11.0 - 10/27/26**

- Run Sphinx directly in ``build-docs`` and ``test-docs`` instead of through
  ``docs/Makefile``

**4.10.1 - 10/21/26**

- Check the Jenkins deploy changelog update against the last successful build rather
  than the previous commit, so a push of several commits deploys
- Fail a Jenkins deploy whose ``CHANGELOG.rst`` version was already released from
  another commit, via the new ``check-release-tag`` make target

**4.10.0 - 10/19/26**

- Run every check in ``make check``, ``make lint``, and Jenkins even when one fails,
  with ``FAIL_FAST`` (a Jenkins parameter, or ``make check fail_fast=1`` locally,
  which also accepts ``FAIL_FAST=1``) to restore stopping at the first failure

**4.9.2 - 10/07/26**

- Add the nutrition optimization pregnancy and child models to the nightly shared
  environment build

**4.9.1 - 09/25/26**

- Carry each library's supported Python versions on ``Lib``

**4.9.0 - 09/23/26**

- Add ``build-candidate-matrix``, backing a scheduled workflow that runs every package's
  declared candidate versions against main
- Read candidate Python versions from ``[tool.vivarium.python-support] candidates``
- Add ``validate-candidates`` to reject a version declared as both supported and a candidate

**4.8.0 - 09/22/26**

- Fail fast when ``make build-env`` fails and tear down the partially-built
  environment, unless ``keep_env=yes`` is passed.

**4.7.0 - 09/09/26**

- Only builds started from a push deploy on their own
- Replace ``SKIP_DEPLOY`` with ``FORCE_DEPLOY``; a hand-started build now opts in
  to deploying

**4.6.1 - 09/04/26**

- Add shared env for vivarium_gates_lsff_2026

**4.6.0 - 08/25/26**

- **Breaking change.** Drop support for Python 3.10

**4.5.1 - 08/12/26**

- Publish docs under the distribution name from ``[project].name`` instead of the
  checkout directory name, so repos built at their root no longer publish docs
  under their Jenkins workspace name. remove unused variables
  
**4.5.0 - 08/05/26**

- Add workflow for testing a release's downstream dependents on pull requests
- Add ``classify-changes`` so the CI and Downstream Check workflows share one
  tested implementation of which libraries a diff touches and what matrix to build

**4.4.2 - 07/23/26**

- Streamline package __init__.py docstring
- Add project.urls to pyproject.toml

**4.4.1 - 07/21/26**

- Remove the orphaned ``publishHTML`` CI step that logged a spurious "Specified
  HTML directory does not exist" error on every build

**4.4.0 - 07/13/26**

- Add ``vivarium.build_utils.dependency_graph`` package for cross-library handling
- Add ``make install CHANGED_LIBS="<lib> ..."`` to install modified, reachable,
  version-compatible upstream libraries editably at their pending versions
- Add runtime dependencies ``packaging`` and ``tomli`` (the latter only on Python < 3.11)

**4.3.0 - 07/08/26**

- Add shared ``update-readme`` tool to sync README supported-Python versions from python_versions.json

**4.2.5 - 07/06/26**

- Add PyPI classifiers

**4.2.4 - 07/01/26**

- Make ``make tag-version`` idempotent and skip if the tag already exists
- Push only the newly created tag rather than all local tags
- Add tests against 'make tag-version'

**4.2.3 - 07/01/26**

- Use the pip cache only on push/PR (feature-branch) builds; main, nightly (cron), and deploy
  builds install cache-free so a from-source wheel build failure isn't masked by a cached wheel

**4.2.2 - 06/30/26**

- Add support for 'make build-env' without access to the IHME Artifactory.

**4.2.1 - 06/30/26**

- Remove pytest-xdist from explicit test dependencies

**4.2.0 - 06/29/26**

- Run pytest with ``-n auto`` by default to parallelize tests across available workers
- Turn coverage off by default

**4.1.0 - 06/29/26**

- Run mypy in CI based on the presence of a ``py.typed`` marker under ``src/``
- Centralize py.typed marker logic in a new ``mypy-if-typed`` Make target
- Deprecate the ``run_mypy`` ``reusable_pipeline`` argument; it is still accepted but ignored

**4.0.2 - 06/24/26**

- Add ``--runslow`` and ``--runweekly`` support to pytest calls so that Jenkins builds pass

**4.0.1 - 06/23/26**

- Bugfix: Fix ``__run_pip_dry_run()`` to handle vbu self-bootstrap case

**4.0.0 - 06/22/26**

First release from the vivarium-suite monorepo; the standalone
``ihmeuw/vivarium_build_utils`` GitHub repository has been archived.

Breaking changes:

- Import changed from ``vivarium_build_utils`` to ``vivarium.build_utils``.

**3.3.2 - 06/17/26**

- Bugfix: Resolve vivarium-built-utils version even if the package doesn't declare it as a dependency

**3.3.1 - 06/17/26**

- Bugfix: Handle monorepo directory layout in get_vbu_version.py

**3.3.0 - 06/17/26**

- Add monorepo support: top-level ``monorepo()`` step that provisions per-package
  Jenkins Multibranch Pipelines, build stages routed into the per-package
  ``libs/<pkg>/`` subdirectory in monorepo builds (resolved from ``JOB_NAME`` via
  the new ``get_package_subdir()`` helper)
- Add ``TAG_PREFIX`` support across ``make tag-version``, ``make validate-tag``,
  and ``validate_tag_version.sh`` so monorepo libs can use prefixed tags
  (e.g. ``vivarium-core-v1.2.3``)
- Add ``env_reqs`` parameter to ``reusable_pipeline.groovy`` for selecting the
  pyproject.toml extras installed during CI
- Add ``github_credentials_id`` parameter to ``reusable_pipeline.groovy`` so
  deployable callers can override the git credential used at deploy time
  (defaults to the credential from the branch source)
- Add a third ``subdir`` argument to the ``get_python_versions(workspace, git_url, subdir)``
  shared-library function so monorepo per-package builds resolve their own
  ``python_versions.json`` (default empty preserves the previous behavior for
  standalone callers)
- Make the artifactory extra-index URL configurable via the ``IHME_PYPI`` Make
  variable; setting it empty disables the extra-index entirely (for GitHub
  Actions runners outside the IHME network)
- Guard ``make deploy-package-artifactory`` against an empty ``IHME_PYPI``
- Search recursively for ``py.typed`` markers so monorepo packages are detected

- ``make install`` now uses ``editable_mode=compat`` so mypy can resolve
  namespace-package siblings in monorepo dev setups (the PEP 660 default's
  ``sys.meta_path`` finder is opaque to mypy's static path walk). Scoped via
  ``--config-settings-package`` so transitive sdist builds are unaffected.
- Add GitHub App authentication support for deployable packages
- Bugfix: Correctly handle capturing cron branch name to send Slack notification for schedule builds

Breaking changes:

- `load_shared_files` renamed to `loadSharedFiles` (called from reusable_pipeline.groovy)

**3.2.2 - 05/07/26**

- Bugfix: Make "run_weekly" parameter available to all stages.

**3.2.1 - 05/07/26**

- Fix bug in manual override for "weekly" cluster tests.

**3.2.0 - 05/06/26**

- Add manual override for "weekly" cluster tests.

**3.1.2 - 05/05/26**

- Feature: Add setup-slack make target to support sending Slack notifications from Slurm

**3.1.1 - 05/04/26**

- Use NFS to build conda env on jobs that require slurm

**3.1.0 - 04/22/26**

- Refactor shared environment pipeline: archive current env with conda-pack before
  rebuild, rebuild in-place, diff packages, and notify Slack with package diffs.
  Add archive retention cleanup (default 7 days).
    
**3.0.4 - 04/17/26**

- Bugfix: Only clean up /svc-simsci/envs on the node that actually has it
- Feature: Catch errors so that we run through all stages rather than aborting on first failure

**3.0.3 - 04/16/26**

- Use --no-cache when running pip install dryrun for getting vbu version

**3.0.2 - 04/15/26**

- Change the vbu-version bootstrapping to use Jenkins coordinator node

**3.0.1 - 04/14/26**

- Move environment building back to /svc-simsci scratch spaces on jenkins nodes.

**3.0.0 - 03/30/26**

- Remove installDependencies stage and upstream_repos config option

**2.3.8 - 03/16/26**

- Create a make target for version validation

**2.3.7 - 03/12/26**

- Validate github repo version prior to deploying

**2.3.6 - 03/10/26**

- Bugfix: Fix list parsing and version comparison for python version inference

**2.3.5 - 03/09/26**

- Feature: Infer python version for builds and deployment from downstream repos

**2.3.4 - 03/02/26**

- Bugfix: Fix cleanup of environments from Jenkins builds

**2.3.3 - 02/27/26**

- Drop support for python 3.13, support 3.12

**2.3.2 - 02/25/26**

- Slack CI channel for failing builds for all scheduled branches

**2.3.1 - 02/23/26**

- Increase cleanup job timeout

**2.3.0 - 02/18/26**

- Feature: Support python 3.13
- Command: `make build-env` now defaults to python 3.13

**2.2.4 - 02/10/26**

- Bugfix: fix timeout env variable in jenkinsfile
- Bugfix: fix the cleanup depth for the shared directory
- Bugfix: fix doc-only / changelog-only skipping behavior

**2.2.3 - 02/09/26**

- Increase the cleanup Jenkins job timeout to 120 minutes
- Message the slack channel when the cleanup job is aborted

**2.2.2 - 01/27/26**

- Stop skipping any builds (temporary)

**2.2.1 - 01/27/26**

- Stop skipping builds if CHANGELOG-only commit (temporary)

**2.2.0 - 01/26/26**

- Feature: Add shared model environments nightly build

**2.1.2 - 01/15/26**

- Bugfix: use PST timezone for CHANGELOG date validation

**2.1.1 - 01/06/26**

- Fail deployment if CHANGELOG date does not match current date
- Add CHANGELOG date validation for Jenkins pipeline

**2.1.0 - 12/16/2025**

- Feature: Add model lineage analysis utility

**2.0.13 - 11/21/2025**

- Bugfix: stop skipping scheduled builds if the last commit was CHANGELOG-only

**2.0.12 - 10/22/2025**

- Skip Jenkins builds for CHANGELOG-only commits
- Skip doc checks if there is no docs/ directory

**2.0.11 - 10/7/2025**

- Stop cacheing secondary uv pip install

**2.0.10 - 10/2/2025**

- Bugfix: Remove Make sources

**2.0.9 - 10/1/2025**

- Bugfix: Change name of doc build directory

**2.0.8 - 9/24/2025**

- Revert disabling dependent branch installs (v2.0.7)
- Stop explicit folder deletion in cleanup

**2.0.7 - 9/23/2025**

- Disable dependent branch installs

**2.0.6 - 8/20/2025**

- Validate arguments passed to reusable_pipeline.groovy

**2.0.5 - 8/8/2025**

- Create pipeline to clean up Jenkins build directories

**2.0.4 - 8/6/2025**

- Revert v2.0.3

**2.0.3 - 8/5/2025**

- Use Jenkins node /tmp/ dir (reversion from v2.0.2) until permissions get resolved

**2.0.2 - 8/4/2025**

- Create all Jenkins build envs in shared team folder

**2.0.1 - 7/25/2025**

- Bugfix: fix broken doc stages in Jenkins pipeline

**2.0.0 - 7/24/2025**

- Clean up and better document Make files

**1.1.2 - 7/16/2025**

- Bugfix: typo in extra-index-url

**1.1.1 - 7/16/2025**

- Bugfix: fix broken pip install --dry-run call in get_vbu_version.py

**1.1.0 - 7/15/2025**

- Allow for pinning in other repos

**1.0.0 - 7/8/2025**

- Initial major release

**0.1.0 - 7/8/2025**

- Initial rc release
