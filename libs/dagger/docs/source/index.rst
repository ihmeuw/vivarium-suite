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
:doc:`python_pipelines`). This version is an alpha that runs every step of a pipeline
definition on every run, as :ref:`what_the_alpha_does` describes.

``dagger`` also runs a pipeline that a YAML file describes, as one Jobmon workflow on
the cluster (see :ref:`dagger <dagger>`). The YAML runner is supported and gets no new
features.

It is one of the libraries in the
`vivarium-suite <https://github.com/ihmeuw/vivarium-suite>`_ monorepo, maintained
by the Institute for Health Metrics and Evaluation's Simulation Science team.

.. toctree::
   :hidden:
   :maxdepth: 2

   self
   python_pipelines
   root_inputs
   troubleshooting
   dagger
   api_reference/index
