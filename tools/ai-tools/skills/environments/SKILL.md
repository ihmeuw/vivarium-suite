---
name: environments
description: How to pick up the right Python environment in a vivarium repo, and how to create one if you need to. Use whenever you need to run tests, lint, scripts, or execute make commands, anything that imports the package. Also use when the user asks to "set up an environment", "use the shared env", "rebuild my env", "sync the venv", or hits import/activation problems.
---

# Vivarium environments

## You almost always need an environment!

Running tests, linting, importing the package, executing scripts — all of it needs an active environment.

## Repos with a `uv.lock`

If the repo root has a committed `uv.lock`, the environment is the checkout's own `.venv`, built from the lock. Do not look for conda envs or `.venv/<repo>_<type>` overlays, and do not pick a leftover conda env with the repo's name: it is not what CI or the team uses.

- Run `make build-env` if the Makefile has it, then `source .venv/bin/activate`. It syncs `.venv` from the lock.
- Otherwise run `uv sync --locked`, then use `.venv/bin/python` or `source .venv/bin/activate`.
- If the sync fails because the lock is out of date, do not run `uv lock` on your own. Tell the user, since the lock is committed.
- `make install` errors in these repos. Don't work around it with `pip install`, which installs outside the lock. uv venvs have no `pip`.
- If a conda environment is active, including `base`, run `conda deactivate` until none is active before you build or activate `.venv`. `make build-env` stops for a named environment and warns for `base`.
- An old `.venv` that holds overlays from before the switch is not a venv. `make build-env` says how to remove it. Ask the user before deleting it.

## Monorepo libraries

The libraries under `libs/` in `vivarium-suite` and `vivarium-internal` have no `uv.lock`. Each one's environment is a uv venv that `make build-env` builds from the lib directory, at `libs/<pkg>/.venv` by default. `name=<name>` builds `libs/<pkg>/.venvs/<name>` instead, so a lib can have several environments, and `py=<version>` picks another Python. It needs `uv` on `PATH`, but no conda and no `python`. These libraries do not use conda.

## Discovering the right environment

For repos without a `uv.lock`, stop as soon as you have a confident match:

1. **VS Code settings.** Check the interpreter for the current workspace in VS Code.
2. **A venv in the checkout.** Look for `.venv` and for named venvs under `.venvs/` in the lib or repo directory. A venv is a directory with a `pyvenv.cfg`. If there are several, ask the user which one to use.
3. **Conda env list.** Only for a standalone repo that has not moved to uv: run `conda env list` and look for envs that either match the repo name or seem to be a shortened version thereof, e.g. 'alzheimers' for 'vivarium_csu_alzheimers'. If one seems borderline, confirm with the user.
4. **Ask the user** if multiple plausible candidates exist. Put the answer in your memory.

Don't silently create a new environment to "make the problem go away". That ends with stale parallel envs and missed bugs.

## Creating one when none exists

In a repo with a `uv.lock`, see above. Otherwise, you can create a new local environment using `make build-env`.

Some model repositories additionally have an `environment.sh` script that will activate an environment, rebuilding if necessary. If you are working in one of those, use it instead of the above commands. You can inspect the file for details.
