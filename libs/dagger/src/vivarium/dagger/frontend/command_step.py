"""Author a pipeline step as a shell command.

:func:`command_step` compiles one shell command into a single backend
:class:`~vivarium.dagger.backend.task.Task` whose ``run`` is the command string. Use it
when a step needs another environment than the pipeline's, or when the work is already a
command-line tool or a script; otherwise use
:func:`~vivarium.dagger.frontend.python_step.python_step`, which always runs in the
pipeline's own process.

The step's inputs and outputs are wired through the shared
:class:`~vivarium.dagger.backend.wiring.FileRegistry`, so downstream steps get real
edges to its outputs, and each one reaches the command as its absolute path through a
named ``{placeholder}``. With an ``env``,
:func:`~vivarium.dagger.backend.build.run_command` puts that environment's ``bin``
directories first on ``PATH`` for the whole command.

A step that names its ``script`` can be skipped. Its code identity starts at the script,
and its parameters node holds the command as written, the values of its ``parameters``
and its ``env`` as written, so the step runs again when the code that the script
imports, the template, a value or ``env`` changes. For any other command step the command, with every path in
it, is hashed with the step, and the code identity is always out of date, so the step runs on
every build.
"""

import difflib
import keyword
import shlex
import string
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pytask import PathNode

from vivarium.dagger.backend.build import SCRIPT_TOKEN as SCRIPT_TOKEN
from vivarium.dagger.backend.code_identity import CodeIdentityNode
from vivarium.dagger.backend.env import resolve_env_prefix
from vivarium.dagger.backend.nodes import parameters_node, saved_names
from vivarium.dagger.backend.task import Task
from vivarium.dagger.backend.wiring import FileKey, FileRegistry, WiringError
from vivarium.dagger.frontend.notebook_step import (
    _RESERVED_NAMES,
    _check_nested_outputs,
    _output_label,
)

_VALUE_TYPES = (str, int, float, bool, type(None))
"""The types a parameter value may have."""


