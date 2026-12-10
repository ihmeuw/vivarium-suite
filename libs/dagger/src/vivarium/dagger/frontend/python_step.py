"""Author a pipeline step as a plain function.

A step is a function that reads its declared inputs and returns a ``pandas``
DataFrame, or a dict of named DataFrames. :func:`python_step` compiles one such function
into a single backend :class:`~vivarium.dagger.backend.task.Task`, resolving the step's
inputs and its outputs through the shared
:class:`~vivarium.dagger.backend.wiring.FileRegistry`, so each input is the producer's own
node and pytask draws the producer-to-consumer edge from its path. Each input reaches the
target as its resolved file path, which the target reads itself; only the returned
DataFrames are autosaved, each to its output's path, in the format named by the output
key's suffix.

The task's ``run`` is a :class:`~vivarium.dagger.runtime.python_run.PythonStepRun`, a
data-only object rather than a closure, so the same step can be rebuilt in another
process from the target's import reference (:func:`target_reference`) and the output
suffix or suffixes.

The step's code identity is a
:class:`~vivarium.dagger.backend.code_identity.CodeIdentityNode` that starts at the file
of the target's module and names the target, so the step runs again when a first-party
file that it imports changes or when it calls another function, and a build in which
neither happened can skip it, unless its code holds a construct that cannot be followed
(see :data:`~vivarium.dagger.backend.code_identity.CONSTRUCTS`). A target that is not a
plain function at a module's top level, such as a lambda, a closure, a bound method, a
callable object or a function that a decorator wraps outside the function's own module,
gets an identity that is always out of date, so its step runs on every build, as does a
target whose module has no source file, such as a function defined in an interactive
session.
"""

import inspect
import sys
from collections.abc import Callable, Iterable, Mapping
from importlib.machinery import SOURCE_SUFFIXES
from pathlib import Path
from types import FunctionType
from typing import Any

import pandas as pd
from pytask import PNode

from vivarium.dagger.backend.code_identity import CodeIdentityNode
from vivarium.dagger.backend.nodes import AlwaysStaleNode, parameters_node, saved_names
from vivarium.dagger.backend.task import Task
from vivarium.dagger.backend.wiring import FileKey, FileRegistry, WiringError
from vivarium.dagger.frontend.command_step import (
    _check_names,
    _check_nested,
    _check_paths,
    _check_shared_keys,
    _no_output,
    _reserved_name,
    _step_name,
)
from vivarium.dagger.frontend.notebook_step import _PYTHON_OUTPUT, _RESERVED_NAMES
from vivarium.dagger.runtime.python_run import (
    PythonStepRun,
    _check_suffix,
    _joined,
    _label,
    resolve_reference,
)


def target_reference(target: Callable[..., Any]) -> str:
    """Return the import reference that names ``target`` in another process.

    Parameters
    ----------
    target
        The callable to name.

    Returns
    -------
        ``"package.module:qualname"``, which
        :func:`~vivarium.dagger.runtime.python_run.resolve_reference` turns back into
        ``target`` itself.

    Raises
    ------
    ValueError
        If ``target`` cannot be imported by reference: it is defined in ``__main__`` (a
        script or a notebook), is a lambda, is defined inside another function (including
        a function wrapped by a decorator that does not use ``functools.wraps``), has no
        module or qualified name (a ``functools.partial`` or a callable instance), its
        reference cannot be imported, or its reference imports a different object (a bound
        method or a classmethod, or a function whose module was reloaded after the step
        was built). The message names the case and says what to do: rebuild the steps
        after a reload, and otherwise define the function at the top level of an
        importable module.
    """
    module = getattr(target, "__module__", None)
    qualname = getattr(target, "__qualname__", None)
    cause: Exception | None = None
    advice = "Define the function at the top level of an importable module."
    if not isinstance(module, str) or not isinstance(qualname, str):
        reason = (
            "it has no module or qualified name, as with a functools.partial or a "
            "callable instance"
        )
    elif module == "__main__":
        reason = "it is defined in __main__ (a script or a notebook)"
    elif "<lambda>" in qualname:
        reason = "it is a lambda"
    elif "<locals>" in qualname:
        reason = (
            "it is defined inside another function (a nested function, or one returned "
            "by a decorator that does not use functools.wraps)"
        )
    else:
        reference = f"{module}:{qualname}"
        try:
            resolved = resolve_reference(reference)
        except (ImportError, AttributeError) as error:
            cause = error
            reason = (
                f"it cannot be imported as {reference!r} "
                f"(importing it raised {type(error).__name__}: {error})"
            )
        else:
            if resolved is target:
                return reference
            if _is_reloaded(target, resolved):
                reason = (
                    f"its reference {reference!r} imports a newer copy of it: its module "
                    "was reloaded after the step was built (importlib.reload or IPython's "
                    "autoreload)"
                )
                advice = "Build the steps again after reloading the module."
            else:
                reason = (
                    f"its reference {reference!r} imports a different object (as for a "
                    "bound method or a classmethod)"
                )
    raise ValueError(f"Cannot import {target!r} by reference: {reason}. {advice}") from cause


