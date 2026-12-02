===============
Vivarium Dagger
===============

This package builds and runs multi-step data pipelines. A pipeline definition is a
Python :class:`~vivarium.dagger.frontend.builder.Pipeline` with steps that each declare
the files they read and write. Dagger wires each step to the steps that produce its
inputs and hands the steps to
`pytask <https://pytask-dev.readthedocs.io/en/stable/>`_, which runs them in order, in
this process or on the cluster through Jobmon. The ``dagger`` command previews, runs,
forces, shows and draws the steps of a pipeline definition (see
:ref:`pipeline_definitions` and :ref:`command_reference`). This version is an alpha that runs every step of a pipeline
definition on every run, as :ref:`what_the_alpha_does` describes.

``dagger`` also runs a pipeline that a YAML file describes, as one Jobmon workflow on
the cluster (see :ref:`dagger <dagger>`). The YAML runner is supported and gets no new
features.

It is one of the libraries in the
`vivarium-suite <https://github.com/ihmeuw/vivarium-suite>`_ monorepo, maintained
by the Institute for Health Metrics and Evaluation's Simulation Science team.

.. toctree::
   :hidden:

   self

.. toctree::
   :hidden:
   :maxdepth: 2
   :caption: User guide

   user_guide/defining_a_pipeline
   user_guide/steps/index
   user_guide/root_inputs
   user_guide/inspecting
   user_guide/running
   user_guide/jobmon
   user_guide/troubleshooting

.. toctree::
   :hidden:
   :maxdepth: 2
   :caption: Concepts

   concepts/alpha

.. toctree::
   :hidden:
   :maxdepth: 2
   :caption: Reference

   reference/commands
   reference/yaml_runner
   api_reference/index