def command_step(
    command: str,
    *,
    outputs: Mapping[str, FileKey],
    registry: FileRegistry,
    inputs: Mapping[str, FileKey] | None = None,
    env: str | None = None,
    resources: dict[str, Any] | None = None,
    name: str | None = None,
    script: str | None = None,
    parameters: Mapping[str, str | int | float | bool | None] | None = None,
    repository_root: Path | None = None,
) -> Task:
    """Compile the shell ``command`` into one task wired through ``registry``.

    Each ``{name}`` placeholder in ``command`` is replaced by the absolute path of the
    input or output of that name, quoted for the shell. Do not put quotes around a
    placeholder. Write ``{{`` and ``}}`` for a literal brace, as with
    :meth:`str.format`: a shell variable ``${VAR}`` is written ``${{VAR}}``, and the
    ``awk`` program ``'{print $1}'`` is written ``'{{print $1}}'``. The command does not
    have to use every input and output name.

    The command runs under bash with ``pipefail`` set
    (:data:`~vivarium.dagger.runtime.command.STEP_SHELL`), both locally and on a compute
    node, so a pipe ``a | b`` fails when ``a`` fails. A pipe whose left side does not
    stop by itself, such as ``yes y | tool``, therefore always fails. The command runs
    in the working directory of the ``dagger`` process.

    Before the command runs, the parent directory of every output is created; if that
    fails, the command does not run. Outputs that an earlier run left are not removed,
    so the command must write every output on every run: an output left by an earlier
    run counts as written.

    Parameters
    ----------
    command
        The shell command, with a ``{name}`` placeholder for each input or output path
        it uses.
    outputs
        Maps placeholder names to the file keys of the files the command writes. Each
        key is registered with ``registry`` as an output of the step. It must have at
        least one entry, and each key must resolve to its own path.
    registry
        The producer/consumer registry that resolves file keys to nodes.
    inputs
        Maps placeholder names to the file keys the registry resolves to the producing
        step's node (or a declared root input). An input that the command does not name
        still orders the step after its producer and marks the step out of date when its
        file changes.
    env
        The environment whose ``bin`` directories go first on ``PATH`` while the command
        runs: a conda env or venv name, or a path to its prefix. Resolved when the
        pipeline is built or planned, not here; a step with ``script`` also resolves
        it when the step is added, and keeps the result for the process. An ``env`` that
        does not resolve then is still accepted and is reported by the build; until it
        resolves, the step's code part is not established. ``None`` runs the command with the
        ``PATH`` of the process that runs it. For a local run that is the ``dagger``
        process's ``PATH`` as it is. For a run through Jobmon it is the compute node's
        ``PATH`` with the ``bin`` directory of the environment ``dagger`` runs in put
        first. Name the environment when the command needs a tool from a particular one,
        so that both kinds of run find the same tool.
    resources
        Jobmon-shaped compute resources, carried on the task for the cluster bridge to
        read later.
    name
        The step's name, which becomes the task name. Defaults to the ``outputs`` key
        when ``outputs`` has one entry, and is required when it has more than one.
    script
        The Python script the command runs, as a path relative to ``repository_root``.
        The command must name it with ``{__script__}``, which is replaced by the
        script's absolute path. The script is not a file input: the step's code identity
        starts at it, with the script's directory first on the search path, so the step
        runs again when the code of the script or of a first-party file it imports
        changes. With ``env``, the imports are followed on the search path of that
        environment's ``python``. Only this script and the first-party modules it
        imports are followed. Code that the command runs in any other way, such as a
        second script named in the command, ``python -m`` or a shell pipeline, is not
        followed, and an edit to it does not make the step run; give such a step no
        ``script``, or make it a python step. ``None`` gives a step that runs on every
        build.
    parameters
        Values for a step that names its ``script``, by placeholder name. Each
        ``{name}`` in the command is replaced by ``str()`` of the value, quoted for the
        shell. A changed value, a changed ``command`` text or a changed ``env`` makes
        the step run again.
    repository_root
        The pipeline's repository root, which ``script`` is relative to.

    Returns
    -------
        One :class:`~vivarium.dagger.backend.task.Task` whose ``run`` is the command with
        its placeholders replaced, preceded by the creation of the output directories;
        whose ``env`` is ``env``; whose inputs are the resolved input nodes (the
        producing step's own node for a produced key, or a node at the file's path for a
        root input) and whose outputs are the registry's nodes for the ``outputs`` keys,
        each keyed by its placeholder name; and whose resources are ``resources``, or
        ``{}`` when it is ``None``. Equal arguments give an identical command, whatever
        the order of the mappings. For a step that names its ``script``, the code
        identity is a :class:`~vivarium.dagger.backend.code_identity.CodeIdentityNode`,
        the parameters node also holds ``command``, ``parameters`` and ``env`` as
        written, so a changed ``env`` makes the step run again, and ``compare_command``
        is ``False``.

    Raises
    ------
    vivarium.dagger.backend.wiring.WiringError
        If an input key resolves to no producer and no root input, or an ``outputs`` key
        is a declared root input, resolves to a path that is not strictly inside the
        run's output directory, resolves to a declared root input's path or a folder
        that holds one (with the messages of
        :meth:`~vivarium.dagger.backend.wiring.FileRegistry.check_not_root_input`),
        resolves to the path of another step's output, or resolves to a path inside
        another step's output or one that contains it. The message starts with
        ``Step '<name>':``, followed by the registry's message, which names the file
        key. The same key claimed by two steps is left for the build to reject.
    ValueError
        If ``command`` is empty or only whitespace; ``name`` or ``env`` is given and
        empty; ``outputs`` is empty; ``name`` is ``None`` and ``outputs`` has more than
        one entry; a name in ``inputs`` or ``outputs`` is not a valid Python identifier,
        is a Python keyword, is reserved (``__code_id__``, ``__command__``,
        ``__executed__``, ``__notebook__``, ``__output__``, ``__parameters__``,
        ``__script__``) or appears in both; ``script`` is given and ``repository_root``
        is ``None``, or ``script`` is an absolute path, leads outside the repository
        root or is not an existing file; ``script`` is given and ``command`` does not
        name ``{__script__}``, or the reverse; ``parameters`` is given without
        ``script``; a parameter's name is reserved or is an input or output name, its
        value is not a ``str``, ``int``, ``float``, ``bool`` or ``None``, or ``command``
        does not name it; two ``outputs`` keys resolve to one path (the message names
        both); one ``outputs`` key resolves to a path inside another's (the message
        names both and says one output cannot hold another); an input and an output are
        one file, by key or by resolved path (the message names both, with their keys);
        a placeholder in ``command`` is not exactly an input or output name, as for an
        unknown name, ``{}``, ``{0}``, a conversion, a format spec, an attribute or an
        index; or ``command`` has a single ``{`` or ``}`` that is not part of a
        placeholder. A placeholder message quotes the placeholder as written, lists the
        input and output names in sorted order, suggests the closest name when one is
        close, and says how to write a literal brace. The message for a single brace
        says that the command has a single ``{`` or ``}`` that is not part of a
        placeholder, lists the names and says how to write a literal brace. A ``{``
        that does not open a placeholder counts as a single brace even when a
        placeholder follows it, as in ``sh { {script}``. A placeholder that cannot be
        parsed, such as ``{out!}`` or ``{out!rr}``, is not a single brace; its message
        lists the names and says how to write a literal brace. Each message starts with
        ``Step '<name>':``, except that an empty ``name``, an empty ``outputs`` with no
        ``name``, and more than one output with no ``name`` start with
        ``command_step:``. Every one of these is raised before anything is registered.
    """
    task_name = _step_name(outputs, name, "command_step")
    if not command.strip():
        raise ValueError(
            f"Step {task_name!r}: command must not be empty or only whitespace, "
            f"got {command!r}."
        )
    if env is not None and not env:
        raise ValueError(
            f"Step {task_name!r}: env must be a non-empty string or None, got {env!r}."
        )
    if not outputs:
        raise ValueError(_no_output(f"Step {task_name!r}"))
    input_keys: dict[str, FileKey] = dict(inputs or {})
    output_keys: dict[str, FileKey] = dict(outputs)
    _check_names(task_name, input_keys, output_keys)
    values = dict(parameters or {})
    _check_parameters(task_name, values, {*input_keys, *output_keys}, script)
    root = None if repository_root is None else repository_root.resolve()
    script_path = _script_path(task_name, script, root)
    names = {*input_keys, *output_keys, *values}
    if script_path is not None:
        names.add(SCRIPT_TOKEN)
    segments = _parse_command(task_name, command, sorted(names))
    used = {field for _, field in segments}
    required = names.difference(input_keys, output_keys)
    unnamed = sorted(name for name in required if name not in used)
    if unnamed:
        raise ValueError(
            f"Step {task_name!r}: the command does not name {_quoted(unnamed)}; the "
            "command of a step with a script must name {__script__} and each parameter."
        )
    _check_shared_keys(task_name, input_keys, output_keys)

    try:
        dependencies = {
            param: registry.resolve_input(key) for param, key in input_keys.items()
        }
    except WiringError as error:
        raise WiringError(f"Step {task_name!r}: {error}") from None
    output_paths = {param: registry.path_for(key) for param, key in output_keys.items()}
    _check_paths(task_name, input_keys, dependencies, output_keys, output_paths)
    try:
        for key in output_keys.values():
            registry.check_output(key)
        _check_nested(task_name, output_keys, output_paths)
        nodes = {param: registry.register_output(key) for param, key in output_keys.items()}
    except WiringError as error:
        raise WiringError(f"Step {task_name!r}: {error}") from None

    texts: dict[str, object] = {
        param: Path(str(node.path)) for param, node in dependencies.items()
    }
    texts.update(output_paths)
    texts.update(values)
    code_id: CodeIdentityNode | None = None
    if script_path is not None:
        texts[SCRIPT_TOKEN] = script_path
        python = None if env is None else _env_python(env)
        code_id = CodeIdentityNode(
            name=f"{task_name}::code",
            start=script_path,
            repository_root=root,
            search_first=script_path.parent,
            interpreter=python if isinstance(python, Path) else None,
            interpreter_unknown=python if isinstance(python, str) else None,
        )
    return Task(
        name=task_name,
        run=_shell_command(segments, texts, output_paths.values()),
        inputs=dependencies,
        outputs=nodes,
        resources={} if resources is None else resources,
        env=env,
        code_id=code_id,
        parameters=parameters_node(
            task_name,
            inputs=saved_names(dependencies),
            outputs=saved_names(nodes),
            template=None if script_path is None else command,
            values=values,
            env=env,
        ),
        compare_command=script_path is None,
    )


