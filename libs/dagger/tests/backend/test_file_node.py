"""Tests of the file node, saved names and node conditions."""

import builtins
import errno
import hashlib
import io
import os
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import _pytask.lockfile as pytask_lockfile
import _pytask.state as pytask_state
import pytest
from pytask import PathNode, PNode, PythonNode

from tests.backend.file_helpers import (
    NOT_ROOT,
    copy_over_keeping_time,
    counted_reads,
    replace_keeping_size_and_time,
    rewrite_keeping_time,
    run_child,
    touch,
)
from vivarium.dagger.backend.code_identity import CodeIdentityNode
from vivarium.dagger.backend.nodes import (
    AlwaysStaleNode,
    Condition,
    FileNode,
    RunDirectoryNode,
    file_node,
    install_saved_names,
    node_condition,
    run_directory_node,
    saved_name,
)

_PACKAGE_DIR = Path(__file__).resolve().parents[2]
"""The ``libs/dagger`` directory, from which a child process imports ``tests.backend``."""

_CONTENT = b"n\n1\n2\n3\n"
"""The bytes of most files here."""

_SAME_SIZE = b"n\n4\n5\n6\n"
"""Other bytes of the size of :data:`_CONTENT`."""

_SENTINEL = "_DONE"
"""A sentinel file name for these tests; the node takes any name it is given."""

_PORTABLE_ID = "build_portable_node_id"
"""The name of the function with which pytask names a lockfile entry."""

_PYTASK_MODULES = (pytask_lockfile, pytask_state)
"""The pytask modules that hold :data:`_PORTABLE_ID`."""

_FIFO_SECONDS = 30
"""The most seconds that the child that reads a named pipe may take."""

_FILE_KINDS: dict[str, Condition] = {
    "readable": "ok",
    "nothing": "missing",
    "dangling_symlink": "missing",
    "directory": "unreadable",
    "unreadable": "unreadable",
}
"""The condition of a file node on each kind of file that :func:`_file_of_kind` makes."""

_RUN_DIRECTORY_KINDS: dict[str, Condition] = {
    "complete": "ok",
    "no_directory": "missing",
    "no_sentinel": "missing",
    "directory_is_a_file": "unreadable",
    "sentinel_is_a_directory": "unreadable",
    "sentinel_unreadable": "unreadable",
}
"""The condition of a run directory node on each kind of run directory that
:func:`_run_directory_of_kind` makes."""

_NEEDS_PERMISSIONS = frozenset({"unreadable", "sentinel_unreadable"})
"""The kinds that remove a read permission, which does not stop root."""

_STATE = """\
import sys

from vivarium.dagger.backend.nodes import file_node

result = file_node(sys.argv[1]).state()
"""
"""A child whose result is the state of the file node of its first argument."""

_FIFO = """\
import os
import sys
from pathlib import Path

from vivarium.dagger.backend.nodes import FileNode

path = Path(sys.argv[1])
os.mkfifo(path)
node = FileNode(name=path.as_posix(), path=path)
result = {"condition": node.condition(), "state": node.state()}
"""
"""A child that makes a named pipe at its first argument, and whose result is the
condition and the state of a file node on it."""

_PLUGIN_LOAD = """\
import sys
from pathlib import Path

import vivarium.dagger.bridge.plugin
from _pytask import lockfile, state
from vivarium.dagger.backend.nodes import FileNode

path = Path(sys.argv[1])
node = FileNode(name=path.as_posix(), path=path, saved_name="repo:data/raw.csv")
result = {
    "same": lockfile.build_portable_node_id is state.build_portable_node_id,
    "lockfile": lockfile.build_portable_node_id(node, path.parent),
    "state": state.build_portable_node_id(node, path.parent),
}
"""
"""A child that only imports the bridge's plugin. Its result says whether the two pytask
modules hold one ``build_portable_node_id``, and holds the id that each gives a file
node, on its first argument, whose saved name is 'repo:data/raw.csv'."""

