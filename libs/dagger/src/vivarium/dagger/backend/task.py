"""An encapsulation of individual pipeline tasks. Front-end representations
compile to tasks, which are consumed by the backend to build the execution DAG."""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pytask import PNode

from vivarium.dagger.backend.nodes import AlwaysStaleNode


@dataclass
class Task:
    """A single pipeline task, ready to be built into a pytask DAG."""

    name: str
    """Name of the task, unique within its pipeline."""
    run: Callable[..., Any] | str
    """Python callable to execute, or a shell command string to run."""
    inputs: Mapping[str, PNode]
    """Dependency nodes keyed by name."""
    outputs: Mapping[str, PNode]
    """Output nodes keyed by name."""
    resources: dict[str, Any]
    """Compute resources following Jobmon's ``compute_resources``."""
    env: str | None
    """Environment a command-string ``run`` executes in, given as a conda env or venv name or
    as a path to its prefix. ``None`` means the current environment. A callable ``run``
    executes in the pipeline's own process, so it cannot declare one."""
    code_id: PNode | None = None
    """Node whose ``state()`` fingerprints the step's code. Omit it to default to an
    :class:`~vivarium.dagger.backend.nodes.AlwaysStaleNode`, which re-runs the step on
    every build. A python step built by the frontend, and a command step that names its
    script, get a :class:`~vivarium.dagger.backend.code_identity.CodeIdentityNode`."""
    parameters: PNode | None = None
    """The step's parameters node (see
    :func:`~vivarium.dagger.backend.nodes.parameters_node`), or ``None`` for a task
    built without one, which then has no such dependency."""
    compare_command: bool = True
    """Whether a command-string ``run`` is a dependency of the step, so a change to its
    text puts the step out of date. A script step sets it to ``False``, because its command
    holds absolute paths. ``False`` is safe only when the task's ``parameters`` node
    holds the command's template; otherwise a changed command is not noticed."""

    def __post_init__(self) -> None:
        """Reject an empty name or a callable ``run`` with an env, and default an omitted
        ``code_id`` to always out of date."""
        if not self.name:
            raise ValueError(f"Task name must be a non-empty string, got {self.name!r}.")
        if callable(self.run) and self.env is not None:
            raise ValueError(
                f"Step {self.name!r}: a Python callable runs in the pipeline's own "
                f"process, so it cannot declare env '{self.env}'; use a command step "
                "to run in another environment."
            )
        if self.code_id is None:
            self.code_id = AlwaysStaleNode(name=f"{self.name}::code")


def check_unique_task_names(tasks: Iterable[Task]) -> None:
    """Raise if any two tasks share a name. pytask hashes on the task name
    and overwrites tasks without raising.

    Parameters
    ----------
    tasks
        Tasks to check. Consumed exactly once, so a one-shot iterator is accepted.

    Raises
    ------
    ValueError
        If any task name occurs more than once.
    """

    counts = Counter(task.name for task in tasks)
    duplicates = sorted(name for name, count in counts.items() if count > 1)
    if duplicates:
        raise ValueError(f"Task names must be unique. Duplicate names found: {duplicates}.")
