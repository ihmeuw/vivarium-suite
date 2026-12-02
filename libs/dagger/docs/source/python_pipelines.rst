.. _python_pipelines:

===========================
Running a Python pipeline
===========================

The ``dagger`` command runs a Python pipeline definition from the command line, as it
runs a workflow YAML file (see :doc:`dagger`). It can preview which steps a run would
execute and why, run every stale step or only the steps that a named step needs, and
force a step to run even when it is current. It is installed with ``vivarium-dagger``.

``-c/--config`` tells the two apart: a value ending in ``.yaml`` or ``.yml`` is a
workflow YAML file, and anything else is a pipeline definition. ``dagger preview`` and
``dagger force`` take only pipeline definitions, and ``dagger restart`` takes only the
output directory of a YAML workflow. The options of ``dagger run`` that override a YAML
file's settings are refused for a pipeline definition, except ``-P/--project``,
``-q/--queue`` and ``-m/--max-attempts``, which a pipeline definition uses when it runs
through Jobmon. ``--until`` and ``--local`` are refused for a YAML file. Each refusal
exits with status 2.

By default, ``dagger run`` and ``dagger force`` run a pipeline definition's stale steps
through Jobmon, as one Jobmon workflow, with each step on a compute node (see
`Running through Jobmon`_). With ``--local``, they run the steps in this process
instead. ``dagger preview`` never runs anything and never uses Jobmon.

.. contents::
   :local:
   :depth: 1

Pipeline definitions
--------------------

A pipeline definition is a Python file or module with a function that takes no
arguments and returns a :class:`~vivarium.dagger.frontend.builder.Pipeline`. The
function is named ``pipeline`` unless you name another one. Every command takes the
definition with ``-c``, in one of these forms::

    path/to/file.py
    path/to/file.py:function
    package.module
    package.module:function

``dagger`` imports the definition and calls the function. Loading a definition builds
nothing and writes no state, so the function should only add steps: it should not
read large data or start work itself. A file is imported as a top-level module named
by its stem, with its directory added to the front of ``sys.path``. A definition inside
a package should be named by its dotted module name, because a file loaded by path
cannot use relative imports. Keep a file's name distinct from the modules it imports;
``dagger`` refuses a file whose stem is the name of a module that is already imported,
such as ``pytask.py``.

A file path works from any directory. A dotted module name must be importable where
``dagger`` runs: its package installed (for example with ``pip install -e .``) or its
directory on ``PYTHONPATH``. ``dagger`` does not add the current directory to
``sys.path``.

A definition makes a :class:`~vivarium.dagger.frontend.builder.Pipeline` with an output
root and a run name, adds each step to it with a method such as
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_python_step`, and returns the
pipeline. Add a step after the steps that produce the files it reads. A step
reads a file that no step produces through the pipeline's root inputs (see
:doc:`root_inputs`). A step's outputs go under ``<output root>/<run name>``. The
pipeline's root, the directory that holds its pytask state, is
``<output root>/.dagger/<run name>``, so two runs with different run names under one
output root keep separate state. The state is pytask's configuration file, its lockfile
``pytask.lock``, its cache of file hashes, and the run lock; a build through Jobmon adds
``.pytask/jobmon``; ``dagger`` writes no ``pytask.sqlite3``. Pass ``state=`` to the
``Pipeline`` to put the root somewhere else; it must be an absolute path, so that the
state does not depend on the directory ``dagger`` is run from. Building the output root
from the definition file's own location, as the example below does, keeps the outputs
and the state next to the definition.

Write a definition with the step methods. The lower layer under them,
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task`, adds a task that was compiled
with a step function directly or built by hand, and ``dagger preview`` names each output
of such a task, and each input whose file key the pipeline does not know, by path.

This example has three steps in a chain. The ``population`` step writes a table,
``adults`` reads it, and ``summary`` reads the output of ``adults``. Everything a
definition needs is imported from ``vivarium.dagger.frontend``:

.. literalinclude:: ../../tests/frontend/pipeline_example/pipeline.py
   :language: python
   :caption: pipeline.py

The commands below are run from the directory that holds ``pipeline.py``, in the order
shown. The library's tests run each of them on a copy of this file, so the page and the
code cannot drift apart. The tests run the command that goes through Jobmon with a
stand-in for Jobmon that runs each step in its own process, as a compute node would.