_BUILD = """\
import shlex
import sys
from pathlib import Path

from tests.backend.file_helpers import counted_reads
from vivarium.dagger.backend.build import build, outcomes
from vivarium.dagger.backend.nodes import file_node
from vivarium.dagger.backend.task import Task
from vivarium.dagger.harness import with_stable_code_id

source, product, root = (Path(argument) for argument in sys.argv[1:4])
task = Task(
    name="copy",
    run=f"cp {shlex.quote(str(source))} {shlex.quote(str(product))}",
    inputs={"source": file_node(source)},
    outputs={"product": file_node(product)},
    resources={},
    env=None,
)
with counted_reads(source) as reads:
    session = build([with_stable_code_id(task)], root)
named = {name: outcome.name for name, outcome in outcomes(session).items()}
result = {"outcomes": named, "bytes_read": reads.bytes_read}
"""
"""A child that builds one step, which copies its first argument to its second, with its
third argument as the root. Its result holds each outcome and how many bytes of the first
file the build read in this process."""

_CHANGES: dict[str, Callable[[Path, bytes], None]] = {
    "os_replace": replace_keeping_size_and_time,
    "rewrite_in_place": rewrite_keeping_time,
    "cp_p": copy_over_keeping_time,
}
"""The ways to change a file's bytes with its size and modification time kept."""


def _sha256(content: bytes) -> str:
    """Return the sha256 hex digest of ``content``."""
    return hashlib.sha256(content).hexdigest()


def _state_in_a_new_process(path: Path) -> str:
    """Return the state that a new process gives the file node of ``path``."""
    state: str = run_child(_STATE, str(path))
    return state


def _build_counting_reads(source: Path, product: Path, root: Path) -> dict[str, Any]:
    """Run :data:`_BUILD` in a new process and return what it prints."""
    result: dict[str, Any] = run_child(
        _BUILD, str(source), str(product), str(root), cwd=_PACKAGE_DIR
    )
    return result


def _node_at(path: Path) -> FileNode:
    """Return a file node on ``path`` itself, which is not resolved."""
    return FileNode(name=path.as_posix(), path=path)


def _file_of_kind(directory: Path, kind: str) -> Path:
    """Make ``directory`` and return a path in it that holds a file of ``kind``."""
    directory.mkdir(parents=True)
    path = directory / "data.csv"
    if kind in ("readable", "unreadable"):
        path.write_bytes(_CONTENT)
        if kind == "unreadable":
            path.chmod(0)
    elif kind == "dangling_symlink":
        path.symlink_to(directory / "no_such_target.csv")
    elif kind == "directory":
        path.mkdir()
    elif kind != "nothing":
        raise AssertionError(f"no kind of file named {kind}")
    return path


def _run_directory_of_kind(directory: Path, kind: str) -> Path:
    """Make ``directory`` and return a path in it that holds a run directory of ``kind``."""
    directory.mkdir(parents=True)
    path = directory / "run"
    if kind == "no_directory":
        return path
    if kind == "directory_is_a_file":
        path.write_bytes(b"a file, not a directory")
        return path
    path.mkdir()
    sentinel = path / _SENTINEL
    if kind in ("complete", "sentinel_unreadable"):
        sentinel.write_bytes(_CONTENT)
        if kind == "sentinel_unreadable":
            sentinel.chmod(0)
    elif kind == "sentinel_is_a_directory":
        sentinel.mkdir()
    elif kind != "no_sentinel":
        raise AssertionError(f"no kind of run directory named {kind}")
    return path


def _cases(kinds: Mapping[str, Condition], *, only_not_ok: bool = False) -> list[Any]:
    """Return a (kind, condition) parameter for each kind, skipped as root where it must be."""
    return [
        pytest.param(kind, expected, marks=NOT_ROOT if kind in _NEEDS_PERMISSIONS else ())
        for kind, expected in kinds.items()
        if not (only_not_ok and expected == "ok")
    ]


