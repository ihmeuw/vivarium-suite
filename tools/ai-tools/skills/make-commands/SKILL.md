---
name: make-commands
description: Reference for the shared `make` targets used across vivarium repositories, centralized in `vivarium/build_utils/resources/makefiles/`. Use this when the task involves making a new environment, formatting code, running development checks, or type hinting. Use whenever the user asks what a `make <target>` does in a vivarium repo, mentions running `make` in this ecosystem, or whenever another skill or instruction says "run `make X`" and you need to know exactly what it does, its arguments, env vars, and side effects.
---

# Vivarium `make` commands

## How the system works

Every vivarium repo's top-level `Makefile` is a thin shim. In a local dev shell it imports two shared makefiles from the installed `vivarium.build_utils` package:

```make
include $(MAKE_INCLUDES)/base.mk
include $(MAKE_INCLUDES)/test.mk
```

Both files live at `vivarium/build_utils/resources/makefiles/`. That means **the same set of `make` targets is available in essentially every vivarium library**. When you see `make <target>` in a vivarium context, look here.

The only target that lives in the *downstream* `Makefile` itself is `build-env` (plus its private `_build-env` helper), because it has to bootstrap `vivarium_build_utils` into a fresh environment before the shared `base.mk` can be loaded. In the monorepo libraries, that environment is a uv venv with a uv-managed Python, at `.venv` or, with `name=<name>`, at `.venvs/<name>`, and `build-env` needs no conda and no `python` on `PATH`. Some standalone repos still have an older `Makefile` that builds a conda env. In a repo with a committed `uv.lock`, the downstream `Makefile` differs: `build-env` syncs `.venv` from the lock instead of running `make install`, the shared makefiles come from the `vivarium.build_utils` installed in `.venv`, and the repo may add its own targets such as `lock-versions` and `upgrade-versions`. Read that `Makefile` for the details. Under Jenkins (`$JENKINS_URL` set), the makefiles are pulled from the workspace instead of from an installed package.

`PACKAGE_NAME` is automatically set to the current directory's basename, so the targets reorient themselves correctly per-repo.

## Quickly figuring out which target the user wants

`make` (no args) prints a generated list of every defined target with its inline `#` description. 
`make help` prints a curated, grouped help message.


## Things to know that surprise people

- **`lint` doesn't fix anything.** It checks. To actually format, run `format`.
- **`make` with no args runs `list`**, not `help`. `.DEFAULT_GOAL := list` is set in `base.mk`.
- **`make install` errors in a standalone repo with a `uv.lock`**, outside Jenkins. It would install outside the lock, so it points to `make build-env` instead. Monorepo libs and Jenkins builds are not affected.
- **`build-env` deletes the env if any step fails.** It runs the create/bootstrap/install steps through the `_build-env` sub-make, then removes the venv directory on failure, so a broken dependency pin leaves you with no env rather than one that activates with nothing installed. Pass `keep_env=yes` to keep the partial env for inspection.
- **`build-env` on a venv that already exists replaces it.** `uv venv --clear` empties it before the rebuild starts, so anything you added to it by hand is gone. It refuses a directory that is not a venv. The model-template refuses unless `force=yes`.
- **A repo still on `vivarium-build-utils` 4.x builds a conda env instead.** Check its pin in `pyproject.toml`. There, `make install` also runs `setup-slack`, a failed `build-env` runs `conda env remove`, and `build-env` on an existing name wipes that conda env without asking. Delete this bullet once no repo uses 4.x.
- **Don't run `make -q build-env`.** `-n` and `-t` are safe, but GNU Make exempts recipe lines containing `$(MAKE)` from query mode, so under `-q` the sub-make reports the `.PHONY` target as out of date, the parent reads that as a build failure, and the teardown branch runs for real.
- **`test-*` targets read `RUNSLOW`/`RUNWEEKLY` as `make` variables**, not pytest CLI flags. `make test-all --runslow` will not work; `make test-all RUNSLOW=true` will.
- **Under Jenkins**, `MAKE_INCLUDES := .` — Jenkins copies `base.mk`/`test.mk` into the workspace ahead of time. In local dev, they're loaded from the installed `vivarium.build_utils` Python package via `get_makefiles_path()`.
- **`make help` and `make --help` are different.** The latter is the built-in GNU Make help, which just lists global options and variables. The former is a custom target that prints a curated message about the available targets in this ecosystem.

## When the user asks "what does `make X` do?"

1. Run make help and look for the target in the output. The inline descriptions are usually enough to answer the question, but if not, you can also:
2. Check the local `Makefile` in the user's CWD — downstream repos sometimes add repo-specific targets on top of the shared base.
3. Read `vivarium/build_utils/resources/makefiles/base.mk` and `test.mk` directly — those are the source of truth and may have changed since this skill was written.