def _check_parameters(
    task_name: str, values: Mapping[str, object], taken: set[str], script: str | None
) -> None:
    """Reject parameters without a script, and a parameter with a bad name or value."""
    if values and script is None:
        raise ValueError(
            f"Step {task_name!r}: parameters= is given without script=; only a step that "
            "names its script takes parameters."
        )
    for name, value in values.items():
        if name in _RESERVED_NAMES:
            raise _reserved_name(task_name, name, "parameters")
        if name in taken:
            raise ValueError(
                f"Step {task_name!r}: parameter {name!r} is also the name of an input or "
                "output; a name may appear in only one of inputs, outputs and parameters."
            )
        if type(value) not in _VALUE_TYPES:
            raise ValueError(
                f"Step {task_name!r}: parameter {name!r} has a value of type "
                f"{type(value).__name__}; a parameter value must be a str, int, float, "
                "bool or None."
            )


def _script_path(task_name: str, script: str | None, root: Path | None) -> Path | None:
    """Return the resolved path of ``script`` under ``root``, or None with no script."""
    if script is None:
        return None
    prefix = f"Step {task_name!r}: script {script!r}"
    if root is None:
        raise ValueError(
            f"{prefix} is a path relative to the repository root, and the pipeline "
            "declares no repository_root."
        )
    if Path(script).is_absolute():
        raise ValueError(
            f"{prefix} is an absolute path; give the path relative to the repository "
            f"root {str(root)!r}."
        )
    path = (root / script).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"{prefix} leads outside the repository root {str(root)!r}.")
    if not path.is_file():
        raise ValueError(f"{prefix} does not exist: there is no file at {str(path)!r}.")
    return path


