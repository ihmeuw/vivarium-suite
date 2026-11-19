---
name: model-development
description:
  "Guided iteration loop for a vivarium model — take one model change from a
  research-spec doc through a staged artifact→component→observer build,
  interactive-simulation verification, review, and a PR. Use when the user asks to
  implement or iterate a model concept (a cause, risk, intervention, or
  observer) in an existing model repo from its vivarium-research documentation,
  or names a MIC ticket that points at one."
argument-hint:
  "A MIC ticket key, a vivarium-research doc/section, or a description of the
  model iteration to build. Optional: the base branch if it is not the default
  branch, or an existing branch to continue."
allowed-tools:
  Read, Grep, Glob, Bash, Edit, Write, Agent(simsci-internal:_model_implementer,
  simsci-internal:_vv_writer, simsci:_validator, simsci:_review_maintainability,
  simsci:_review_dry, simsci:_review_design, simsci:_review_tests,
  simsci:_review_documentation, simsci:_review_scorer)
---

Run an end-to-end model-development loop for: $ARGUMENTS

You own the **iteration plan** — the contract that pins the artifact keys,
pipeline names, state-table columns, and observer output schema a change
touches, plus the quantitative expectations harvested from the research doc.
From that single contract you drive a **staged build** ordered by the model's
data-dependency chain (artifact → component → observer, skipping layers the
change doesn't touch) and, **in parallel**, a verification author that is blind
to the implementation. You fan out `simsci:_validator` and run the shared
`simsci:_review-core` skill for review. Work the phases in order; keep the user in the
loop at the plan, artifact-build, and PR gates.

**Scope.** You own the model-repo code for this iteration and its verification —
nothing else. Building or relocating the artifact is a user-gated hand-off (pause
and ask); a change to a core/framework repo (`vivarium`, `vivarium_public_health`)
is out of scope — surface it and stop, deferring to `/simsci:framework-development`.

## Control flow

The phases below are the canonical detail; this is the skeleton:

```
setup                                 # Setup: model repo, env, feature branch; require a runnable env
plan  = iteration plan from research  # Plan: pin keys/pipelines/columns/outputs + expectations; user-gated

# Build and verification-authoring run in parallel off the approved plan:
build  = _model_implementer per layer    # Build: artifact -> [user gate: build artifact] -> component -> observer
verify = _vv_writer                   # Verify author: blind to the build — interactive-simulation checks + notebook

# Verify by running the simulation:
run simsci:_validator (existing suite) + new checks + local simulate + notebook  ->  traces
    artifact unavailable  ->  "unverified — sim checks not run"   # never a false PASS

# Critic loop, up to 3 rounds:
repeat while failures:
    impl bug   ->  re-dispatch the owning build stage (behavioral terms)
    check bug  ->  re-dispatch _vv_writer (weaken a check only with user approval)
    plan gap   ->  amend the contract, notify user, re-dispatch
    exhausted, still failing  ->  stop and surface to the user (do not review)

review = review_core                  # Review: five-lens fan-out + correctness; findings -> critic loop

finalize & PR = finalize_core         # Finalize: artifacts held out; user-gated PR(s), stacked per layer; then post traces
```

## Setup

1. Resolve the target **model repo** from $ARGUMENTS (a `vivarium_*` model repo,
   e.g. `vivarium_gates_mncnh`) and `cd` there. This workflow runs in the model
   repo, not in `vivarium-suite`.
2. Activate the repo's environment. Use the `environments` skill: in a repo with a
   `uv.lock` that means `source environment.sh` (or `uv sync --locked`) and the
   checkout's `.venv`, not a conda env.
3. Get the latest code from the remote: run `git fetch origin`. If the fetch
   fails, tell the user and ask whether to continue from the local state.
4. Choose the **base branch**. If $ARGUMENTS names one, use it. Otherwise use
   the default branch (`git rev-parse --abbrev-ref origin/HEAD`). If $ARGUMENTS
   names no base and the current branch is not the default branch, ask the user
   which branch to use. Do not guess. Record the base, because Finalize passes
   it on.
5. Create a **feature branch** for the iteration from the fetched base branch
   (`git switch -c <branch> origin/<base>`), not from a local branch that may be
   out of date. If $ARGUMENTS names an existing branch to continue, switch to it
   and report whether it is behind its upstream instead. The base from step 4
   still applies.

**Exit criterion — a runnable env.** Before leaving setup, confirm the repo
imports and the simulation entry points are on PATH. The verify step
_runs the model_, so a half-built env produces a false PASS later — resolve it
now rather than discovering it at verify time.

## Iteration plan (the contract)

- Pull the research requirements: if $ARGUMENTS references a MIC ticket or a
  vivarium-research page, fetch it. The research doc is the source of truth for
  _what the model should do_.
- Survey the repo before proposing changes: the components list and model spec
  YAML (`src/<pkg>/model_specifications/`), the artifact keys available to it,
  the existing components and observers, and the existing tests (`tests/`,
  including any `model_notebooks/` and V&V tests). Follow the existing structure
  — extend modules rather than inventing parallel ones.
- Then write the **iteration plan**, and have the user approve it. The plan is
  the contract every later phase builds from, so it must name things concretely:
  - **Layers touched** — which of artifact / component / observer this change
    needs, and which it deliberately leaves alone.
  - **Prerequisites** — anything the build depends on that this workflow won't
    produce: **new or changed artifact data** (you build/place it at the artifact
    gate) and any **core/framework change** (`vivarium`, `vivarium_public_health`
    — land it first via `/simsci:framework-development` or by hand). Name them here
    so they are arranged up front, not discovered mid-build.
  - **Per-layer change list** — for each touched layer, the specific keys,
    pipelines, state-table columns, and observer outputs to add or change, by
    name. These names are what let the verification author work blind.
  - **Quantitative expectations** — the numbers the change should produce,
    lifted from the research doc: exposure distributions, relative risks, rates,
    coverage levels. This is what verification checks against.
  - **Non-goals** — what is explicitly out of scope for this iteration.

**Gate — approve the plan.** Exit the plan phase only with a written iteration plan
the user has agreed to — including any prerequisites it names (artifact data, a
core change).

## Staged build

Dispatch `_model_implementer` **once per touched layer**, in data-dependency
order, **skipping any layer the plan leaves alone**. Each stage works directly
on the feature branch — stages are sequential, so they cannot collide, and you
**diff-check each stage's output before dispatching the next** (the next stage
needs the real names the previous one produced, not the planned ones). **Commit
each stage as its own layer commit** (artifact / component / observer) so the
per-layer structure carries into the finalize-phase PRs.

