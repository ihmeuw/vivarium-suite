"""Producer/consumer wiring: resolve declared file keys to shared nodes.

A pipeline names each file it reads or writes with a logical key. An output registers its key
against one resolved file node under the run's output directory, or against a run
directory node for a key registered by
:meth:`~vivarium.dagger.backend.wiring.FileRegistry.register_directory_output`.
An input naming that key resolves to the producer's own node. pytask draws the
producer-to-consumer edge from the node's path: a path node's signature is a hash of its
path, and pytask's graph keeps one node per signature. Sharing the producer's node keeps
the node's type, which matters for a run directory: a plain path node for the same
directory, added after the run directory node, replaces it in the graph and makes the
build fail with ``IsADirectoryError``. The output root and run name namespace produced
paths, so two runs write to distinct directories.

This is a plain registry, not a container class: a pipeline builds its tasks into
a list and hands them to :func:`~vivarium.dagger.backend.build.build`.
Register every output before resolving inputs. The guards here are the ones pytask
cannot make for us -- a hard error when two keys resolve to one path (which pytask
would otherwise silently merge), a hard error when a step declares a root input's key
as its output (which would otherwise shadow the root input for every consumer), a
hard error when one key is registered as both a file output and a run directory
output, and a did-you-mean on a mistyped key. An unresolved input (no producer and no root-input
file) is caught here with a did-you-mean; everything heavier (a cycle, two tasks
claiming one output) is left to pytask, which fails safe.
"""

import difflib
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath

from pytask import PathNode

from vivarium.dagger.backend.nodes import RunDirectoryNode, file_node, run_directory_node

FileKey = str
"""A logical file name, resolved to a node under the run's output directory.

The node is a file node, or a run directory node for a key registered by
:meth:`~vivarium.dagger.backend.wiring.FileRegistry.register_directory_output`.
"""

_LISTED_KEYS = 10
"""How many registered keys an unresolved input's message lists when no key is close."""


class WiringError(Exception):
    """A definition-time error in how a pipeline's files are wired or supplied."""


