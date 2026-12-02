.. _python_pipelines:

===========================
Running a Python pipeline
===========================

The ``dagger`` command runs a Python pipeline definition from the command line, as it
runs a workflow YAML file (see :doc:`dagger`). It can preview which steps a run would
execute and why, run every step or only the steps that a named step needs, force named
steps to run, print what each step reads, writes and runs, and draw the steps and the
files between them as a graph. It is installed with ``vivarium-dagger``. This version
is an alpha that runs every step on every run; `What the alpha does`_ says what that
means.

``-c/--config`` tells the two apart: a value ending in ``.yaml`` or ``.yml`` is a
workflow YAML file, and anything else is a pipeline definition. ``dagger preview``,
``dagger force``, ``dagger show`` and ``dagger graph`` take only pipeline definitions,
and ``dagger restart`` takes only the output directory of a YAML workflow. The options
of ``dagger run`` that override a YAML file's settings are refused for a pipeline
definition, except ``-P/--project``, ``-q/--queue`` and ``-m/--max-attempts``, which a
pipeline definition uses when it runs through Jobmon. ``--until`` and ``--local`` are
refused for a YAML file. Each refusal exits with status 2.

By default, ``dagger run`` and ``dagger force`` run a pipeline definition's steps
through Jobmon, as one Jobmon workflow, with each step on a compute node (see
`Running through Jobmon`_). With ``--local``, they run the steps in this process
instead. ``dagger preview`` never runs anything and never uses Jobmon.
:doc:`troubleshooting` covers problems that people meet in a run, most of them in a
run through Jobmon.

.. contents::
   :local:
   :depth: 1

.. _what_the_alpha_does:

What the alpha does
-------------------

This version of ``dagger`` is an alpha. Every step that a step method adds (python,
notebook, command and simulation steps) runs on every ``dagger run`` and ``dagger
force``, both with ``--local`` and through Jobmon. A step cannot yet declare a
fingerprint of its code, so ``dagger`` gives each such step a new code identity on every
build, and pytask counts every step as out of date. A task added with
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task` keeps the code identity it
was built with, so it can be skipped. In detail:

- ``--until`` is the only way to leave steps out of a run.
- ``dagger preview`` shows the steps in the order the definition adds them, with
  pytask's reasons, and every step as ``run``, except the steps that ``--until`` leaves
  out, which it shows as ``skip <step>: not selected``. ``dagger show`` and
  ``dagger graph`` show which file each step reads from which step.
- ``dagger force`` runs the named steps, which would run anyway, so it runs the same
  steps as ``dagger run``.
- After a step fails or a run is interrupted, the next run runs every step again,
  including the steps that had finished. ``dagger restart``, which continues a YAML
  workflow from where it stopped, does not take a pipeline definition.
- There is no pin of a run's inputs, no record of where an output came from, no check of
  the GBD release a step used, and no early cutoff, which would let the steps after a
  step whose output came out unchanged skip.

The sections below say where a rule about skipping a step applies only once a step can
declare a fingerprint of its code.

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
:doc:`root_inputs`). A step's outputs go under ``<output root>/<run name>``: an output
key is a path relative to that directory, and a step whose output would land outside it
(with ``..``, an absolute path outside it, or a symbolic link to another place), inside
another step's output, or on a root input or a folder that holds one is refused when it
is added. A file outside the run is a root input. The
pipeline's root, the directory that holds its pytask state, is
``<output root>/.dagger/<run name>``, so two runs under one output root whose run names
name different directories, neither inside the other, keep separate state. Pass
``state=`` to the ``Pipeline`` to put the root somewhere else; it must be an absolute
path, so that the state does not depend on the directory ``dagger`` is run from. Building
the output root from the definition file's own location, as the example below does, keeps
the outputs and the state next to the definition.

The run's output directory, ``<output root>/<run name>``, can be a symbolic link to a
directory inside the output root. A ``Pipeline`` whose run directory a symbolic link puts
outside the output root, or in ``<output root>/.dagger``, is refused when it is made, and
so is one whose ``.dagger`` is a link to its run's output directory. ``dagger`` does not
check a link from one run's output directory to another's, a ``.dagger`` that is a link
to a directory inside a run's output directory, run names that name one directory
(``run1`` and ``./run1``), or nested run names (``a`` and ``a/b``). Avoid these, because
two runs would then share an output directory or state, one run would write inside the
other's output directory, or a run's outputs would hold the state of every run.

Write a definition with the step methods. The lower layer under them,
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task`, adds a task that was compiled
with a step function directly or built by hand, and ``dagger preview`` names each output
of such a task, and each input whose file key the pipeline does not know, by path. Such a
task is built from objects of the backend package, ``vivarium.dagger.backend``
(:class:`~vivarium.dagger.backend.task.Task` and the node functions of
:mod:`~vivarium.dagger.backend.nodes`), and its outputs are not checked to be inside the
run's output directory. A definition that uses only the step methods imports nothing
from the backend.

