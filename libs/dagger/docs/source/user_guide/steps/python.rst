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
shows only ``step 'population' would run first``, because this example names no
repository root, so ``population`` runs on every build (see :ref:`python_step_code`).

A step with one output is named after its key by default. A step with more than one
output has no default name, so pass ``name=``. An output name must be a valid Python
identifier, must not be a Python keyword or one of the reserved names ``__code_id__``,
``__command__``, ``__executed__``, ``__notebook__``, ``__output__``, ``__parameters__``
and ``__script__``, and must not be
the name of one of the step's inputs. These rules, and the rules for each key, are
checked when the step is added, before any of its keys is registered.

If the function returns something other than a dict, a dict with a missing or extra
name, or a value that is not a DataFrame, the step fails and nothing is saved. The
message names the function and the output names:

.. code-block:: text

   Step 'split' failed: ValueError: Python step target split_by_age returned a dict whose keys do not match its output names: the output 'children' is missing. The output names are 'adults' and 'children'.

.. _python_step_code:

What a Python step's code is
----------------------------

A Python step is skipped when its code, the files that it declares and its parameters are
unchanged since it last succeeded. A Python step's code identity is the set of first-party
files that its function's module
imports, directly or through other files, each with a hash of its code, together with
any data file whose path one of those modules passes to a function while it is imported,
such as ``open`` or ``pandas.read_csv``, when the path is built from the module's own
location. ``dagger`` computes such a path only from ``__file__`` and string literals with
``/``, ``.parent``, ``.parents[n]``, ``.joinpath()``, ``.resolve()``, ``.absolute()``,
``Path()``, ``PurePath()``, ``os.path.join()``, ``os.path.dirname()``, ``str()`` and
``os.fspath()``, through module-level names assigned once. A data file read only inside a
function, even one that runs at import, is not part of it. A call that writes a file, such
as ``open(path, "w")``, is not a read. The files are read, not imported. A comment or a
formatting edit does not change the hash, and a code edit to any listed file puts the
step out of date. The identity also names the function, so pointing a step at another
function puts it out of date.

First-party code is code under the pipeline's repository root and the source of any
editable install in the environment ``dagger`` runs in. Name the top directory of the
repository that holds the pipeline's code when you make the pipeline, for a definition in
the repository's top directory:

.. code-block:: python

   pipeline = Pipeline(output_root, "baseline", repository_root=Path(__file__).parent)

Without a repository root, only editable installs are first-party. ``dagger`` cannot
follow a step's code, and the step runs on every build, when its function is not in
first-party code,
when its code imports a file that is neither first-party nor installed, when its code
builds a data path from its own location that leads outside the first-party code, when a
first-party package that it imports with ``*`` has an ``__all__`` that is not a literal
list or tuple of strings, when two different files would get the same name, or when a
first-party file cannot be read. So does a step whose function is not a plain function at
a module's top level, such as a lambda, a closure or a callable object, or a function that
is wrapped after it was defined, such as ``step = cached(lib.make)``. A decorator applied
where the function is defined, ``@cached`` with ``functools.wraps``, keeps the identity.

Installed packages are not part of the code identity, so upgrading a package such as
``pandas`` does not put a step out of date; force the steps that depend on it (see
:ref:`forcing_a_step`).

.. _constructs:

Some code cannot be followed by reading it. A step runs on every build when a file of its
code under the repository root holds one of these constructs:

- A process start: a call into ``subprocess``, or of ``os.system``, ``os.popen``, or an
  ``os.exec*``, ``os.spawn*`` or ``os.posix_spawn*`` function.
- Code that is not written in the file: a call of ``exec`` or ``eval``, also as
  ``builtins.exec`` and ``builtins.eval``, or of ``importlib.import_module`` or
  ``__import__`` with a name that is not a literal absolute name. A literal absolute name,
  as in ``importlib.import_module("pkg.mod")``, is followed as an import.
- A change to ``sys.path``: a method call that changes it, an assignment to it or into
  it, or a deletion such as ``del sys.path[0]``.
- A file read while the file is imported, through ``open()``, ``io.open()``,
  ``codecs.open()`` or ``Path.open()``, or an ``.open()``, ``.read_text()`` or
  ``.read_bytes()`` method, whose path ``dagger`` does not compute from the file's own
  ``__file__``, such as ``open("table.csv")``, an f-string, an unknown name or an
  ``importlib.resources`` path. The path is an open function's first positional argument
  or ``file=``, or a method's receiver. An ``.open()`` method is also followed when its
  first positional argument, as in ``gzip.open(HERE / "f.gz")``, or an argument of a
  receiver that is a call, as in ``zipfile.ZipFile(HERE / "d.zip").open("data.csv")``, is
  computed from ``__file__``. A call whose mode only writes, such as ``open(path, "w")``,
  is not a read.
- A file that the Python that runs ``dagger`` cannot parse.
- An import of a simulation builder: ``Simulation``, ``InteractiveContext``,
  ``SimulationContext`` or ``run_simulation`` from a module whose top-level name starts
  with ``vivarium``, or an import of ``vivarium.interactive``.

A name imported from one of these modules, such as ``run`` after ``from subprocess import
run``, and an alias of the module, such as ``sp`` after ``import subprocess as sp``, count
the same as the full name. A construct counts wherever it is in the file, also inside a
function that the step does not call, except a file read, which counts only in code that
runs when the file is imported. Code under ``if TYPE_CHECKING:`` does not count, and
neither does code in the ``if __name__ == "__main__":`` block of a file other than the one
that holds the step's function. Only files under the repository root count: the same
construct in an editable install outside the repository root does not make the step run,
and a file there that cannot be parsed is listed by the hash of its bytes, with no imports
followed from it.

``dagger`` reads the whole of the step's code first. ``dagger inspect plan`` then shows
the first construct, by file name and then by line, in parentheses at the end of the
step's code reason, with the file, the line and what the line does:

.. code-block:: text

   run  adults: code of 'adults' changed (steps/adults.py:12: starts a process)

``dagger`` does not see a process that installed code starts, or a file that a function
reads while the step runs.

``dagger`` reads a step's code from the files, not from the running process. In a Python
process that builds a pipeline more than once, such as a notebook kernel that calls
:func:`~vivarium.dagger.frontend.execution.run` twice, restart the process after you edit
code that a step imports. Without a restart, the next build runs the step with the module
that the process had already imported and records the step as up to date for the edited
file, and later builds skip the step although its output came from the old code. ``dagger
run`` starts a new process for each build, and a step that runs through Jobmon imports its
code on the compute node, so neither is affected.

A file that a module writes while it is imported counts as a file that it reads, unless it
is written with ``open()`` and a mode that writes, ``write_text()`` or ``write_bytes()``. A
module that calls ``DataFrame.to_csv()`` or ``gzip.open(path, "wb")`` at import, with a path
built from its own location, has that file in its code identity, so a change to the
file's bytes makes the step run again.