Compose a **stage brief** for each dispatch from the plan: the layer-specific
guidance, the plan slice for that layer, the contract names to honor, exemplar
files in the repo to pattern-match, and the contract facts the previous stage
actually produced.

1. **Artifact** — `_model_implementer` writes the data-loading/artifact-building
   code (new keys, loaders). It does **not** build the artifact.

   **Gate (conditional) — the artifact build.** If this iteration changed
   artifact keys, the new data must exist before the simulation can run, and
   building it generally needs GBD/cluster data access. **Pause and ask the
   user** to build the artifact (or point the model spec at an updated one)
   before continuing. The workflow never rebuilds the artifact itself.

2. **Component** — `_model_implementer` writes the states, pipelines, and
   wiring that consume the artifact keys. May update model spec.

3. **Observer** — `_model_implementer` writes the outputs and stratification.
   May update model spec.


When a stage reports a forced deviation from the plan (a key or pipeline that
had to be named differently, a missing dependency), **update the contract** and
carry the corrected facts forward.

## Verification author (parallel with the build)

Because the verification author is **blind to the implementation by design**, it
does not wait for the build — dispatch `_vv_writer` **as soon as the
plan is approved**, concurrently with the build. Hand it the iteration plan (the contract
names and the quantitative expectations), pointers to the repo's existing test
patterns (`conftest.py` fixtures, `FuzzyChecker` from `vivarium.fuzzy_checker`,
the step/event mapping, `model_notebooks/`), and the target paths.

`_vv_writer` produces two things from the plan alone, both **internal to this
loop** (not committed by default — see the finalize phase):

