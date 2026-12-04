.. _python_steps:

============
Python steps
============

:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_python_step` adds a step that
calls a Python function in the pipeline's own process. :ref:`pipeline_definitions` shows
an example.

What a Python step writes
-------------------------

A Python step's function returns a pandas DataFrame, and the step saves it at its
output key in the format that the key's suffix names, ``.parquet`` or ``.csv``. A key
with another suffix is refused when the step is added. A ``.csv`` file does not keep
the DataFrame's index, and a ``.parquet`` file does. To keep an index in a CSV file,
call ``reset_index()`` in the function before it returns.

A Python step writes only tables. For a file of another kind, such as an HDF artifact
or a figure, use a command step that runs a script (see :ref:`command_steps`)
or a notebook step (see :ref:`notebook_steps`).

Steps with several outputs
--------------------------

A Python step can write more than one file. Pass ``outputs`` a mapping of output names
to file keys, and have the function return a dict with exactly those names, each mapped
to a DataFrame. Each DataFrame is saved at its key in the format that the key's suffix
names, ``.parquet`` or ``.csv``, so one step can write files in both formats. In this
example, ``split`` writes the children's rows to a CSV file and the adults' rows to a
Parquet file, and ``summary`` reads only the Parquet file:

.. literalinclude:: ../../../../tests/frontend/several_outputs_example/pipeline.py
   :language: python
   :caption: pipeline.py

Every key in the mapping is an output of the step. A later step reads one of them by
naming its key in ``inputs``, as ``summary`` does with ``adults.parquet``. Each output
is a separate file, so a ``dagger inspect plan`` reason about one output names it by its
key, such as ``file 'children.csv' is missing``. In this example the line for ``split``
shows only ``step 'population' would run first``, because in the alpha ``population``
runs on every build.

A step with one output is named after its key by default. A step with more than one
output has no default name, so pass ``name=``. An output name must be a valid Python
identifier, must not be a Python keyword or one of the reserved names ``__code_id__``,
``__command__``, ``__executed__``, ``__notebook__`` and ``__output__``, and must not be
the name of one of the step's inputs. These rules, and the rules for each key, are
checked when the step is added, before any of its keys is registered.

If the function returns something other than a dict, a dict with a missing or extra
name, or a value that is not a DataFrame, the step fails and nothing is saved. The
message names the function and the output names:

.. code-block:: text

   Step 'split' failed: ValueError: Python step target split_by_age returned a dict whose keys do not match its output names: the output 'children' is missing. The output names are 'adults' and 'children'.