This example has three steps in a chain. The ``population`` step writes a table,
``adults`` reads it, and ``summary`` reads the output of ``adults``. Everything a
definition written with the step methods needs is imported from
``vivarium.dagger.frontend``:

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

``dagger preview`` runs nothing and writes nothing under the state root of a pipeline
that has run, so it is safe while ``dagger run`` works on the same pipeline. On a
pipeline that never ran, it creates the state root, its ``pytask.toml``, pytask's
``.pytask`` folder with pytask's database, and the run's empty output folder, and it
writes no output file. It prints one line per step, in the order the definition adds the steps. A
step that would run is printed as ``run <step>``, followed by pytask's reasons,
separated by semicolons. A step that would not run is printed as
``skip <step>: not selected``, because ``--until`` leaves it out. In the alpha every
other step would run; once a step can declare a fingerprint of its code, a step whose
inputs and code are unchanged will print as ``skip <step>: unchanged``. A last line,
such as ``2 of 3 steps would run.``, counts the steps that would run. Each reason names
a file by its key, a step's code as ``code of '<step>'``, and a step as
``step '<step>'``, never by a file path. For this example, before its first run, the
output starts like this::

    run  population: code of 'population' has no recorded state; step 'population' has no recorded state; file 'population.parquet' is missing
    run  adults: step 'population' would run first

``dagger preview`` also takes ``--until``, and plans only the steps that ``dagger run``
would run with the same option.

pytask's own output is not shown while ``dagger preview`` plans. If pytask stops the plan
for a reason other than the errors listed under `Errors in a definition or a command`_,
for example because a step's input file is missing, ``dagger`` writes pytask's output to
standard error, followed by a line naming pytask's exit code, and exits with status 1.

Showing what a definition compiled to
-------------------------------------

.. code-block:: console

   $ dagger show -c pipeline.py

``dagger show`` prints what each step reads, writes and runs, without running anything
or writing anything. Like ``dagger preview``, it exits with status 2 if the pipeline's
root cannot be written, if a step is added before a step it depends on, or if steps
depend on each other in a cycle, with the message a preview gives. Each step is a block
of labeled lines, in the order the definition adds the steps: the step's name and kind,
and its env if it has one; one ``input`` or ``output`` line per file; and a ``runs``
line with the step's whole shell command, or, for a python step, a ``calls`` line with
the function it calls. An input or output line gives the file's name and, for a file
that the pipeline knows (an output of a step method or a root input), its file key and
absolute path; a run directory is shown as ``run directory '<key>' at <path>``. Any
other file, such as a notebook's source or an output of a task added with
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task`, is shown by its path as the
step gives it, and a node that is not a file by its name. Each further line of a command
is on its own line below, indented to the same column; a command step's command starts
with the line that ``dagger`` adds to create the directories of its outputs.
``dagger show -c pipeline.py STEP...`` prints only the named steps.

This is the output for the command example's own ``pipeline.py``, the definition shown
in `Steps that run a command`_, not the example above. Run from that example's
directory, ``dagger show -c pipeline.py adults`` prints::

   Step 'adults' (command step, env /home/user/miniconda3/envs/model)
     input  script: 'select_adults.py' at /home/user/model/select_adults.py
     input  population: 'population.csv' at /home/user/model/output/example/population.csv
     output adults: 'adults.csv' at /home/user/model/output/example/adults.csv
     runs   mkdir -p /home/user/model/output/example || exit $?
            python /home/user/model/select_adults.py /home/user/model/output/example/population.csv /home/user/model/output/example/adults.csv


Drawing a pipeline's graph
--------------------------

.. code-block:: console

   $ dagger graph -c pipeline.py graph.mmd

``dagger graph`` draws the definition's steps and the files between them to the file it
is given, without running anything. The file is the only thing it writes, and, as for
``dagger show``, it exits with status 2, and writes nothing, if the pipeline's root
cannot be written, if a step is added before a step it depends on, or if steps depend on
each other in a cycle. The graph has a node for each step, labeled with its name and
kind, and a node for each root input that a step reads and for each output that no step
reads, labeled with its file key. There is one edge from a step to each step that reads
files it writes, labeled with the keys of those files. The edges from root inputs and to
final outputs have no label, because their nodes carry the keys. A file that a step
reads but that is neither written by a step nor a root input, such as a notebook's
source, is left out.

The file's extension picks the format. ``.mmd`` writes Mermaid text, which GitHub, VS
Code's Markdown preview and JupyterLab draw as a picture, and ``.md`` writes the same text
in a Markdown code block. ``.dot`` or ``.gv`` writes Graphviz DOT text. ``.svg``, ``.png``
and ``.pdf`` write an image and need `Graphviz <https://graphviz.org/download/>`_
installed, with its ``dot`` program on ``PATH``. Graphviz is not a Python package, so an
environment built with ``uv`` or ``pip`` does not have it. Without it, ``dagger`` refuses
these extensions and names the formats that work. If ``dot`` fails, no file is written.
From Python,
:func:`~vivarium.dagger.frontend.drawing.graph` does the same for a ``Pipeline``.

