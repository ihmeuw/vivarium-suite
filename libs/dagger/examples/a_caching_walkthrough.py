# ---
# jupyter:
#   jupytext:
#     text_representation:
#       extension: .py
#       format_name: percent
#   kernelspec:
#     display_name: Python 3
#     language: python
#     name: python3
# ---

# %% [markdown]
# # Caching walkthrough: a build runs only what changed
#
# This notebook is the evidence for the caching validation review (Jira story MIC-7698,
# first slice). Each section is headed by a claim from the review, with the ticket that
# made it true. Run it top to bottom: every outcome and timing below comes from your own
# run of the installed `dagger` command on this branch.
#
# Every section is local. No section uses Jobmon or the cluster, and every run passes
# `--local`. The whole notebook takes about a minute on a laptop. What a build through
# Jobmon does is shown by a scripted run on the cluster, which the review document cites.
#
# Run it from `libs/dagger` with an env that has `vivarium-dagger` installed, as a notebook
# or with `python examples/a_caching_walkthrough.py`. It writes only under a workspace
# folder: `A_WALKTHROUGH_DIR` if that is set, and a new temporary folder if it is not.

# %% [markdown]
# ## How this notebook works
#
# The files a modeler writes are in `a_walkthrough_defs/`: the definition `pipeline.py`,
# the functions of its python steps in `steps/`, the script that its command steps run in
# `scripts/`, and one delivered file for each of two locations in `inputs/`. The definition
# imports only `Pipeline` from `vivarium.dagger.frontend`. Every section runs the installed
# `dagger` command on that definition in a separate process, the way a modeler types it in
# a shell.
#
# The rest of this notebook is machinery for showing many runs and many edits in one place.
# A modeler would not write any of it.
#
# Each section works in its own copy of `a_walkthrough_defs/` under the workspace folder. A
# definition keeps its outputs next to itself (`HERE / "output"`), and its state inside
# them (`output/.dagger/walk`), so sections that shared one folder would each start from
# what the sections before left. The committed files never change.
#
# A modeler would edit their files between builds. Here `edit(path, [(old, new)])` applies
# each edit and prints it as `- old` and `+ new`, so that you can see what changed before
# you read what the next build does.
#
# `dagger(...)` runs the command, prints what a modeler would see in the terminal with its
# exit status and time, and returns the result so that the cell can check it. `plan` reads
# the lines of a preview. `ran` reads the table that pytask prints for a run: the table
# lists only the steps that ran, and a step that is skipped has no row. `counts` reads the
# summary under the table.
#
# The `assert` lines turn the walkthrough into a test of what each section claims. A
# modeler reads the output instead.

# %% [markdown]
# This cell imports what the notebook needs and finds this example folder, the installed
# `dagger` next to this Python, and the workspace. The child processes get this process's
# environment without its colour settings, which would otherwise put pytask's live tables
# into the captured output.

# %%
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

for EXAMPLES in (Path("examples").resolve(), Path.cwd()):
    if (EXAMPLES / "a_walkthrough_defs").is_dir():
        break
else:
    EXAMPLES = Path(__file__).resolve().parent
LIB = EXAMPLES.parent
DAGGER = Path(sys.executable).parent / "dagger"
WORK = Path(os.environ.get("A_WALKTHROUGH_DIR") or tempfile.mkdtemp(prefix="caching_"))
WORK = WORK.resolve()
WORK.mkdir(parents=True, exist_ok=True)
CHILD_ENV = {
    k: v
    for k, v in os.environ.items()
    if k not in {"FORCE_COLOR", "CLICOLOR_FORCE", "CLICOLOR"}
} | {"TERM": "dumb", "COLUMNS": "100"}
STEPS = [
    "population_ethiopia",
    "adults_ethiopia",
    "population_nigeria",
    "adults_nigeria",
    "summary",
]
STARTED = time.perf_counter()


