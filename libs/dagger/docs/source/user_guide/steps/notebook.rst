.. _notebook_steps:

==============
Notebook steps
==============

:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_notebook_step` adds a step that
runs a Jupyter notebook with papermill in the environment named by ``env``. Use it when
the work is already a notebook, or when you want to keep the notebook with the outputs
of every cell as a record of the run.

This example puts a notebook step after a Python step. The ``population`` step writes a
table, and ``summary`` runs ``summarize.ipynb`` on it:

.. literalinclude:: ../../../../tests/frontend/notebook_example/pipeline.py
   :language: python
   :caption: pipeline.py

The notebook, ``summarize.ipynb``, is in the same directory. Its first cell has the tag
``parameters``:

.. code-block:: python

   population = None
   summary = None
   excluded_age_group = "0-14"

Its second cell sums the rows that are not in the excluded age group:

.. code-block:: python

   import pandas as pd

   frame = pd.read_csv(population)
   kept = frame[frame["age_group"] != excluded_age_group]
   pd.DataFrame({"adults": [kept["count"].sum()]}).to_csv(summary, index=False)

It runs like any other definition:

.. code-block:: text

   dagger inspect plan -c pipeline.py
   dagger run -c pipeline.py --local

``inputs``, ``outputs`` and ``parameters`` map the names of notebook parameters to
values. In ``inputs`` and ``outputs`` each value is a file key, and the notebook gets
the absolute path of that file as a ``str``. The notebook reads and writes those paths
itself. ``parameters`` gives scalar values: a ``str``, a real number, a ``bool`` or
``None``. Each keeps its Python type, so the string ``"123"`` stays a string. Give the
notebook a file through ``inputs``, so that the step runs after the step that writes the
file. A name can be in only one of the three mappings. The notebook runs with its own
directory as the working directory.

Every name that the step passes must be assigned at the top level of the notebook's
first cell tagged ``parameters``, by a plain assignment such as ``population = None`` or
an annotated one such as ``population: str``. papermill puts the values that the step
passes in a new cell after that cell, so the notebook's own values are the defaults when
you run it by hand. Assignments in loops, in conditions or through ``globals()`` are not
counted. The cell must be a code cell that is valid Python, so keep magics and shell
commands in a later cell. A notebook with no cell tagged ``parameters`` takes no names.
The step checks this when it is added, so a misspelled name stops the definition before
any step runs. The error names the step, the notebook and each name that the cell does
not assign, with the closest name that it does assign (see
:ref:`definition_errors`).

``executed`` is the file key of the executed notebook, which must end in ``.ipynb``. It
is an output of the step, and the step is named after it unless you give ``name=``. It
holds the outputs of every cell that ran. The step removes the executed notebook of an
earlier run before the notebook starts, so an executed notebook found after a failure is
always from the run that failed. The step does not remove the other outputs of an
earlier run, so the notebook must write every output on every run. ``dagger`` creates
the directory of each output, and of the executed notebook, before the notebook runs.

``env`` names the environment that the notebook runs in, as a conda env
or venv name or the path to its prefix, and it is checked when the pipeline is built or
planned. That environment must have ``papermill`` and ``ipykernel`` installed; the
environment that ``dagger`` runs in needs neither. The notebook always runs on the
Python of ``env``: the step makes a temporary Jupyter kernel for it, and the kernel that
the notebook's metadata names is not used. Without ``env``, the step uses the
environment that ``dagger`` runs in, which the example names as ``sys.prefix``; that
environment must then have ``papermill`` and ``ipykernel``.

A notebook step runs on every build, because ``dagger`` does not follow the code that a
notebook runs (see :ref:`what_the_alpha_does`). ``resources=`` sets the step's compute resources for a run
through Jobmon, as for the other steps (see :ref:`compute_resources`).

When the notebook raises an error, the step fails, and ``dagger``'s line for it names
the notebook, the error, the cell, and the path of the executed notebook, which has the
error's traceback. :ref:`when_a_step_fails` shows an example and describes a notebook that
stops before it records an error.