For the example above, ``graph.mmd`` holds::

   flowchart LR
     s0["population<br/>python step"]
     s1["adults<br/>python step"]
     s2["summary<br/>python step"]
     o0[/"summary.csv"/]
     s0 -->|"population.parquet"| s1
     s1 -->|"adults.parquet"| s2
     s2 --> o0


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

Without ``--until``, ``dagger run`` runs every step, so this run executes all three
steps again. In the alpha every step is out of date on every build (see
`What the alpha does`_). Once a step can declare a fingerprint of its code, a step whose
inputs and code are unchanged since it last succeeded will be skipped.

``dagger run`` prints pytask's progress table while the steps run.

Forcing a step
--------------

.. code-block:: console

   $ dagger force -c pipeline.py --local population

``dagger force`` runs each named step, together with every other step that is out of
date. In the alpha every step is out of date, so it runs the same steps as ``dagger
run``: in this example, all three. It is for later, when a step can be up to date: it
will then run a named step that a run would skip.

.. _running_through_jobmon:

Running through Jobmon
----------------------

Without ``--local``, ``dagger run`` and ``dagger force`` plan the run in this process and
then run every step as a task of one Jobmon workflow on the Slurm cluster. Each task
runs one step on a compute node and waits for the steps it depends on. When the workflow
ends, ``dagger`` records each step's result in the pipeline's state, exactly as a local
run does. In the alpha a later run still runs every step again.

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
module was imported from, and the node puts that directory first on ``sys.path``, as a
local run does. The directory that the job starts in is not on the node's ``sys.path``,
so a module there with the same name does not take the place of the step's module. That
directory, and any modules the definition imports from it, must be readable from every
compute node. The pipeline's root, its outputs, and its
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
half when it retries a step that ran out of them. Jobmon tries the step again whatever
made it fail, also a bug in the step's own code, and ``dagger``'s report does not say
that a step was tried twice. Pass ``-m 1`` to stop each step after its first failure.

Every step needs a project. If some step would have none, ``dagger`` names each such step
and the three ways to set a project (``-P``, ``Pipeline(resources=...)``, and the step's
``resources=``), and exits with status 2 before anything is written.

From Python
~~~~~~~~~~~

:func:`~vivarium.dagger.frontend.execution.run` runs a pipeline from Python, for
example from a script. With ``jobmon=True`` it runs the steps through Jobmon, as
``dagger run`` does without ``--local``:

.. code-block:: python

   from vivarium.dagger.frontend import load_pipeline, run

   pipeline = load_pipeline("pipeline.py")
   run(pipeline, jobmon=True, jobmon_resources={"project": "proj_example"})

