.. _what_the_alpha_does:

===================
What the alpha does
===================

This version of ``dagger`` is an alpha. Every step that a step method adds (python,
notebook, command and simulation steps) runs on every ``dagger run`` and ``dagger
force``, both with ``--local`` and through Jobmon. A step cannot yet declare a
fingerprint of its code, so ``dagger`` gives each such step a new code identity on every
build, and pytask counts every step as out of date. A task added with
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task` keeps the code identity it
was built with, so it can be skipped. In detail:

- ``--until`` is the only way to leave steps out of a run.
- ``dagger inspect plan`` shows the steps in the order the definition adds them, with
  pytask's reasons, and every step as ``run``, except the steps that ``--until`` leaves
  out, which it shows as ``skip <step>: not selected``. ``dagger inspect steps`` and
  ``dagger inspect graph`` show which file each step reads from which step.
- ``dagger force`` runs the named steps, which would run anyway, so it runs the same
  steps as ``dagger run``.
- After a step fails or a run is interrupted, the next run runs every step again,
  including the steps that had finished. ``dagger restart``, which continues a YAML
  workflow from where it stopped, does not take a pipeline definition.
- There is no pin of a run's inputs, no record of where an output came from, no check of
  the GBD release a step used, and no early cutoff, which would let the steps after a
  step whose output came out unchanged skip.

The pages of the user guide say where a rule about skipping a step applies only once a
step can declare a fingerprint of its code.
