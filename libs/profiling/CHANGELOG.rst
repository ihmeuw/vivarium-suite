**0.8.3 - 12/17/26**

- Require ``vivarium-build-utils`` 5, which builds environments in uv venvs
- Build the development environment in a uv venv with ``make build-env``
- Make ``make build-env`` match the other framework libraries: drop the ``type`` and
  ``lfs`` arguments and the redis install. The ``dev`` extra now includes ``data``, so
  one environment can run simulations and build artifacts

**0.8.2 - 12/09/26**

- Import ``vivarium-inputs`` from its new path, ``vivarium.inputs``, and require
  ``vivarium-inputs>=10.0.0`` in the ``data`` extra

**0.8.1 - 12/02/26**

- Pin ``vivarium-inputs`` below 10.0.0. Version 10 moves the package to the
  ``vivarium.inputs`` import path.

**0.8.0 - 11/17/26**

- Require ``vivarium-dependencies>=2.0.0``, which raises the floors of this library's
  dependencies to ``click>=8.4.0``, ``loguru>=0.7.2``, ``matplotlib>=3.9.2``,
  ``numpy>=2.1.0``, ``pandas>=3.0.0``, ``scipy>=1.14.1``, ``tables>=3.10.1``
- Get matplotlib and pyyaml from ``vivarium-dependencies`` so that they have the
  shared floors

**0.7.2 - 11/03/26**

- Fix ``make_artifacts -l all``: build the locations in parallel as a Jobmon
  workflow in place of the removed DRMAA helper, and pass ``--years`` to every
  location's build
- Install ``vivarium-cluster-tools[cluster]`` with the ``cluster`` extra, so
  that the Jobmon build of ``make_artifacts -l all`` can import ``jobmon``

**0.7.1 - 10/29/26**

- Remove the unused ``_load_em_from_meid`` from the data loader, along with
  the loader's only import of ``vivarium_gbd_access``

**0.7.0 - 10/28/26**

- Require ``vivarium-engine`` 6 and, for the ``cluster`` extra,
  ``vivarium-cluster-tools`` 4.8.0

**0.6.2 - 10/20/26**

- Use the pytest-vivarium ``cluster`` marker for the SLURM-only parser test

**0.6.1 - 09/22/26**

- Fail fast when ``make build-env`` fails and tear down the partially-built
  environment, unless ``keep_env=yes`` is passed.

**0.6.0 - 08/25/26**

- **Breaking change.** Drop support for Python 3.10 and add support for Python 3.12 and 3.13

**0.5.4 - 07/23/26**

- Streamline package __init__.py docstring
- Add project.urls to pyproject.toml

**0.5.3 - 07/16/26**

- Stop xfailing two tests

**0.5.2 - 07/14/26**

- Update stale references for monorepo libraries

**0.5.1 - 07/06/26**

- Add PyPI classifiers

**0.5.0 - 07/02/26**

**Breaking change:** drop the transitional ``vivarium-compat`` runtime dependency.
Downstream code that still does ``import vivarium_profiling`` will now raise ``ModuleNotFoundError``;
switch to ``import vivarium.profiling``.

**0.4.17 - 06/30/26**

- Add support for 'make build-env' without access to the IHME Artifactory.

**0.4.16 - 06/22/26**

- Pin vivarium-build-utils to v4.x and update Makefile to use ``vivarium.build_utils``

**0.4.15 - 06/17/26**

- Switch Jenkins ``vivarium_build_utils`` shared library loading from the ``epic/monorepo``
  branch to the version returned by ``get_vbu_version()``

**0.4.14 - 06/04/26**

- Delegate terminal logging to ``vivarium.engine.framework.logging``
- Use the shared ``verbose_option`` Click decorator

**0.4.13 - 06/03/26**

- Update vivarium_cluster_tools imports to vivarium.cluster_tools

**0.4.12 - 06/03/26**

- Fix test fixture component path so profiling tests pass on Python 3.11

**0.4.11 - 06/01/26**

- Update vivarium imports to use new vivarium-engine package

**0.4.10 - 05/20/26**

- Update Artifact imports to use new package

**0.4.9 - 05/20/26**

- Tighten tag pattern
- Tighten setuptools include pattern (avoid matching hypothetical sibling packages)

**0.4.8 - 05/19/26**

- Update old-style imports and dependencies

**0.4.7 - 05/19/26**

- Update LICENSE file
- Remove .gitignore file
- Add package-level tests (test_package.py)

**0.4.6 - 05/18/26**

- Update init fallback version
- Add explicit 'lint' optional dependency
- Use double-quotes in Jenkinsfile

**0.4.5 - 05/15/26**

- Bump vivarium-compat dependency
- Add explicit dependency for vivarium-config-tree to prevent transitive import from vivarium
- Update imports for config_tree
- Remove unused environment.sh and artifact_requirements.txt
- Change fallback version

**0.4.4 - 05/13/26**

- Stop writing out _version file
- Remove unnecessary CODEOWNERS

**0.4.3 - 05/13/26**

- Add vivarium_testing_utils to test requirements for --runslow plugin

**0.4.2 - 05/12/26**

- Delete unused .github/ directory

**0.4.1 - 05/12/26**

- Pin vivarium_build_utils to epic/monorepo branch (temporary until all packages are migrated)

**0.4.0 - 05/11/26**

Initial release from the vivarium-suite monorepo; the standalone ``vivarium_profiling``
repository has been archived.

Breaking changes:
- Import path changed from ``vivarium_profiling`` to ``vivarium.profiling``.

**0.3.6 - 05/05/26**

Archive notice: this package is archived and no longer maintained. Please use the 
vivarium-suite monorepo for future development. Refer to the README for more details.

**0.3.5 - 04/21/26**

- Update for VPH v5

**0.3.4 - 04/16/26**

- Tighten vivarium_build_utils pin

**0.3.3 - 04/15/26**

- Update vivarium_build_utils pin

**0.3.2 - 03/25/26**

- Remove upstream_repos from Jenkinsfile

**0.3.1 - 01/27/2026**

- Adjust the parameters for run_benchmark command
- Update makefile

**0.3.0 - 01/22/2026**

- Convert data ETL to click commands
- add configurable function call patterns
- add notebook support

**0.2.0 - 01/02/2026**

- Add MultiComponentParser with Causes, Risks, RiskEffects

**0.1.0 - 10/24/2025**

- Convert bash script to python
- add profiling CLI with scalene backend

**0.0.1 - 10/20/2025**

- Initial release
