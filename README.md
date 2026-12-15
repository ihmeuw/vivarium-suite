# vivarium-suite

Monorepo for the Vivarium simulation framework and ecosystem libraries.

## Packages

| Directory | PyPI name | Import path | Documentation |
|---|---|---|---|
| `libs/artifact/` | `vivarium-artifact` | `import vivarium.artifact` | https://vivarium-artifact.readthedocs.io |
| `libs/build-utils/` | `vivarium-build-utils` | `import vivarium.build_utils` | *(no docs)* |
| `libs/cluster-tools/` | `vivarium-cluster-tools` | `import vivarium.cluster_tools` | https://vivarium-cluster-tools.readthedocs.io |
| `libs/config-tree/` | `vivarium-config-tree` | `import vivarium.config_tree` | https://vivarium-config-tree.readthedocs.io |
| `libs/dagger/` | `vivarium-dagger` | `import vivarium.dagger` | https://vivarium-dagger.readthedocs.io |
| `libs/dependencies/` | `vivarium-dependencies` | *(meta-package)* | *(no docs)* |
| `libs/engine/` | `vivarium-engine` | `import vivarium.engine` | https://vivarium-engine.readthedocs.io |
| `libs/fuzzy-checker/` | `vivarium-fuzzy-checker` | `import vivarium.fuzzy_checker` | https://vivarium-fuzzy-checker.readthedocs.io |
| `libs/gbd-mapping/` | `vivarium-gbd-mapping` | `import vivarium.gbd_mapping` | https://vivarium-gbd-mapping.readthedocs.io |
| `libs/interactive/` | `vivarium-interactive` | `import vivarium.interactive` | https://vivarium-interactive.readthedocs.io |
| `libs/profiling/` | `vivarium-profiling` | `import vivarium.profiling` | *(no docs)* |
| `libs/psimulate/` | `vivarium-psimulate` | `import vivarium.psimulate` | https://vivarium-psimulate.readthedocs.io |
| `libs/public-health/` | `vivarium-public-health` | `import vivarium.public_health` | https://vivarium-public-health.readthedocs.io |
| `libs/pytest-vivarium/` | `pytest-vivarium` | *(pytest plugin — auto-loaded)* | https://pytest-vivarium.readthedocs.io |
| `libs/risk-distributions/` | `vivarium-risk-distributions` | `import vivarium.risk_distributions` | https://vivarium-risk-distributions.readthedocs.io |
| `libs/validation/` | `vivarium-validation` | `import vivarium.validation` | https://vivarium-validation.readthedocs.io |

## Tools

Developer tooling that is not a Python package and is not published to PyPI lives under `tools/`.
CI does not build or test these. The two Claude Code plugins are tagged and given a GitHub Release
by `.github/workflows/release-ai-tools-public.yml` (`simsci`) and `.github/workflows/release-ai-tools.yml`
(`simsci-internal`) whenever the plugin's `CHANGELOG.rst` changes on `main`; `tools/model-template/`
has no release process.

| Directory | Purpose |
|---|---|
| `tools/ai-tools-public/` | Claude Code plugin (`simsci`): generic AI developer workflows for any IHME team (review-to-PR prep with multi-agent review, git rescue, commit splitting, type hinting, regression debugging, change propagation, workflow assessment, guided TDD) |
| `tools/ai-tools/` | Claude Code plugin (`simsci-internal`): SimSci/vivarium-specific agent workflows (model development, team conventions, vivarium references); depends on `simsci` |
| `tools/model-template/` | Cookiecutter template for producing research model repositories |

To install the `simsci` plugin in Claude Code:

```text
/plugin marketplace add ihmeuw/vivarium-suite
/plugin install simsci@vivarium-ai-tools
```

Setup and usage are in [`tools/ai-tools-public/README.rst`](tools/ai-tools-public/README.rst).

## Local development

Each package has its own development environment, a [uv](https://docs.astral.sh/uv/)
venv in the package directory. You need `uv` on your `PATH`, but not conda or Python.
From the package directory:

```bash
cd libs/engine
make build-env
source .venv/bin/activate
```

`make build-env name=<name>` builds `.venvs/<name>` instead, so a package can have
several environments.

To install a package into an already-active environment:

```bash
uv pip install -e "libs/engine[dev]"
```

CI uses [uv](https://docs.astral.sh/uv/) as the package manager.

## CI

- **Push/PR builds**: GitHub Actions (`.github/workflows/ci.yml`) — runs only for affected packages
- **Downstream check**: GitHub Actions (`.github/workflows/downstream-check.yml`) - when a PR changes
  a package's `CHANGELOG.rst`, tests that package's dependents in this repo against the pending version.
  Every PR into `main` needs the `run-downstream` label to pass the required `downstream-status` check
- **Scheduled builds**: Jenkins — per-package Multibranch Pipelines provisioned by the top-level `Jenkinsfile`
- **Scheduled candidate check**: GitHub Actions (`.github/workflows/candidate-check.yml`) — weekly run of each
  package's declared candidate Python versions against `main`; never gates a merge

## Releasing

Final releases are triggered automatically when a `CHANGELOG.rst` is updated on `main`, and betas
when one is updated on a `beta/**` branch (see `CONTRIBUTING.rst`). A release can
also be triggered manually via `workflow_dispatch` on `.github/workflows/release.yml` (useful for
recovery or retries). See that file for details. The two Claude Code plugins under `tools/` release
the same way through `.github/workflows/release-ai-tools-public.yml` and `release-ai-tools.yml`.
