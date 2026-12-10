"""Node constructors for backend tasks.

A file node and a run directory node always give a state. When the file is missing or
cannot be read, the state is a new string on every call, so the step that reads or writes
the file runs, and the node's ``condition()`` says which of the two it is.
:mod:`~vivarium.dagger.bridge.plugin` fails a step that has such an input or product, so
no such state is saved. pytask saves each of these nodes in ``pytask.lock`` under its
``saved_name``, which does not hold the path of the repository checkout.
"""

import hashlib
import json
import os
import stat
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import _pytask.lockfile
import _pytask.state
from _pytask.path import HashPathCache
from pytask import PathNode, PNode

Condition = Literal["ok", "missing", "unreadable"]
"""Whether a node can give a state.

The value is ``"ok"`` when the node's file exists and can be read, ``"missing"`` when it
does not exist, and ``"unreadable"`` when it exists and cannot be read as what the node
expects.
"""

CONDITION_WORDING: Mapping[Condition, str] = {
    "missing": "is missing",
    "unreadable": "cannot be read",
}
"""What a message says after a node's name for each condition that is not ``"ok"``."""

_Guard = tuple[int, int, int, int]
"""A file's size, modification time, change time and inode, read from an open file."""


def _hash_bytes(path: Path, guard: _Guard) -> str:
    """Return the file's sha256 hex digest, read by an open of its own."""
    # ``guard`` is not used here, but it is part of pytask's cache key and must stay.
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


# pytask types memoize with a ty-only Intersection, which mypy cannot read.
_hash_file = cast(Callable[[Path, _Guard], str], HashPathCache.memoize(_hash_bytes))
"""``_hash_bytes`` behind pytask's file-hash cache, keyed by ``path`` and ``guard``."""


def _local_path(node: PathNode) -> Path:
    """Return the node's path, which dagger always makes a local path."""
    assert isinstance(node.path, Path)
    return node.path


def _examine(path: Path) -> tuple[Condition, _Guard | None]:
    """Return the condition of the file at ``path`` and, when it is ok, its guard."""
    try:
        # Without O_NONBLOCK, opening a named pipe waits for a writer.
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            # A stat by path can return old attributes on shared storage.
            status = os.fstat(descriptor)
        finally:
            os.close(descriptor)
    except FileNotFoundError:
        return "missing", None
    except (OSError, ValueError):
        return "unreadable", None
    if not stat.S_ISREG(status.st_mode):
        return "unreadable", None
    return "ok", (status.st_size, status.st_mtime_ns, status.st_ctime_ns, status.st_ino)


def _file_state(path: Path) -> str:
    """Return the hash of the file at ``path``, or a new string if it is not ok."""
    condition, guard = _examine(path)
    if guard is not None:
        try:
            digest: str = _hash_file(path, guard)
        except OSError:
            condition = "unreadable"
        else:
            return digest
    return f"{condition}-{uuid.uuid4().hex}"


@dataclass(kw_only=True)
class FileNode(PathNode):
    """A declared file, whose state is the hash of its bytes.

    The hash is kept in pytask's own file-hash cache (``.pytask/file_hashes.json`` under
    the state directory) under the file's path, size, modification time, change time and
    inode. A file replaced or rewritten with its size and modification time kept
    therefore gets a new state, and an unchanged file's bytes are read once after its
    attributes change and not again. The attributes are read from an open file, never by
    a ``stat`` of the path, and the bytes are read by a second open. A file replaced
    between the two is cached under attributes that never occur again, so the next build
    hashes it again.

    ``signature`` is pytask's ``PathNode`` signature, a hash of the absolute path, so two
    files are never one node.
    """

    saved_name: str | None = None
    """The name of the file's entry in ``pytask.lock``, or ``None`` for pytask's own name
    (the path relative to the state directory). See :func:`saved_name`."""

    def condition(self) -> Condition:
        """Return whether the file exists and is a readable regular file; never raise."""
        return _examine(_local_path(self))[0]

    def state(self) -> str:
        """Return the sha256 hex digest of the file's bytes; never raise.

        When :meth:`condition` is not ``"ok"``, return ``"<condition>-<id>"`` with a new
        id on every call, which matches no saved state.
        """
        return _file_state(_local_path(self))


