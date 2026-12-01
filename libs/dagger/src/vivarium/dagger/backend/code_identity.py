"""The code part of a step's identity: the first-party files that the step imports.

A step's code part is the set of first-party files that its starting point imports,
directly or through other files, each with a hash of its code. The import analysis
reads the files and imports nothing. It follows every ``import`` statement at any depth,
including imports inside functions and class bodies, but not imports under
``if TYPE_CHECKING:`` and not imports inside the ``if __name__ == "__main__":`` block of
a file other than the starting point.

Each imported name is resolved as the interpreter resolves it. The directories of the
search path are tried first, in order, and an editable finder's ``MAPPING`` (see below)
is used only for a name that the search path does not find, because setuptools adds its
finder after the path finder. A package whose ``__init__.py`` assigns ``__path__`` from
``pkgutil.extend_path(__path__, __name__)``, spelled as ``pkgutil.extend_path`` after
``import pkgutil``, as ``extend_path`` after ``from pkgutil import extend_path`` (either
with any alias), or as ``__import__("pkgutil").extend_path``, or that calls
``pkg_resources.declare_namespace(__name__)``, spelled as
``pkg_resources.declare_namespace`` after ``import pkg_resources``, as
``declare_namespace`` after ``from pkg_resources import declare_namespace`` (either with
any alias), or as ``__import__("pkg_resources").declare_namespace``, has its submodules
resolved in its own directory and then in each ``<entry>/<package name>`` directory that
the path finder finds a package portion in, for each entry of the search path in order,
as ``extend_path`` makes its ``__path__``. The ``vivarium`` package of this repository
is such a package, so ``vivarium.<lib>`` of an editable library resolves to that
library's source. Other ways to extend a package's ``__path__``, such as a
``__path__.append`` or a ``<dir>/<name>.pkg`` file, are not followed, so a submodule
that only they make importable is left out of the code part. A module that resolves to
a compiled extension or to a ``.pyc`` file without source is listed by the SHA-256 of its
bytes, so rebuilding it changes the code part.

A relative import is resolved as the absolute import it stands for. The name of the
package it imports from is computed from the importing file's dotted module name and the
import's level, and that name is resolved from the search path, so ``extend_path`` and
``declare_namespace`` portions and a ``MAPPING`` apply. A relative import that goes above
the top-level package, or one in a top-level module, adds nothing, as it fails when run.
The dotted module name of a file that an import loads is the name it is resolved by, and
that of the starting file is its given module name (see below). When a file's dotted name
is not known, as for a starting file whose module name is not given or not used, or a
file that such a relative import loads, its relative imports are resolved in the
directories above the file.

``from <package> import *`` loads each name of the package's ``__all__`` that is a
submodule on the package's path, as the other names of a from-import are. For a
first-party package, ``__all__`` is read only as a list or tuple of string literals that
is the one binding of ``__all__``, at the top level of the package's ``__init__.py``. A
package without ``__all__`` adds no submodule, as Python imports none, and a package
whose ``__all__`` is bound in any other way makes the code part not established.
``import *`` from an installed package adds nothing.

Importing the starting file also runs the ``__init__.py`` of each package that holds
it, so these are followed too. When the starting module's dotted name is given and the
search path resolves that name to the starting file, each package prefix of that name is
resolved as an absolute import. A pipeline file run by path puts its own directory first
on the search path, so the name cannot be found from the file's location alone. When the
name is not given, is ``__main__``, or resolves to another file, the starting file's
dotted module name is its path below the longest search-path directory that holds it,
and each package prefix of that name is resolved as an import resolves it. A parent
package found in another directory, such as a ``vivarium/__init__.py`` that
``extend_path`` shares, is followed, and an ``__init__.py`` that the import does not run
is not. For a starting file below no
search-path directory, the ``__init__.py`` of each directory above it is followed, up to
a search-path directory or the first directory without one.

First-party code is code in the pipeline's declared repository root, or in the source of
an editable install. An editable install is recognised in either of the two forms that
setuptools writes into a ``site-packages`` directory on the search path: a ``.pth`` file
that adds a source directory to the search path (compat mode), or an editable finder
module, ``__editable___*_finder.py``, whose literal ``MAPPING`` maps each package or
module name to its source, which an import of that name then resolves to. A ``MAPPING``
target that is a directory without ``__init__.py`` is a namespace package at that
directory. Neither form is imported or run. A file in an editable install's source is
named relative to the root of that source. For a ``.pth`` file the root is the directory
that it adds. For a ``MAPPING`` name whose dotted parts are the last components of its
target's resolved path, such as ``vivarium.dagger`` for ``/src/vivarium/dagger``, the root
is that path with those components removed (``/src``), so the two forms give one file the
same name; for any other ``MAPPING`` name the root is the directory that holds its target.
The scan of the ``site-packages`` directories for these files is kept for the process for
each search path, and is repeated only when the listing of one of those directories, the
content of a file it read, or whether a directory it checked exists has changed.
Code that the environment installs, including
anything under a ``site-packages`` or ``dist-packages`` directory or a virtual
environment inside the repository, is not first-party; it belongs to the environment
part of the identity, and the analysis stops there. The standard library and built-in
modules are installed code, and so is a file under a directory that the caller gives as
``installed``.

A module can add data files to the code part. The code that runs when a module is
imported is its top level, including the bodies of its classes but not the bodies of its
functions and lambdas. A call there adds a data file for each argument, positional or by
keyword, whose path the analysis computes, and a call of ``open()``, ``read_text()`` or
``read_bytes()`` adds the path that it is called on; the path must be built from the
module's own location, ``__file__``, and name an existing file. A first-party file is
added, an installed file adds nothing, and any other file makes the code part not
established. A read at import whose path is not computed from ``__file__`` is the ``read``
construct (see :data:`CONSTRUCTS`). So, with ``HERE = Path(__file__).parent``, each of ``open(HERE / "t.txt")``,
``pd.read_csv(HERE / "t.csv")``, ``np.load(HERE / "a.npy")``,
``yaml.safe_load(HERE / "c.yaml")``, ``json.load(open(HERE / "c.json"))`` and
``(HERE / "c.txt").read_text()`` adds its file.

A call that writes a file reads none. A mode writes a file when it is a string literal
that contains ``w``, ``a`` or ``x`` and not ``+``; a mode with ``+``, such as ``r+`` or
``w+``, also reads the file. A call of the function ``open()``, ``io.open()``,
``codecs.open()`` or ``Path.open()`` whose mode, its second positional argument or
``mode=``, writes adds no file, nor does any path within its arguments. The same holds
for an ``.open()`` method call whose mode, its first positional argument or ``mode=``,
writes, when it is called on a path: a call of ``Path()`` or ``PurePath()`` (also as
``pathlib.Path()`` and ``pathlib.PurePath()``), or an expression whose path is computed
from ``__file__``. An ``.open()`` method call on anything else, such as
``zipfile.ZipFile(HERE / "d.zip").open("data.csv")``, is not a write, so it and the
paths within it are read as in any other call. The path that ``write_text()`` or
``write_bytes()`` is called on adds no file. A data file is classified and named by its location, the absolute path as
computed, and hashed by the bytes of the file it leads to, so a symlink inside the
repository to a file outside every root is a first-party data file. The location is
compared with the repository root and the editable roots both as given and as resolved,
so a repository reached through a symlinked directory names its data files as it does
when it is given by its resolved path. A location outside every root is classified by
its resolved path instead, and a file that two paths lead to is listed once.

A path is computed from string literals,
``__file__``, the ``/`` operator, ``.parent``, ``.parents[<n>]``, ``Path()``,
``PurePath()`` (also as ``pathlib.Path()`` and ``pathlib.PurePath()``),
``os.path.join()``, ``.joinpath()``, ``os.path.dirname()``, ``str()``, ``os.fspath()``,
``os.path.abspath()``, ``os.path.realpath()``, ``os.path.normpath()``, ``.resolve()``,
``.absolute()``, and module-level names. Only bindings that run in module scope count:
those at the module's top level or nested, at any depth, in the blocks of its ``if``,
``elif``, ``else``, ``for``, ``while``, ``with``, ``try``, ``except``, ``finally`` and
``match`` statements, together with each name that a function or class declares
``global``. A parameter, and a binding inside a function, a lambda or a comprehension, do
not count. A name is used only when it has exactly one such binding and that binding is
a plain assignment ``NAME = ...`` or ``NAME: <type> = ...`` at the module's top level,
also as one target of ``A = B = ...``. A name with a second binding, or whose one binding
is of another kind, such as an augmented assignment, a ``for`` or ``with`` target,
``:=``, unpacking, an import, a ``def`` or ``class``, ``del``, or an assignment nested in
one of those blocks, is unknown, and so is ``__file__`` when the module binds it; a path
that uses an unknown name adds no data file. The value of each part of a module's path
expressions is kept while the module is analysed, so a chain of names that each use the
one before twice is computed in time linear in its length.

A Python file is hashed with :func:`~vivarium.dagger.backend.code_hash.python_code_hash`,
and a data file by its bytes. Each Python file content is read once per check of a node's
state, and parsed at most twice: once for its hash and once for its imports, each result
kept for the process. Each file is named by its path relative to the root that holds it,
so the same content in two checkouts at different paths gives the same code part.

The code part is not established when the starting point is installed code or is outside
every first-party root, when an import or a data path resolves to a file that is neither
first-party nor installed, when two different files would get the same name, or when a
first-party package that is imported with ``*`` has an ``__all__`` that is not a literal
list or tuple of strings. It is also not established when a file under the repository
root holds a construct that the analysis cannot follow; :data:`CONSTRUCTS` gives the
rules. A node whose state is not established makes its step run on every build.

"""

