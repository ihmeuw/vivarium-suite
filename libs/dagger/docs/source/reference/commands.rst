.. _command_reference:

==================
The dagger command
==================

The ``dagger`` command runs a Python pipeline definition from the command line, as it
runs a workflow YAML file (see :doc:`yaml_runner`). It can show which steps a run would
execute and why, run every step that is out of date or only those that a named step
needs, force named
steps to run, print what each step reads, writes and runs, and draw the steps and the
files between them as a graph. It is installed with ``vivarium-dagger``. This version
is an alpha; :ref:`what_the_alpha_does` says which steps it can skip and which run on
every build.

``-c/--config`` tells the two apart: a value ending in ``.yaml`` or ``.yml`` is a
workflow YAML file, and anything else is a pipeline definition. ``dagger inspect plan``,
``dagger force``, ``dagger inspect steps`` and ``dagger inspect graph`` take only
pipeline definitions,
and ``dagger restart`` takes only the output directory of a YAML workflow. The options
of ``dagger run`` that override a YAML file's settings are refused for a pipeline
definition, except ``-P/--project``, ``-q/--queue`` and ``-m/--max-attempts``, which a
pipeline definition uses when it runs through Jobmon. ``--until`` and ``--local`` are
refused for a YAML file. Each refusal exits with status 2.

By default, ``dagger run`` and ``dagger force`` run a pipeline definition's steps
through Jobmon, as one Jobmon workflow, with each step on a compute node (see
:ref:`running_through_jobmon`). With ``--local``, they run the steps in this process
instead. ``dagger inspect plan`` never runs anything and never uses Jobmon.
:ref:`troubleshooting` covers problems that people meet in a run, most of them in a
run through Jobmon.

Commands
--------

Each command takes ``-c/--config``, except ``dagger restart``.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Command
     - What it does
   * - ``dagger run -c DEFINITION``
     - Runs every step that is out of date, or with ``--until`` only those among the
       named steps and the steps they depend on. See :ref:`running_steps`.
   * - ``dagger force -c DEFINITION STEP...``
     - Runs each named step, even when it is up to date, with every other step that is
       out of date. See
       :ref:`forcing_a_step`.
   * - ``dagger inspect plan -c DEFINITION``
     - Shows which steps a run would execute, and why. Runs nothing. See
       :ref:`planning_a_run`.
   * - ``dagger inspect steps -c DEFINITION [STEP]...``
     - Prints what each step, or each named step, reads, writes and runs. See
       :ref:`showing_a_definition`.
   * - ``dagger inspect graph -c DEFINITION FILE``
     - Draws the steps and the files between them to ``FILE``. See
       :ref:`drawing_a_graph`.
   * - ``dagger run -c WORKFLOW.yaml``
     - Runs a workflow YAML file through Jobmon. See :ref:`dagger`.
   * - ``dagger restart RESULTS_DIRECTORY``
     - Continues a YAML workflow from its output directory. See :ref:`dagger`.

Options for a pipeline definition
---------------------------------

.. list-table::
   :header-rows: 1
   :widths: 25 20 55

   * - Option
     - Commands
     - Meaning
   * - ``-c, --config``
     - all five
     - The definition: ``path/to/file.py`` or ``package.module``, optionally followed
       by ``:function``. See :ref:`pipeline_definitions`.
   * - ``--until STEP``
     - ``run``, ``inspect plan``
     - Use only ``STEP`` and the steps it depends on. Repeat it to name more steps.
   * - ``--local``
     - ``run``, ``force``
     - Run the steps in this process. Without it, they run through Jobmon.
   * - ``-P, --project``
     - ``run``, ``force``
     - For a run through Jobmon, the project of every step that does not set its own.
       See :ref:`compute_resources`.
   * - ``-q, --queue``
     - ``run``, ``force``
     - For a run through Jobmon, the queue of every step that does not set its own.
   * - ``-m, --max-attempts``
     - ``run``, ``force``
     - For a run through Jobmon, how many times Jobmon tries each step. The default
       is 2.

.. _exit_status:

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

The full reference for the command and its options is in :mod:`vivarium.dagger.cli`.