def saved_name(
    path: Path, *, repository_root: Path | None = None, output_root: Path | None = None
) -> str:
    """Return the name under which the file at ``path`` is saved in ``pytask.lock``.

    Parameters
    ----------
    path
        The resolved path of the file or run directory.
    repository_root
        The pipeline's repository root, which is resolved here, or ``None``.
    output_root
        The pipeline's output root, which is resolved here, or ``None``.

    Returns
    -------
        ``"out:<path relative to output_root>"`` for a path under the output root,
        ``"repo:<path relative to repository_root>"`` for a path under the repository
        root, and the absolute path otherwise, each in POSIX form. The output root is
        tested first, so an output root inside the repository gives ``out:`` names.
    """
    for prefix, root in (("out:", output_root), ("repo:", repository_root)):
        if root is None:
            continue
        resolved_root = root.resolve()
        if path.is_relative_to(resolved_root):
            return prefix + path.relative_to(resolved_root).as_posix()
    return path.as_posix()


def saved_names(nodes: Mapping[str, PNode]) -> dict[str, str]:
    """Return, for each node in ``nodes``, its ``saved_name``, or else its ``name``.

    The ``name`` is used for a node whose ``saved_name`` is missing, ``None`` or empty.
    """
    names: dict[str, str] = {}
    for key, node in nodes.items():
        saved = getattr(node, "saved_name", None)
        names[key] = saved if isinstance(saved, str) and saved else node.name
    return names


def _saved_name_or_none(
    resolved: Path, repository_root: Path | None, output_root: Path | None
) -> str | None:
    """Return ``saved_name`` of ``resolved`` under the roots, or None when no root is given."""
    if repository_root is None and output_root is None:
        return None
    return saved_name(resolved, repository_root=repository_root, output_root=output_root)


def node_condition(node: object) -> Condition:
    """Return ``node.condition()`` for a node that has one, and ``"ok"`` for any other node."""
    condition: Callable[[], Condition] | None = getattr(node, "condition", None)
    return "ok" if condition is None else condition()


def describe_unusable(head: str, nodes: Iterable[object]) -> str | None:
    """Return ``head`` and a line per node that is missing or cannot be read, or None.

    Each line is indented and reads ``"<path> is missing"`` or ``"<path> cannot be
    read"``, in sorted order, with the node's name for a node that has no path. The
    result is ``None`` when every node is ok.
    """
    lines: list[str] = []
    for node in nodes:
        condition = node_condition(node)
        if condition != "ok":
            label = getattr(node, "path", None) or getattr(node, "name", node)
            lines.append(f"\n    {label} {CONDITION_WORDING[condition]}")
    return head + "".join(sorted(lines)) if lines else None


_pytask_node_id: Callable[[Any, Path], str] | None = getattr(
    _pytask.lockfile, "build_portable_node_id", None
)
"""pytask's own ``build_portable_node_id``, read before :func:`install_saved_names`."""


def _saved_node_id(node: Any, root: Path) -> str:
    """Return the node's ``saved_name`` if it is a non-empty string, else pytask's name."""
    name = getattr(node, "saved_name", None)
    if isinstance(name, str) and name:
        return name
    assert _pytask_node_id is not None  # install_saved_names raises before this is used.
    return _pytask_node_id(node, root)


def install_saved_names() -> None:
    """Make pytask save a node under its ``saved_name`` when it has one.

    pytask names a lockfile entry with ``build_portable_node_id``, which both
    ``_pytask.lockfile`` and ``_pytask.state`` hold. This replaces the function in both
    with one that returns a node's ``saved_name`` when it is a non-empty string and
    pytask's own name otherwise. Calling it again changes nothing.

    Raises
    ------
    RuntimeError
        If either pytask module has no ``build_portable_node_id``, which means this
        pytask version names entries another way. The message names the module.
    """
    for module in (_pytask.lockfile, _pytask.state):
        if not hasattr(module, "build_portable_node_id"):
            raise RuntimeError(
                f"{module.__name__} has no build_portable_node_id, so this pytask version "
                "names the entries of pytask.lock in a way that vivarium-dagger does not "
                "support."
            )
        setattr(module, "build_portable_node_id", _saved_node_id)