``jobmon_resources`` takes the place of ``-P`` and ``-q``, ``jobmon_max_attempts`` the
place of ``-m``, and ``only=`` the place of ``--until``. A keyword that starts with
``jobmon`` but is not one of the bridge's keys, such as ``jobmon_max_atempts=1``, raises
``TypeError`` before anything runs. A run from Python needs the
``cluster`` extra and a compute node with ``/opt/slurm/bin`` on ``PATH``, as the command
does. :func:`~vivarium.dagger.frontend.execution.run` returns each step's outcome. It
raises :class:`~vivarium.dagger.frontend.execution.StepFailed` when a step fails,
:class:`~vivarium.dagger.frontend.execution.StepExited` when a step ends the process,
:class:`~vivarium.dagger.frontend.execution.RunRefused` when another run holds the lock,
and :class:`~vivarium.dagger.frontend.execution.RunInterrupted` when the run is
interrupted.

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

In a Slurm allocation, ``dagger`` stops waiting for the workflow five minutes before the
allocation ends, records the steps that finished, and reports the others. Running the
same command again runs every step again, including the steps that finished. A run
started from Python can change the five minutes with
:func:`~vivarium.dagger.frontend.execution.run`'s ``jobmon_settle_margin=``, in seconds.
Jobmon counts this time from when it starts to schedule the workflow's jobs, so a
workflow that takes long to submit stops correspondingly later, and the margin must
leave room for that. If the ``dagger`` process gets SIGTERM or SIGHUP while the workflow
runs, it stops waiting in the same way, prints ``Interrupted.`` with the Jobmon workflow
id, and says to run the same command again to run the pipeline again. It exits with
status 130. Until ``dagger`` has recorded the steps and written the run's state file, it
ignores every other SIGTERM and SIGHUP. So a signal that comes again does not stop the
recording, and a signal that first arrives while ``dagger`` records a workflow that
finished, or that Jobmon stopped at its time limit, has no effect: ``dagger`` prints
nothing about it and exits with the status it would have had without it. To stop
``dagger`` while it records, press Ctrl-C or send SIGINT, or send SIGKILL. After the
state file is written, a signal ends the process as usual. When there was little to
record, a second signal can thus still end ``dagger`` before it prints ``Interrupted.``,
with the signal's exit status and not 130; nothing that was recorded is lost then. A
signal that the process already ignores, as SIGHUP is under ``nohup``, stays ignored. In
a Jupyter or IPython kernel, a signal does not stop the wait, and only the margin before
the allocation ends does. If the connection of an interactive
``srun --pty`` session drops, Slurm kills ``dagger`` at once and nothing is recorded, so
run a long build in a batch job, or start ``srun`` inside ``tmux`` or ``screen`` on the
login node. The workflow is not cancelled, so its jobs that already started can still be
running; the next run warns about them. If you press Ctrl-C while the workflow runs,
Jobmon asks whether to stop; if you confirm, the run stops in the same way.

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
``resources`` runtime when the definition runs through Jobmon (see
`Running a simulation step through Jobmon`_). psimulate stops waiting at most 120
seconds before the time of the step's job runs out (with ``--local``, the time of the
allocation), with Jobmon's error ``Not all tasks completed within the given workflow
timeout length``. The step then fails before it can check the run. ``dagger``'s line for
the step is the line for a command that failed before the check wrote a message (see
`When a step fails`_), and pytask's report for the step has Jobmon's error. The step
does not cancel the simulations that had started, so they can keep running on the
cluster.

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
under it: an output inside it, declared by another step in either order, is refused when
the second of the two steps is added. The scratch folder
``<run directory>.psimulate`` is replaced on every run too; dagger does not check it, so
do not put other outputs there.

The step's command runs psimulate and then a check that confirms that every simulation
finished and moves the run to the run directory. The command names the check's script
as ``"$DAGGER_COLLECT_SIMULATION"``, an environment variable that ``dagger`` sets when
it runs the step, and ends with a comment that holds a hash of the script, so that a
change to the check changes the command. A command copied from ``dagger show`` therefore
does not run by hand as it is. Without that variable, the shell runs psimulate and then
stops at the check with a message that names ``DAGGER_COLLECT_SIMULATION``, and the run
stays in ``<run directory>.psimulate``. Run the step with ``dagger`` instead, for
example with ``dagger run --until`` and the step's name.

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

``env`` names the environment that psimulate runs in. Without ``env``, the step uses
the environment that ``dagger`` runs in, which the example names as ``sys.prefix``;
that environment must then have ``vivarium-psimulate`` with its ``cluster`` extra.

