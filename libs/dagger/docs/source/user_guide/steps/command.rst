.. _command_steps:

========================
Steps that run a command
========================

:meth:`~vivarium.dagger.frontend.builder.Pipeline.add_command_step` adds a step that runs a
shell command. Use it when the step needs another environment than the pipeline's, or
when the work is already a command-line tool or a script. A Python step always runs in
the pipeline's own process, so it cannot use another environment. For any other step,
use :meth:`~vivarium.dagger.frontend.builder.Pipeline.add_python_step`.

This example puts a command step between two Python steps. The ``population`` step
writes a table, ``adults`` runs a script on it, and ``summary`` reads the script's
output:

.. literalinclude:: ../../../../tests/frontend/command_example/pipeline.py
   :language: python
   :caption: pipeline.py

The script, ``select_adults.py``, is in the same directory:

.. literalinclude:: ../../../../tests/frontend/command_example/select_adults.py
   :language: python
   :caption: select_adults.py

It runs like any other definition:

.. code-block:: text

   dagger inspect plan -c pipeline.py
   dagger run -c pipeline.py --local

``inputs`` and ``outputs`` map names to file keys. Each ``{name}`` in the command is
replaced by the absolute path of the input or output of that name, quoted for the
shell, so do not put quotes around a placeholder. The placeholders follow Python's
:meth:`str.format`, so a literal brace in the command must be doubled: write the shell
variable ``${VAR}`` as ``${{VAR}}``, and the ``awk`` program ``'{print $1}'`` as
``'{{print $1}}'``. A placeholder that is not an input or output name, a parameter name
or ``{__script__}`` (see below) is refused when
the definition is loaded, with the valid names and, when one is close, the closest one.
The command does not have to use every input and output name. An input that it does not
name still runs the step after the input's producer and puts the step out of date when
the input changes.

The command runs under bash with ``pipefail`` set (``/bin/bash -o pipefail -c``), both
with ``--local`` and on a compute node. In a pipe ``a | b``, the step fails when ``a``
fails, as well as when ``b`` fails. A pipe that ends before its left side does fails
too: in ``producer | head -1``, ``producer`` can exit with status 141 (SIGPIPE) once
``head`` has stopped reading. Do not answer a tool's prompts with ``yes y | tool``,
because ``yes`` never stops by itself and the step always fails. Write to a new, empty
output directory so that the tool has nothing to ask, or use the tool's
non-interactive option. Bash reads the file that ``BASH_ENV`` names before it runs the
command, so a ``BASH_ENV`` in the environment that runs ``dagger`` applies to every
step.

``env`` names the environment whose ``bin`` directories go first on ``PATH`` while the
command runs, for every part of a command such as ``a && b``. It is a conda env or venv
name, or the path to its prefix, and it is checked when the pipeline is built or
planned. In a model, ``env`` names the other environment the step needs. The example
uses ``sys.prefix``, the pipeline's own environment, so that it runs anywhere. Without
``env``, the command runs with the ``PATH`` of the process that runs it, and the two
kinds of run differ. A local run uses the ``dagger`` process's ``PATH`` as it is. A run
through Jobmon uses the compute node's ``PATH`` with the ``bin`` directory of the
environment ``dagger`` runs in put first, so that the command finds that environment's
``python`` before the node's. Name the environment whenever the command needs a tool
from a particular one, so that both kinds of run find the same tool.

When the command runs a Python script, name the script with ``script=``, as a path
relative to the pipeline's ``repository_root``, as the example does with
``select_adults.py``. The command must then contain
``{__script__}``, which ``dagger`` replaces with the script's absolute path; a step with
``script=`` whose command does not contain it is refused.
The script is not an input, so do not declare it as a root input. ``__script__`` cannot
be the name of an input, an output or a parameter.

``parameters=`` gives a step that has a script its other values. Each one is a string,
an integer, a float, a boolean or ``None``, and replaces the ``{name}`` of its name in
the command, quoted for the shell. A value is written with ``str()``, so ``None``,
``True`` and ``False`` appear as those words, and an empty string as an empty argument:

.. code-block:: python

   pipeline.add_command_step(
       "python {__script__} {draws} {fit} --location {location} --knots {knots}",
       script="scripts/fit_model.py",
       inputs={"draws": "draws"},
       outputs={"fit": "fit"},
       parameters={"location": "Kenya", "knots": 5},
   )

The command must name every parameter, and a parameter cannot have the name of an input
or an output.

A step that names its script is skipped when it is up to date. ``dagger`` follows the
script's imports as
it follows those of a Python step's function (see :ref:`python_step_code`), with the
script's own directory first on
the search path. The step is out of date, and runs again, when one of these changes:

- the code of the script, or of a first-party file that it imports;
- the command as you wrote it, with its placeholders;
- the value of a parameter;
- ``env``, as you wrote it;
- an input file, or which file an input or an output is.

A changed comment in the script does not make the step run again, and neither does
another checkout path or output root. When the step has an ``env``, ``dagger`` asks that
environment's ``python`` for its search path and follows the imports there. If that
``python`` cannot be started, or the script holds one of
:ref:`the constructs <constructs>` that ``dagger`` cannot follow, such as a process
start, the step runs on every build and ``dagger inspect plan`` gives the cause. A changed
package in the step's environment does not make the step run again.

The script's own ``if __name__ == "__main__":`` block counts as code that runs when the
file is imported. A script that opens an input file directly in that block therefore runs
on every build, so open the files inside a function, as ``select_adults.py`` does.

``dagger`` follows only the named script and the first-party modules that it imports.
Code that the command runs in any other way, such as a second script named in the
command, ``python -m`` or a shell pipeline, is not followed, and an edit to it does not
make the step run. Give such a step no ``script=``, so that it runs on every build, or
make it a Python step.

A command step with no script runs on every build, because ``dagger`` cannot tell
whether the code that it runs changed.

Before the command runs, ``dagger`` creates the directory of each output. Outputs from
an earlier run are not removed first, so the command must write every output on every
run; an output left by an earlier run counts as written.

When the command exits with a status other than 0, the step fails, and ``dagger``'s
line for it gives the status, or the signal that stopped the command:

.. code-block:: text

   Step 'adults' failed: the command exited with status 1; its output is in pytask's report for the step.

The command and its output are in pytask's report for the step.