import ast
import hashlib
import json
import os
import subprocess
import sys
import sysconfig
import time
import uuid
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from importlib.machinery import (
    BYTECODE_SUFFIXES,
    EXTENSION_SUFFIXES,
    SOURCE_SUFFIXES,
    all_suffixes,
)
from pathlib import Path, PurePath
from typing import Any, Literal

from vivarium.dagger.backend.code_hash import (
    parse_source,
    python_code_hash,
    syntax_error_line,
)


@dataclass(frozen=True)
class CodePart:
    """The first-party files of a step's code part, or the reason it is not established."""

    files: Mapping[str, str]
    """Each first-party file's name, relative to the root that holds it, mapped to the
    digest of its code (a Python file) or of its bytes (a data file, a compiled extension
    or a ``.pyc`` file without source). Empty when the code part is not established."""
    reason: str | None = None
    """Why the code part is not established, naming the file that caused it, or ``None``
    when it is established."""

    @property
    def established(self) -> bool:
        """Whether the code part could be computed."""
        return self.reason is None


def code_part(
    start: Path | str,
    repository_root: Path | str | None,
    search_path: Sequence[str],
    *,
    module: str | None = None,
    installed: Sequence[str] = (),
) -> CodePart:
    """Return the code part of a step whose starting point is the Python file ``start``.

    Parameters
    ----------
    start
        The Python file the step's code starts in, such as the file of the module that
        defines a step's function. The starting file's own ``__main__`` block is followed.
    repository_root
        The pipeline's declared repository root, or ``None`` when the pipeline declares
        none; then only the directories of editable installs are first-party.
    search_path
        The directories that imports are resolved against, in order, as in
        :data:`sys.path`. Editable installs are recognised from the ``site-packages``
        directories on it, and entries that are not directories, such as an editable
        finder's path hook, are ignored.
    module
        The dotted name the starting file is imported by, such as a step function's
        ``__module__``. Its package prefixes give the packages whose ``__init__.py``
        importing the file runs, and it gives the package that the file's relative
        imports start from. It is not used when it is ``None`` or ``__main__``, or when
        the search path does not resolve it to ``start``; then the name is guessed from
        the longest search-path directory that holds ``start``.
    installed
        More directories whose files are installed code, such as the standard library
        and site directories of another interpreter (see :func:`interpreter_paths`).

    Returns
    -------
        The code part. It is not established when ``start`` is installed code or is
        outside every first-party root, or in the other cases that the module describes,
        such as an import that resolves to a file outside the first-party roots that is
        not installed code, or a construct of :data:`CONSTRUCTS` in a file under the
        repository root; the reason names the file.
    """
    start_path = os.path.abspath(start)
    given_root = None if repository_root is None else os.path.abspath(repository_root)
    root = None if repository_root is None else os.path.realpath(repository_root)
    directories = tuple(os.path.abspath(entry) for entry in search_path)
    limit = sys.get_int_max_str_digits()
    installed_directories = tuple(os.path.realpath(entry) for entry in installed)
    key = (start_path, given_root, root, directories, module, limit, installed_directories)
    memo: _Memo = {}
    cached = _analyses.get(key)
    if cached is not None and _unchanged(cached.listed, memo):
        return cached.part
    walk = _Walk(root, given_root, directories, memo, installed_directories)
    part = walk.run(start_path, module)
    if part.established:
        _analyses[key] = _Analysis(part, tuple(walk.listed))
    else:
        _analyses.pop(key, None)
    return part


@dataclass
class CodeIdentityNode:
    """A step's identity node, whose state is a hash of the step's code part and target.

    The node implements pytask's node protocol. Its state is computed from
    :func:`code_part` for the file ``start``, with the pipeline's ``repository_root`` and
    the build process's :data:`sys.path` unless ``search_first`` or ``interpreter``
    changes the search path (see below), together with ``target``, so a step that
    switches to another function of an unchanged module runs again. When the code part
    is not established, the state is a new string on every call, so the step runs on
    every build. The state is never ``None`` or empty, and :meth:`state` never raises.
    Within one process the code part of one starting point is analysed once for each
    content of the files it lists.

    With ``search_first``, that directory is put first on the search path. With an
    ``interpreter``, the search path and the installed directories are those that
    :func:`interpreter_paths` gives for it, not those of the build process. With
    ``interpreter_unknown``, the code part is not established, that text is the reason,
    and no interpreter is started.

    Two nodes with the same ``name``, ``start``, ``repository_root``, ``target``,
    ``module``, ``search_first``, ``interpreter`` and ``interpreter_unknown`` are equal.
    """

    name: str
    """Identifier of the node, unique within its task, such as ``"<step>::code"``."""
    start: Path
    """The resolved Python file the step's code starts in."""
    repository_root: Path | None = None
    """The pipeline's resolved repository root, or ``None`` when it declares none."""
    target: str | None = None
    """The import reference of the function the step calls, ``"module:qualname"``, or
    ``None`` for a node built without one."""
    attributes: dict[Any, Any] = field(default_factory=dict, compare=False)
    """pytask node attributes; unused, kept to satisfy the node protocol."""
    module: str | None = None
    """The dotted name the starting file is imported by, passed to :func:`code_part`, or
    ``None`` to guess it from the file's location."""
    search_first: Path | None = None
    """A directory put first on the search path, as Python puts a script's own directory
    there, or ``None`` for a step that is not a script."""
    interpreter: Path | None = None
    """The Python whose search path and installed directories the analysis uses (see
    :func:`interpreter_paths`), or ``None`` for the Python that runs the build. When that
    Python cannot be asked, the code part is not established."""
    interpreter_unknown: str | None = None
    """Why the step's Python is not known, such as the message for an environment that
    does not resolve, or ``None`` when it is known."""

    @property
    def signature(self) -> str:
        """Return a hash of the node's name, which is stable across processes."""
        return hashlib.sha256(self.name.encode()).hexdigest()

    def state(self) -> str:
        """Return a hash of the code part and target, or a new string if not established."""
        # A failed analysis makes the step run, rather than failing the build.
        try:
            part = self._code_part()
        except Exception:
            return _not_established()
        return _state(part, self.target) if part.established else _not_established()

    def _code_part(self) -> CodePart:
        """Return the code part of the node's starting file on the node's search path."""
        if self.interpreter_unknown is not None:
            return CodePart({}, self.interpreter_unknown)
        path = list(sys.path)
        installed: tuple[str, ...] = ()
        if self.interpreter is not None:
            paths = _ask_interpreter(os.fspath(self.interpreter))
            if isinstance(paths, str):
                reason = (
                    f"The interpreter {self.interpreter} could not be asked for its "
                    f"search path, so the imports of {self.start} cannot be followed: "
                    f"{paths}"
                )
                return CodePart({}, reason)
            path, installed = list(paths.search_path), paths.installed
        if self.search_first is not None:
            path.insert(0, str(self.search_first))
        return code_part(
            self.start, self.repository_root, path, module=self.module, installed=installed
        )

    def explain(self) -> tuple[str, ...]:
        """Return why the step runs on every build.

        Returns
        -------
            The reason the code part is not established, as one string, or an empty
            tuple when it is established. For a construct of :data:`CONSTRUCTS` the
            reason reads ``"<file>:<line>: <phrase>"``, with the file relative to the
            repository root. Never raises: an analysis that fails gives one reason that
            says so.
        """
        try:
            part = self._code_part()
        except Exception as error:
            return (
                f"The code of {self.start} could not be analysed "
                f"({type(error).__name__}: {error}).",
            )
        return () if part.reason is None else (part.reason,)

    def load(self, is_product: bool = False) -> "CodeIdentityNode":
        """Return the node itself; a step's function does not receive it."""
        return self

    def save(self, value: Any) -> None:
        """Refuse to save, since the node is read-only.

        Raises
        ------
        NotImplementedError
            Always.
        """
        raise NotImplementedError("A CodeIdentityNode is a dependency and cannot be saved.")


_Kind = Literal["process", "dynamic", "sys_path", "read", "parse", "simulation"]


@dataclass(frozen=True)
class InterpreterPaths:
    """The search path and the installed directories of one Python interpreter."""

    search_path: tuple[str, ...]
    """The interpreter's ``sys.path``, without its first entry when that is the empty
    string that stands for the script directory. With ``PYTHONSAFEPATH`` set there is no
    such entry, and none is dropped."""
    installed: tuple[str, ...]
    """The interpreter's resolved standard library and site directories, whose files
    are installed code."""


def interpreter_paths(python: Path | str) -> InterpreterPaths | None:
    """Return the search path and installed directories of the interpreter ``python``.

    The first answer of each path is kept for the life of the process, and later calls
    return it. An interpreter that gives no answer is asked again by the next call.

    Parameters
    ----------
    python
        The path of a Python executable.

    Returns
    -------
        The paths, or ``None`` if the interpreter cannot be started, does not answer
        within 30 seconds, or gives an answer that cannot be read. Never raises.
    """
    answer = _ask_interpreter(os.fspath(python))
    return answer if isinstance(answer, InterpreterPaths) else None