def _is_reloaded(target: Callable[..., Any], resolved: Callable[..., Any]) -> bool:
    """Return whether ``resolved`` is a reloaded module's copy of the plain function ``target``."""
    return (
        inspect.isfunction(target)
        and inspect.isfunction(resolved)
        and resolved.__module__ == target.__module__
        and resolved.__qualname__ == target.__qualname__
    )


def python_step(
    target: Callable[..., pd.DataFrame | Mapping[str, pd.DataFrame]],
    *,
    inputs: Mapping[str, FileKey],
    outputs: FileKey | Mapping[str, FileKey],
    registry: FileRegistry,
    resources: dict[str, Any] | None = None,
    name: str | None = None,
    repository_root: Path | str | None = None,
) -> Task:
    """Compile ``target`` into one backend task wired through ``registry``.

    The step runs in the pipeline's own environment; a step that needs another
    environment is a :func:`~vivarium.dagger.frontend.command_step.command_step`.

    Parameters
    ----------
    target
        A function returning a DataFrame, or, when ``outputs`` is a mapping, a dict that
        maps each of its names to a DataFrame. Each declared input is passed to it, by
        its parameter name, as the input's resolved file path; the function reads the
        path itself.
    inputs
        Maps each of ``target``'s parameter names to the file key the registry
        resolves to the producing step's node (or a declared root input). No input name
        may be reserved.
    outputs
        The file key of the output, or a mapping of output names to file keys. Each
        key's suffix names the format its DataFrame is saved in (``.parquet`` or
        ``.csv``), and each key is registered with ``registry`` so that a downstream
        step that names it gets an edge to this step. An output name must be a valid
        Python identifier, not a keyword, not a reserved name, and not one of
        ``inputs``' names. With one key, the output's path reaches the run under the
        reserved name ``__output__``. The mapping must have at least one entry. Each
        output's parent directory is created when the step runs.
    registry
        The producer/consumer registry that resolves file keys to nodes.
    resources
        Jobmon-shaped compute resources, carried on the task for the cluster
        bridge to read later.
    name
        The step's name, which becomes the task name. Defaults to ``outputs`` when it
        is a key, or to its one key when it is a mapping with one entry. Required when
        it has more than one.
    repository_root
        The pipeline's repository root, whose files are first-party code for the step's
        code identity, or ``None``; see
        :class:`~vivarium.dagger.frontend.builder.Pipeline`.

    Returns
    -------
        One :class:`~vivarium.dagger.backend.task.Task` whose ``run`` is a
        :class:`~vivarium.dagger.runtime.python_run.PythonStepRun` of ``target`` and the
        output suffix (or each output name's suffix), whose outputs are the registry's
        node for ``outputs`` under ``"__output__"``, or for each mapped key under its
        name, and whose inputs are the resolved nodes, ready to collect into a list and
        hand to ``build`` or ``plan``. Its ``code_id`` is a
        :class:`~vivarium.dagger.backend.code_identity.CodeIdentityNode` that starts at
        the file of ``target``'s module, or a node that is always out of date when
        ``target`` is not a plain function at a module's top level, is wrapped by a
        decorator outside its own module, or comes from a module with no source file.

    Raises
    ------
    vivarium.dagger.backend.wiring.WiringError
        If an input key resolves to no producer and no root input, or an ``outputs``
        key is a declared root input, resolves to a path that is not strictly inside
        the run's output directory, resolves to a declared root input's path or a
        folder that holds one (with the messages of
        :meth:`~vivarium.dagger.backend.wiring.FileRegistry.check_not_root_input`),
        resolves to the path of another step's output, or resolves to a path inside
        another step's output or one that contains it. The message starts with ``Step '<name>':``, followed by the
        registry's message, which names the file key. Raised before any key is
        registered.
    ValueError
        If an ``outputs`` key has an unsupported suffix (the message names the key, and
        with a mapping its output name); ``name`` is empty; the mapping is empty; the
        mapping has more than one entry and ``name`` is ``None``; an input name is
        reserved; an output name is not a valid Python identifier, is a Python keyword,
        is reserved, or is also an input name; two outputs resolve to one path; one
        output's path is inside another's (the message names both and says one output
        cannot hold another); or an input and an output are one file. The messages for
        an empty name, an empty mapping with no name, and several outputs with no name
        start with ``python_step:``; every other message starts with ``Step '<name>':``.
        Every one of these is raised before anything is registered. Also if ``target``
        cannot be called with the input names as keyword arguments, as
        :meth:`inspect.Signature.bind` decides: an input name that is not a parameter of
        ``target``, or a required parameter that no input gives. The message starts
        with ``Step '<name>':`` and names ``target``, the parameter, and the input names.
        A target whose signature :func:`inspect.signature` cannot read is not checked.
        A decorated target is checked against the signature of the wrapper that the step
        calls, not the function it wraps, so a wrapper that takes ``**kwargs`` accepts
        any input names, and a wrapper without a readable signature, such as
        :func:`functools.lru_cache`'s, is not checked.
        This check comes after the checks of the step's name, input and output names,
        suffixes and shared keys, and after the inputs are resolved, so those errors
        take precedence. It comes before the outputs are checked against the registry
        and registered.
    """
    if isinstance(outputs, Mapping):
        return _compile_outputs(
            target, inputs, dict(outputs), registry, resources, name, repository_root
        )
    task_name = outputs if name is None else name
    if not task_name:
        raise ValueError(f"python_step: name must be a non-empty string, got {task_name!r}.")
    suffix = Path(outputs).suffix
    _check_suffix(suffix, f"Step {task_name!r}: output key {outputs!r}")
    run = PythonStepRun(target, suffix)
    for param in inputs:
        if param in _RESERVED_NAMES:
            raise _reserved_name(task_name, param, "inputs")
    try:
        dependencies = {param: registry.resolve_input(key) for param, key in inputs.items()}
    except WiringError as error:
        raise WiringError(f"Step {task_name!r}: {error}") from None
    _check_signature(task_name, target, inputs)
    try:
        node = registry.register_output(outputs)
    except WiringError as error:
        raise WiringError(f"Step {task_name!r}: {error}") from None
    nodes = {_PYTHON_OUTPUT: node}
    return Task(
        name=task_name,
        run=run,
        inputs=dependencies,
        outputs=nodes,
        resources={} if resources is None else resources,
        env=None,
        code_id=_code_identity(task_name, target, repository_root),
        parameters=parameters_node(
            task_name, inputs=saved_names(dependencies), outputs=saved_names(nodes)
        ),
    )


