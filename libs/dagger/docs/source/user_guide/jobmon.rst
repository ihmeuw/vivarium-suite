.. _running_through_jobmon:

======================
Running through Jobmon
======================

Without ``--local``, ``dagger run`` and ``dagger force`` plan the run in this process and
then run every step that is out of date as a task of one Jobmon workflow on the Slurm
cluster. Each task
runs one step on a compute node and waits for the steps it depends on. While the workflow
runs, ``dagger`` records each step's result in the pipeline's state a few seconds after
the step finishes, exactly as a local run does, and it records any remaining step when the
workflow ends. A later run, with or without ``--local``, skips a step that is up to date.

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

.. _compute_resources:

Compute resources
-----------------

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

.. _run_from_python:

From Python
-----------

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

.. _when_a_jobmon_run_stops:

When a run through Jobmon stops
-------------------------------

A step that fails on its compute node is reported as any failed step is (see
:ref:`when_a_step_fails`): pytask's report for the step shows the traceback from the node,
which starts in the step's own code, and what the step printed there, and ``dagger``'s
line for the step gives the error's type and message. The steps that depend on it do not
run, and ``dagger`` exits with status 1.

Only one run through Jobmon works on a pipeline's root at a time. A second one, from you
or from another user, stops before it plans anything, prints the lock file and who holds
it, and exits with status 1. A run with ``--local`` and a plan take no lock.

In a Slurm allocation, ``dagger`` stops waiting for the workflow five minutes before the
allocation ends, records the steps that finished, and reports the others. Running the
same command again skips each recorded step that is still up to date and runs the
others. A run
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
``srun --pty`` session drops, Slurm kills ``dagger`` at once and nothing more is
recorded, so
run a long build in a batch job, or start ``srun`` inside ``tmux`` or ``screen`` on the
login node. The workflow is not cancelled, so its jobs that already started can still be
running; the next run warns about them. If you press Ctrl-C while the workflow runs,
Jobmon asks whether to stop; if you confirm, the run stops in the same way.

If the ``dagger`` process is killed outright, the steps that it had already recorded stay
recorded. A step that finished in the last few seconds before the kill was not recorded
and runs again. The next run skips a recorded step only when it is up to date. A Python
step whose code ``dagger`` cannot follow (see :ref:`python_step_code`), every notebook
and simulation step, and every command step without a script is out of date on every
build, so it runs again as well.

.. _simulation_step_through_jobmon:

Running a simulation step through Jobmon
----------------------------------------

When a pipeline runs through Jobmon, a simulation step is one Jobmon task. The task's job
runs ``psimulate run`` on a compute node. psimulate submits the simulations as a Jobmon
workflow of its own and waits for that workflow, so the step's job holds its node until
the last simulation ends. The ``dagger`` process waits for the step and stops waiting
five minutes before its own allocation ends (see :ref:`when_a_jobmon_run_stops`).
The allocation that ``dagger`` runs in must therefore last for the time that the step
waits in the queue, the step's whole run, and five minutes more.

The step's ``resources`` are for psimulate's own process, not for the simulations:

- ``runtime`` must be longer than the whole simulation. Add up the time that the
  simulations wait in the queue, the time that they run, including their retries, the
  120 seconds that psimulate keeps from the step's own job to stop cleanly, and about a
  minute for psimulate to submit the simulations and for the step to check the run after
  them. ``dagger``'s default runtime (see :ref:`compute_resources`) is enough only for a
  short simulation.
- ``memory`` is for psimulate's process, which submits the simulations and waits for
  them. ``dagger``'s default memory was enough for a toy model of four simulations,
  whose step used at most 0.44 GB. A step with many more simulations can need more.
- The memory and the run time of each simulation are psimulate's options
  ``peak_memory`` and ``max_runtime``, and how many times psimulate tries each
  simulation is its option ``max_attempts``. Set these in the step's ``options``.

If the step's job has less than 120 seconds left when psimulate starts, psimulate stops
at once without submitting any simulation. The step then fails with the line for a
command that failed before the check wrote a message (see :ref:`when_a_step_fails`), and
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

Jobmon's own attempts at each step (``-m/--max-attempts``, see :ref:`compute_resources`)
are separate from psimulate's ``max_attempts``. When a simulation step fails, Jobmon's
next attempt runs the whole simulation again, including the simulations that finished
in the earlier attempt. If that attempt succeeds, the step succeeds, and nothing in
``dagger``'s output shows that the first attempt failed. To stop the step after its
first failure, pass ``-m 1``, or ``jobmon_max_attempts=1`` from Python. This applies to
every step of the run, not only to simulation steps.