Running a simulation step through Jobmon
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When a pipeline runs through Jobmon, a simulation step is one Jobmon task. The task's job
runs ``psimulate run`` on a compute node. psimulate submits the simulations as a Jobmon
workflow of its own and waits for that workflow, so the step's job holds its node until
the last simulation ends. The ``dagger`` process waits for the step and stops waiting
five minutes before its own allocation ends (see `When a run through Jobmon stops`_).
The allocation that ``dagger`` runs in must therefore last for the time that the step
waits in the queue, the step's whole run, and five minutes more.

The step's ``resources`` are for psimulate's own process, not for the simulations:

- ``runtime`` must be longer than the whole simulation. Add up the time that the
  simulations wait in the queue, the time that they run, including their retries, the
  120 seconds that psimulate keeps from the step's own job to stop cleanly, and about a
  minute for psimulate to submit the simulations and for the step to check the run after
  them. ``dagger``'s default runtime (see `Compute resources`_) is enough only for a
  short simulation.
- ``memory`` is for psimulate's process, which submits the simulations and waits for
  them. ``dagger``'s default memory was enough for a toy model of four simulations,
  whose step used at most 0.44 GB. A step with many more simulations can need more.
- The memory and the run time of each simulation are psimulate's options
  ``peak_memory`` and ``max_runtime``, and how many times psimulate tries each
  simulation is its option ``max_attempts``. Set these in the step's ``options``.

If the step's job has less than 120 seconds left when psimulate starts, psimulate stops
at once without submitting any simulation. The step then fails with the line for a
command that failed before the check wrote a message (see `When a step fails`_), and
pytask's report for the step has psimulate's error: ``SLURM allocation has <time>
remaining, which is less than the 120s safety buffer``.

For example, for a step whose simulations each take up to eight hours:

.. code-block:: python

   p.add_simulation_step(
       spec=HERE / "model_spec.yaml",
       branches=HERE / "branches.yaml",
       outputs="sims/main",
       env="simulation",
       options={"project": "proj_example", "max_runtime": "08:00:00", "peak_memory": 3},
       resources={"runtime": 24 * 3600, "memory": 2},
   )

Jobmon's own attempts at each step (``-m/--max-attempts``, see `Compute resources`_)
are separate from psimulate's ``max_attempts``. When a simulation step fails, Jobmon's
next attempt runs the whole simulation again, including the simulations that finished
in the earlier attempt. If that attempt succeeds, the step succeeds, and nothing in
``dagger``'s output shows that the first attempt failed. To stop the step after its
first failure, pass ``-m 1``, or ``jobmon_max_attempts=1`` from Python. This applies to
every step of the run, not only to simulation steps.

When a step fails
-----------------

pytask prints a failure report for each failed step. Its traceback starts in the
step's own code, and the report includes what the step printed. ``dagger`` then prints one
line per failed step, with its error's type and message, and lists the steps that did
not run because a step they depend on failed. Both are in the order the definition adds
the steps. pytask's reports above them are in the order pytask recorded the steps, which
in a local run is the order the steps failed. The traceback is shown only once. Steps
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

When psimulate started its workers, the line also names the directory of the workers'
logs, ``<model>/<timestamp>/logs/<launch>/worker_logs`` under the scratch directory
``<run directory>.psimulate``. That is where to find why a simulation failed. ``dagger``
does not show the simulation's own traceback, because the simulations run in psimulate's
Jobmon workers, which write their errors to those log files. A worker that was killed
for running out of memory or time leaves no traceback at all. ``dagger`` names the
directory and does not read the files, because their layout belongs to psimulate and to
the Jobmon Slurm plugin and can change with them. If no workers' log directory exists,
for example because psimulate failed before it started any workers, or if more than one
matches, the line names the scratch directory instead.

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
finished before the interrupt are recorded, but in the alpha running the same command
again runs every step again. `When a run through Jobmon stops`_ describes an interrupted run
through Jobmon.

Exit status
-----------

``dagger`` exits with one of these codes, so a script can chain it, for example
``dagger run -c pipeline.py --local && next-command``:

====  ===================================================================================
Code  Meaning
====  ===================================================================================
0     The command succeeded.
1     A step failed or exited, another run through Jobmon holds the pipeline's root,
      Jobmon stopped the workflow at its time limit, or the build stopped for another
      reason, possibly before any step ran.