def _check_signature(
    task_name: str, target: Callable[..., Any], input_names: Iterable[str]
) -> None:
    """Raise ValueError if ``target`` cannot take ``input_names`` as keyword arguments."""
    names = list(input_names)
    try:
        signature = inspect.signature(target, follow_wrapped=False)
    except (ValueError, TypeError):
        # Some builtins and C callables have no readable signature; leave them to run.
        return
    try:
        signature.bind(**dict.fromkeys(names))
    except TypeError as error:
        listed = (
            f"The step's inputs are {_joined([repr(name) for name in names])}."
            if names
            else "The step has no inputs."
        )
        raise ValueError(
            f"Step {task_name!r}: target {_label(target)} cannot take the step's inputs "
            f"as keyword arguments: {error}. {listed}"
        ) from None


def _compile_outputs(
    target: Callable[..., pd.DataFrame | Mapping[str, pd.DataFrame]],
    inputs: Mapping[str, FileKey],
    outputs: dict[str, FileKey],
    registry: FileRegistry,
    resources: dict[str, Any] | None,
    name: str | None,
    repository_root: Path | str | None,
) -> Task:
    """Compile a python step whose ``outputs`` maps output names to file keys."""
    task_name = _step_name(outputs, name, "python_step")
    if not outputs:
        raise ValueError(_no_output(f"Step {task_name!r}"))
    input_keys = dict(inputs)
    _check_names(task_name, input_keys, outputs)
    suffixes: dict[str, str] = {}
    for output, key in outputs.items():
        suffixes[output] = Path(key).suffix
        _check_suffix(
            suffixes[output], f"Step {task_name!r}: output {output!r} (key {key!r})"
        )
    _check_shared_keys(task_name, input_keys, outputs)
    try:
        dependencies = {
            param: registry.resolve_input(key) for param, key in input_keys.items()
        }
    except WiringError as error:
        raise WiringError(f"Step {task_name!r}: {error}") from None
    output_paths = {output: registry.path_for(key) for output, key in outputs.items()}
    _check_paths(task_name, input_keys, dependencies, outputs, output_paths)
    _check_signature(task_name, target, input_keys)
    try:
        for key in outputs.values():
            registry.check_output(key)
        _check_nested(task_name, outputs, output_paths)
        nodes = {output: registry.register_output(key) for output, key in outputs.items()}
    except WiringError as error:
        raise WiringError(f"Step {task_name!r}: {error}") from None
    return Task(
        name=task_name,
        run=PythonStepRun(target, suffixes),
        inputs=dependencies,
        outputs=nodes,
        resources={} if resources is None else resources,
        env=None,
        code_id=_code_identity(task_name, target, repository_root),
        parameters=parameters_node(
            task_name, inputs=saved_names(dependencies), outputs=saved_names(nodes)
        ),
    )