def file_node(
    path: Path | str,
    *,
    repository_root: Path | None = None,
    output_root: Path | None = None,
) -> FileNode:
    """Return the node of the file at ``path``, named by its resolved path in POSIX form.

    Its ``saved_name`` is :func:`saved_name` of the resolved path under the two roots,
    or ``None`` when neither root is given.
    """
    resolved = Path(path).resolve()
    name = _saved_name_or_none(resolved, repository_root, output_root)
    return FileNode(name=resolved.as_posix(), path=resolved, saved_name=name)


@dataclass(kw_only=True)
class RunDirectoryNode(PathNode):
    """A directory written whole by one command, whose state is a sentinel file inside it.

    The command writes the sentinel last, only once everything else in the directory is
    complete. The node's state is the hash of that one file, kept as for a
    :class:`FileNode`, so a directory without it counts as missing and its producer runs
    again, and a new sentinel marks the directory changed for its consumers. The other
    files in the directory are not hashed.

    ``load()`` returns the directory's path, so a consumer receives the directory and
    reads the files in it. The directory cannot be saved from a value. ``signature`` is
    pytask's ``PathNode`` signature, a hash of the path, so the node keeps one identity in
    the DAG across builds.
    """

    sentinel: str
    """The file name, inside the directory, of the file whose content is the node's state."""
    saved_name: str | None = None
    """The name of the directory's entry in ``pytask.lock``, as for a :class:`FileNode`."""

    def condition(self) -> Condition:
        """Return whether the sentinel exists and is a readable regular file; never raise.

        A directory that is itself a file is ``"unreadable"``.
        """
        return _examine(_local_path(self) / self.sentinel)[0]

    def state(self) -> str:
        """Return the sha256 hex digest of the sentinel's bytes; never raise.

        When :meth:`condition` is not ``"ok"``, return a new string on every call, as
        :meth:`FileNode.state` does.
        """
        return _file_state(_local_path(self) / self.sentinel)

    def save(self, value: Any) -> None:
        """Reject saves: the directory is written by its command, not saved from a value.

        Raises
        ------
        TypeError
            Always.
        """
        raise TypeError(
            f"The run directory {self.path} is written by its command and cannot be saved "
            f"from a value of type {type(value).__name__}."
        )


def run_directory_node(
    path: Path | str,
    sentinel: str,
    *,
    repository_root: Path | None = None,
    output_root: Path | None = None,
) -> RunDirectoryNode:
    """Return a node for the run directory at ``path`` whose state is its ``sentinel`` file.

    ``sentinel`` is a file name inside the directory. The node's name, path and
    ``saved_name`` are those of the directory, as for :func:`file_node`.
    """
    resolved = Path(path).resolve()
    name = _saved_name_or_none(resolved, repository_root, output_root)
    return RunDirectoryNode(
        name=resolved.as_posix(), path=resolved, sentinel=sentinel, saved_name=name
    )


@dataclass
class AlwaysStaleNode:
    """A read-only node that reports a new state on every build, so its task always re-runs.

    This is the default code identity of a task built without a ``code_id``, and the
    identity of a step whose code cannot be placed. With no way to prove that the step's
    code is unchanged between builds, the safe default is to assume it changed and re-run.
    A python step whose code can be placed gets a
    :class:`~vivarium.dagger.backend.code_identity.CodeIdentityNode` instead, which lets it
    skip when its code is unchanged.

    It satisfies pytask's node protocol as a dependency. ``state()`` returns a fresh
    value on every call, which never matches the state pytask recorded on the previous
    build, so the step is always out of date on this dimension. ``signature`` is stable, so
    the node keeps one identity in the DAG across builds.
    """

    name: str
    """Identifier for the node, unique within its task."""
    attributes: dict[Any, Any] = field(default_factory=dict)
    """pytask node attributes; unused, kept to satisfy the node protocol."""

    @property
    def signature(self) -> str:
        """A stable hash of the node name, so its DAG identity is fixed across builds."""
        return hashlib.sha256(self.name.encode()).hexdigest()

    def state(self) -> str | None:
        """Return a fresh value on every call, so the node always compares as changed."""
        return uuid.uuid4().hex

    def load(self, is_product: bool = False) -> "AlwaysStaleNode":
        """Return the node itself; a code identity carries no value the task reads."""
        return self

    def save(self, value: Any) -> None:
        """Reject saves: this is a dependency, not a product."""
        raise NotImplementedError("AlwaysStaleNode is a dependency and cannot be saved.")