def commit():
    """Return the commit this walkthrough runs from."""
    out = subprocess.run(
        ["git", "-C", str(LIB), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
    )
    return out.stdout.strip() or "unknown"


print(f"workspace: {WORK}")
print(f"dagger: {DAGGER}")
print(f"python {sys.version.split()[0]} at {sys.executable}; commit {commit()}")


# %% [markdown]
# These helpers copy the definition and apply the edits.

# %%
def lines(text, sign):
    """Return the lines of `text` without their common indentation, each after `sign`."""
    return [f"{sign} {line}" for line in textwrap.dedent(text).strip("\n").splitlines()]


def edit(path, pairs):
    """Apply (old, new) edits to the file at `path` and print each one; each old occurs once."""
    text = path.read_text()
    for old, new in pairs:
        assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {path.name}"
        text = text.replace(old, new)
        for number, line in enumerate(lines(old, "-") + lines(new, "+")):
            print(f"{path.name + ':' if number == 0 else '':<{len(path.name) + 1}} {line}")
    path.write_text(text)


def make_defs(name):
    """Copy the definition folder into a new folder under WORK and return it."""
    folder = WORK / name
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(
        EXAMPLES / "a_walkthrough_defs",
        folder,
        ignore=shutil.ignore_patterns("__pycache__", "output"),
    )
    return folder


# %% [markdown]
# These helpers run the installed `dagger` and read what it printed and left.

# %%
def dagger(*args, cwd, show=True, stdout=True):
    """Run the installed `dagger` with `args` in `cwd`, print what a modeler sees, and return it."""
    start = time.perf_counter()
    proc = subprocess.run(
        [str(DAGGER), *map(str, args)],
        cwd=cwd,
        env=CHILD_ENV,
        capture_output=True,
        text=True,
    )
    proc.seconds = time.perf_counter() - start
    if show:
        print(
            f"$ dagger {shlex.join(map(str, args))}    # exit {proc.returncode}, {proc.seconds:.1f} s"
        )
        if stdout and proc.stdout.strip():
            print(proc.stdout.rstrip())
        if proc.stderr.strip():
            print("[stderr]\n" + proc.stderr.rstrip())
        print()
    return proc


def preview(folder):
    """Run `dagger preview` in `folder` and return its lines as {step: line}."""
    proc = dagger("preview", "-c", "pipeline.py", cwd=folder)
    assert proc.returncode == 0, proc.stderr
    found = [l for l in proc.stdout.splitlines() if re.match(r"(run |skip) ", l)]
    return {l.split()[1].rstrip(":"): l for l in found}


def would_run(plan):
    """Return the steps that a preview shows as `run`, in the order printed."""
    return [step for step, line in plan.items() if line.startswith("run")]


def build(folder, *args, stdout=False):
    """Run `dagger run --local` (or the given command) in `folder` and return the result."""
    command = args or ("run", "-c", "pipeline.py", "--local")
    return dagger(*command, cwd=folder, stdout=stdout)


def ran(proc):
    """Return the steps in pytask's table for a run as {step: outcome}; '.' is a success."""
    rows = dict(re.findall(r"^│ (\S+)\s+│ (\S+)\s+│$", proc.stdout, flags=re.M))
    rows.pop("Task", None)
    return rows


def counts(proc):
    """Return the summary under pytask's table as {outcome text: number of steps}."""
    found = re.findall(r"^│\s+(\d+)\s+(.+?)\s+(?:\(\S+\))?\s*│$", proc.stdout, flags=re.M)
    return {text.strip(): int(number) for number, text in found}


def written(folder):
    """Return {output file: time last written, in ns} for the run's output folder."""
    out = folder / "output" / "walk"
    return {str(p.relative_to(out)): p.stat().st_mtime_ns for p in sorted(out.rglob("*.csv"))}


def show_runs(label, proc):
    """Print which steps a build ran and what the summary says."""
    print(f"{label}: ran {sorted(ran(proc)) or 'nothing'}; {counts(proc)}")


# %% [markdown]
# The definition has one delivered file for each of two locations. For each location, the
# python step `population_<location>` reads the delivered census and the command step
# `adults_<location>` runs the script `scripts/select_adults.py` on its output, with the
# literal value `min_age`. The python step `summary` reads both `adults` files. The
# pipeline names its repository root, which is what lets `dagger` follow the code of each
# step.

# %%
print((EXAMPLES / "a_walkthrough_defs" / "pipeline.py").read_text())

# %% [markdown]
# ## A1 — A build with nothing changed runs nothing
#
# MIC-7760, MIC-7859, MIC-7761, MIC-7858. Before this work every step ran on every build.
#
# The first build runs all five steps. A preview after it shows every step as `skip ...:
# unchanged` and ends with `0 of 5 steps would run.` The same command, given again, runs
# no step and writes no output file again.

# %%
A1 = make_defs("a1")
before = preview(A1)
assert would_run(before) == list(before) and len(before) == 5
first = build(A1, stdout=True)
written_first = written(A1)
assert first.returncode == 0 and ran(first) == dict.fromkeys(sorted(STEPS), "."), ran(first)

# %%
after = preview(A1)
assert would_run(after) == []
assert all(line == f"skip {step}: unchanged" for step, line in after.items()), after
second = build(A1, stdout=True)
assert second.returncode == 0 and ran(second) == {}
assert counts(second)["Skipped because unchanged"] == 5
assert written(A1) == written_first
print("the second build wrote no output file again")

# %% [markdown]
# ## A2 — After `--until`, a plain run runs only the steps that remain
#
# Story criterion 1. In a fresh copy, `run --until adults_ethiopia` runs that step and the
# step it depends on. The plain `run` that follows runs the other three steps and skips
# those two.

# %%
A2 = make_defs("a2")
until = build(A2, "run", "-c", "pipeline.py", "--local", "--until", "adults_ethiopia")
show_runs("run --until adults_ethiopia", until)
assert sorted(ran(until)) == ["adults_ethiopia", "population_ethiopia"]
rest = build(A2)
show_runs("run", rest)
assert sorted(ran(rest)) == ["adults_nigeria", "population_nigeria", "summary"]
assert counts(rest)["Skipped because unchanged"] == 2

# %% [markdown]
# ## A3 — A delivered file that changes re-runs its location and nothing else
#
# MIC-7859, and story criterion 5. A file's state is a hash of its bytes.
#
# After a build, Nigeria's census is delivered again with one more row. The preview names
# the file by its key, and the build runs Nigeria's two steps and the summary below them.
# Ethiopia's two steps are skipped.
#
# Two more deliveries follow. A file with other bytes but the same size, whose modification
# time is set back to what it was, still re-runs its reader: the old cache key of pytask,
# the path and the modification time, would have missed it. A file that is only touched,
# with the same bytes, re-runs nothing.

# %%
A3 = make_defs("a3")
dagger("run", "-c", "pipeline.py", "--local", cwd=A3, show=False)
census = A3 / "inputs" / "nigeria" / "census.csv"
with census.open("a") as handle:
    handle.write("90,5\n")
print("nigeria/census.csv: one row added\n")
plan = preview(A3)
assert would_run(plan) == ["population_nigeria", "adults_nigeria", "summary"], plan
assert "file 'nigeria/census.csv' changed" in plan["population_nigeria"]
delivered = build(A3)
show_runs("run", delivered)
assert sorted(ran(delivered)) == ["adults_nigeria", "population_nigeria", "summary"]

# %%
status = census.stat()
census.write_text(census.read_text().replace("90,5", "91,5"))
os.utime(census, ns=(status.st_atime_ns, status.st_mtime_ns))
assert census.stat().st_size == status.st_size
assert census.stat().st_mtime_ns == status.st_mtime_ns
print("nigeria/census.csv: one digit changed, same size, modification time set back\n")
plan = preview(A3)
assert "file 'nigeria/census.csv' changed" in plan["population_nigeria"], plan
same_time = build(A3)
show_runs("run", same_time)
assert "population_nigeria" in ran(same_time)

os.utime(census)
print("nigeria/census.csv: touched, same bytes\n")
assert would_run(preview(A3)) == []
touched = build(A3)
show_runs("run", touched)
assert ran(touched) == {}

# %% [markdown]
# ## A4 — A code edit re-runs the steps that import the edited file
#
# MIC-7856, MIC-7760, MIC-7858. A step's code is the set of first-party files that its
# function or its script imports, each with a hash of its parsed code.
#
# A comment added to the helper of the python steps re-runs nothing. A code edit in that
# helper re-runs the three python steps, which all import it. The preview says `code of
# '<step>' changed`. The edit does not change what `population` writes, so the script
# steps below it are skipped in this local build, although the preview listed them: a
# preview shows every step below a step that would run.
#
# A code edit in `scripts/shared.py`, which the script imports by bare name from its own
# folder, re-runs the two script steps and no python step.

# %%
A4 = make_defs("a4")
dagger("run", "-c", "pipeline.py", "--local", cwd=A4, show=False)
helper = A4 / "steps" / "helpers.py"
edit(helper, [("def with_share", "# A comment changes nothing.\ndef with_share")])
print()
assert would_run(preview(A4)) == []

# %%
edit(
    helper,
    [
        (
            '    return frame.assign(share=(frame["count"] / frame["count"].sum()).round(3))',
            '    total = frame["count"].sum()\n'
            '    return frame.assign(share=(frame["count"] / total).round(3))',
        )
    ],
)
print()
plan = preview(A4)
for step in ("population_ethiopia", "population_nigeria"):
    assert f"code of '{step}' changed" in plan[step], plan
assert would_run(plan) == list(plan)
helper_edit = build(A4)
show_runs("run", helper_edit)
assert sorted(ran(helper_edit)) == ["population_ethiopia", "population_nigeria", "summary"]
assert counts(helper_edit)["Skipped because unchanged"] == 2

# %%
edit(
    A4 / "scripts" / "shared.py",
    [("    return age >= min_age", "    old_enough = age >= min_age\n    return old_enough")],
)
print()
plan = preview(A4)
assert "code of 'adults_ethiopia' changed" in plan["adults_ethiopia"], plan
assert plan["population_ethiopia"] == "skip population_ethiopia: unchanged"
script_edit = build(A4)
show_runs("run", script_edit)
assert sorted(ran(script_edit)) == ["adults_ethiopia", "adults_nigeria"]

# %% [markdown]
# ## A5 — A changed value or argument re-runs the step that is given it
#
# MIC-7761, MIC-7858. Each step has a parameters node. For every step it holds which file
# is behind each argument and each output. For a script step it also holds the command as
# written, the literal values and the environment as written.
#
# Nigeria's `min_age` changes from 15 to 18. The preview says `parameters of
# 'adults_nigeria' changed`. The build runs that step and the summary, whose input changed,
# and it skips Ethiopia's script step, which has the same script and another value.
#
# Then the two arguments of `summary` exchange files. No file changed, and the step still
# runs again, because its function would now read Nigeria's file as Ethiopia's.

# %%
A5 = make_defs("a5")
dagger("run", "-c", "pipeline.py", "--local", cwd=A5, show=False)
definition = A5 / "pipeline.py"
edit(definition, [('"nigeria": 15}', '"nigeria": 18}')])
print()
plan = preview(A5)
assert "parameters of 'adults_nigeria' changed" in plan["adults_nigeria"], plan
assert would_run(plan) == ["adults_nigeria", "summary"]
value = build(A5)
show_runs("run", value)
assert sorted(ran(value)) == ["adults_nigeria", "summary"]

# %%
edit(
    definition,
    [
        (
            'inputs={location: f"{location}/adults.csv" for location in LOCATIONS},',
            'inputs={"ethiopia": "nigeria/adults.csv", "nigeria": "ethiopia/adults.csv"},',
        )
    ],
)
print()
plan = preview(A5)
assert "parameters of 'summary' changed" in plan["summary"], plan
assert would_run(plan) == ["summary"]
swapped = build(A5)
show_runs("run", swapped)
assert sorted(ran(swapped)) == ["summary"]
print((A5 / "output" / "walk" / "summary.csv").read_text())

# %% [markdown]
# ## A6 — A step whose code cannot be followed runs on every build, and says why
#
# MIC-7857. `dagger` reads a step's code and does not run it, so it cannot follow a
# process that the code starts. A step with such code runs on every build. That costs time
# and never gives a wrong skip.
#
# The helper of the python steps gets an `import subprocess` and a call. The preview shows
# the file, the line and what the line does at the end of each python step's code reason.
# Two builds in a row run the three python steps. With the call removed, the next build
# runs them once more, because their code changed, and the build after that skips every
# step.

# %%
A6 = make_defs("a6")
dagger("run", "-c", "pipeline.py", "--local", cwd=A6, show=False)
helper = A6 / "steps" / "helpers.py"
edit(
    helper,
    [
        ("import pandas as pd\n", "import subprocess\n\nimport pandas as pd\n"),
        (
            '    """Return ``frame`` with each row\'s share of the total count."""\n',
            '    """Return ``frame`` with each row\'s share of the total count."""\n'
            '    subprocess.run(["true"], check=True)\n',
        ),
    ],
)
print()
plan = preview(A6)
assert "steps/helpers.py:10: starts a process" in plan["population_ethiopia"], plan
for number in (1, 2):
    again = build(A6)
    show_runs(f"run {number}", again)
    assert sorted(ran(again)) == ["population_ethiopia", "population_nigeria", "summary"]

# %%
edit(helper, [('    subprocess.run(["true"], check=True)\n', "")])
edit(helper, [("import subprocess\n\n", "")])
print()
removed = build(A6)
show_runs("run after the call is removed", removed)
assert sorted(ran(removed)) == ["population_ethiopia", "population_nigeria", "summary"]
assert would_run(preview(A6)) == []

# %% [markdown]
# ## A7 — A file that is missing or cannot be read stops only the step that needs it
#
# MIC-7859. A declared file is in one of three conditions: it can be read, it is missing,
# or it is there and cannot be read.
#
# Ethiopia's census loses its read permission after a build. The preview completes and
# says `file 'ethiopia/census.csv' cannot be read`. The build fails `population_ethiopia`
# before it runs, with a message that names the file, and it does not run the steps below
# it. Nigeria's steps are unchanged and are skipped. The command exits with status 1.
#
# With the permission back, an output of a finished step is deleted. The preview says
# `file 'ethiopia/population.csv' is missing`, and the build runs the step that writes it.
# The file comes back with the same bytes, so the steps below it are skipped.
#
# A root input that is deleted is a different case: `dagger` checks that each root input
# exists when it loads the definition, so every command stops there with status 2 and a
# message that names the step, the key and the path.

# %%
A7 = make_defs("a7")
dagger("run", "-c", "pipeline.py", "--local", cwd=A7, show=False)
census = A7 / "inputs" / "ethiopia" / "census.csv"
census.chmod(0)
print("ethiopia/census.csv: no read permission\n")
try:
    plan = preview(A7)
    assert "file 'ethiopia/census.csv' cannot be read" in plan["population_ethiopia"], plan
    unreadable = build(A7, stdout=True)
    assert unreadable.returncode == 1
    assert ran(unreadable)["population_ethiopia"] == "F", ran(unreadable)
    assert "census.csv cannot be read" in unreadable.stdout + unreadable.stderr
    assert "population_nigeria" not in ran(unreadable)
finally:
    census.chmod(0o644)
assert would_run(preview(A7)) == []

# %%
(A7 / "output" / "walk" / "ethiopia" / "population.csv").unlink()
print("output ethiopia/population.csv: deleted\n")
plan = preview(A7)
assert "file 'ethiopia/population.csv' is missing" in plan["population_ethiopia"], plan
rebuilt = build(A7)
show_runs("run", rebuilt)
assert sorted(ran(rebuilt)) == ["population_ethiopia"]

# %%
census.unlink()
print("ethiopia/census.csv: deleted\n")
gone = dagger("preview", "-c", "pipeline.py", cwd=A7)
assert gone.returncode == 2
assert "input 'ethiopia/census.csv' is unresolved" in gone.stderr

# %% [markdown]
# ## A8 — After `force`, a step below runs again only when the forced step's output changed
#
# Story criterion 2. `dagger force population_ethiopia` runs that step although it is
# current. It writes the same bytes as before, so the steps below it are skipped.

# %%
A8 = make_defs("a8")
dagger("run", "-c", "pipeline.py", "--local", cwd=A8, show=False)
forced = build(A8, "force", "-c", "pipeline.py", "--local", "population_ethiopia")
show_runs("force population_ethiopia", forced)
assert sorted(ran(forced)) == ["population_ethiopia"]
assert counts(forced)["Skipped because unchanged"] == 4
assert would_run(preview(A8)) == []

# %% [markdown]
# ## A9 — The state does not hold the path of the checkout
#
# MIC-7859, MIC-7761. `dagger` saves each file under a name that does not hold the path of
# the repository: `repo:<path>` for a file under the repository root and `out:<path>` for
# a file under the output root. The cell prints the saved entry of one step from
# `pytask.lock`, and the names of the files in the state folder: there is no
# `pytask.sqlite3`.
#
# The whole folder is then moved to another path. A preview there shows nothing to run.

# %%
A9 = make_defs("a9")
dagger("run", "-c", "pipeline.py", "--local", cwd=A9, show=False)
state = A9 / "output" / ".dagger" / "walk"
lock = (state / "pytask.lock").read_text()
entry = lock[lock.index('id = "adults_nigeria"') :].split("[[task]]")[0]
print(re.sub(r'= "([0-9a-f]{8})[0-9a-f]{56}"', r'= "\1..."', entry))
assert '"out:walk/nigeria/population.csv"' in entry and '"adults_nigeria::code"' in entry
assert str(WORK) not in lock
names = sorted(str(p.relative_to(state)) for p in state.rglob("*") if p.is_file())
print("state folder:", names)
assert "pytask.sqlite3" not in names and ".pytask/file_hashes.json" in names

# %%
moved = WORK / "a9-moved"
shutil.rmtree(moved, ignore_errors=True)
shutil.move(A9, moved)
print(f"the folder moved from {A9.name}/ to {moved.name}/\n")
assert would_run(preview(moved)) == []

# %% [markdown]
# ## A10 — Two limits that a definition's author should know
#
# MIC-7760, MIC-7858. The guide states both.
#
# A command step that names no script runs on every build, because `dagger` cannot tell
# what the command's code is. The edit adds such a step below `summary`. Two builds in a
# row run it. The preview gives `code of 'count_lines' changed` as the reason, with no
# detail, although nothing changed; the review document records that wording as a finding.
#
# A script is named by a path relative to the repository root. A pipeline that names no
# root cannot have a script step, and the definition is refused when it is loaded.

# %%
A10 = make_defs("a10")
definition = A10 / "pipeline.py"
edit(
    definition,
    [
        (
            "    return p\n",
            "    p.add_command_step(\n"
            '        "wc -l < {summary} > {lines}",\n'
            '        inputs={"summary": "summary.csv"},\n'
            '        outputs={"lines": "lines.txt"},\n'
            '        name="count_lines",\n'
            "    )\n"
            "    return p\n",
        )
    ],
)
print()
dagger("run", "-c", "pipeline.py", "--local", cwd=A10, show=False)
plan = preview(A10)
assert would_run(plan) == ["count_lines"], plan
for number in (1, 2):
    again = build(A10)
    show_runs(f"run {number}", again)
    assert sorted(ran(again)) == ["count_lines"]

# %%
edit(definition, [("        repository_root=HERE,\n", "")])
print()
no_root = dagger("preview", "-c", "pipeline.py", cwd=A10)
assert no_root.returncode == 2
assert "repository" in no_root.stderr

# %% [markdown]
# ## What ran

# %%
print(f"All sections finished in {time.perf_counter() - STARTED:.0f} s. Workspace: {WORK}")
