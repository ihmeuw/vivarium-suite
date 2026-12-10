.. _running_a_pipeline:

==================
Running a pipeline
==================

``dagger run`` runs a pipeline definition's steps, and ``dagger force`` runs the steps
that it names. The examples on this page use the definition in
:ref:`pipeline_definitions`.

.. _running_steps:

Running steps
-------------

The examples in this section use ``--local``, so they run the steps in this process. The
same commands without ``--local`` run the steps through Jobmon, as
:ref:`running_through_jobmon` describes.

.. code-block:: console

   $ dagger run -c pipeline.py --local --until adults

``--until STEP`` runs ``STEP`` and every step it depends on, and nothing else. In this
example it runs ``population`` and ``adults``, and ``summary.csv`` is not written. Give
``--until`` more than once to run the steps that any of the named steps need.

.. code-block:: console

   $ dagger run -c pipeline.py --local

Without ``--until``, ``dagger run`` runs every step that is out of date. A step whose
code, declared files and parameters are unchanged since it last succeeded is up to date,
and is skipped. A Python step's code is the set of first-party files that its function
imports (see :ref:`python_step_code`). This example names no repository root, so
``dagger`` cannot follow the code of its steps, and this run executes all three steps
again.

``dagger run`` prints pytask's progress table while the steps run.

.. _forcing_a_step:

Forcing a step
--------------

.. code-block:: console

   $ dagger force -c pipeline.py --local population

``dagger force`` runs each named step even when it is up to date, together with every
other step that is out of date. A step that has never run is run as usual. In a
``--local`` run, a step after a forced step runs again only if the forced step's output
changed. Through Jobmon, every step after a step that runs is run again. This
example names no repository root, so every step in it is out of date on every build, and
``adults`` and ``summary`` run as well.

.. _when_a_step_fails:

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
finished before the interrupt are recorded, so running the same command again skips each
of them that is still up to date and runs the others. :ref:`when_a_jobmon_run_stops`
describes an interrupted run through Jobmon.

.. _definition_errors:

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
  ``dagger inspect steps`` and ``dagger inspect graph`` check them without building it.
  The message names
  the step and then the later step it depends on, and says which to add first.
- The pipeline cannot be built as defined, for example because a step declares an
  environment that does not exist or steps depend on each other in a cycle. ``dagger``
  prints the reason.
- The pipeline's root cannot be created or written, for example because it is an
  existing file or a directory above it is not writable. ``dagger`` checks this before
  pytask starts, without creating anything, and names the root and the reason.
- For a run through Jobmon: Jobmon is not installed or cannot run on this host, or a
  step would have no project (see :ref:`running_through_jobmon`). ``-P``, ``-q`` or ``-m``
  given with ``--local`` is refused too.
- ``dagger``'s pytask plugin is not registered in the environment. ``dagger run``,
  ``dagger force`` and ``dagger inspect plan`` then refuse to build or plan. Reinstalling
  ``vivarium-dagger`` fixes it (see :ref:`troubleshooting`).

For an error raised by the definition's own code, ``dagger`` prints the traceback with
the frames of ``vivarium.dagger``, pytask, pluggy, click, and Python's import
machinery removed, followed by a line such as ``[3 framework frames hidden]``. The
traceback then starts in the definition file. If no frame would be left, ``dagger`` prints
the whole traceback, except for a syntax error in the definition file itself: then it
prints only the file, the line number, the line with a caret under the error, and the
``SyntaxError``, as Python does.
