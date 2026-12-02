.. _step_types:

==========
Step types
==========

A step method of :class:`~vivarium.dagger.frontend.builder.Pipeline` adds one step. There
is one page for each kind of step:

- :doc:`python`: a step that calls a Python function and saves the tables it returns.
- :doc:`command`: a step that runs a shell command.
- :doc:`notebook`: a step that runs a Jupyter notebook with papermill.
- :doc:`simulation`: a step that runs a vivarium simulation with ``psimulate run``.

.. toctree::
   :hidden:

   python
   command
   notebook
   simulation