def _assert_state_for(node: FileNode | RunDirectoryNode, expected: Condition) -> None:
    """Assert that the node's state is the sha256 of :data:`_CONTENT` when ``expected`` is
    'ok', and otherwise a new string on every call that starts with the condition."""
    first, second = node.state(), node.state()
    if expected == "ok":
        assert first == second == _sha256(_CONTENT)
        return
    prefix = f"{expected}-"
    for state in (first, second):
        assert isinstance(state, str), repr(state)
        assert state.startswith(prefix), state
        assert len(state) > len(prefix), state
    assert first != second


def _refuse_to_open(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """Make ``os.open``, ``io.open`` and ``open`` raise PermissionError for ``path``."""

    def refusing(real: Callable[..., Any]) -> Callable[..., Any]:
        """Return ``real`` wrapped so that it refuses ``path``."""

        def opener(file: Any, *args: Any, **kwargs: Any) -> Any:
            if isinstance(file, (str, bytes, os.PathLike)) and os.fsdecode(file) == str(path):
                raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
            return real(file, *args, **kwargs)

        return opener

    for module in (os, io, builtins):
        monkeypatch.setattr(module, "open", refusing(getattr(module, "open")))


def _portable_id(module: ModuleType, node: object, root: Path) -> str:
    """Return the id that ``module``'s build_portable_node_id gives ``node`` under ``root``."""
    identifier = getattr(module, _PORTABLE_ID)(node, root)
    assert isinstance(identifier, str), repr(identifier)
    return identifier


@pytest.mark.parametrize("how", sorted(_CHANGES))
def test_a_replaced_file_with_size_and_modification_time_kept_gets_a_new_state(
    tmp_path: Path, how: str
) -> None:
    """For a replacement by os.replace of a file of equal size with its modification time set equal, a rewrite in place with the modification time restored, and `cp -p` of a file of equal size and time, FileNode.state() differs from the state before, in the same process and in a new process."""
    path = tmp_path / "data.csv"
    path.write_bytes(_CONTENT)
    node = file_node(path)
    before = node.state()
    assert before == _state_in_a_new_process(path)

    _CHANGES[how](path, _SAME_SIZE)

    assert path.read_bytes() == _SAME_SIZE
    assert node.state() != before
    assert _state_in_a_new_process(path) != before


def test_an_unchanged_file_is_hashed_once_after_its_attributes_change(tmp_path: Path) -> None:
    """After os.utime and os.chmod of a file with unchanged bytes, state() equals the state before and the bytes are read once; a second call, and a call in a new process that loaded the saved cache of a build, read no bytes."""
    path = tmp_path / "data.csv"
    path.write_bytes(_CONTENT)
    node = file_node(path)
    before = node.state()

    touch(path)
    with counted_reads(path) as first:
        after = node.state()
    with counted_reads(path) as second:
        again = node.state()

    assert after == before
    assert again == before
    assert first.bytes_read == len(_CONTENT)
    assert second.bytes_read == 0

    root = tmp_path / "state"
    product = tmp_path / "copy.csv"
    saved = _build_counting_reads(path, product, root)
    # The first build has no saved cache, so it shows that the child counts the reads.
    assert saved == {"outcomes": {"copy": "SUCCESS"}, "bytes_read": len(_CONTENT)}
    assert (root / ".pytask" / "file_hashes.json").is_file()

    loaded = _build_counting_reads(path, product, root)

    assert loaded == {"outcomes": {"copy": "SKIP_UNCHANGED"}, "bytes_read": 0}


def test_the_state_is_the_sha256_of_the_bytes(tmp_path: Path) -> None:
    """state() of a file, of an empty file, and of two files with equal bytes at two paths is the sha256 hex digest of the bytes."""
    files = {
        "data.csv": _CONTENT,
        "empty.csv": b"",
        "one/same.csv": _SAME_SIZE,
        "two/same.csv": _SAME_SIZE,
    }
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)

    states = {name: file_node(tmp_path / name).state() for name in files}

    assert states == {name: _sha256(content) for name, content in files.items()}


