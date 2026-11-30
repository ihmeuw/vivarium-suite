"""Fixtures shared by the frontend tests."""

import importlib
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import pytest

from tests.frontend.notebooks import isolated_jupyter_dirs

ImportFrom = Callable[[Path, str], ModuleType]
"""The type of the ``import_from`` fixture, which imports the named module from a
directory that it puts first on sys.path."""


@pytest.fixture
def jupyter_dirs(tmp_path: Path) -> Iterator[None]:
    """Point IPython and Jupyter at empty directories, so no kernel reads or writes HOME."""
    with isolated_jupyter_dirs(tmp_path / "jupyter"):
        yield


@pytest.fixture
def import_from(monkeypatch: pytest.MonkeyPatch) -> Iterator[ImportFrom]:
    """Return a function that imports a module from a directory put first on sys.path.

    Every module imported from such a directory is removed from sys.modules after the
    test, so tests do not share modules, and no bytecode is written next to the files.
    """
    directories: list[Path] = []
    monkeypatch.setattr(sys, "dont_write_bytecode", True)

    def import_module(directory: Path, name: str) -> ModuleType:
        monkeypatch.syspath_prepend(str(directory))
        directories.append(directory.resolve())
        return importlib.import_module(name)

    yield import_module
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if not isinstance(file, str):
            continue
        if any(Path(file).resolve().is_relative_to(directory) for directory in directories):
            del sys.modules[name]