- **Interactive-simulation checks** (`vivarium.interactive.Simulation`) following
  the repo's existing patterns — spin up the sim, advance to the relevant step, and
  assert the quantitative expectations against the state table / pipeline values.
- A **`model_<N>`-style verification notebook** (mirroring the repo's
  `model_notebooks/` convention) whose plots and tables are the **traces**
  posted to the PR.

## Verify

A runnable env and (for artifact-key changes) a built artifact are preconditions
— if either is missing, checks that cannot be executed must be surfaced to
the user.

1. Spawn `simsci:_validator` with the **model repo root** (the directory containing the
   Makefile — a model repo is a standalone repo, not a monorepo `libs/<pkg>`
   path), the env, and targets (`make test-*`, `make lint`, `make mypy` if the
   repo ships `py.typed`) for the repo's existing suite. It returns a compact
   PASS/FAIL report.
2. Run the new interactive-simulation checks, and a small **local `simulate` run**
   on a reduced spec/population to confirm the iteration completes end-to-end
   (a reduced-scope run is typically on the order of an hour — set that
   expectation with the user).
3. Execute the verification notebook to produce its **traces** (plots and
   tables) — for the user to eyeball against the research targets now, and to
   post to the PR at the finalize phase.

**Missing-artifact degradation.** If the artifact a sim check needs cannot be
produced in this environment, run everything that doesn't need it (lint, the
existing unit suite, review) and stop with an explicit **"unverified — sim
checks not run"** status. Leave the branch and checks in place to run where the
artifact exists. Never report PASS for a sim check that did not run.

## Critic loop (bounded)

Triage each failure and re-dispatch to the owner, **bounded at ≤3 iterations**:

- **Implementation bug** → `_model_implementer` for the owning layer, in its
  stage brief, with the failure in **behavioral terms** (scenario → expected vs.
  observed).
- **Check bug** (an assertion beyond the plan, a threshold that doesn't match
  the research doc) → `_vv_writer`. A verification check may only be
  **weakened** (threshold loosened, assertion dropped) with **explicit user
  approval** — the loop must not negotiate the checks down to make the build
  pass.
- **Plan gap** (legitimate behavior the plan never named) → amend the contract,
  notify the user, and re-dispatch the owning stage.

Re-verify each round. **On exhaustion with unresolved failures, stop and
surface them to the user — do not proceed to review or finalize.**

## Review

Invoke the `simsci:_review-core` skill with the integrated diff, the changed-file list,
and a one-line description of the iteration. Carry its findings into the critic-loop
triage.

## Finalize and PR (gated)

1. **Don't commit the verification artifacts by default.** They are an
   internal loop for engineering confidence, not formal V&V (a separate
   research task). Ask whether to keep any in the repo (e.g. an
   interactive-simulation check kept as a regression test); commit only on an
   explicit yes. Settle this **before** step 3: whatever the user does not keep
   becomes a **hold-out path** you hand to the finalize block, which excludes it
   from the commit grouping and reports it as still uncommitted. Without that,
   `simsci:_split_proposer` sees an untracked notebook and groups it in.
2. **Decide the PR shape — this ordering is yours to impose.** A multi-layer
   iteration ships as stacked per-layer PRs in data-dependency order (artifact ->
   component -> observer), matching team practice; a single-layer change is one
   PR. Run step 3 once per layer PR, in that order.
3. Invoke the `simsci:_finalize-core` skill and follow it. Four things it can't
   work out on its own: the critic loop already settled what is being addressed,
   so the **scope line is already drawn**; its residual issues are the **leftover**
   set; the hold-out paths from step 1 stay uncommitted; and the partition rule
   from step 2 governs. Pass the **base branch** from Setup for the first PR.
   For each later PR in a stack, pass the branch of the PR before it. Carry any
   "unverified" status through as the verification verdict. The test summary
   (`team-conventions` §6) covers the plan's per-layer changes and expectations,
   and the verification checks and local `simulate` run.
4. **Post the verification traces to each PR.** Once the PR exists, attach the key
   plots, tables, and output from the verification notebook — the record that the
   iteration was checked against the research expectations. This is in addition to
   the not-addressed comment `simsci:_finalize-core` posts, not a replacement for
   it.