2     The definition or the command is wrong, or Jobmon cannot run here, and nothing
      ran.
130   The command was interrupted: by Ctrl-C, or, while ``dagger`` submitted or waited
      for the Jobmon workflow, by SIGTERM, SIGHUP, or the stop at half the settle
      margin before the allocation ends.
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
  that names the step, the notebook and each name. A Python step whose function cannot
  take the step's input names as keyword arguments, because an input name is not one of
  its parameters or a required parameter has no input, is rejected with an error that
  names the step, the function and the parameter.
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
- A step is added before a step it depends on, for example a notebook step whose
  notebook a later step writes. A step method refuses an input file key that is neither
  a root input nor an output of an earlier step, when the step is added, as described
  above. ``dagger`` checks every other dependency when it builds the pipeline, and
  ``dagger show`` and ``dagger graph`` check them without building it. The message names
  the step and then the later step it depends on, and says which to add first.
- The pipeline cannot be built as defined, for example because a step declares an
  environment that does not exist or steps depend on each other in a cycle. ``dagger``
  prints the reason.
- The pipeline's root cannot be created or written, for example because it is an
  existing file or a directory above it is not writable. ``dagger`` checks this before
  pytask starts, without creating anything, and names the root and the reason.
- For a run through Jobmon: Jobmon is not installed or cannot run on this host, or a
  step would have no project (see `Running through Jobmon`_). ``-P``, ``-q`` or ``-m``
  given with ``--local`` is refused too.

For an error raised by the definition's own code, ``dagger`` prints the traceback with
the frames of ``vivarium.dagger``, pytask, pluggy, click, and Python's import
machinery removed, followed by a line such as ``[3 framework frames hidden]``. The
traceback then starts in the definition file. If no frame would be left, ``dagger`` prints
the whole traceback, except for a syntax error in the definition file itself: then it
prints only the file, the line number, the line with a caret under the error, and the
``SyntaxError``, as Python does.

The full reference for the command and its options is in :mod:`vivarium.dagger.cli`.

What a Python step writes
-------------------------

A Python step's function returns a pandas DataFrame, and the step saves it at its
output key in the format that the key's suffix names, ``.parquet`` or ``.csv``. A key
with another suffix is refused when the step is added. A ``.csv`` file does not keep
the DataFrame's index, and a ``.parquet`` file does. To keep an index in a CSV file,
call ``reset_index()`` in the function before it returns.

A Python step writes only tables. For a file of another kind, such as an HDF artifact
or a figure, use a command step that runs a script (see `Steps that run a command`_)
or a notebook step (see `Notebook steps`_).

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
shows only ``step 'population' would run first``, because in the alpha ``population``
runs on every build.

A step with one output is named after its key by default. A step with more than one
output has no default name, so pass ``name=``. An output name must be a valid Python
identifier, must not be a Python keyword or one of the reserved names ``__code_id__``,
``__command__``, ``__executed__``, ``__notebook__`` and ``__output__``, and must not be
the name of one of the step's inputs. These rules, and the rules for each key, are
checked when the step is added, before any of its keys is registered.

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
``'{{print $1}}'``. A placeholder that is not an input or output name is refused when
the definition is loaded, with the valid names and, when one is close, the closest one.
The command does not have to use every name. An input that it does not name still runs
the step after the input's producer.

The command runs under bash with ``pipefail`` set (``/bin/bash -o pipefail -c``), both
with ``--local`` and on a compute node. In a pipe ``a | b``, the step fails when ``a``
fails, as well as when ``b`` fails. A pipe that ends before its left side does fails
too: in ``producer | head -1``, ``producer`` can exit with status 141 (SIGPIPE) once
``head`` has stopped reading. Do not answer a tool's prompts with ``yes y | tool``,
because ``yes`` never stops by itself and the step always fails. Write to a new, empty
output directory so that the tool has nothing to ask, or use the tool's
non-interactive option. Bash reads the file that ``BASH_ENV`` names before it runs the
command, so a ``BASH_ENV`` in the environment that runs ``dagger`` applies to every
step.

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

Like every step in the alpha, a command step runs on every build. Once a step can
declare a fingerprint of its code, a changed command, or a change to any input, will put
the step out of date, but a change to a script that the command runs will not unless the
script is an input. Declaring the script as a root input and passing it through a
placeholder, as the example does with ``{script}``, prepares for that.

