.. _what_the_alpha_does:

===================
What the alpha does
===================

This version of ``dagger`` is an alpha. A step that is out of date runs, and a step that
is up to date is skipped, both with ``--local`` and through Jobmon; through Jobmon, a
step after a step that runs also runs. A step is up to date
when its code, the files that it declares and its parameters are unchanged since it last
succeeded. ``dagger`` can tell that only for a step whose code it can follow: a Python
step (see :ref:`python_step_code`) or a command step that names its script (see
:ref:`command_steps`), in a pipeline that names its ``repository_root`` or whose code is
in an editable install. Every other step that a step method adds runs on every ``dagger
run`` and ``dagger force``, because ``dagger`` gives it a new code identity on every
build and pytask counts it as out of date:

- a Python step whose code ``dagger`` cannot follow, for example because the pipeline
  names no ``repository_root``;
- a Python step, or a command step with a script, whose code holds one of
  :ref:`the constructs <constructs>`, such as a process start;
- a command step with no script;
- every notebook step and every simulation step.

A task added with
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task` keeps the code identity it
was built with, so it can be skipped. In detail:

- ``--until`` leaves steps out of a run whether or not they are up to date.
- ``dagger inspect plan`` shows the steps in the order the definition adds them, with
  pytask's reasons: a step that would run as ``run``, a step that is up to date as
  ``skip <step>: unchanged``, and the steps that ``--until`` leaves
  out as ``skip <step>: not selected``. ``dagger inspect steps`` and
  ``dagger inspect graph`` show which file each step reads from which step.
- ``dagger force`` runs the named steps even when they are up to date, together with
  every other step that is out of date. In a ``--local`` run, a step after a forced step
  runs again only if the forced step's output changed. Through Jobmon, every step after
  a step that runs is run again.
- After a step fails or a run is interrupted, the next run skips the steps that had
  finished and are still up to date, and runs the others. ``dagger restart``, which
  continues a YAML
  workflow from where it stopped, does not take a pipeline definition.
- An installed package is not part of a step's code, so an upgrade of a package such as
  ``pandas`` does not put a step out of date. Force the steps that depend on it.
- There is no pin of a run's inputs, no record of where an output came from, and no check
  of the GBD release a step used.

The pages of the user guide say, for each kind of step, when it runs on every build.