def _code_identity(
    task_name: str, target: Callable[..., Any], repository_root: Path | str | None
) -> PNode:
    """Return the step's code identity, starting at the file of ``target``'s module.

    The identity is named ``"<step>::code"`` and records the reference of ``target``
    after ``inspect.unwrap``, and its module name, from which the code part finds the
    packages that importing the module runs. A wrapped target counts only when its module
    exposes it under the unwrapped function's qualified name, as a decorator applied at
    definition does. A target that is not then a plain module-level function, such as one
    wrapped where the pipeline is defined, or whose module has no source file, such as a
    function defined in an interactive session, gets an identity that is always out of
    date.
    """
    name = f"{task_name}::code"
    function = _plain_function(target)
    if function is None:
        return AlwaysStaleNode(name=name)
    module = sys.modules.get(function.__module__)
    file = getattr(module, "__file__", None)
    if not isinstance(file, str) or not file.endswith(tuple(SOURCE_SUFFIXES)):
        return AlwaysStaleNode(name=name)
    root = None if repository_root is None else Path(repository_root).resolve()
    return CodeIdentityNode(
        name=name,
        start=Path(file).resolve(),
        repository_root=root,
        target=f"{function.__module__}:{function.__qualname__}",
        module=function.__module__,
    )


def _plain_function(target: Callable[..., Any]) -> FunctionType | None:
    """Return ``target`` unwrapped if it is a plain module-level function, else None."""
    try:
        function: object = inspect.unwrap(target)
    except ValueError:
        return None
    if not inspect.isfunction(function) or function.__closure__:
        return None
    if "<locals>" in function.__qualname__ or function.__name__ == "<lambda>":
        return None
    if function is not target:
        # Only a decorator applied at definition leaves the wrapper under the function's
        # own name; a wrapper made elsewhere runs code that the module does not hold.
        exposed: object = sys.modules.get(function.__module__)
        for part in function.__qualname__.split("."):
            exposed = getattr(exposed, part, None)
        if exposed is not target:
            return None
    return function