def test_a_symlink_follows_its_target(tmp_path: Path) -> None:
    """A FileNode on a symlink to a file has the state of the target's bytes, and the state changes when the target's bytes change."""
    target = tmp_path / "target.csv"
    target.write_bytes(_CONTENT)
    link = tmp_path / "link.csv"
    link.symlink_to(target)
    node = _node_at(link)

    first = node.state()
    target.write_bytes(b"other bytes of the target\n")
    second = node.state()

    assert first == _sha256(_CONTENT)
    assert second == _sha256(b"other bytes of the target\n")


@pytest.mark.parametrize("kind, expected", _cases(_FILE_KINDS))
def test_the_condition_of_a_file_node(tmp_path: Path, kind: str, expected: Condition) -> None:
    """condition() is 'ok' for a readable regular file, 'missing' for a path with nothing at it and for a dangling symlink, and 'unreadable' for a directory and for a file without read permission; it never raises."""
    node = _node_at(_file_of_kind(tmp_path / "files", kind))

    assert node.condition() == expected


@pytest.mark.parametrize("kind, expected", _cases(_FILE_KINDS, only_not_ok=True))
def test_the_state_of_a_file_that_is_not_ok_is_new_on_every_call(
    tmp_path: Path, kind: str, expected: Condition
) -> None:
    """For a missing file, a directory and an unreadable file, state() returns a non-empty string that starts with the condition and a hyphen ('missing-', 'unreadable-') and differs between two calls, and it never raises."""
    _assert_state_for(_node_at(_file_of_kind(tmp_path / "files", kind)), expected)


def test_a_file_that_cannot_be_opened_or_is_a_named_pipe_is_unreadable(
    tmp_path: Path,
) -> None:
    """A file for which os.open, io.open and open raise PermissionError (also for root), and a named pipe, which a child process must not block on, each have the condition 'unreadable' and a new 'unreadable-' state on every call."""
    path = _file_of_kind(tmp_path / "files", "readable")
    refused = _node_at(path)
    with pytest.MonkeyPatch.context() as monkeypatch:
        _refuse_to_open(monkeypatch, path)

        condition = refused.condition()
        _assert_state_for(refused, "unreadable")

    pipe = run_child(_FIFO, str(tmp_path / "pipe"), timeout=_FIFO_SECONDS)

    assert condition == "unreadable"
    assert pipe["condition"] == "unreadable"
    assert pipe["state"].startswith("unreadable-"), pipe


@pytest.mark.parametrize("kind, expected", _cases(_RUN_DIRECTORY_KINDS))
def test_the_run_directory_node_reports_conditions(
    tmp_path: Path, kind: str, expected: Condition
) -> None:
    """RunDirectoryNode.condition() is 'ok' with its sentinel file present, 'missing' when the directory or the sentinel does not exist, and 'unreadable' when the directory is a file or the sentinel is a directory or unreadable; state() is the sentinel's sha256 when ok and otherwise a new non-empty string on every call, never None, and never raises."""
    node = run_directory_node(_run_directory_of_kind(tmp_path / "runs", kind), _SENTINEL)

    assert node.condition() == expected
    _assert_state_for(node, expected)


def test_node_condition_of_other_nodes_is_ok(tmp_path: Path) -> None:
    """node_condition returns the node's own condition for a FileNode and a RunDirectoryNode, and 'ok' for an AlwaysStaleNode, a CodeIdentityNode and a plain pytask PythonNode."""
    own = {f"file: {kind}": expected for kind, expected in _FILE_KINDS.items()}
    for kind, expected in _RUN_DIRECTORY_KINDS.items():
        own[f"run directory: {kind}"] = expected
    nodes = {**_nodes_in_every_condition(tmp_path), "python": PythonNode(name="v", value=1)}

    assert len(nodes) > len(nodes.keys() & own.keys()) > 0
    for label, node in nodes.items():
        if isinstance(node, (FileNode, RunDirectoryNode)):
            assert node.condition() == own[label], label
        assert node_condition(node) == own.get(label, "ok"), label