_env_pythons: dict[str, Path] = {}
"""The ``python`` of each environment that resolved, by the env as written."""


def _env_python(env: str) -> Path | str:
    """Return the ``python`` of ``env``, or the resolver's message if it does not resolve."""
    known = _env_pythons.get(env)
    if known is None:
        try:
            known = Path(resolve_env_prefix(env)) / "bin" / "python"
        except RuntimeError as error:
            # The build reports the env; here it only makes the code part not established.
            return str(error)
        _env_pythons[env] = known
    return known


def _no_output(prefix: str) -> str:
    """Return the message for a step with no output, starting with ``prefix``."""
    return (
        f"{prefix}: outputs must have at least one entry; a step with no output cannot "
        "be consumed and cannot be skipped."
    )


def _step_name(outputs: Mapping[str, FileKey], name: str | None, caller: str) -> str:
    """Return the step's name; raise the errors that have no name to report, as ``caller``."""
    if name is not None:
        if not name:
            raise ValueError(f"{caller}: name must be a non-empty string, got {name!r}.")
        return name
    if not outputs:
        raise ValueError(_no_output(caller))
    if len(outputs) > 1:
        raise ValueError(
            f"{caller}: the outputs mapping has more than one entry, with keys "
            f"{_quoted(sorted(outputs.values()))}, so the step has no default name; "
            "pass name= to name it."
        )
    return next(iter(outputs.values()))


