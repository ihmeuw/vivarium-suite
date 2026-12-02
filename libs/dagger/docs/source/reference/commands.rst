.. _command_reference:

==================
The dagger command
==================

The ``dagger`` command runs a Python pipeline definition from the command line, as it
runs a workflow YAML file (see :doc:`yaml_runner`). It can preview which steps a run would
execute and why, run every step or only the steps that a named step needs, force named
steps to run, print what each step reads, writes and runs, and draw the steps and the
files between them as a graph. It is installed with ``vivarium-dagger``. This version
is an alpha that runs every step on every run; :ref:`what_the_alpha_does` says what that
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
:ref:`running_through_jobmon`). With ``--local``, they run the steps in this process
instead. ``dagger preview`` never runs anything and never uses Jobmon.
:ref:`troubleshooting` covers problems that people meet in a run, most of them in a
run through Jobmon.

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