_PATHS_SNIPPET = """\
import sys
if sys.path[:1] == [""]:
    del sys.path[0]
import json, os, site, sysconfig
paths = sysconfig.get_paths()
found = [paths[key] for key in ("stdlib", "platstdlib") if key in paths]
found += site.getsitepackages()
if site.ENABLE_USER_SITE:
    found.append(site.getusersitepackages())
found += [os.path.realpath(each) for each in found]
answer = {"search_path": sys.path, "installed": list(dict.fromkeys(found))}
print(json.dumps(answer))
"""
"""The code that an interpreter runs to report its paths; standard library only.

With ``-c`` the current directory is first on ``sys.path`` as the empty string, so it is
removed before any module that a file there could replace is imported."""

_ASK_TIMEOUT = 30
"""How many seconds an interpreter has to report its paths."""

_interpreters: dict[str, InterpreterPaths] = {}
"""The paths that each interpreter reported, by its path; a failure is not kept."""


def _ask_interpreter(python: str) -> InterpreterPaths | str:
    """Return the paths that the interpreter at ``python`` reports, or why it gave none."""
    known = _interpreters.get(python)
    if known is not None:
        return known
    try:
        answer = subprocess.run(
            [python, "-c", _PATHS_SNIPPET],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=_ASK_TIMEOUT,
            check=True,
        )
        found = json.loads(answer.stdout)
        search_path, installed = found["search_path"], found["installed"]
        if not all(isinstance(each, str) for each in (*search_path, *installed)):
            return "its answer holds a path that is not a string"
        paths = InterpreterPaths(tuple(search_path), tuple(installed))
    except subprocess.TimeoutExpired:
        return f"no answer within {_ASK_TIMEOUT} s"
    except subprocess.CalledProcessError as error:
        tail = str(error.stderr or "").strip()[-300:]
        return f"exit status {error.returncode}: {tail}" if tail else str(error)
    except Exception as error:
        return f"{type(error).__name__}: {error}"
    _interpreters[python] = paths
    return paths


CONSTRUCTS: Mapping[_Kind, str] = {
    "process": "starts a process",
    "dynamic": "runs code that is not written in the file (exec, eval, or an import by a computed name)",
    "sys_path": "changes sys.path",
    "read": "reads a file at import whose path is not computed from the file's own location",
    "parse": "cannot be parsed by this interpreter",
    "simulation": "imports a simulation builder",
}
"""The constructs that the analysis cannot follow, each with the phrase its reason uses.

A file under the repository root that holds one makes the code part not established, so
the step runs on every build. The guide gives the rule of each kind (see
:ref:`the constructs <constructs>`).
"""

_INSTALLED_NAMES = frozenset({"site-packages", "dist-packages"})
"""Names of the directories that hold installed code."""

# Only this prefix marks a file outside the repository root; _visit relies on it.
_EDITABLE = "<editable>/"
"""The prefix of the name of a file in an editable install's source outside the repository."""

_OUTSIDE = "outside the repository root and the source of every editable install"

_BYTES = "bytes:"
"""The prefix of the digest of a file hashed by its bytes."""

_STATE_VERSION = "code-part-2"
"""The version of the canonical text that a node's state hashes."""

_RACY_NS = 2_000_000_000
"""How much older than its reading a file's last change must be for its stat to be trusted."""

_SOURCE = tuple(SOURCE_SUFFIXES)

_MODULE_SUFFIXES = (*EXTENSION_SUFFIXES, *SOURCE_SUFFIXES, *BYTECODE_SUFFIXES)
"""The suffixes of module files, in the order the path finder tries them."""

_PATH_READS = frozenset({"open", "read_text", "read_bytes"})
"""Path methods that open or read the file of the path they are called on."""

_PATH_WRITES = frozenset({"write_text", "write_bytes"})
"""Path methods that write the file of the path they are called on."""

_OPEN_FUNCTIONS = frozenset(
    {"open", "io.open", "codecs.open", "Path.open", "pathlib.Path.open"}
)
"""Functions whose second positional argument is the mode a file is opened with."""

_WRITE_MODES = frozenset("wax")
"""The mode characters that open a file for writing; with ``+`` the file is also read."""

_PATH_TYPES = frozenset({"Path", "pathlib.Path", "PurePath", "pathlib.PurePath"})

_SAME_PATH_CALLS = frozenset(
    {"str", "os.fspath", "os.path.abspath", "os.path.realpath", "os.path.normpath"}
)
"""Calls that return the path their one argument names."""

_IMPORT_CALLS = frozenset({"__import__", "importlib.import_module"})

_PROCESS_CALLS = (
    "subprocess.",
    "os.system",
    "os.popen",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
)
"""The prefixes of the dotted names of the calls that start a process."""

_DYNAMIC_CALLS = frozenset({"exec", "eval", "builtins.exec", "builtins.eval"})

_PATH_CHANGES = frozenset(
    {"append", "insert", "extend", "remove", "pop", "clear", "sort", "reverse"}
)
"""The list methods that change ``sys.path``."""

_BUILDERS = frozenset(
    {"Simulation", "InteractiveContext", "SimulationContext", "run_simulation"}
)
"""The names of the simulation builders that a ``vivarium*`` module exports."""

_MAX_DEPTH = 32
"""The deepest path expression that is computed."""

_Memo = dict[str, tuple[tuple[int, ...], str, bytes]]
"""The stat, SHA-256 and bytes of each Python file read during one call of code_part."""

_Frame = tuple[ast.AST, bool, bool, tuple[ast.expr, ...]]
"""A node to scan, whether it is deferred and ``__main__``-only, and its read guards."""


@dataclass(frozen=True)
class _Import:
    """An import statement's module, imported names, relative level and block."""

    module: str
    names: tuple[str, ...]
    level: int
    main_only: bool


@dataclass(frozen=True)
class _Read:
    """An expression that may name a file that a module reads at import."""

    path: ast.expr
    main_only: bool
    guards: tuple[ast.expr, ...] = ()
    """The receivers of the enclosing ``.open()`` calls whose mode writes; the expression
    is not read when one of them is a path."""


@dataclass(frozen=True)
class _Construct:
    """A construct of ``CONSTRUCTS`` in a file, with its line and block."""

    line: int
    kind: _Kind
    main_only: bool
    paths: tuple[ast.expr, ...] = ()
    """A read's possible paths; it counts unless one is computed from ``__file__``."""


@dataclass(frozen=True)
class _Scan:
    """What the analysis follows in a file, and how its paths are computed."""

    constructs: tuple[_Construct, ...]
    imports: tuple[_Import, ...]
    reads: tuple[_Read, ...]
    assignments: Mapping[str, ast.expr]
    """The value of each name that the module binds once, by a top-level assignment."""
    file_known: bool
    """Whether ``__file__`` is not bound in the module."""
    extends_path: bool
    """Whether the module assigns ``__path__`` from ``pkgutil.extend_path`` or calls
    ``pkg_resources.declare_namespace``."""
    exports: tuple[str, ...] | None
    """The names of the module's literal ``__all__``, none when the module does not bind
    ``__all__``, or None when its ``__all__`` is not a literal list or tuple of strings."""


@dataclass(frozen=True)
class _Content:
    """The code digest of one Python file content, and its scan if it parses."""

    digest: str
    scan: _Scan | None
    error_line: int
    """The line of the syntax error when there is no scan, or 1 if not known; else 1."""


@dataclass(frozen=True)
class _Seen:
    """A file's stat and SHA-256 when it was last read, and whether the stat is trusted."""

    stat: tuple[int, ...]
    sha: str
    trusted: bool


@dataclass(frozen=True)
class _Analysis:
    """An established code part and the path and SHA-256 of each file it lists."""

    part: CodePart
    listed: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class _Module:
    """A module's file, if it has one, and its search path if it is a package."""

    file: str | None
    path: tuple[str, ...] | None


@dataclass(frozen=True)
class _Resolved:
    """The module files that an import loads, and the last package's search path."""

    files: tuple[str, ...]
    path: tuple[str, ...] | None
    packages: tuple[str | None, ...]
    """The package that each file's relative imports start from, or None if not known."""

    def loaded(self) -> list[tuple[str, str | None]]:
        """Return each file with the package that its relative imports start from."""
        return list(zip(self.files, self.packages))


@dataclass(frozen=True)
class _PathValue:
    """A path computed from a syntax tree, and whether it is built from ``__file__``."""

    path: str
    from_file: bool


@dataclass(frozen=True)
class _SiteListing:
    """The editable-install files of a ``site-packages`` directory, and its stat then."""

    directory: str
    stat: tuple[int, ...] | None
    trusted: bool
    names: frozenset[str]


@dataclass(frozen=True)
class _SiteScan:
    """The search directories and editable installs that a search path gives."""

    directories: tuple[str, ...]
    """The directories of the search path, and those that ``.pth`` files add, in order."""
    mapping: Mapping[str, str]
    """The ``MAPPING`` of the editable finders, the first one for each name."""
    editable_roots: tuple[str, ...]
    given_roots: tuple[str, ...]
    """The editable roots as their ``.pth`` files and ``MAPPING`` give them, unresolved."""
    checked: tuple[tuple[str, bool], ...]
    """Each directory whose existence the scan depends on, and whether it existed."""
    sites: tuple[_SiteListing, ...]
    read: tuple[tuple[str, str | None], ...]
    """Each file read, with the SHA-256 of its bytes, or None if it could not be read."""