def _quoted(names: Sequence[str]) -> str:
    """Return ``names`` quoted and joined as ``'a', 'b' and 'c'``."""
    quoted = [repr(each) for each in names]
    if len(quoted) < 2:
        return "".join(quoted)
    return f"{', '.join(quoted[:-1])} and {quoted[-1]}"


def _check_names(
    task_name: str, inputs: Mapping[str, FileKey], outputs: Mapping[str, FileKey]
) -> None:
    """Reject a name that is not an identifier, is a keyword or reserved, or is used twice."""
    for group, names in (("inputs", inputs), ("outputs", outputs)):
        for name in names:
            if not name.isidentifier():
                problem = "is not a valid Python identifier"
            elif keyword.iskeyword(name):
                problem = "is a Python keyword"
            elif name in _RESERVED_NAMES:
                raise _reserved_name(task_name, name, group)
            elif group == "outputs" and name in inputs:
                problem = (
                    "also appears in inputs; a name may appear in only one of inputs "
                    "and outputs"
                )
            else:
                continue
            raise ValueError(f"Step {task_name!r}: name {name!r} in {group} {problem}.")


def _reserved_name(task_name: str, name: str, group: str) -> ValueError:
    """Return the error for a reserved ``name`` in ``group``."""
    reserved = ", ".join(repr(each) for each in sorted(_RESERVED_NAMES))
    return ValueError(
        f"Step {task_name!r}: name {name!r} in {group} is reserved; the reserved names "
        f"are {reserved}."
    )


def _names_and_hint(names: Sequence[str], suggestion: str = "") -> str:
    """List the valid placeholder names, then add ``suggestion`` and the brace hint."""
    noun = "name is" if len(names) == 1 else "names are"
    return (
        f"The {noun} {_quoted(names)}.{suggestion} To write a literal brace in the "
        "command, double it: {{ or }}."
    )


def _parse_command(
    task_name: str, command: str, names: Sequence[str]
) -> list[tuple[str, str | None]]:
    """Split ``command`` into pairs of literal text and the placeholder name after it."""
    try:
        parsed = list(string.Formatter().parse(command))
    except ValueError as error:
        # Formatter.parse reports a lone or unclosed brace, or a { inside a field
        # name (as in "sh { {script}"), with these messages; its other errors come
        # from a malformed conversion or an unclosed format spec, such as {out!rr}
        # or {out:.
        single_brace = (
            "Single '",
            "expected '}' before end of string",
            "unexpected '{' in field name",
        )
        if str(error).startswith(single_brace):
            problem = "a single { or } that is not part of a placeholder"
        else:
            problem = "a { or } that does not form a placeholder"
        raise ValueError(
            f"Step {task_name!r}: the command has {problem}. {_names_and_hint(names)}"
        ) from None
    segments: list[tuple[str, str | None]] = []
    position = 0
    for literal, field, spec, conversion in parsed:
        # Every brace in the literal text was written doubled in the command.
        position += len(literal) + literal.count("{") + literal.count("}")
        if field is None:
            segments.append((literal, None))
            continue
        written = _placeholder_text(field, spec, conversion)
        if not command.startswith(written, position):
            # Formatter.parse gives the same empty spec for {x} and {x:}.
            written = f"{written[:-1]}:}}"
        position += len(written)
        if written != f"{{{field}}}" or field not in names:
            raise ValueError(_placeholder_error(task_name, written, field, names))
        segments.append((literal, field))
    return segments


