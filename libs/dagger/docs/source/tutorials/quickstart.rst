.. _quickstart:

==========
Quickstart
==========

This tutorial writes a pipeline definition with three steps, plans it, runs it on your
own machine, and looks at what the run wrote. It needs no cluster. The library's tests run
each command on this page, on a copy of the same file.

Install dagger
--------------

Install ``vivarium-dagger`` into a Python environment:

.. code-block:: text

   pip install vivarium-dagger

Write a pipeline definition
---------------------------

Make a new folder, and save this file in it as ``pipeline.py``:

.. literalinclude:: ../../../tests/frontend/pipeline_example/pipeline.py
   :language: python
   :caption: pipeline.py

A pipeline definition is a Python file with a function named ``pipeline`` that returns a
:class:`~vivarium.dagger.frontend.builder.Pipeline`. This one puts its output files in the
folder ``output/example`` next to ``pipeline.py``.

Each call to :meth:`~vivarium.dagger.frontend.builder.Pipeline.add_python_step` adds one
step. A step has a function, a name, the files that it reads (``inputs``) and the file
that it writes (``outputs``). Each file is named by a file key, which is its path under
``output/example``. The ``adults`` step reads the file key ``population.parquet``, which
the ``population`` step writes, so ``dagger`` runs ``population`` first. When a step runs,
its function gets the path of each input file as the argument that ``inputs`` names, and
``dagger`` saves the table that the function returns.

Plan the run
------------

Run each command from the folder that holds ``pipeline.py``. ``dagger inspect plan`` shows
which steps a run would execute, and why. It runs no step:

.. code-block:: console

   $ dagger inspect plan -c pipeline.py

Before the first run, it prints::

   run  population: parameters of 'population' has no recorded state; code of 'population' has no recorded state (The starting file /home/user/model/pipeline.py is outside the repository root and the source of every editable install.); step 'population' has no recorded state; file 'population.parquet' is missing
   run  adults: step 'population' would run first
   run  summary: step 'population' would run first
   3 of 3 steps would run.

The path in parentheses is that of your own ``pipeline.py``; here the folder is
``/home/user/model``.

Run some of the steps
---------------------

``--until`` runs one step and the steps that it depends on. ``--local`` runs the steps in
this process. Without ``--local``, ``dagger`` runs the steps on the cluster through
Jobmon.

.. code-block:: console

   $ dagger run -c pipeline.py --local --until adults

This runs ``population`` and ``adults``. While the steps run, ``dagger`` prints a table
with one row for each step that ran, and then a summary:

.. code-block:: text

   ╭────────────┬─────────╮
   │ Task       │ Outcome │
   ├────────────┼─────────┤
   │ adults     │ .       │
   │ population │ .       │
   ╰────────────┴─────────╯

A ``.`` is a step that succeeded. The run wrote ``output/example/population.parquet`` and
``output/example/adults.parquet``. It did not write ``summary.csv``, because ``--until
adults`` leaves the ``summary`` step out.

Run every step
--------------

.. code-block:: console

   $ dagger run -c pipeline.py --local

This runs all three steps, also the two that ran before. ``dagger`` skips a step that is
up to date, but only when it can follow the step's code, and this definition does not
name its repository root, as the detail in parentheses in the plan says. With
``repository_root=HERE`` in the call to ``Pipeline``, this run would skip the two steps
that ran before (see :ref:`python_step_code`). The folder now
holds:

.. code-block:: text

   pipeline.py
   output/
       example/
           population.parquet
           adults.parquet
           summary.csv
       .dagger/
           example/

``output/example`` holds the files that the steps wrote. ``output/.dagger/example`` holds
the state that ``dagger`` keeps about the run. ``summary.csv`` holds the number of adults:

.. code-block:: text

   adults
   70

Look at the pipeline
--------------------

``dagger inspect steps`` prints what each step reads, writes and runs. With a step name,
it prints
only that step:

.. code-block:: console

   $ dagger inspect steps -c pipeline.py summary

If the folder is ``/home/user/model``, it prints::

   Step 'summary' (python step)
     input  adults: 'adults.parquet' at /home/user/model/output/example/adults.parquet
     output 'summary.csv' at /home/user/model/output/example/summary.csv
     calls  pipeline:total_adults

``dagger inspect graph`` draws the steps and the files between them to a file:

.. code-block:: console

   $ dagger inspect graph -c pipeline.py graph.mmd

``graph.mmd`` holds Mermaid text, which GitHub, VS Code's Markdown preview and JupyterLab
draw as a picture. :ref:`drawing_a_graph` shows the text for this pipeline and lists the
other formats.

Where to go next
----------------

- :ref:`pipeline_definitions` describes a definition in full: the forms that ``-c``
  takes, where the outputs and the state go, and which outputs are refused.
- :ref:`step_types` describes the steps that run a shell command, a Jupyter notebook or
  a vivarium simulation.
- :doc:`/user_guide/root_inputs` describes how a step reads a file that no step
  produces.
- :ref:`running_through_jobmon` describes a run on the cluster, which starts with
  ``dagger run -c pipeline.py -P <project>``.
- :ref:`when_a_step_fails` describes what ``dagger`` prints when a step fails, and
  :ref:`troubleshooting` covers problems that people meet in a run.
