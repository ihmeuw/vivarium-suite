.. _pipeline_definitions:

====================
Pipeline definitions
====================

A pipeline definition is a Python file or module with a function that takes no
arguments and returns a :class:`~vivarium.dagger.frontend.builder.Pipeline`. The
function is named ``pipeline`` unless you name another one. Every command takes the
definition with ``-c``, in one of these forms::

    path/to/file.py
    path/to/file.py:function
    package.module
    package.module:function

``dagger`` imports the definition and calls the function. Loading a definition builds
nothing and writes no state, so the function should only add steps: it should not
read large data or start work itself. A file is imported as a top-level module named
by its stem, with its directory added to the front of ``sys.path``. A definition inside
a package should be named by its dotted module name, because a file loaded by path
cannot use relative imports. Keep a file's name distinct from the modules it imports;
``dagger`` refuses a file whose stem is the name of a module that is already imported,
such as ``pytask.py``.

A file path works from any directory. A dotted module name must be importable where
``dagger`` runs: its package installed (for example with ``pip install -e .``) or its
directory on ``PYTHONPATH``. ``dagger`` does not add the current directory to
``sys.path``.

A definition makes a :class:`~vivarium.dagger.frontend.builder.Pipeline` with an output
root and a run name, adds each step to it with a method such as
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_python_step`, and returns the
pipeline. Add a step after the steps that produce the files it reads. A step
reads a file that no step produces through the pipeline's root inputs (see
:doc:`root_inputs`). A step's outputs go under ``<output root>/<run name>``: an output
key is a path relative to that directory, and a step whose output would land outside it
(with ``..``, an absolute path outside it, or a symbolic link to another place), inside
another step's output, or on a root input or a folder that holds one is refused when it
is added. A file outside the run is a root input. The
pipeline's root, the directory that holds its pytask state, is
``<output root>/.dagger/<run name>``, so two runs under one output root whose run names
name different directories, neither inside the other, keep separate state. The state is
pytask's configuration file, its lockfile ``pytask.lock``, and its caches of file hashes
and of step runtimes; a build through Jobmon adds the run lock ``run.lock`` and
``.pytask/jobmon``; ``dagger`` writes no
``pytask.sqlite3``. Pass
``state=`` to the ``Pipeline`` to put the root somewhere else; it must be an absolute
path, so that the state does not depend on the directory ``dagger`` is run from. Building
the output root from the definition file's own location, as the example below does, keeps
the outputs and the state next to the definition. Pass ``repository_root=`` to name the
top directory of the repository that holds the pipeline's code; ``dagger`` needs it to
tell whether a step's code changed, and so whether the step can be skipped (see
:ref:`python_step_code`).

The run's output directory, ``<output root>/<run name>``, can be a symbolic link to a
directory inside the output root. A ``Pipeline`` whose run directory a symbolic link puts
outside the output root, or in ``<output root>/.dagger``, is refused when it is made, and
so is one whose ``.dagger`` is a link to its run's output directory. ``dagger`` does not
check a link from one run's output directory to another's, a ``.dagger`` that is a link
to a directory inside a run's output directory, run names that name one directory
(``run1`` and ``./run1``), or nested run names (``a`` and ``a/b``). Avoid these, because
two runs would then share an output directory or state, one run would write inside the
other's output directory, or a run's outputs would hold the state of every run.

Write a definition with the step methods. The lower layer under them,
:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_task`, adds a task that was compiled
with a step function directly or built by hand, and ``dagger inspect plan`` names each
output
of such a task, and each input whose file key the pipeline does not know, by path. Such a
task is built from objects of the backend package, ``vivarium.dagger.backend``
(:class:`~vivarium.dagger.backend.task.Task` and the node functions of
:mod:`~vivarium.dagger.backend.nodes`), and its outputs are not checked to be inside the
run's output directory. A definition that uses only the step methods imports nothing
from the backend.

This example has three steps in a chain. The ``population`` step writes a table,
``adults`` reads it, and ``summary`` reads the output of ``adults``. Everything a
definition written with the step methods needs is imported from
``vivarium.dagger.frontend``:

.. literalinclude:: ../../../tests/frontend/pipeline_example/pipeline.py
   :language: python
   :caption: pipeline.py

The commands on the pages :ref:`inspecting_a_pipeline`, :ref:`running_a_pipeline` and
:ref:`running_through_jobmon` are run from the directory that holds ``pipeline.py``, in
the order shown. The library's tests run each of them on a copy of this file, so the pages and the
code cannot drift apart. The tests run the command that goes through Jobmon with a
stand-in for Jobmon that runs each step in its own process, as a compute node would.