def _nodes_in_every_condition(tmp_path: Path) -> dict[str, PNode]:
    """Return a node of each type in each condition it can be in, by a label.

    The kinds that need a read permission removed are left out, since root reads them.
    """
    nodes: dict[str, PNode] = {}
    for kind in _FILE_KINDS.keys() - _NEEDS_PERMISSIONS:
        nodes[f"file: {kind}"] = _node_at(_file_of_kind(tmp_path / f"file_{kind}", kind))
    for kind in _RUN_DIRECTORY_KINDS.keys() - _NEEDS_PERMISSIONS:
        directory = _run_directory_of_kind(tmp_path / f"run_{kind}", kind)
        nodes[f"run directory: {kind}"] = run_directory_node(directory, _SENTINEL)
    nodes["always stale"] = AlwaysStaleNode(name="step::code")
    repo = tmp_path / "repo"
    repo.mkdir()
    start = repo / "fn_every_steps.py"
    start.write_text("def make() -> int:\n    return 1\n")
    nodes["code identity: established"] = CodeIdentityNode(
        name="followed::code", start=start, repository_root=repo
    )
    nodes["code identity: not established"] = CodeIdentityNode(
        name="deleted::code", start=repo / "fn_every_deleted.py", repository_root=repo
    )
    return nodes


def test_every_node_type_gives_a_non_empty_state(tmp_path: Path) -> None:
    """For a FileNode, a RunDirectoryNode, an AlwaysStaleNode and a CodeIdentityNode, each in every condition it can be in, state() returns a non-empty string and does not raise."""
    nodes = _nodes_in_every_condition(tmp_path)

    states = {label: node.state() for label, node in nodes.items()}

    for label, state in states.items():
        assert isinstance(state, str), (label, state)
        assert state, label


@pytest.mark.parametrize(
    "case, expected",
    [
        ("under_the_output_root", "out:run1/a.parquet"),
        ("under_the_repository_root", "repo:data/raw.csv"),
        ("output_root_inside_the_repository", "out:run1/a.parquet"),
        ("under_neither", None),
        ("no_roots", None),
    ],
)
def test_saved_name_by_root(tmp_path: Path, case: str, expected: str | None) -> None:
    """saved_name returns 'out:<relative>' for a path under the output root, 'repo:<relative>' for a path under the repository root, 'out:' for a path under an output root that is inside the repository root, and the absolute POSIX path for a path under neither or when both roots are None."""
    base = tmp_path.resolve()
    repository: Path | None = base / "repo"
    output: Path | None = base / "out"
    if case == "under_the_output_root":
        path = base / "out" / "run1" / "a.parquet"
    elif case == "under_the_repository_root":
        path = base / "repo" / "data" / "raw.csv"
    elif case == "output_root_inside_the_repository":
        output = base / "repo" / "output"
        path = base / "repo" / "output" / "run1" / "a.parquet"
    elif case == "under_neither":
        path = base / "elsewhere" / "extra.csv"
    else:
        repository, output = None, None
        path = base / "repo" / "data" / "raw.csv"
    path.parent.mkdir(parents=True)
    path.write_bytes(_CONTENT)

    name = saved_name(path, repository_root=repository, output_root=output)

    assert name == (path.as_posix() if expected is None else expected)


