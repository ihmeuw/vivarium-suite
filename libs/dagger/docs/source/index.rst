===============
Vivarium Dagger
===============

This package builds and runs multi-step data pipelines. A pipeline definition is a
Python :class:`~vivarium.dagger.frontend.builder.Pipeline` with steps that each declare
the files they read and write. Dagger wires each step to the steps that produce its
inputs and hands the steps to
`pytask <https://pytask-dev.readthedocs.io/en/stable/>`_, which runs them in order, in
this process or on the cluster through Jobmon. The ``dagger`` command plans, runs,
forces, shows and draws the steps of a pipeline definition (see
:ref:`pipeline_definitions` and :ref:`command_reference`). A run skips a step whose code,
declared files and parameters are unchanged. This version is an alpha, and
:ref:`what_the_alpha_does` says which steps it runs on every build.

``dagger`` also runs a pipeline that a YAML file describes, as one Jobmon workflow on
the cluster (see :ref:`dagger <dagger>`). The YAML runner is supported and gets no new
features.

Where to start
--------------

- :ref:`quickstart` writes a small pipeline, runs it on your own machine, and looks at
  what the run wrote.
- The user guide describes each part of the work: :ref:`pipeline_definitions`, the
  :ref:`step_types`, :doc:`user_guide/root_inputs`, :ref:`inspecting_a_pipeline`,
  :ref:`running_a_pipeline`, :ref:`running_through_jobmon`, and
  :ref:`troubleshooting`.
- :ref:`what_the_alpha_does` says what this version leaves out.
- The reference has :ref:`the command and its options <command_reference>`, the
  :ref:`YAML runner <dagger>`, and the :doc:`Python API <api_reference/index>`.

It is one of the libraries in the
`vivarium-suite <https://github.com/ihmeuw/vivarium-suite>`_ monorepo, maintained
by the Institute for Health Metrics and Evaluation's Simulation Science team.

.. toctree::
   :hidden:

   self

.. toctree::
   :hidden:
   :maxdepth: 2
   :caption: Tutorials

   tutorials/quickstart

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