class FileRegistry:
    """Resolve declared file keys to shared nodes for one run.

    A key resolves to a file node, or to a run directory node when it is registered by
    :meth:`register_directory_output`.

    Parameters
    ----------
    output_root
        Directory under which produced files live.
    run_name
        Names this run's output subdirectory, so two runs do not collide.
    root_inputs
        Source files the pipeline consumes but does not produce, keyed by the same
        logical key an input names. Resolved to a file node when the file exists.
    repository_root
        The pipeline's repository root, or ``None``. With the output root, it gives each
        node its name in ``pytask.lock`` (see
        :func:`~vivarium.dagger.backend.nodes.saved_name`).
    """

    def __init__(
        self,
        output_root: Path | str,
        run_name: str,
        root_inputs: Mapping[FileKey, Path | str] | None = None,
        *,
        repository_root: Path | str | None = None,
    ) -> None:
        self._output_root = Path(output_root).resolve()
        self._repository_root = (
            None if repository_root is None else Path(repository_root).resolve()
        )
        self._run_dir = self._output_root / run_name
        self._root_inputs = {key: Path(p).resolve() for key, p in (root_inputs or {}).items()}
        self._producers: dict[FileKey, PathNode] = {}
        # Seed the collision guard with root-input paths so an output cannot land on
        # one and be silently merged into it by pytask.
        self._key_by_path: dict[Path, FileKey] = {
            path: key for key, path in self._root_inputs.items()
        }

    @property
    def saved_name_roots(self) -> dict[str, Path | None]:
        """The resolved repository root and output root, as keyword arguments of a node."""
        return {"repository_root": self._repository_root, "output_root": self._output_root}

    def path_for(self, key: FileKey) -> Path:
        """Return the resolved path a produced ``key`` resolves to for this run."""
        return (self._run_dir / key).resolve()

    def key_for(self, path: Path | str) -> FileKey | None:
        """Return the key of the registered output or root input at ``path``, or ``None``.

        ``path`` is resolved first, so a relative path or one through a symlink still
        matches.

        Parameters
        ----------
        path
            A file path, such as a node's path.

        Returns
        -------
            The output key or root-input key registered at ``path``, or ``None`` if no
            key is registered there.
        """
        return self._key_by_path.get(Path(path).resolve())

    def check_output(self, key: FileKey) -> Path:
        """Return ``key``'s path, raising as :meth:`register_output` would for it.

        Nothing is registered, so a step with several outputs can check every key before
        it registers any.

        Parameters
        ----------
        key
            The output's logical key.

        Returns
        -------
            The absolute path that ``key`` resolves to.

        Raises
        ------
        WiringError
            In each case in which :meth:`register_output` raises it for ``key``, with the
            same message.
        """
        resolved = self._claim_output_path(key)
        if isinstance(self._producers.get(key), RunDirectoryNode):
            raise WiringError(
                f"output {key!r} is already registered as a run directory; a step cannot "
                "also produce it as a file."
            )
        return resolved

    def register_output(self, key: FileKey) -> PathNode:
        """Register ``key`` as produced by a step and return its file node.

        Registering the same key again returns the same node, so two tasks claiming
        one output is left for pytask to reject.

        Parameters
        ----------
        key
            The output's logical key.

        Returns
        -------
            The file node the key resolves to, shared with any consumer of the key.

        Raises
        ------
        WiringError
            If ``key`` is itself a declared root input, which a step cannot also
            produce, if a different key -- an output or a declared root input --
            already resolves to this key's path, or if ``key`` is already registered as
            a directory output by :meth:`register_directory_output`. The last message
            names the key.
        """
        resolved = self.check_output(key)
        node = self._producers.get(key)
        if node is None:
            node = file_node(resolved, **self.saved_name_roots)
            self._producers[key] = node
            self._key_by_path[resolved] = key
        return node

    def register_directory_output(self, key: FileKey, sentinel: str) -> RunDirectoryNode:
        """Register ``key`` as a run directory produced by a step and return its node.

        The directory is at :meth:`path_for` of ``key``, and its state is the content of
        its ``sentinel`` file, as :class:`~vivarium.dagger.backend.nodes.RunDirectoryNode`
        describes. A consumer names ``key`` as its input, and :meth:`resolve_input`
        returns this same node, so the consumer gets an edge to the producer and receives
        the directory's path. :meth:`key_for` of the directory's path returns ``key``.
        Registering the same key again returns the same node.

        Parameters
        ----------
        key
            The run directory's logical key.
        sentinel
            The file name, inside the directory, that the producing command writes last.

        Returns
        -------
            The run directory node the key resolves to, shared with any consumer of the
            key.

        Raises
        ------
        WiringError
            If ``key`` is a declared root input or a different key already resolves to
            the directory's path, with the same messages as :meth:`register_output`, or
            if ``key`` is already registered as a file output by :meth:`register_output`,
            with a message that names the key.
        """
        resolved = self._claim_output_path(key)
        node = self._producers.get(key)
        if node is None:
            directory = run_directory_node(resolved, sentinel, **self.saved_name_roots)
            self._producers[key] = directory
            self._key_by_path[resolved] = key
            return directory
        if not isinstance(node, RunDirectoryNode):
            raise WiringError(
                f"output {key!r} is already registered as a file; a step cannot also "
                "produce it as a run directory."
            )
        return node

    def _claim_output_path(self, key: FileKey) -> Path:
        """Return ``key``'s path, refusing a root input's key or a path another key holds."""
        source = self._root_inputs.get(key)
        if source is not None:
            raise WiringError(
                f"output {key!r} is a declared root input at {source}; a step cannot "
                "also produce it."
            )
        resolved = self.path_for(key)
        claimant = self._key_by_path.get(resolved)
        if claimant is not None and claimant != key:
            raise WiringError(
                f"keys {claimant!r} and {key!r} resolve to one path {resolved}."
            )
        return resolved

    def resolve_input(self, key: FileKey) -> PathNode:
        """Resolve an input ``key`` to the node that produces it, or a root-input file.

        Parameters
        ----------
        key
            The input's logical key.

        Returns
        -------
            The node a producer registered for ``key``, shared so that the consumer's
            input keeps the producer's node type, such as a run directory node (pytask
            draws the edge from the node's path), or a file node for a declared root
            input that exists on disk.

        Raises
        ------
        WiringError
            If ``key`` has no registered producer and no root-input file on disk. The
            message for a key that is neither produced nor a root input reads
            ``input '<key>' is unresolved: no registered producer and no root input.``
            and ends with a did-you-mean suggestion, ``Did you mean '<close key>'?``,
            when a registered key is close. Closeness is judged on the file name
            without its suffix, among the registered keys in the same directory with
            the same suffix, so a shared directory and ``.parquet`` alone make no key
            close; when no registered key shares both, or ``key`` has no suffix, whole
            keys are compared. When no key is close,
            the message ends with the keys registered so far instead, produced keys
            and root-input keys together in sorted order: ``The keys registered so far
            are 'a.csv', 'b.csv'.``, or the first ten followed by ``, and <N> more.``
            when there are more than ten, or ``No keys are registered so far.`` when
            there are none. A step's producers are registered before the step, so the
            list holds only the keys of root inputs and of steps declared before it.
        """
        produced = self._producers.get(key)
        if produced is not None:
            return produced
        source = self._root_inputs.get(key)
        if source is not None:
            if not source.exists():
                raise WiringError(
                    f"input {key!r} is unresolved: declared as a root input but no file "
                    f"at {source}."
                )
            return file_node(source, **self.saved_name_roots)
        known = sorted({*self._producers, *self._root_inputs})
        hint = _closest_key(key, known)
        ending = f"Did you mean {hint!r}?" if hint is not None else _registered_keys(known)
        raise WiringError(
            f"input {key!r} is unresolved: no registered producer and no root input. "
            f"{ending}"
        )


def _closest_key(key: FileKey, known: list[FileKey]) -> FileKey | None:
    """Return the key in ``known`` closest to ``key``, comparing stems among its siblings."""
    path = PurePosixPath(key)
    # Filtering on parent and suffix makes each stem name exactly one key.
    by_stem = {
        PurePosixPath(name).stem: name
        for name in known
        if path.suffix
        and PurePosixPath(name).suffix == path.suffix
        and PurePosixPath(name).parent == path.parent
    }
    if by_stem:
        match = difflib.get_close_matches(path.stem, list(by_stem), n=1)
        return by_stem[match[0]] if match else None
    match = difflib.get_close_matches(key, known, n=1)
    return match[0] if match else None


def _registered_keys(keys: list[FileKey]) -> str:
    """Return the sentence listing up to ``_LISTED_KEYS`` of the sorted ``keys``."""
    if not keys:
        return "No keys are registered so far."
    return f"The keys registered so far are {_quoted_list(keys, _LISTED_KEYS)}."


def _quoted_list(names: Sequence[str], limit: int) -> str:
    """Quote and join the first ``limit`` names, then count the rest as ``and N more``."""
    listed = ", ".join(repr(name) for name in names[:limit])
    rest = len(names) - limit
    return f"{listed}, and {rest} more" if rest > 0 else listed