def _placeholder_text(field: str, spec: str | None, conversion: str | None) -> str:
    """Return a placeholder as written, from the parts Formatter.parse gives."""
    converted = "" if conversion is None else f"!{conversion}"
    formatted = f":{spec}" if spec else ""
    return f"{{{field}{converted}{formatted}}}"


def _placeholder_error(step: str, written: str, field: str, names: Sequence[str]) -> str:
    """Return the message for a placeholder that is not exactly a valid name."""
    if written == f"{{{SCRIPT_TOKEN}}}":
        return (
            f"Step {step!r}: the command names {written}, but the step names no script; "
            "pass script= with the script's path relative to the repository root."
        )
    if field.isidentifier() and written == f"{{{field}}}":
        problem = f"names {written}, which is not an input or output of the step"
    else:
        problem = (
            f"has the placeholder {written}, but a placeholder must be exactly the name of "
            "an input or output, with no conversion, format spec, attribute or index"
        )
    close = difflib.get_close_matches(field.split(".")[0].split("[")[0], names, n=1)
    suggestion = f" Did you mean {close[0]!r}?" if close else ""
    return f"Step {step!r}: the command {problem}. {_names_and_hint(names, suggestion)}"


def _check_shared_keys(
    task_name: str, inputs: Mapping[str, FileKey], outputs: Mapping[str, FileKey]
) -> None:
    """Reject an input and an output that name the same file key."""
    pairs = [
        f"input {name!r} (key {key!r}) and output {output!r} (key {output_key!r}) are "
        "one file"
        for name, key in inputs.items()
        for output, output_key in outputs.items()
        if key == output_key
    ]
    if pairs:
        raise ValueError(_same_file_message(task_name, pairs))


def _check_paths(
    task_name: str,
    inputs: Mapping[str, FileKey],
    dependencies: Mapping[str, PathNode],
    outputs: Mapping[str, FileKey],
    output_paths: Mapping[str, Path],
) -> None:
    """Reject two outputs at one path, or an input at an output's path."""
    claimed: dict[Path, str] = {}
    for output, path in output_paths.items():
        label = _output_label(output, outputs[output])
        if path in claimed:
            raise ValueError(
                f"Step {task_name!r}: {claimed[path]} and {label} resolve to one path "
                f"{str(path)!r}; each output must be written to its own path."
            )
        claimed[path] = label
    pairs: list[str] = []
    for name, node in dependencies.items():
        path = Path(str(node.path)).resolve()
        if path in claimed:
            pairs.append(
                f"input {name!r} (key {inputs[name]!r}) and {claimed[path]} are one "
                f"file at {str(path)!r}"
            )
    if pairs:
        raise ValueError(_same_file_message(task_name, pairs))


def _check_nested(
    task_name: str, outputs: Mapping[str, FileKey], output_paths: Mapping[str, Path]
) -> None:
    """Reject one of a step's outputs whose path is inside another's."""
    labels = {
        _output_label(output, outputs[output]): path for output, path in output_paths.items()
    }
    _check_nested_outputs(task_name, labels)


def _same_file_message(task_name: str, pairs: Iterable[str]) -> str:
    """Return the message for inputs and outputs that are one file."""
    return (
        f"Step {task_name!r}: {'; '.join(pairs)}; a step cannot read and write the same "
        "file."
    )


def _shell_command(
    segments: Iterable[tuple[str, str | None]],
    texts: Mapping[str, object],
    outputs: Iterable[Path],
) -> str:
    """Return the command that makes the output directories, then runs the author's."""
    body = "".join(
        literal + ("" if field is None else shlex.quote(str(texts[field])))
        for literal, field in segments
    )
    directories = sorted({str(path.parent) for path in outputs})
    # The author's text follows on its own line, unwrapped, so exit, cd, a trailing
    # comment and a heredoc behave as written.
    return f"mkdir -p {shlex.join(directories)} || exit $?\n{body}"
