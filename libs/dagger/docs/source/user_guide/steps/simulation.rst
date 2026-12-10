.. _simulation_steps:

================
Simulation steps
================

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
:ref:`simulation_step_through_jobmon`). psimulate stops waiting at most 120
seconds before the time of the step's job runs out (with ``--local``, the time of the
allocation), with Jobmon's error ``Not all tasks completed within the given workflow
timeout length``. The step then fails before it can check the run. ``dagger``'s line for
the step is the line for a command that failed before the check wrote a message (see
:ref:`when_a_step_fails`), and pytask's report for the step has Jobmon's error. The step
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
simulation again; the step does not resume a partial run. A simulation step runs on every
build, because ``dagger`` does not follow the code that a simulation runs (see
:ref:`what_the_alpha_does`).

The step replaces its run directory on every successful run, so no other step may write
under it: an output inside it, declared by another step in either order, is refused when
the second of the two steps is added. The scratch folder
``<run directory>.psimulate`` is replaced on every run too; dagger does not check it, so
do not put other outputs there.

The step's command runs psimulate and then a check that confirms that every simulation
finished and moves the run to the run directory. The command names the check's script
as ``"$DAGGER_COLLECT_SIMULATION"``, an environment variable that ``dagger`` sets when
it runs the step, and ends with a comment that holds a hash of the script, so that a
change to the check changes the command. A command copied from ``dagger inspect steps``
therefore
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

.. literalinclude:: ../../../../tests/frontend/simulation_example/pipeline.py
   :language: python
   :caption: pipeline.py

``env`` names the environment that psimulate runs in. Without ``env``, the step uses
the environment that ``dagger`` runs in, which the example names as ``sys.prefix``;
that environment must then have ``vivarium-psimulate`` with its ``cluster`` extra.