_seen: dict[str, _Seen] = {}
"""The last reading of each file, by path."""

_contents: dict[tuple[str, int], _Content] = {}
"""Each Python file content, by SHA-256 of its bytes and the int-string digit limit."""

_plain_inits: set[str] = set()
"""The SHA-256 of each ``__init__.py`` content that mentions neither ``extend_path`` nor
``declare_namespace``."""

_AnalysisKey = tuple[
    str, str | None, str | None, tuple[str, ...], str | None, int, tuple[str, ...]
]
"""A starting file, root as given and resolved, search path, module name, limit and the
installed directories."""

_analyses: dict[_AnalysisKey, _Analysis] = {}
"""The last established code part of each analysis key."""

_site_scans: dict[tuple[str, ...], _SiteScan] = {}
"""The last site scan of each search path."""


class _Walk:
    """One analysis of the first-party files that a starting file imports."""

    def __init__(
        self,
        root: str | None,
        given_root: str | None,
        search_path: Sequence[str],
        memo: _Memo,
        installed: Sequence[str] = (),
    ) -> None:
        self.memo = memo
        self.installed = tuple(installed)
        self.listings: dict[str, frozenset[str]] = {}
        self.environments: dict[str, bool] = {}
        site = _site_scan(tuple(search_path))
        self.directories = site.directories
        self.mapping = site.mapping
        self.roots: tuple[str, ...] = () if root is None else (root,)
        given: tuple[str, ...] = () if given_root is None else (given_root,)
        self.lexical_roots = self.roots + given
        self.editable_roots = site.editable_roots
        self.lexical_editable_roots = site.editable_roots + site.given_roots
        self.search_set = {os.path.realpath(directory) for directory in self.directories}
        self.visited: set[str] = set()
        self.data_files: set[str] = set()
        self.names: dict[str, str] = {}
        self.queue: list[tuple[str, str, bool, str | None]] = []
        self.python: dict[str, str] = {}
        self.data: dict[str, str] = {}
        self.listed: list[tuple[str, str]] = []
        self.constructs: list[tuple[str, int, str]] = []
        self.reason: str | None = None

    def run(self, start: str, module: str | None) -> CodePart:
        """Return the code part of the starting file ``start`` of the module ``module``."""
        real = os.path.realpath(start)
        if not os.path.isfile(real):
            return CodePart({}, f"The starting file {start} does not exist.")
        kind, name = self._classify(real)
        if kind == "installed":
            return CodePart({}, f"The starting file {start} is installed code.")
        if kind != "first":
            return CodePart({}, f"The starting file {start} is {_OUTSIDE}.")
        self.visited.add(real)
        self.names[name] = real
        named = self._named_start(real, module)
        self.queue.append((start, name, True, None if named is None else named[1]))
        if named is None:
            self._add_packages(start, real)
        else:
            self._add_all(named[0].loaded(), start)
        while self.queue and self.reason is None:
            self._visit(*self.queue.pop())
        if self.reason is None and self.constructs:
            self.reason = "{}:{}: {}".format(*min(self.constructs))
        if self.reason is not None:
            return CodePart({}, self.reason)
        files = {**self.data, **self.python}
        return CodePart(dict(sorted(files.items())))

    def _claim(self, name: str, real: str) -> bool:
        """Give ``name`` to the resolved file ``real``, or end the analysis if it is taken."""
        holder = self.names.setdefault(name, real)
        if holder != real:
            self.reason = (
                f"The files {holder} and {real} would both be named {name} in the code part."
            )
        return holder == real

    def _listing(self, directory: str) -> frozenset[str]:
        """Return the names in a directory, or none if it cannot be listed."""
        listing = self.listings.get(directory)
        if listing is None:
            try:
                listing = frozenset(os.listdir(directory))
            except OSError:
                listing = frozenset()
            self.listings[directory] = listing
        return listing

    def _classify(self, path: str, lexical: bool = False) -> tuple[str, str]:
        """Return a file's kind and name, by the given roots too if ``lexical``."""
        if _installed(path) or any(_within(path, each) for each in self.installed):
            return "installed", ""
        roots = self.lexical_roots if lexical else self.roots
        editable_roots = self.lexical_editable_roots if lexical else self.editable_roots
        holders = [root for root in roots if _within(path, root)]
        prefix = ""
        if not holders:
            holders = [root for root in editable_roots if _within(path, root)]
            prefix = _EDITABLE
        if not holders:
            return "foreign", ""
        holder = max(holders, key=len)
        if self._in_environment(path, holder):
            return "installed", ""
        return "first", prefix + PurePath(os.path.relpath(path, holder)).as_posix()

    def _in_environment(self, real: str, holder: str) -> bool:
        """Return whether a file is in a virtual environment below the root ``holder``."""
        directory = os.path.dirname(real)
        while directory != holder and _within(directory, holder):
            found = self.environments.get(directory)
            if found is None:
                found = os.path.isfile(os.path.join(directory, "pyvenv.cfg"))
                self.environments[directory] = found
            if found:
                return True
            directory = os.path.dirname(directory)
        return False

    def _add_packages(self, start: str, real: str) -> None:
        """Queue the ``__init__.py`` of each package that importing the starting file runs."""
        parents = self._parent_names(real)
        if parents is None:
            self._add_enclosing_packages(real)
            return
        resolved = self._resolve(parents, self.directories, "") if parents else None
        if resolved is not None:
            self._add_all(resolved.loaded(), start)

    def _named_start(self, real: str, module: str | None) -> tuple[_Resolved, str] | None:
        """Return the starting module's parent packages and package, or None if unnamed."""
        if module is None or module == "__main__":
            return None
        *parents, last = module.split(".")
        if not all(part.isidentifier() for part in (*parents, last)):
            return None
        resolved = self._resolve(parents, self.directories, "")
        if resolved is None or resolved.path is None:
            return None
        found = self._find(last, resolved.path, module)
        if found is None or found.file is None or os.path.realpath(found.file) != real:
            return None
        return resolved, module if found.path is not None else ".".join(parents)

    def _add_all(self, loaded: Iterable[tuple[str, str | None]], importer: str) -> None:
        """Queue or list each loaded file with its package, until the analysis ends."""
        for found, package in loaded:
            self._add(found, importer, package)
            if self.reason is not None:
                return

    def _parent_names(self, real: str) -> list[str] | None:
        """Return the parent packages of the starting file's module, or None if unknown."""
        holders = [entry for entry in self.search_set if _within(real, entry)]
        if not holders:
            return None
        entry = max(holders, key=len)
        *packages, filename = PurePath(os.path.relpath(real, entry)).parts
        suffix = next((s for s in _MODULE_SUFFIXES if filename.endswith(s)), None)
        if suffix is None:
            return None
        stem = filename[: -len(suffix)]
        if stem == "__init__":
            if not packages:
                return None
            packages.pop()
        elif not stem.isidentifier():
            return None
        return packages if all(part.isidentifier() for part in packages) else None

    def _add_enclosing_packages(self, start: str) -> None:
        """Queue the ``__init__.py`` of each directory above ``start``, as far as they go."""
        directory = os.path.dirname(start)
        if os.path.basename(start) == "__init__.py":
            directory = os.path.dirname(directory)
        while directory not in self.search_set and "__init__.py" in self._listing(directory):
            init = os.path.realpath(os.path.join(directory, "__init__.py"))
            kind, name = self._classify(init)
            if kind != "first":
                return
            if init not in self.visited:
                self.visited.add(init)
                if not self._claim(name, init):
                    return
                self.queue.append((init, name, False, None))
            parent = os.path.dirname(directory)
            if parent == directory:
                return
            directory = parent

    def _visit(self, file: str, name: str, is_start: bool, package: str | None) -> None:
        """List one first-party Python file and follow what it imports and opens."""
        try:
            sha, data = _file_sha(file, self.memo)
            content = _python_content(file, sha, data)
        except OSError:
            role = "starting" if is_start else "first-party"
            self.reason = f"The {role} file {file} cannot be read."
            return
        self.python[name] = content.digest
        self.listed.append((file, sha))
        scan = content.scan
        in_repository = not name.startswith(_EDITABLE)
        if scan is None:
            if in_repository:
                phrase = "{} (Python {}.{})".format(CONSTRUCTS["parse"], *sys.version_info)
                self.constructs.append((name, content.error_line, phrase))
            return
        evaluator = _PathEvaluator(file if scan.file_known else None, scan.assignments)
        for construct in scan.constructs if in_repository else ():
            if not is_start and construct.main_only:
                continue
            # A read counts unless a candidate is built from __file__; _add_data, which
            # lists the file, only ignores the other paths.
            values = [evaluator.value(path) for path in construct.paths]
            if not any(value is not None and value.from_file for value in values):
                self.constructs.append((name, construct.line, CONSTRUCTS[construct.kind]))
        for statement in scan.imports:
            if is_start or not statement.main_only:
                self._follow(statement, file, package)
                if self.reason is not None:
                    return
        for read in scan.reads:
            if not is_start and read.main_only:
                continue
            if any(evaluator.is_path(receiver) for receiver in read.guards):
                continue
            self._add_data(evaluator.value(read.path), file)
            if self.reason is not None:
                return

    def _follow(self, statement: _Import, file: str, importer: str | None) -> None:
        """Queue the first-party files that an import statement in ``file`` loads.

        ``importer`` is the package that ``file``'s relative imports start from, or None
        when it is not known.
        """
        module: _Resolved | None
        package: str | None
        if statement.level and importer is None:
            parts = statement.module.split(".") if statement.module else []
            base = os.path.dirname(file)
            for _ in range(statement.level - 1):
                base = os.path.dirname(base)
            if parts:
                module = self._resolve(parts, (base,), None)
            else:
                module = _Resolved((), (base,), ())
            package = None
        else:
            if statement.level and importer is not None:
                package = _absolute_name(importer, statement.level, statement.module)
            else:
                package = statement.module
            if not package or package.split(".")[0] in sys.builtin_module_names:
                return
            module = self._resolve(package.split("."), self.directories, "")
        if module is None:
            return
        found = module.loaded()
        if module.path is not None:
            names = [name for name in statement.names if name != "*"]
            if "*" in statement.names:
                init, exports = self._exports(module.path, file)
                if self.reason is not None:
                    return
                if init is not None and init not in module.files:
                    found.append((init, package))
                names += exports
            for name in names:
                submodule = self._resolve([name], module.path, package)
                if submodule is not None:
                    found += submodule.loaded()
        self._add_all(found, file)

    def _exports(
        self, path: Sequence[str], importer: str
    ) -> tuple[str | None, tuple[str, ...]]:
        """Return a first-party package's ``__init__`` and the names that ``*`` imports."""
        init = self._module_file(path[0], "__init__") if path else None
        if init is None or self._classify(os.path.realpath(init))[0] != "first":
            return None, ()
        prefix = f"{importer} imports * from the package {init}, whose __all__"
        if not init.endswith(_SOURCE):
            self.reason = f"{prefix} cannot be read from source."
            return None, ()
        try:
            sha, data = _file_sha(init, self.memo)
            scan = _python_content(init, sha, data).scan
        except OSError:
            self.reason = f"The first-party file {init} cannot be read."
            return None, ()
        if scan is None:
            return init, ()
        if scan.exports is None:
            self.reason = f"{prefix} is not a literal list or tuple of strings."
            return None, ()
        return init, scan.exports

    def _resolve(
        self, parts: Sequence[str], path: Sequence[str], package: str | None
    ) -> _Resolved | None:
        """Return the module files that importing ``parts`` from ``path`` loads, or None."""
        files: list[str] = []
        packages: list[str | None] = []
        for index, part in enumerate(parts):
            name = None if package is None else f"{package}.{part}" if package else part
            module = self._find(part, path, name)
            if module is None:
                if not self._maps_below(name):
                    if not index:
                        return None
                    return _Resolved(tuple(files), None, tuple(packages))
                path, package = (), name
                continue
            if module.file is not None:
                files.append(module.file)
                if name is None or module.path is not None:
                    packages.append(name)
                else:
                    packages.append(name.rpartition(".")[0])
            if module.path is None:
                return _Resolved(tuple(files), None, tuple(packages))
            path, package = module.path, name
        return _Resolved(tuple(files), tuple(path), tuple(packages))

    def _maps_below(self, name: str | None) -> bool:
        """Return whether an editable finder maps a module inside the package ``name``."""
        return name is not None and any(key.startswith(f"{name}.") for key in self.mapping)

    def _find(self, part: str, path: Sequence[str], name: str | None) -> _Module | None:
        """Return the module ``part`` as the import system finds it on ``path``, or None."""
        portions: list[str] = []
        for directory in path:
            candidate = os.path.join(directory, part)
            is_entry = part in self._listing(directory)
            if is_entry:
                init = self._module_file(candidate, "__init__")
                if init is not None:
                    return self._package(init, candidate, part, path)
            module = self._module_file(directory, part)
            if module is not None:
                return _Module(module, None)
            if is_entry and os.path.isdir(candidate):
                portions.append(candidate)
        if portions:
            return _Module(None, tuple(portions))
        # setuptools appends its editable finder to sys.meta_path, after the path finder.
        if name is not None and name in self.mapping:
            return self._mapped(self.mapping[name], part, path)
        return None

    def _package(self, init: str, directory: str, part: str, path: Sequence[str]) -> _Module:
        """Return a regular package with the search path that its ``__init__`` gives it."""
        portions = [directory]
        if init.endswith(_SOURCE) and self._extends_path(init):
            for entry in path:
                portion = self._portion(entry, part)
                if portion is not None and portion not in portions:
                    portions.append(portion)
        return _Module(init, tuple(portions))

    def _portion(self, entry: str, part: str) -> str | None:
        """Return ``<entry>/<part>`` if the path finder finds a package portion there."""
        candidate = os.path.join(entry, part)
        if part not in self._listing(entry) or not os.path.isdir(candidate):
            return None
        if self._module_file(candidate, "__init__") is not None:
            return candidate
        return candidate if self._module_file(entry, part) is None else None

    def _extends_path(self, init: str) -> bool:
        """Return whether a package's ``__init__.py`` extends its path as a namespace."""
        try:
            sha, data = _file_sha(init, self.memo)
        except OSError:
            return False
        content = _contents.get((sha, sys.get_int_max_str_digits()))
        if content is None:
            if sha in _plain_inits:
                return False
            try:
                data = Path(init).read_bytes() if data is None else data
            except OSError:
                return False
            if b"extend_path" not in data and b"declare_namespace" not in data:
                _plain_inits.add(sha)
                return False
            content = _python_content(init, sha, data)
        return content.scan is not None and content.scan.extends_path

    def _mapped(self, target: str, part: str, path: Sequence[str]) -> _Module | None:
        """Return the module that an editable finder maps a name to, or None."""
        init = os.path.join(target, "__init__.py")
        if os.path.isfile(init):
            return self._package(init, target, part, path)
        try:
            candidates = [
                str(PurePath(target).with_suffix(suffix)) for suffix in all_suffixes()
            ]
        except ValueError:
            candidates = []
        for candidate in candidates:
            if os.path.isfile(candidate):
                return _Module(candidate, None)
        return _Module(None, (target,)) if os.path.isdir(target) else None

    def _module_file(self, directory: str, stem: str) -> str | None:
        """Return the module file ``stem`` in ``directory``, as the path finder picks it."""
        listing = self._listing(directory)
        for suffix in _MODULE_SUFFIXES:
            path = os.path.join(directory, stem + suffix)
            if stem + suffix in listing and os.path.isfile(path):
                return path
        return None

    def _add(self, found: str, importer: str, package: str | None) -> None:
        """Queue or list a file that an import loads, or end the analysis if foreign."""
        real = os.path.realpath(found)
        if real in self.visited:
            return
        self.visited.add(real)
        kind, name = self._classify(real)
        if kind == "foreign":
            self.reason = (
                f"{importer} imports {found}, which is {_OUTSIDE} and is not installed code."
            )
        elif kind != "first" or not self._claim(name, real):
            return
        elif found.endswith(_SOURCE):
            self.queue.append((found, name, False, package))
        else:
            try:
                sha, _ = _file_sha(found, None)
            except OSError:
                self.reason = f"The first-party file {found} cannot be read."
                return
            self.python[name] = _BYTES + sha
            self.listed.append((found, sha))

    def _add_data(self, value: _PathValue | None, reader: str) -> None:
        """List a data file whose path a module builds from its ``__file__``."""
        if value is None or not value.from_file or not os.path.isabs(value.path):
            return
        location = os.path.abspath(value.path)
        if not os.path.isfile(location):
            return
        real = os.path.realpath(location)
        if real in self.visited or real in self.data_files:
            return
        kind, name = self._classify(location, lexical=True)
        if kind == "foreign":
            # The module's own path may reach the root through a symlinked directory.
            kind, name = self._classify(real)
        if kind == "foreign":
            self.reason = (
                f"{reader} reads {location}, which is {_OUTSIDE} and is not installed code."
            )
            return
        if kind != "first" or not self._claim(name, real) or name in self.data:
            return
        try:
            sha, _ = _file_sha(location, None)
        except OSError:
            return
        self.data[name] = _BYTES + sha
        self.data_files.add(real)
        self.listed.append((location, sha))