def test_file_node_carries_its_saved_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """file_node(path, repository_root=..., output_root=...) returns a FileNode whose name is the resolved path in POSIX form and whose saved_name is saved_name of that path, also when the roots are given as symlinks to them; with no root given saved_name is None; two nodes for two paths have different signatures; run_directory_node(path, sentinel, output_root=...) gives a run directory under the output root its 'out:' name."""
    base = tmp_path.resolve()
    repository, output = base / "repo", base / "out"
    resolved = repository / "data" / "raw.csv"
    resolved.parent.mkdir(parents=True)
    resolved.write_bytes(_CONTENT)
    output.mkdir()
    repository_link, output_link = base / "repo_link", base / "out_link"
    repository_link.symlink_to(repository, target_is_directory=True)
    output_link.symlink_to(output, target_is_directory=True)
    monkeypatch.chdir(repository)

    node = file_node("data/../data/raw.csv", repository_root=repository, output_root=output)
    product = file_node(
        output / "data" / "raw.csv", repository_root=repository, output_root=output
    )
    without_roots = file_node(resolved)
    through_links = file_node(
        resolved, repository_root=repository_link, output_root=output_link
    )
    product_through_links = file_node(
        output / "data" / "raw.csv", repository_root=repository_link, output_root=output_link
    )
    run_directory = run_directory_node(
        output / "run1" / "sims" / "toy", _SENTINEL, output_root=output
    )

    assert through_links.saved_name == "repo:data/raw.csv"
    assert product_through_links.saved_name == "out:data/raw.csv"
    assert run_directory.saved_name == "out:run1/sims/toy"
    assert isinstance(node, FileNode)
    assert node.path == resolved
    assert node.name == resolved.as_posix()
    assert node.saved_name == saved_name(
        resolved, repository_root=repository, output_root=output
    )
    assert node.saved_name == "repo:data/raw.csv"
    assert product.saved_name == "out:data/raw.csv"
    assert without_roots.saved_name is None
    assert without_roots.name == resolved.as_posix()
    assert node.signature != product.signature


def test_install_saved_names_replaces_both_pytask_functions(tmp_path: Path) -> None:
    """After install_saved_names(), _pytask.lockfile.build_portable_node_id and _pytask.state.build_portable_node_id return a node's saved_name when it is a non-empty string, and pytask's own id for a node whose saved_name is None and for a node without that attribute; a second call changes nothing."""
    root = tmp_path / "state"
    path = tmp_path / "data" / "raw.csv"
    named = FileNode(name=path.as_posix(), path=path, saved_name="repo:data/raw.csv")
    unnamed = FileNode(name=path.as_posix(), path=path)
    plain = PathNode(name=path.as_posix(), path=path)
    code = AlwaysStaleNode(name="step::code")
    # pytask's own id of a path node is its path relative to the root.
    relative = Path(os.path.relpath(path, root)).as_posix()

    # The replacement is left in place: it gives every other node pytask's own id, and
    # dagger's plugin makes it in any process that builds.
    install_saved_names()
    installed = [getattr(module, _PORTABLE_ID) for module in _PYTASK_MODULES]
    install_saved_names()
    installed_again = [getattr(module, _PORTABLE_ID) for module in _PYTASK_MODULES]

    for function, function_again in zip(installed, installed_again):
        assert function_again is function
    for module in _PYTASK_MODULES:
        assert _portable_id(module, named, root) == "repo:data/raw.csv", module.__name__
        assert _portable_id(module, unnamed, root) == relative, module.__name__
        assert _portable_id(module, plain, root) == relative, module.__name__
        assert _portable_id(module, code, root) == "step::code", module.__name__


def test_loading_the_plugin_installs_saved_names(tmp_path: Path) -> None:
    """In a new process that only imports vivarium.dagger.bridge.plugin, _pytask.lockfile and _pytask.state hold one build_portable_node_id, which returns a node's saved_name."""
    loaded = run_child(_PLUGIN_LOAD, str(tmp_path / "data" / "raw.csv"))

    assert loaded == {
        "same": True,
        "lockfile": "repo:data/raw.csv",
        "state": "repo:data/raw.csv",
    }


@pytest.mark.parametrize("module", _PYTASK_MODULES, ids=lambda module: module.__name__)
def test_install_saved_names_raises_when_pytask_has_no_such_function(
    monkeypatch: pytest.MonkeyPatch, module: ModuleType
) -> None:
    """With build_portable_node_id removed from _pytask.lockfile or from _pytask.state (monkeypatched), install_saved_names raises RuntimeError whose message names that module."""
    # Setting each function to itself makes monkeypatch restore it after the test.
    for held_by in _PYTASK_MODULES:
        monkeypatch.setattr(held_by, _PORTABLE_ID, getattr(held_by, _PORTABLE_ID))
    monkeypatch.delattr(module, _PORTABLE_ID)

    with pytest.raises(RuntimeError, match=re.escape(module.__name__)):
        install_saved_names()