Previewing a run
----------------

.. code-block:: console

   $ dagger preview -c pipeline.py

``dagger preview`` runs nothing and writes no output. It prints one line per step, in
the order pytask would run them. A step that would run is printed as ``run <step>``,
followed by pytask's reasons, separated by semicolons; a reason for a step's code can end
with a detail in parentheses (see `What a Python step's code is`_). A step that would not
run is printed as ``skip <step>``, followed by why: ``unchanged``, or ``not selected``
when ``--until`` leaves it out. A last line, such as ``2 of 3 steps would run.``, counts
the steps that would run. Apart from the detail described below, each reason names a file
by its key, a step's code as ``code of '<step>'``, a step's parameters as ``parameters of
'<step>'``, and a step as ``step '<step>'``, never by a file path. For this example,
before its first run, the output starts like this::

    run  population: parameters of 'population' has no recorded state; code of 'population' has no recorded state; step 'population' has no recorded state; file 'population.parquet' is missing
    run  adults: step 'population' would run first

Every step also runs again when its definition changes: when an argument is given another
file (including when a root input's key is pointed at another file), an input is added or
removed, or a product is renamed. ``dagger preview`` then shows ``parameters of '<step>'
changed`` as the step's reason.

``dagger preview`` also takes ``--until``, and plans only the steps that ``dagger run``
would run with the same option.

A file that a step reads or writes and that does not exist is shown as ``file '<key>' is
missing``, and one that exists but cannot be read, such as a directory or a file without
read permission, as ``file '<key>' cannot be read``. The preview still completes. A build
fails a step that reads such a file before the step runs, and fails a step that leaves
such an output after it runs.

pytask's own output is not shown while ``dagger preview`` plans. If pytask stops the plan
for a reason other than the errors listed under `Errors in a definition or a command`_,
``dagger`` writes pytask's output to standard error, followed by a line naming pytask's
exit code, and exits with status 1.

Running steps
-------------

The examples in this section use ``--local``, so they run the steps in this process. The
same commands without ``--local`` run the steps through Jobmon, as
`Running through Jobmon`_ describes.

.. code-block:: console

   $ dagger run -c pipeline.py --local --until adults

``--until STEP`` runs ``STEP`` and every step it depends on, and nothing else. In this
example it runs ``population`` and ``adults``, and ``summary.csv`` is not written. Give
``--until`` more than once to run the steps that any of the named steps need.

.. code-block:: console

   $ dagger run -c pipeline.py --local

Without ``--until``, ``dagger run`` runs every stale step. A step whose inputs and code
are unchanged since it last succeeded is skipped. A Python step's code is the set of
first-party files that its function imports (see `What a Python step's code is`_). This
example declares no repository root, so its steps' code cannot be placed and this run
executes all three steps again.

``dagger run`` prints pytask's progress table while the steps run.

Forcing a step
--------------

.. code-block:: console

   $ dagger force -c pipeline.py --local population

``dagger force`` runs each named step even when it is current, together with every other
stale step. A step that has never run is run as usual. A step downstream of a forced
step runs again only if the forced step's output changed. This example declares no
repository root, so every Python step in it is stale on every build, and ``adults`` and
``summary`` run as well.

What a Python step's code is
----------------------------

A Python step's code identity is the set of first-party files that its function's module
imports, directly or through other files, each with a hash of its code, together with
any data file whose path one of those modules passes to a function while it is imported,
such as ``open`` or ``pandas.read_csv``, when the path is built from the module's own
location. ``dagger`` computes such a path only from ``__file__`` and string literals with
``/``, ``.parent``, ``.parents[n]``, ``.joinpath()``, ``.resolve()``, ``.absolute()``,
``Path()``, ``PurePath()``, ``os.path.join()``, ``os.path.dirname()``, ``str()`` and
``os.fspath()``, through module-level names assigned once. A data file read only inside a
function, even one that runs at import, is not part of it. A call that writes a file, such
as ``open(path, "w")``, is not a read. The files are read, not imported. A comment or a
formatting edit does not change the hash, and a code edit to any listed file makes the
step stale. The identity also names the function, so pointing a step at another function
makes it stale.

First-party code is code under the pipeline's repository root and the source of any
editable install in the environment ``dagger`` runs in. Name the top directory of the
repository that holds the pipeline's code when you make the pipeline, for a definition in
the repository's top directory:

.. code-block:: python

   pipeline = Pipeline(output_root, "baseline", repository_root=Path(__file__).parent)

Without a repository root, only editable installs are first-party. A step's code cannot be
placed, and the step runs on every build, when its function is not in first-party code,
when its code imports a file that is neither first-party nor installed, when its code
builds a data path from its own location that leads outside the first-party code, when a
first-party package that it imports with ``*`` has an ``__all__`` that is not a literal
list or tuple of strings, when two different files would get the same name, or when a
first-party file cannot be read. So does a step whose function is not a plain function at
a module's top level, such as a lambda, a closure or a callable object, or a function that
is wrapped after it was defined, such as ``step = cached(lib.make)``. A decorator applied
where the function is defined, ``@cached`` with ``functools.wraps``, keeps the identity.

Installed packages are not part of the code identity, so upgrading a package such as
``pandas`` does not make a step stale; force the steps that depend on it.

.. _constructs:

Some code cannot be followed by reading it. A step runs on every build when a file of its
code under the repository root holds one of these constructs:

- A process start: a call into ``subprocess``, or of ``os.system``, ``os.popen``, or an
  ``os.exec*``, ``os.spawn*`` or ``os.posix_spawn*`` function.
- Code that is not written in the file: a call of ``exec`` or ``eval``, also as
  ``builtins.exec`` and ``builtins.eval``, or of ``importlib.import_module`` or
  ``__import__`` with a name that is not a literal absolute name. A literal absolute name,
  as in ``importlib.import_module("pkg.mod")``, is followed as an import.
- A change to ``sys.path``: a method call that changes it, an assignment to it or into
  it, or a deletion such as ``del sys.path[0]``.
- A file read while the file is imported, through ``open()``, ``io.open()``,
  ``codecs.open()`` or ``Path.open()``, or an ``.open()``, ``.read_text()`` or
  ``.read_bytes()`` method, whose path ``dagger`` does not compute from the file's own
  ``__file__``, such as ``open("table.csv")``, an f-string, an unknown name or an
  ``importlib.resources`` path. The path is an open function's first positional argument
  or ``file=``, or a method's receiver. An ``.open()`` method is also followed when its
  first positional argument, as in ``gzip.open(HERE / "f.gz")``, or an argument of a
  receiver that is a call, as in ``zipfile.ZipFile(HERE / "d.zip").open("data.csv")``, is
  computed from ``__file__``. A call whose mode only writes, such as ``open(path, "w")``,
  is not a read.
- A file that the Python that runs ``dagger`` cannot parse.
- An import of a simulation builder: ``Simulation``, ``InteractiveContext``,
  ``SimulationContext`` or ``run_simulation`` from a module whose top-level name starts
  with ``vivarium``, or an import of ``vivarium.interactive``.

A name imported from one of these modules, such as ``run`` after ``from subprocess import
run``, and an alias of the module, such as ``sp`` after ``import subprocess as sp``, count
the same as the full name. A construct counts wherever it is in the file, also inside a
function that the step does not call, except a file read, which counts only in code that
runs when the file is imported. Code under ``if TYPE_CHECKING:`` does not count, and
neither does code in the ``if __name__ == "__main__":`` block of a file other than the one
that holds the step's function. Only files under the repository root count: the same
construct in an editable install outside the repository root does not make the step run,
and a file there that cannot be parsed is listed by the hash of its bytes, with no imports
followed from it.

``dagger`` reads the whole of the step's code first. ``dagger preview`` then shows the
first construct, by file name and then by line, in parentheses at the end of the step's
code reason, with the file, the line and what the line does:

.. code-block:: text

   run  adults: code of 'adults' changed (steps/adults.py:12: starts a process)

``dagger`` does not see a process that installed code starts, or a file that a function
reads while the step runs.

``dagger`` reads a step's code from the files, not from the running process. In a Python
process that builds a pipeline more than once, such as a notebook kernel that calls
:func:`~vivarium.dagger.frontend.execution.run` twice, restart the process after you edit
code that a step imports. Without a restart, the next build runs the step with the module
that the process had already imported and records the step as current for the edited file,
and later builds skip the step although its output came from the old code. ``dagger run``
starts a new process for each build, and a step that runs through Jobmon imports its code
on the compute node, so neither is affected.

A file that a module writes while it is imported counts as a file that it reads, unless it
is written with ``open()`` and a mode that writes, ``write_text()`` or ``write_bytes()``. A
module that calls ``DataFrame.to_csv()`` or ``gzip.open(path, "wb")`` at import, with a path
built from its own location, has that file in its code identity, so a change to the
file's bytes makes the step run again.

Running through Jobmon
----------------------

Without ``--local``, ``dagger run`` and ``dagger force`` plan the run in this process and
then run every stale step as a task of one Jobmon workflow on the Slurm cluster. Each task
runs one step on a compute node and waits for the steps it depends on. While the workflow
runs, ``dagger`` records each step's result in the pipeline's state a few seconds after the
step finishes, exactly as a local run does, and it records any remaining step when the
workflow ends. A later run, with or without ``--local``, skips a step that is current.

.. code-block:: console

   $ dagger run -c pipeline.py -P proj_example

A run through Jobmon needs the ``cluster`` extra (``pip install
"vivarium-dagger[cluster]"``), and ``dagger`` must run on a compute node with
``/opt/slurm/bin`` on ``PATH``, because Jobmon calls Slurm's commands from the host that
runs the workflow. ``dagger`` waits there until the whole workflow ends, so start it in an
allocation that lasts longer than the workflow, for example:

.. code-block:: text

   srun -A proj_example -p all.q -c 1 --mem 4G -t 24:00:00 --pty bash
   dagger run -c pipeline.py -P proj_example

In a batch script, start ``dagger`` with ``exec``, as in
``exec dagger run -c pipeline.py -P proj_example``, so that it gets the SIGTERM that Slurm
sends when the allocation's time runs out and can stop cleanly, as described below.

If Jobmon is not installed, or the installed Jobmon or this host cannot run the workflow,
``dagger`` says what is missing, adds that ``--local`` runs the steps in this process, and
exits with status 2 before anything is written.

A step function defined in the definition file runs on the compute node without any
change to ``PYTHONPATH``: each step tells the node the directory that its function's
module was imported from. That directory, and any modules the definition imports from
it, must be readable from every compute node. The pipeline's root, its outputs, and its
inputs must be on storage that every compute node can read and write, such as a team
share. A node's own
disk, such as ``/tmp``, does not work.

Compute resources
~~~~~~~~~~~~~~~~~

Each step's compute resources come from four layers. Each layer overrides the one
before it, key by key:

1. ``dagger``'s defaults, :data:`~vivarium.dagger.constants.DEFAULT_RESOURCES`: the
   ``all.q`` queue, 1 GB of memory, a runtime of 3600 seconds, and 1 core. There is no
   default project.
2. The definition's defaults, given as ``resources`` to its ``Pipeline``. A model can
   keep them in its own constants module, for example
   ``Pipeline(HERE / "output", run_name="example", resources=PIPELINE_RESOURCES)``
   with ``PIPELINE_RESOURCES = {"project": "proj_example", "memory": 4}``.
3. The command's options: ``-P/--project`` and ``-q/--queue``.
4. The step's own ``resources=``, such as
   ``p.add_python_step(..., resources={"memory": 16, "runtime": 7200})``.

Memory is in gigabytes and runtime in seconds. ``-m/--max-attempts`` sets how many times
Jobmon tries each step; the default is 2. Jobmon raises a step's memory and runtime by
half when it retries a step that ran out of them.

Every step needs a project. If some step would have none, ``dagger`` names each such step
and the three ways to set a project (``-P``, ``Pipeline(resources=...)``, and the step's
``resources=``), and exits with status 2 before anything is written.

When a run through Jobmon stops
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A step that fails on its compute node is reported as any failed step is (see
`When a step fails`_): pytask's report for the step shows the traceback from the node,
which starts in the step's own code, and what the step printed there, and ``dagger``'s
line for the step gives the error's type and message. The steps that depend on it do not
run, and ``dagger`` exits with status 1.

Only one run through Jobmon works on a pipeline's root at a time. A second one, from you
or from another user, stops before it plans anything, prints the lock file and who holds
it, and exits with status 1. A run with ``--local`` and a preview take no lock.

If the ``dagger`` process gets SIGTERM while the workflow runs, as Slurm sends at the end
of the allocation's time, it stops waiting for the workflow, records the steps that
finished, prints ``Interrupted.`` with the Jobmon workflow id, and says that running the
same command again continues the run. It exits with status 130. The workflow is not
cancelled, so its jobs that already started can still be running; the next run warns about
them. If you press Ctrl-C while the workflow runs, Jobmon asks whether to stop; if you
confirm, the run stops in the same way.

If the ``dagger`` process is killed outright, the steps that it had already recorded stay
recorded. A step that finished in the last few seconds before the kill was not recorded
and runs again. The next run skips a recorded step only when it is current. A Python
step whose code cannot be placed or followed (see `What a Python step's code is`_), and
every notebook and simulation step, and every command step without a script, is stale on
every build, so it runs again as well.

Simulation steps
----------------

:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_simulation_step` adds a step that runs
a vivarium simulation with ``psimulate run`` in the environment named by ``env``, which
needs ``vivarium-psimulate`` installed with its ``cluster`` extra. psimulate runs only
on a cluster compute node: it refuses to start on a submit host or outside the cluster.
A ``dagger run --local`` of a pipeline with a simulation step must therefore be started
inside an allocation, for example:

.. code-block:: text

   srun -A proj_simscience -p i.q -c 2 --mem 8G -t 01:00:00 --pty bash
   dagger run -c pipeline.py --local

psimulate submits its own Jobmon workflow and waits for it to finish. The allocation
that the step runs in must last for the whole simulation, and so must the step's
``resources`` runtime when the definition runs through Jobmon. psimulate stops waiting
when the allocation's time runs out, and the step then fails because some simulations
did not finish.

``outputs`` names the run directory. A step that reads the simulation's results names
the same key as an input and receives the run directory's path: a ``pathlib.Path`` in a
Python step's function, and a ``str`` in a notebook step. The run directory holds
psimulate's run, with one file per simulation for each metric in
``results/<metric>/*.parquet``, the simulations' metadata in ``metadata/``, and
psimulate's logs in ``logs/``. The step counts as done only when every simulation
finished and wrote every metric, so a consumer never reads a partial run. The
``Pipeline``'s output root must be on storage that every node sees, because
psimulate's workers write the results.

When a simulation does not finish, the step fails with how many of the simulations
finished, and the steps that read its results do not run. The last complete run stays
in the run directory, where the consumers expect it. The partial run stays beside it, in
``<run directory>.psimulate``, until the step runs again. A re-run starts the whole
simulation again; the step does not resume a partial run.

The step replaces its run directory on every successful run, so no other step may write
under it.

``options`` holds psimulate's options for ``run``, keyed by long option name with
``_`` for ``-``. ``project`` is required. ``backup_freq``, ``hardware``,
``max_attempts``, ``max_runtime``, ``max_workers``, ``peak_memory``, ``project``,
``queue``, ``slack_channel`` and ``slack_tag`` take a string or a number. ``no_slack``
takes ``True`` or ``False``. psimulate sends a Slack message when the run ends unless
you pass ``no_slack=True``. ``no_slack=True`` cannot be combined with ``slack_channel``
or ``slack_tag``, and ``slack_tag`` needs ``slack_channel``. The step sets the model
specification, the branches file, the artifact and the result directory itself, from
``spec``, ``branches``, ``artifact`` and ``outputs``. Any other key is refused when the
step is defined.

This example runs a toy model with two draws and two seeds, so four simulations, and
sums the deaths by draw:

.. literalinclude:: ../../tests/frontend/simulation_example/pipeline.py
   :language: python
   :caption: pipeline.py

In a model's pipeline, ``env`` names the model's environment. The example uses
``sys.prefix``, the environment that ``dagger`` runs in, so that it needs no other
environment; that environment must then have ``vivarium-psimulate`` with its
``cluster`` extra.

When a step fails
-----------------

pytask prints a failure report for each failed step. Its traceback starts in the
step's own code, and the report includes what the step printed. ``dagger`` then prints one
line per failed step, with its error's type and message, and lists the steps that did
not run because a step they depend on failed. The traceback is shown only once. Steps
that do not depend on a failed step still run.

For a notebook step whose notebook raised an error, the line names the notebook, the
error, the cell it was raised in, numbered as papermill and Jupyter number it, and the
path of the executed notebook, which keeps the outputs of every cell that ran and the
error's traceback. For example:

.. code-block:: text

   Step 'summarize' failed: notebook summarize.ipynb raised KeyError: 'no_such_column' in cell In [3]. The executed notebook, with the error, is at /home/user/model/output/run1/executed/summarize.ipynb.

When the error's message has more than one line, the line gives only the first one that
is not blank. The executed notebook has the whole message.

If the notebook stopped before it recorded an error, for example because its environment
does not have papermill, the line says so and gives the exit status of the step's
command, or the signal that stopped it (for example SIGKILL). For any other step that
runs a shell command, the line gives the command's exit status, or the signal that
stopped it. In both cases the command itself and its output are in pytask's report for
the step, not in ``dagger``'s line.

For a simulation step in which some simulations did not finish, the line gives how many
finished, where the partial run is, and whether the previous complete run was kept. For
example:

.. code-block:: text

   Step 'sims/toy' failed: psimulate finished 3 of 4 simulations; the partial run is at /home/user/model/output/example/sims/toy.psimulate/toy_model/2026_11_10_09_30_00. The previous complete run at /home/user/model/output/example/sims/toy was kept.

If the step's command failed before the check wrote a message, for example because
psimulate itself failed, the line says only that the command failed, with its exit
status, where psimulate's logs are, and whether the previous complete run was kept. If
the check itself failed with an unexpected error, the line names the check and the
error.

If pytask stops the build for another reason, for example because its configuration
file or lockfile under the root cannot be read or a pytask plugin failed, pytask's
output shows the cause and ``dagger`` names pytask's exit code. (``dagger force`` reads the
lockfile itself before pytask starts, so there a lockfile that pytask cannot parse exits
with status 2.) If reading or writing pytask's state under the root fails, for example
because the disk is full or ``dagger force`` cannot open the lockfile, ``dagger`` names the
root and the error. Each of these exits with status 1, even when it happens before any
step has run. If a step ends the Python
process, for example by calling ``sys.exit``, the build stops there and ``dagger`` names
the step that exited and its exit code.

If you interrupt a run (Ctrl-C), ``dagger`` says that it was interrupted. The steps that
finished before the interrupt are recorded, so running the same command again
continues the run. `When a run through Jobmon stops`_ describes an interrupted run
through Jobmon.

Exit status
-----------

``dagger`` exits with one of these codes, so a script can chain it, for example
``dagger run -c pipeline.py --local && next-command``:

====  ===================================================================================
Code  Meaning
====  ===================================================================================
0     The command succeeded.
1     A step failed or exited, another run through Jobmon holds the pipeline's root, or
      the build stopped for another reason, possibly before any step ran.
2     The definition or the command is wrong, or Jobmon cannot run here, and nothing
      ran.
130   The command was interrupted, also by SIGTERM while Jobmon ran the workflow.
====  ===================================================================================

Errors in a definition or a command
-----------------------------------

Each of these exits with status 2 before any step runs:

- The definition cannot be found, has no function of the given name, or the function
  does not return a ``Pipeline``. ``dagger`` prints a one-line message.
- The definition's code raises an error, or calls ``sys.exit``, while it is imported
  or while its function runs. ``dagger`` prints the traceback as described below. For a
  step that reads a file that no step produces and that is not a root input, the
  error names the step and the file key, with the closest key that does exist. If
  no key is close, it lists the keys registered so far instead, which are the root
  inputs and the outputs of the steps defined before the one that reads the key.
  A notebook step that passes a name its notebook's ``parameters`` cell does not
  assign, or passes names to a notebook with no such cell, is rejected with an error
  that names the step, the notebook and each name.
- A step is added to a ``Pipeline`` with the name of a step already added, or with a
  output that a step already added produces. The ``Pipeline`` refuses the step when it
  is added, so the traceback ends on the line of the definition that adds it, and the
  message names the step and, for an output, the file key and the step that already
  produces it. When both apply, the message is the one for the output.
- A step name given to ``--until`` or ``dagger force`` is not a step of the pipeline.
  ``dagger`` lists the valid step names.
- A location's primary data fails the location inputs check (see
  :ref:`location-inputs-helper`).
  ``dagger`` prints only the check's message, which lists each problem by location.
- The pipeline cannot be built as defined, for example because a step declares an
  environment that does not exist or pytask cannot order the steps. ``dagger`` prints
  the reason.
- The pipeline's root cannot be created or written, for example because it is an
  existing file or a directory above it is not writable. ``dagger`` checks this before
  pytask starts, without creating anything, and names the root and the reason.
- For a run through Jobmon: Jobmon is not installed or cannot run on this host, or a
  step would have no project (see `Running through Jobmon`_). ``-P``, ``-q`` or ``-m``
  given with ``--local`` is refused too.
- ``dagger``'s pytask plugin is not registered in the environment. Every command then
  refuses to build or preview. Reinstalling ``vivarium-dagger`` fixes it.

For an error raised by the definition's own code, ``dagger`` prints the traceback with
the frames of ``vivarium.dagger``, pytask, pluggy, click, and Python's import
machinery removed, followed by a line such as ``[3 framework frames hidden]``. The
traceback then starts in the definition file. If no frame would be left, ``dagger`` prints
the whole traceback, except for a syntax error in the definition file itself: then it
prints only the file, the line number, the line with a caret under the error, and the
``SyntaxError``, as Python does.

The full reference for the command and its options is in :mod:`vivarium.dagger.cli`.

Steps with several outputs
--------------------------

A Python step can write more than one file. Pass ``outputs`` a mapping of output names
to file keys, and have the function return a dict with exactly those names, each mapped
to a DataFrame. Each DataFrame is saved at its key in the format that the key's suffix
names, ``.parquet`` or ``.csv``, so one step can write files in both formats. In this
example, ``split`` writes the children's rows to a CSV file and the adults' rows to a
Parquet file, and ``summary`` reads only the Parquet file:

.. literalinclude:: ../../tests/frontend/several_outputs_example/pipeline.py
   :language: python
   :caption: pipeline.py

Every key in the mapping is an output of the step. A later step reads one of them by
naming its key in ``inputs``, as ``summary`` does with ``adults.parquet``. Each output
is a separate file, so a ``dagger preview`` reason about one output names it by its
key, such as ``file 'children.csv' is missing``. In this example the line for ``split``
shows only ``step 'population' would run first``, because ``population`` is a Python
step whose code this example does not place in a repository root, so it re-runs on every
build.

A step with one output is named after its key by default. A step with more than one
output has no default name, so pass ``name=``. An output name must be a valid Python
identifier, must not be a Python keyword or one of the reserved names ``__code_id__``,
``__command__``, ``__executed__``, ``__notebook__``, ``__output__``,
``__parameters__`` and ``__script__``, and must not be the name of one of the step's inputs. These rules,
and the rules for each key, are checked when the step is added, before any of its keys
is registered.

If the function returns something other than a dict, a dict with a missing or extra
name, or a value that is not a DataFrame, the step fails and nothing is saved. The
message names the function and the output names:

.. code-block:: text

   Step 'split' failed: ValueError: Python step target split_by_age returned a dict whose keys do not match its output names: the output 'children' is missing. The output names are 'adults' and 'children'.

Steps that run a command
------------------------

:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_command_step` adds a step that runs a
shell command. Use it when the step needs another environment than the pipeline's, or
when the work is already a command-line tool or a script. A Python step always runs in
the pipeline's own process, so it cannot use another environment. For any other step,
use :meth:`~vivarium.dagger.frontend.builder.Pipeline.add_python_step`.

This example puts a command step between two Python steps. The ``population`` step
writes a table, ``adults`` runs a script on it, and ``summary`` reads the script's
output:

.. literalinclude:: ../../tests/frontend/command_example/pipeline.py
   :language: python
   :caption: pipeline.py

The script, ``select_adults.py``, is in the same directory:

.. literalinclude:: ../../tests/frontend/command_example/select_adults.py
   :language: python
   :caption: select_adults.py

It runs like any other definition:

.. code-block:: text

   dagger preview -c pipeline.py
   dagger run -c pipeline.py --local

``inputs`` and ``outputs`` map names to file keys. Each ``{name}`` in the command is
replaced by the absolute path of the input or output of that name, quoted for the
shell, so do not put quotes around a placeholder. The placeholders follow Python's
:meth:`str.format`, so a literal brace in the command must be doubled: write the shell
variable ``${VAR}`` as ``${{VAR}}``, and the ``awk`` program ``'{print $1}'`` as
``'{{print $1}}'``. A placeholder that is not an input or output name, a parameter name
or ``{__script__}`` (see below) is refused when the definition is loaded, with the valid
names and, when one is close, the closest one. The command does not have to use every
input and output name. An input that it does not name still runs the step after the
input's producer and makes the step stale when the input changes.

The command runs under ``/bin/sh``, not bash, both with ``--local`` and on a compute
node. On Ubuntu that is dash. Use POSIX sh syntax only: bash forms such as ``[[ ]]``,
``source``, ``set -o pipefail`` and ``{a,b}`` fail. In a pipe ``a | b``, the step's
status is the status of ``b`` alone, so a failure of ``a`` is lost. When you need bash,
write ``bash -c '...'`` or put the work in a script.

``env`` names the environment whose ``bin`` directories go first on ``PATH`` while the
command runs, for every part of a command such as ``a && b``. It is a conda env or venv
name, or the path to its prefix, and it is checked when the pipeline is built or
previewed. In a model, ``env`` names the other environment the step needs. The example
uses ``sys.prefix``, the pipeline's own environment, so that it runs anywhere. Without
``env``, the command runs with the ``PATH`` of the process that runs it, and the two
kinds of run differ. A local run uses the ``dagger`` process's ``PATH`` as it is. A run
through Jobmon uses the compute node's ``PATH`` with the ``bin`` directory of the
environment ``dagger`` runs in put first, so that the command finds that environment's
``python`` before the node's. Name the environment whenever the command needs a tool
from a particular one, so that both kinds of run find the same tool.

When the command runs a Python script, name the script with ``script=``, as a path
relative to the pipeline's ``repository_root``. The command must then contain
``{__script__}``, which ``dagger`` replaces with the script's absolute path; a step with
``script=`` whose command does not contain it is refused.
The script is not an input, so do not declare it as a root input. ``__script__`` cannot
be the name of an input, an output or a parameter.

``parameters=`` gives a step that has a script its other values. Each one is a string,
an integer, a float, a boolean or ``None``, and replaces the ``{name}`` of its name in
the command, quoted for the shell. A value is written with ``str()``, so ``None``,
``True`` and ``False`` appear as those words, and an empty string as an empty argument:

.. code-block:: python

   pipeline.add_command_step(
       "python {__script__} {draws} {fit} --location {location} --knots {knots}",
       script="scripts/fit_model.py",
       inputs={"draws": "draws"},
       outputs={"fit": "fit"},
       parameters={"location": "Kenya", "knots": 5},
   )

The command must name every parameter, and a parameter cannot have the name of an input
or an output.

A step that names its script can be skipped. ``dagger`` follows the script's imports as
it follows those of a Python step's function, with the script's own directory first on
the search path. The step runs again when one of these changes:

- the code of the script, or of a first-party file that it imports;
- the command as you wrote it, with its placeholders;
- the value of a parameter;
- ``env``, as you wrote it;
- an input file, or which file an input or an output is.

A changed comment in the script does not make the step run again, and neither does
another checkout path or output root. When the step has an ``env``, ``dagger`` asks that
environment's ``python`` for its search path and follows the imports there. If that
``python`` cannot be started, or the script holds one of
:ref:`the constructs <constructs>` that ``dagger`` cannot follow, such as a process
start, the step runs on every build and the preview gives the cause. A changed package
in the step's environment does not make the step run again.

``dagger`` follows only the named script and the first-party modules that it imports.
Code that the command runs in any other way, such as a second script named in the
command, ``python -m`` or a shell pipeline, is not followed, and an edit to it does not
make the step run. Give such a step no ``script=``, so that it runs on every build, or
make it a Python step.

A command step with no script runs on every build, because ``dagger`` cannot tell
whether the code that it runs changed.

Before the command runs, ``dagger`` creates the directory of each output. Outputs from
an earlier run are not removed first, so the command must write every output on every
run; an output left by an earlier run counts as written.

When the command exits with a status other than 0, the step fails, and ``dagger``'s
line for it gives the status, or the signal that stopped the command:

.. code-block:: text

   Step 'adults' failed: the command exited with status 1; its output is in pytask's report for the step.

The command and its output are in pytask's report for the step.
