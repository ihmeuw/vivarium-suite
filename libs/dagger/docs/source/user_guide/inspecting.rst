.. _inspecting_a_pipeline:

=====================
Inspecting a pipeline
=====================

``dagger inspect plan``, ``dagger inspect steps`` and ``dagger inspect graph`` describe
a pipeline definition
without running a step. The examples on this page use the definition in
:ref:`pipeline_definitions`.

.. _previewing_a_run:

Previewing a run
----------------

.. code-block:: console

   $ dagger inspect plan -c pipeline.py

``dagger inspect plan`` runs nothing and writes nothing under the state root of a pipeline
that has run, so it is safe while ``dagger run`` works on the same pipeline. On a
pipeline that never ran, it creates the state root, its ``pytask.toml``, pytask's
``.pytask`` folder with pytask's database, and the run's empty output folder, and it
writes no output file. It prints one line per step, in the order the definition adds the steps. A
step that would run is printed as ``run <step>``, followed by pytask's reasons,
separated by semicolons. A step that would not run is printed as
``skip <step>: not selected``, because ``--until`` leaves it out. In the alpha every
other step would run; once a step can declare a fingerprint of its code, a step whose
inputs and code are unchanged will print as ``skip <step>: unchanged``. A last line,
such as ``2 of 3 steps would run.``, counts the steps that would run. Each reason names
a file by its key, a step's code as ``code of '<step>'``, and a step as
``step '<step>'``, never by a file path. For the example in :ref:`pipeline_definitions`, before its first run, the
output starts like this::

    run  population: code of 'population' has no recorded state; step 'population' has no recorded state; file 'population.parquet' is missing
    run  adults: step 'population' would run first

``dagger inspect plan`` also takes ``--until``, and plans only the steps that ``dagger run``
would run with the same option.

pytask's own output is not shown while ``dagger inspect plan`` plans. If pytask stops
the plan
for a reason other than the errors listed under :ref:`definition_errors`,
for example because a step's input file is missing, ``dagger`` writes pytask's output to
standard error, followed by a line naming pytask's exit code, and exits with status 1.

.. _showing_a_definition:

Showing what a definition compiled to
-------------------------------------

.. code-block:: console

   $ dagger inspect steps -c pipeline.py

``dagger inspect steps`` prints what each step reads, writes and runs, without running
anything
or writing anything. Like ``dagger inspect plan``, it exits with status 2 if the pipeline's
root cannot be written, if a step is added before a step it depends on, or if steps
depend on each other in a cycle, with the message a preview gives. Each step is a block
of labeled lines, in the order the definition adds the steps: the step's name and kind,
and its env if it has one; one ``input`` or ``output`` line per file; and a ``runs``
line with the step's whole shell command, or, for a python step, a ``calls`` line with
the function it calls. An input or output line gives the file's name and, for a file
that the pipeline knows (an output of a step method or a root input), its file key and
absolute path; a run directory is shown as ``run directory '<key>' at <path>``. Any
other file, such as a notebook's source or an output of a task added with
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task`, is shown by its path as the
step gives it, and a node that is not a file by its name. Each further line of a command
is on its own line below, indented to the same column; a command step's command starts
with the line that ``dagger`` adds to create the directories of its outputs.
``dagger inspect steps -c pipeline.py STEP...`` prints only the named steps.

This is the output for the command example's own ``pipeline.py``, the definition shown
in :ref:`command_steps`, not the example in :ref:`pipeline_definitions`. Run from that example's
directory, ``dagger inspect steps -c pipeline.py adults`` prints::

   Step 'adults' (command step, env /home/user/miniconda3/envs/model)
     input  script: 'select_adults.py' at /home/user/model/select_adults.py
     input  population: 'population.csv' at /home/user/model/output/example/population.csv
     output adults: 'adults.csv' at /home/user/model/output/example/adults.csv
     runs   mkdir -p /home/user/model/output/example || exit $?
            python /home/user/model/select_adults.py /home/user/model/output/example/population.csv /home/user/model/output/example/adults.csv


.. _drawing_a_graph:

Drawing a pipeline's graph
--------------------------

.. code-block:: console

   $ dagger inspect graph -c pipeline.py graph.mmd

``dagger inspect graph`` draws the definition's steps and the files between them to the
file it
is given, without running anything. The file is the only thing it writes, and, as for
``dagger inspect steps``, it exits with status 2, and writes nothing, if the pipeline's root
cannot be written, if a step is added before a step it depends on, or if steps depend on
each other in a cycle. The graph has a node for each step, labeled with its name and
kind, and a node for each root input that a step reads and for each output that no step
reads, labeled with its file key. There is one edge from a step to each step that reads
files it writes, labeled with the keys of those files. The edges from root inputs and to
final outputs have no label, because their nodes carry the keys. A file that a step
reads but that is neither written by a step nor a root input, such as a notebook's
source, is left out.

The file's extension picks the format. ``.mmd`` writes Mermaid text, which GitHub, VS
Code's Markdown preview and JupyterLab draw as a picture, and ``.md`` writes the same text
in a Markdown code block. ``.dot`` or ``.gv`` writes Graphviz DOT text. ``.svg``, ``.png``
and ``.pdf`` write an image and need `Graphviz <https://graphviz.org/download/>`_
installed, with its ``dot`` program on ``PATH``. Graphviz is not a Python package, so an
environment built with ``uv`` or ``pip`` does not have it. Without it, ``dagger`` refuses
these extensions and names the formats that work. If ``dot`` fails, no file is written.
From Python,
:func:`~vivarium.dagger.frontend.drawing.graph` does the same for a ``Pipeline``.

For the example in :ref:`pipeline_definitions`, ``graph.mmd`` holds::

   flowchart LR
     s0["population<br/>python step"]
     s1["adults<br/>python step"]
     s2["summary<br/>python step"]
     o0[/"summary.csv"/]
     s0 -->|"population.parquet"| s1
     s1 -->|"adults.parquet"| s2
     s2 --> o0