@dataclass
class ParametersNode:
    """A step's parameters: which file each argument and each product is.

    pytask saves a state for each node a step depends on, but not which argument a node
    is passed as, and it does not notice a dependency that was removed. This node's state
    covers both. It holds the saved name of each file, as ``pytask.lock`` does (see
    :func:`saved_name`), so the state is the same from another checkout and into another
    output root for files under the repository root or the output root. A file outside
    both roots is named by its absolute path. The state does not change when the content
    of an input file changes. For a command step that names its script, the node also
    holds the command template, the parameter values and ``env`` as written.
    """

    name: str
    """The node's name, ``"<step>::parameters"``, which is unique in the pipeline."""
    text: str
    """The canonical JSON of the step's parameters, as :func:`parameters_node` builds it."""
    attributes: dict[Any, Any] = field(default_factory=dict, compare=False)
    """pytask node attributes; unused, kept to satisfy the node protocol."""

    @property
    def signature(self) -> str:
        """Return a hash of the node's name, so no two steps share a node."""
        return hashlib.sha256(self.name.encode()).hexdigest()

    def state(self) -> str:
        """Return the sha256 hex digest of ``text``."""
        return hashlib.sha256(self.text.encode()).hexdigest()

    def load(self, is_product: bool = False) -> "ParametersNode":
        """Return the node itself; a step's function does not receive it."""
        return self

    def save(self, value: Any) -> None:
        """Refuse to save, since the node is read-only."""
        raise NotImplementedError("ParametersNode is a dependency and cannot be saved.")


def parameters_node(
    step: str,
    *,
    inputs: Mapping[str, str],
    outputs: Mapping[str, str],
    template: str | None = None,
    values: Mapping[str, str | int | float | bool | None] | None = None,
    env: str | None = None,
) -> ParametersNode:
    """Return the parameters node of the step named ``step``.

    Parameters
    ----------
    step
        The step's name.
    inputs
        The saved name of the file of each input, by argument name, as
        :func:`saved_names` gives it. A file outside the repository root and the output
        root is named by its absolute path, as in ``pytask.lock``.
    outputs
        The saved name of the file of each product, by output name, in the same form.
    template
        The command of a script step as its author wrote it, with its placeholders, or
        ``None`` for any other step.
    values
        The value of each parameter of a script step, by name. Not used when
        ``template`` is ``None``.
    env
        The environment of a script step as its author wrote it, not its resolved
        prefix, which differs between machines. Not used when ``template`` is ``None``.

    Returns
    -------
        A node named ``"<step>::parameters"`` whose ``text`` is canonical JSON with the
        two keys ``"inputs"`` and ``"outputs"``: keys sorted at every level, no
        insignificant white space, ASCII only. Two calls whose mappings differ only in
        key order give equal text. With a ``template``, the JSON also has the keys
        ``"template"``, ``"values"`` and ``"env"``, and the values ``1``, ``1.0``,
        ``True``, ``"1"`` and ``None`` give different text.
    """
    content: dict[str, Any] = {"inputs": dict(inputs), "outputs": dict(outputs)}
    if template is not None:
        content["env"] = env
        content["template"] = template
        content["values"] = dict(values or {})
    text = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return ParametersNode(name=f"{step}::parameters", text=text)