@dataclass(frozen=True)
class _PathEvaluator:
    """Compute the paths that a module builds from its ``__file__`` and string literals."""

    file: str | None
    assignments: Mapping[str, ast.expr]
    computed: dict[tuple[int, int], _PathValue | None] = field(
        default_factory=dict, compare=False, repr=False
    )
    """The value of each expression, by its id and the depth it was computed at."""

    def value(self, expression: ast.expr | None, depth: int = 0) -> _PathValue | None:
        """Return the path that ``expression`` computes, or None."""
        if expression is None or depth > _MAX_DEPTH:
            return None
        # Keyed by depth too, since the depth limit can cut short a deeper computation.
        key = (id(expression), depth)
        if key not in self.computed:
            self.computed[key] = self._value(expression, depth)
        return self.computed[key]

    def is_path(self, expression: ast.expr) -> bool:
        """Return whether ``expression`` is a path type's call or a path from ``__file__``."""
        if isinstance(expression, ast.Call) and _dotted(expression.func) in _PATH_TYPES:
            return True
        value = self.value(expression)
        return value is not None and value.from_file

    def _value(self, expression: ast.expr, depth: int) -> _PathValue | None:
        """Return the path that ``expression`` computes at ``depth``, or None."""
        if isinstance(expression, ast.Constant):
            text = expression.value
            return _PathValue(text, False) if isinstance(text, str) else None
        if isinstance(expression, ast.Name):
            if expression.id == "__file__":
                return None if self.file is None else _PathValue(self.file, True)
            return self.value(self.assignments.get(expression.id), depth + 1)
        if isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Div):
            left = self.value(expression.left, depth + 1)
            return _joined([left, self.value(expression.right, depth + 1)])
        if isinstance(expression, ast.Attribute) and expression.attr == "parent":
            return _parent(self.value(expression.value, depth + 1), 1)
        if isinstance(expression, ast.Subscript):
            return self._parents(expression, depth)
        if isinstance(expression, ast.Call):
            return self._call(expression, depth)
        return None

    def _parents(self, expression: ast.Subscript, depth: int) -> _PathValue | None:
        """Return the path that ``<path>.parents[<int>]`` computes."""
        owner, index = expression.value, expression.slice
        if not isinstance(owner, ast.Attribute) or owner.attr != "parents":
            return None
        if not isinstance(index, ast.Constant) or type(index.value) is not int:
            return None
        if index.value < 0:
            return None
        return _parent(self.value(owner.value, depth + 1), index.value + 1)

    def _call(self, call: ast.Call, depth: int) -> _PathValue | None:
        """Return the path that a call computes, for the calls that build paths."""
        name = _dotted(call.func)
        arguments = [self.value(argument, depth + 1) for argument in call.args]
        if name in _PATH_TYPES or name == "os.path.join":
            return _joined(arguments)
        if len(arguments) == 1 and name == "os.path.dirname":
            return _parent(arguments[0], 1)
        if len(arguments) == 1 and name in _SAME_PATH_CALLS:
            return arguments[0]
        if not isinstance(call.func, ast.Attribute):
            return None
        receiver = self.value(call.func.value, depth + 1)
        if call.func.attr in ("resolve", "absolute") and not arguments:
            return receiver
        if call.func.attr == "joinpath":
            return _joined([receiver, *arguments])
        return None