Before the command runs, ``dagger`` creates the directory of each output. Outputs from
an earlier run are not removed first, so the command must write every output on every
run; an output left by an earlier run counts as written.

When the command exits with a status other than 0, the step fails, and ``dagger``'s
line for it gives the status, or the signal that stopped the command:

.. code-block:: text

   Step 'adults' failed: the command exited with status 1; its output is in pytask's report for the step.

The command and its output are in pytask's report for the step.

Notebook steps
--------------

:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_notebook_step` adds a step that
runs a Jupyter notebook with papermill in the environment named by ``env``. Use it when
the work is already a notebook, or when you want to keep the notebook with the outputs
of every cell as a record of the run.

This example puts a notebook step after a Python step. The ``population`` step writes a
table, and ``summary`` runs ``summarize.ipynb`` on it:

.. literalinclude:: ../../tests/frontend/notebook_example/pipeline.py
   :language: python
   :caption: pipeline.py

The notebook, ``summarize.ipynb``, is in the same directory. Its first cell has the tag
``parameters``:

.. code-block:: python

   population = None
   summary = None
   excluded_age_group = "0-14"

Its second cell sums the rows that are not in the excluded age group:

.. code-block:: python

   import pandas as pd

   frame = pd.read_csv(population)
   kept = frame[frame["age_group"] != excluded_age_group]
   pd.DataFrame({"adults": [kept["count"].sum()]}).to_csv(summary, index=False)

It runs like any other definition:

.. code-block:: text

   dagger preview -c pipeline.py
   dagger run -c pipeline.py --local

``inputs``, ``outputs`` and ``parameters`` map the names of notebook parameters to
values. In ``inputs`` and ``outputs`` each value is a file key, and the notebook gets
the absolute path of that file as a ``str``. The notebook reads and writes those paths
itself. ``parameters`` gives scalar values: a ``str``, a real number, a ``bool`` or
``None``. Each keeps its Python type, so the string ``"123"`` stays a string. Give the
notebook a file through ``inputs``, so that the step runs after the step that writes the
file. A name can be in only one of the three mappings. The notebook runs with its own
directory as the working directory.

Every name that the step passes must be assigned at the top level of the notebook's
first cell tagged ``parameters``, by a plain assignment such as ``population = None`` or
an annotated one such as ``population: str``. papermill puts the values that the step
passes in a new cell after that cell, so the notebook's own values are the defaults when
you run it by hand. Assignments in loops, in conditions or through ``globals()`` are not
counted. The cell must be a code cell that is valid Python, so keep magics and shell
commands in a later cell. A notebook with no cell tagged ``parameters`` takes no names.
The step checks this when it is added, so a misspelled name stops the definition before
any step runs. The error names the step, the notebook and each name that the cell does
not assign, with the closest name that it does assign (see
`Errors in a definition or a command`_).

``executed`` is the file key of the executed notebook, which must end in ``.ipynb``. It
is an output of the step, and the step is named after it unless you give ``name=``. It
holds the outputs of every cell that ran. The step removes the executed notebook of an
earlier run before the notebook starts, so an executed notebook found after a failure is
always from the run that failed. The step does not remove the other outputs of an
earlier run, so the notebook must write every output on every run. ``dagger`` creates
the directory of each output, and of the executed notebook, before the notebook runs.

``env`` names the environment that the notebook runs in, as a conda env
or venv name or the path to its prefix, and it is checked when the pipeline is built or
previewed. That environment must have ``papermill`` and ``ipykernel`` installed; the
environment that ``dagger`` runs in needs neither. The notebook always runs on the
Python of ``env``: the step makes a temporary Jupyter kernel for it, and the kernel that
the notebook's metadata names is not used. Without ``env``, the step uses the
environment that ``dagger`` runs in, which the example names as ``sys.prefix``; that
environment must then have ``papermill`` and ``ipykernel``.

Like every step in the alpha, a notebook step runs on every build (see
`What the alpha does`_). ``resources=`` sets the step's compute resources for a run
through Jobmon, as for the other steps (see `Compute resources`_).

When the notebook raises an error, the step fails, and ``dagger``'s line for it names
the notebook, the error, the cell, and the path of the executed notebook, which has the
error's traceback. `When a step fails`_ shows an example and describes a notebook that
stops before it records an error.
