"""
===============
Vivarium Dagger
===============

Build and run multi-step data pipelines. A pipeline definition is a Python
``Pipeline`` whose steps declare the files they read and write; pytask runs the steps
in order, in this process or on the cluster through Jobmon. A build skips a step whose
code, declared files and parameters are unchanged. The ``dagger`` CLI also runs the steps
that a YAML config defines as one Jobmon workflow.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("vivarium-dagger")
except PackageNotFoundError:
    __version__ = "0.0.0+not-installed"