def _joined(values: Sequence[_PathValue | None]) -> _PathValue | None:
    """Return paths joined as ``os.path.join`` joins them, or None if one is unknown."""
    known = [value for value in values if value is not None]
    if not known or len(known) != len(values):
        return None
    start = max((i for i, value in enumerate(known) if os.path.isabs(value.path)), default=0)
    kept = known[start:]
    path = os.path.normpath(os.path.join(*(value.path for value in kept)))
    return _PathValue(path, any(value.from_file for value in kept))


def _parent(value: _PathValue | None, levels: int) -> _PathValue | None:
    """Return the directory ``levels`` levels above a path."""
    if value is None:
        return None
    path = value.path
    for _ in range(levels):
        path = os.path.dirname(path)
    return _PathValue(path, value.from_file)


def _absolute_name(package: str, level: int, module: str) -> str | None:
    """Return the name a relative import from ``package`` imports, or None if it fails."""
    parts = package.split(".") if package else []
    if level > len(parts):
        return None
    base = parts[: len(parts) - level + 1]
    return ".".join([*base, module] if module else base)


def _dotted(expression: ast.expr) -> str | None:
    """Return the dotted name that an expression of names and attributes spells, or None."""
    parts: list[str] = []
    while isinstance(expression, ast.Attribute):
        parts.append(expression.attr)
        expression = expression.value
    if not isinstance(expression, ast.Name):
        return None
    parts.append(expression.id)
    return ".".join(reversed(parts))


def _scan(tree: ast.Module) -> _Scan:
    """Return what the analysis follows in a module's syntax tree."""
    imports: list[_Import] = []
    reads: list[_Read] = []
    path_values: list[ast.expr] = []
    pkgutil_names: set[str] = set()
    extend_names: set[str] = set()
    calls: list[ast.Call] = []
    resources_names: set[str] = set()
    declare_names: set[str] = set()
    constructs: list[_Construct] = []
    # One mapping for the file: scope is ignored on purpose, so a shadowed name still counts.
    aliases: dict[str, str] = {}
    pending: list[tuple[ast.expr, bool]] = []
    written: set[int] = set()
    # A stack, not recursion, so that deeply nested code does not exceed the recursion limit.
    stack: list[_Frame] = [(tree, False, False, ())]
    while stack:
        node, deferred, main_only, guards = stack.pop()
        # A written path is scanned as deferred code is: for constructs, not for reads.
        deferred = deferred or id(node) in written
        children: list[_Frame]
        if isinstance(node, ast.If) and _is_type_checking(node.test):
            children = [(child, deferred, main_only, guards) for child in node.orelse]
        elif isinstance(node, ast.If) and _is_main_guard(node.test):
            children = [(child, deferred, True, guards) for child in node.body]
            children += [(child, deferred, main_only, guards) for child in node.orelse]
        else:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                aliases.update(_import_aliases(node))
                if _imports_builder(node):
                    constructs.append(_Construct(node.lineno, "simulation", main_only))
            elif isinstance(node, ast.Call) or (
                isinstance(node, (ast.Attribute, ast.Subscript))
                and isinstance(node.ctx, (ast.Store, ast.Del))
            ):
                pending.append((node, main_only))
            if isinstance(node, ast.Import):
                imports += [_Import(alias.name, (), 0, main_only) for alias in node.names]
                pkgutil_names.update(_aliases(node, "pkgutil"))
                resources_names.update(_aliases(node, "pkg_resources"))
            elif isinstance(node, ast.ImportFrom):
                names = tuple(alias.name for alias in node.names)
                imports.append(_Import(node.module or "", names, node.level or 0, main_only))
                if node.module == "pkgutil" and not node.level:
                    extend_names.update(_aliases(node, "extend_path"))
                if node.module == "pkg_resources" and not node.level:
                    declare_names.update(_aliases(node, "declare_namespace"))
            elif isinstance(node, ast.Call) and not deferred:
                paths, targets, receiver, opened = _call_paths(node)
                if receiver is not None:
                    guards = (*guards, receiver)
                reads += [_Read(path, main_only, guards) for path in paths]
                written.update(id(target) for target in targets)
                calls.append(node)
                if opened is not None:
                    read = _Construct(node.lineno, "read", main_only, tuple(opened))
                    constructs.append(read)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and not deferred:
                if node.value is not None and "__path__" in _target_names(node):
                    path_values.append(node.value)
            body = _deferred_ids(node)
            children = [
                (child, deferred or id(child) in body, main_only, guards)
                for child in ast.iter_child_nodes(node)
            ]
        stack.extend(reversed(children))
    # Classified after the pass, since an import can follow the code that uses its name.
    for expression, main_only in pending:
        name = _imported(expression, aliases)
        kind = _construct_kind(expression, aliases)
        # An import by call whose name is not a literal absolute name ("") is dynamic.
        if name == "" or kind is not None:
            constructs.append(_Construct(expression.lineno, kind or "dynamic", main_only))
        elif name:
            imports.append(_Import(name, (), 0, main_only))
    extends = any(
        _is_extend_path(value, pkgutil_names, extend_names) for value in path_values
    )
    declares = any(
        _is_declare_namespace(call, resources_names, declare_names) for call in calls
    )
    bindings = _module_bindings(tree)
    assignments = _assignments(tree, bindings)
    return _Scan(
        tuple(constructs),
        tuple(imports),
        tuple(reads),
        assignments,
        "__file__" not in bindings,
        extends or declares,
        _strings(assignments.get("__all__")) if bindings["__all__"] else (),
    )


