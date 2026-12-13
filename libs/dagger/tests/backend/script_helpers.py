"""Make a second virtual environment, and a python that counts how often it starts.

The tests of script steps in the backend and in the frontend use this module.
"""

import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ENV_MODULE = "dagger_script_env_only"
"""A module that is installed only in the environment of :func:`make_environment`."""

ENV_EDITABLE = "dagger_script_env_editable"
"""A module that only that environment installs, editable, from a source directory."""


@dataclass(frozen=True)
class Environment:
    """A virtual environment that is not the one the tests run in."""

    prefix: Path
    """The environment's resolved prefix directory."""
    python: Path
    """The environment's ``bin/python``."""
    site: Path
    """The environment's ``site-packages`` directory, which holds :data:`ENV_MODULE`."""
    editable: Path
    """The source file of :data:`ENV_EDITABLE`, outside the environment."""


def make_environment(base: Path) -> Environment:
    """Make a virtual environment under ``base`` with :data:`ENV_MODULE` and :data:`ENV_EDITABLE`.

    The environment has no pip, so making it needs no network. The editable module is
    installed in compat mode: a ``.pth`` file in ``site-packages`` adds its source
    directory, ``<base>/source``, to the search path.
    """
    prefix = base.resolve() / "env"
    command = [sys.executable, "-m", "venv", "--without-pip", str(prefix)]
    subprocess.run(command, check=True, timeout=120)
    [site] = prefix.glob("lib/python*/site-packages")
    (site / f"{ENV_MODULE}.py").write_text("VALUE = 1\n")
    source = base.resolve() / "source"
    source.mkdir()
    editable = source / f"{ENV_EDITABLE}.py"
    editable.write_text("VALUE = 1\n")
    (site / f"__editable__.{ENV_EDITABLE}-0.1.pth").write_text(f"{source}\n")
    return Environment(prefix, prefix / "bin" / "python", site, editable)


def counting_python(path: Path, log: Path) -> Path:
    """Write at ``path`` a python that appends a line to ``log`` when it is asked a question.

    A start counts when its first argument is ``-c``, as for the question about its
    paths, so a start that runs a script is not counted. It then runs the Python of the
    tests with its arguments. Returns ``path``.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = -c ]; then echo started >> {shlex.quote(str(log))}; fi\n'
        f'exec {shlex.quote(sys.executable)} "$@"\n'
    )
    path.chmod(0o755)
    return path


def starts(log: Path) -> int:
    """Return how often a python of :func:`counting_python` with ``log`` was asked."""
    return len(log.read_text().splitlines()) if log.exists() else 0