def _import_aliases(node: ast.Import | ast.ImportFrom) -> dict[str, str]:
    """Return the dotted name that each name bound by an absolute import stands for."""
    bound: dict[str, str] = {}
    for alias in node.names:
        if isinstance(node, ast.Import):
            top = alias.name.split(".")[0]
            bound[alias.asname or top] = alias.name if alias.asname else top
        elif node.module and not node.level:
            bound[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return bound


def _spellings(expression: ast.expr, aliases: Mapping[str, str]) -> set[str]:
    """Return an expression's dotted name, as written and with its import alias replaced."""
    name = _dotted(expression)
    if name is None:
        return set()
    head, dot, rest = name.partition(".")
    return {name, aliases.get(head, head) + dot + rest}


def _imports_builder(node: ast.Import | ast.ImportFrom) -> bool:
    """Return whether an import statement imports a simulation builder."""
    names = [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        module = node.module or ""
        if node.level or not module.startswith("vivarium"):
            return False
        if not _BUILDERS.isdisjoint(names):
            return True
        names = [module, *(f"{module}.{name}" for name in names)]
    return any(f"{name}.".startswith("vivarium.interactive.") for name in names)


def _imported(expression: ast.expr, aliases: Mapping[str, str]) -> str | None:
    """Return an import by call's literal absolute name, "" for another name, else None."""
    if not isinstance(expression, ast.Call):
        return None
    if _spellings(expression.func, aliases).isdisjoint(_IMPORT_CALLS):
        return None
    first = next(iter(_leading(expression, "name")), None)
    if not isinstance(first, ast.Constant) or not isinstance(first.value, str):
        return ""
    return "" if first.value.startswith(".") else first.value


def _construct_kind(expression: ast.expr, aliases: Mapping[str, str]) -> _Kind | None:
    """Return the kind of construct that a call or an assignment target is, or None."""
    if isinstance(expression, ast.Subscript):
        expression = expression.value
    if not isinstance(expression, ast.Call):
        return "sys_path" if "sys.path" in _spellings(expression, aliases) else None
    function = expression.func
    names = _spellings(function, aliases)
    if any(name.startswith(_PROCESS_CALLS) for name in names):
        return "process"
    if not names.isdisjoint(_DYNAMIC_CALLS):
        return "dynamic"
    if isinstance(function, ast.Attribute) and function.attr in _PATH_CHANGES:
        if "sys.path" in _spellings(function.value, aliases):
            return "sys_path"
    return None


def _strings(value: ast.expr | None) -> tuple[str, ...] | None:
    """Return the strings of a list or tuple of string literals, or None for another value."""
    if not isinstance(value, (ast.List, ast.Tuple)):
        return None
    strings = [
        element.value
        for element in value.elts
        if isinstance(element, ast.Constant) and isinstance(element.value, str)
    ]
    return tuple(strings) if len(strings) == len(value.elts) else None


def _deferred_ids(node: ast.AST) -> set[int]:
    """Return the ids of the children of ``node`` that do not run when it runs."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return {id(statement) for statement in node.body}
    if isinstance(node, ast.Lambda):
        return {id(node.body)}
    return set()


def _is_type_checking(test: ast.expr) -> bool:
    """Return whether an ``if`` test is ``TYPE_CHECKING`` or ``<module>.TYPE_CHECKING``."""
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


def _is_main_guard(test: ast.expr) -> bool:
    """Return whether an ``if`` test is ``__name__ == "__main__"``."""
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return False
    if not isinstance(test.ops[0], ast.Eq):
        return False
    sides = [test.left, test.comparators[0]]
    names = [side.id for side in sides if isinstance(side, ast.Name)]
    constants = [side.value for side in sides if isinstance(side, ast.Constant)]
    return names == ["__name__"] and constants == ["__main__"]


def _call_paths(
    call: ast.Call,
) -> tuple[list[ast.expr], list[ast.expr], ast.expr | None, list[ast.expr] | None]:
    """Return a call's read paths, written paths, write receiver and opened paths.

    The write receiver is that of an ``.open()`` method whose mode writes. The opened
    paths are the expressions one of which names the file that a call reads, or None for
    a call that is not such a read.
    """
    function = call.func
    if isinstance(function, ast.Attribute) and function.attr in _PATH_WRITES:
        return _arguments(call), [function.value], None, None
    opener = _dotted(function) in _OPEN_FUNCTIONS
    if opener and _writes(_mode(call, 1)):
        written = _arguments(call)
        if isinstance(function, ast.Attribute):
            written.append(function.value)
        return [], written, None, None
    paths = _arguments(call)
    receiver = None
    opened = _leading(call, "file") if opener else None
    if isinstance(function, ast.Attribute) and function.attr in _PATH_READS:
        paths.append(function.value)
        if function.attr == "open" and not opener and _writes(_mode(call, 0)):
            receiver = function.value
        elif not opener:
            opened = [function.value]
            if function.attr == "open":
                # The other candidates of an .open() method; the guide gives the rule.
                opened += call.args[:1]
                if isinstance(function.value, ast.Call):
                    opened += _arguments(function.value)
    return paths, [], receiver, opened


def _leading(call: ast.Call, keyword: str) -> list[ast.expr]:
    """Return a call's first positional argument or, with none, its ``keyword`` argument."""
    named = [argument.value for argument in call.keywords if argument.arg == keyword]
    return [*call.args, *named][:1]


def _arguments(call: ast.Call) -> list[ast.expr]:
    """Return a call's arguments, positional and by keyword, other than unpacked ones."""
    paths = [argument for argument in call.args if not isinstance(argument, ast.Starred)]
    paths += [keyword.value for keyword in call.keywords if keyword.arg is not None]
    return paths


def _mode(call: ast.Call, position: int) -> ast.expr | None:
    """Return a call's ``mode=`` or its positional argument at ``position``, or None."""
    for keyword in call.keywords:
        if keyword.arg == "mode":
            return keyword.value
    leading = call.args[: position + 1]
    if len(leading) <= position:
        return None
    if any(isinstance(argument, ast.Starred) for argument in leading):
        return None
    return leading[position]


def _writes(mode: ast.expr | None) -> bool:
    """Return whether a mode is a string literal that writes a file without reading it."""
    if not isinstance(mode, ast.Constant) or not isinstance(mode.value, str):
        return False
    return "+" not in mode.value and not _WRITE_MODES.isdisjoint(mode.value)


def _module_bindings(tree: ast.Module) -> Counter[str]:
    """Return how often each name is bound in module scope or declared global."""
    bindings: Counter[str] = Counter()
    # A stack, not recursion, so that deeply nested code does not exceed the recursion limit.
    stack: list[tuple[ast.AST, bool]] = [(tree, True)]
    while stack:
        node, module_scope = stack.pop()
        if not module_scope:
            if isinstance(node, ast.Global):
                bindings.update(node.names)
            stack.extend((child, False) for child in ast.iter_child_nodes(node))
            continue
        bindings.update(_bound_names(node))
        stack.extend(_module_scope_children(node))
    return bindings


def _module_scope_children(node: ast.AST) -> list[tuple[ast.AST, bool]]:
    """Return a module-scope node's children, each with whether it runs in module scope."""
    if isinstance(node, ast.comprehension):
        # The target is local to the comprehension, but a := in it binds in module scope.
        return [(node.iter, True), *((condition, True) for condition in node.ifs)]
    if isinstance(node, ast.AnnAssign) and node.value is None:
        # An annotation without a value binds nothing.
        return [(node.annotation, True)]
    local: set[int] = set()
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        local = {id(statement) for statement in node.body}
    elif isinstance(node, ast.Lambda):
        local = {id(node.body)}
    return [(child, id(child) not in local) for child in ast.iter_child_nodes(node)]


def _bound_names(node: ast.AST) -> list[str]:
    """Return the names that a syntax-tree node binds in the scope it runs in."""
    if isinstance(node, ast.Name):
        return [node.id] if isinstance(node.ctx, (ast.Store, ast.Del)) else []
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [
            alias.asname or alias.name.split(".")[0]
            for alias in node.names
            if alias.name != "*"
        ]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return [] if node.name is None else [node.name]
    if isinstance(node, ast.MatchMapping):
        return [] if node.rest is None else [node.rest]
    return []


def _aliases(node: ast.Import | ast.ImportFrom, imported: str) -> list[str]:
    """Return the names that an import statement binds to the name ``imported``."""
    return [alias.asname or alias.name for alias in node.names if alias.name == imported]


def _target_names(node: ast.Assign | ast.AnnAssign) -> list[str]:
    """Return the plain names that an assignment assigns to."""
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    return [target.id for target in targets if isinstance(target, ast.Name)]


def _is_extend_path(value: ast.expr, modules: set[str], functions: set[str]) -> bool:
    """Return whether an expression is pkgutil's ``extend_path(__path__, __name__)``."""
    if not isinstance(value, ast.Call):
        return False
    named = _calls(value.func, "pkgutil", "extend_path", modules, functions)
    if not named or len(value.args) > 2:
        return False
    arguments: dict[str | None, ast.expr] = {}
    for key, argument in zip(("path", "name"), value.args):
        arguments[key] = argument
    for keyword in value.keywords:
        arguments[keyword.arg] = keyword.value
    return (
        len(arguments) == 2
        and _is_name(arguments.get("path"), "__path__")
        and _is_name(arguments.get("name"), "__name__")
    )


def _is_declare_namespace(call: ast.Call, modules: set[str], functions: set[str]) -> bool:
    """Return whether a call is pkg_resources' ``declare_namespace(__name__)``."""
    if not _calls(call.func, "pkg_resources", "declare_namespace", modules, functions):
        return False
    arguments = [*call.args, *(k.value for k in call.keywords if k.arg == "packageName")]
    return (
        len(call.args) + len(call.keywords) == 1
        and len(arguments) == 1
        and _is_name(arguments[0], "__name__")
    )


def _calls(
    function: ast.expr, module: str, name: str, modules: set[str], functions: set[str]
) -> bool:
    """Return whether a callee is ``<module>.<name>``, given the names bound to each."""
    if isinstance(function, ast.Name):
        return function.id in functions
    if not isinstance(function, ast.Attribute) or function.attr != name:
        return False
    owner = function.value
    if isinstance(owner, ast.Name) and owner.id in modules:
        return True
    return _imported(owner, {}) == module


def _is_name(expression: ast.expr | None, name: str) -> bool:
    """Return whether an expression is the plain name ``name``."""
    return isinstance(expression, ast.Name) and expression.id == name


def _assignments(tree: ast.Module, bindings: Counter[str]) -> dict[str, ast.expr]:
    """Return the value of each name bound only once, by a top-level plain assignment."""
    assignments: dict[str, ast.expr] = {}
    for statement in tree.body:
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
            continue
        value = statement.value
        if value is not None:
            for name in _target_names(statement):
                if bindings[name] == 1:
                    assignments[name] = value
    return assignments


def _site_scan(search_path: tuple[str, ...]) -> _SiteScan:
    """Return the site scan of a search path, scanning again only if its inputs changed."""
    cached = _site_scans.get(search_path)
    current = None if cached is None else _current_scan(cached)
    if current is None:
        current = _scan_sites(search_path)
    _site_scans[search_path] = current
    return current


def _scan_sites(search_path: Sequence[str]) -> _SiteScan:
    """Return the directories and editable installs that a search path's sites give."""
    given = set(search_path)
    directories: list[str] = []
    mapping: dict[str, str] = {}
    roots: list[str] = []
    given_roots: list[str] = []
    checked: list[tuple[str, bool]] = []
    sites: list[_SiteListing] = []
    read: list[tuple[str, str | None]] = []
    for entry in search_path:
        if entry in directories:
            continue
        exists = os.path.isdir(entry)
        checked.append((entry, exists))
        if not exists:
            continue
        directories.append(entry)
        if os.path.basename(entry) not in _INSTALLED_NAMES:
            continue
        listing = _site_listing(entry)
        sites.append(listing)
        for name in sorted(listing.names):
            path = os.path.join(entry, name)
            sha, data = _site_file(path)
            read.append((path, sha))
            if name.endswith(".pth"):
                for directory in _pth_directories(data, entry):
                    exists = os.path.isdir(directory)
                    checked.append((directory, exists))
                    if not exists:
                        continue
                    roots.append(os.path.realpath(directory))
                    given_roots.append(directory)
                    if directory not in given and directory not in directories:
                        directories.append(directory)
            else:
                for package, target in _finder_mapping(data).items():
                    mapping.setdefault(package, target)
                    roots.append(_editable_root(package, os.path.realpath(target)))
                    given_roots.append(_editable_root(package, os.path.abspath(target)))
    return _SiteScan(
        tuple(directories),
        mapping,
        tuple(roots),
        tuple(given_roots),
        tuple(checked),
        tuple(sites),
        tuple(read),
    )


def _current_scan(scan: _SiteScan) -> _SiteScan | None:
    """Return a site scan with its listings refreshed, or None if its inputs changed."""
    if any(os.path.isdir(directory) != exists for directory, exists in scan.checked):
        return None
    sites: list[_SiteListing] = []
    for listing in scan.sites:
        current = _current_listing(listing)
        if current is None:
            return None
        sites.append(current)
    if any(_sha_or_none(path) != sha for path, sha in scan.read):
        return None
    return replace(scan, sites=tuple(sites))


def _site_listing(directory: str) -> _SiteListing:
    """Return the editable-install files of a ``site-packages`` directory."""
    now = time.time_ns()
    try:
        status = os.stat(directory)
        names = os.listdir(directory)
    except OSError:
        return _SiteListing(directory, None, False, frozenset())
    # As for a file, a listing within the timestamp resolution of a change is not trusted.
    trusted = max(status.st_mtime_ns, status.st_ctime_ns) < now - _RACY_NS
    found = frozenset(name for name in names if _is_site_file(name))
    return _SiteListing(directory, _stat_key(status), trusted, found)


def _current_listing(listing: _SiteListing) -> _SiteListing | None:
    """Return a directory's listing if its editable-install files are unchanged, or None."""
    if listing.trusted:
        try:
            if _stat_key(os.stat(listing.directory)) == listing.stat:
                return listing
        except OSError:
            return None
    current = _site_listing(listing.directory)
    return current if current.names == listing.names else None


def _is_site_file(name: str) -> bool:
    """Return whether a ``site-packages`` entry is a ``.pth`` file or an editable finder."""
    if name.startswith("."):
        return False
    return name.endswith(".pth") or (
        name.startswith("__editable___") and name.endswith("_finder.py")
    )


def _site_file(path: str) -> tuple[str | None, bytes]:
    """Return the SHA-256 and bytes of a file, or None and no bytes if it cannot be read."""
    try:
        sha, data = _file_sha(path, None)
        if data is None:
            data = Path(path).read_bytes()
            sha = hashlib.sha256(data).hexdigest()
    except OSError:
        return None, b""
    return sha, data


def _sha_or_none(path: str) -> str | None:
    """Return the SHA-256 of a file's bytes, or None if it cannot be read."""
    try:
        return _file_sha(path, None)[0]
    except OSError:
        return None


def _pth_directories(data: bytes, site: str) -> list[str]:
    """Return the directories that the lines of a ``.pth`` file in ``site`` name."""
    directories: list[str] = []
    for line in data.decode("utf-8-sig", errors="replace").splitlines():
        # A line that starts with "import" is code that site runs; it is not run here.
        if not line.strip() or line.startswith(("#", "import ", "import\t")):
            continue
        directories.append(os.path.abspath(os.path.join(site, line.rstrip())))
    return directories


def _finder_mapping(data: bytes) -> dict[str, str]:
    """Return the literal ``MAPPING`` of a setuptools editable finder module's source."""
    tree = parse_source(data) if data else None
    if not isinstance(tree, ast.Module):
        return {}
    for statement in tree.body:
        targets: list[ast.expr]
        if isinstance(statement, ast.Assign):
            targets = statement.targets
            value = statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets = [statement.target]
            value = statement.value
        else:
            continue
        if "MAPPING" not in [target.id for target in targets if isinstance(target, ast.Name)]:
            continue
        try:
            mapping = ast.literal_eval(value)
        except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
            return {}
        if not isinstance(mapping, dict):
            return {}
        return {
            key: target
            for key, target in mapping.items()
            if isinstance(key, str) and isinstance(target, str)
        }
    return {}


def _editable_root(name: str, target: str) -> str:
    """Return the root of an editable source that maps ``name`` to ``target``."""
    parts = PurePath(target).parts
    names = tuple(name.split("."))
    if len(parts) > len(names) and parts[-len(names) :] == names:
        return str(PurePath(*parts[: -len(names)]))
    return os.path.dirname(target)


@cache
def _standard_library() -> tuple[str, ...]:
    """Return the resolved standard library directories of this interpreter."""
    paths = sysconfig.get_paths()
    found = [os.path.realpath(paths[key]) for key in ("stdlib", "platstdlib") if key in paths]
    return tuple(dict.fromkeys(found))


def _installed(real: str) -> bool:
    """Return whether a resolved path is under the standard library or site-packages."""
    if not _INSTALLED_NAMES.isdisjoint(PurePath(real).parts):
        return True
    return any(_within(real, directory) for directory in _standard_library())


def _within(path: str, directory: str) -> bool:
    """Return whether ``path`` is ``directory`` or below it."""
    return path == directory or path.startswith(directory.rstrip(os.sep) + os.sep)


def _stat_key(status: os.stat_result) -> tuple[int, ...]:
    """Return the parts of a stat that change when a file or directory changes."""
    return (
        status.st_dev,
        status.st_ino,
        status.st_size,
        status.st_mtime_ns,
        status.st_ctime_ns,
    )


def _file_sha(path: str, memo: _Memo | None) -> tuple[str, bytes | None]:
    """Return the SHA-256 of a file's bytes, and the bytes if they were read in this call."""
    status = os.stat(path)
    stat = _stat_key(status)
    remembered = None if memo is None else memo.get(path)
    if remembered is not None and remembered[0] == stat:
        return remembered[1], remembered[2]
    seen = _seen.get(path)
    if seen is not None and seen.trusted and seen.stat == stat:
        return seen.sha, None
    now = time.time_ns()
    data = Path(path).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    # An edit within the file system's timestamp resolution can leave the stat unchanged, so
    # the stat is trusted only for a file whose last change is well before it was read.
    trusted = max(status.st_mtime_ns, status.st_ctime_ns) < now - _RACY_NS
    _seen[path] = _Seen(stat, sha, trusted)
    if memo is not None:
        memo[path] = (stat, sha, data)
    return sha, data


def _python_content(path: str, sha: str, data: bytes | None) -> _Content:
    """Return the code digest and scan of a Python file whose bytes have SHA-256 ``sha``."""
    key = (sha, sys.get_int_max_str_digits())
    content = _contents.get(key)
    if content is None:
        if data is None:
            data = Path(path).read_bytes()
            key = (hashlib.sha256(data).hexdigest(), key[1])
        code = python_code_hash(data)
        tree = parse_source(data) if code.parsed else None
        scan = _scan(tree) if isinstance(tree, ast.Module) else None
        line = syntax_error_line(data) if scan is None else 1
        content = _Content(code.digest, scan, line)
        _contents[key] = content
    return content


def _unchanged(listed: Iterable[tuple[str, str]], memo: _Memo) -> bool:
    """Return whether every listed file still has the bytes it had when it was listed."""
    try:
        return all(
            _file_sha(path, memo if path.endswith(_SOURCE) else None)[0] == sha
            for path, sha in listed
        )
    except OSError:
        return False


def _state(part: CodePart, target: str | None) -> str:
    """Return the hash of the canonical text of an established code part and a target."""
    text = json.dumps(
        [_STATE_VERSION, target, sorted(part.files.items())],
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _not_established() -> str:
    """Return a state that matches no other, for a code part that is not established."""
    return f"not established: {uuid.uuid4()}"
