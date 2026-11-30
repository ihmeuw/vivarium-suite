"""Register the Jobmon bridge with pytask, and keep a dry run from writing.

pytask loads this module in every run through the ``vivarium_dagger_bridge`` entry
point, so it imports only pytask and the standard library. In a dry run, such as a
preview, it keeps pytask from saving its file-hash cache, ``.pytask/file_hashes.json``,
so the dry run writes nothing under the root of a build that has run. Otherwise it
does nothing unless a build sets ``jobmon=True``. Such a build runs its stale steps
through :mod:`~vivarium.dagger.bridge.execute` as one Jobmon workflow, unless it is a
dry run, an explanation, or runs under the debugger or a trace
(:data:`LOCAL_ONLY_MODES`), which stay in the build's process.

:func:`~vivarium.dagger.backend.build.build` passes its extra keyword arguments to
pytask's configuration, so a build sets the bridge's keys there:

``jobmon``
    Run the stale steps through Jobmon. The default is ``False``.
``jobmon_cluster``
    The Jobmon cluster to run on, such as ``"slurm"`` or ``"multiprocess"``. The default
    is :data:`DEFAULT_CLUSTER`.
``jobmon_resources``
    The compute resources that every step starts from, such as ``{"project":
    "proj_simscience", "queue": "all.q", "memory": 4, "runtime": 3600, "cores": 1}``.
    A step's :attr:`~vivarium.dagger.backend.task.Task.resources` override them key by
    key. The default is an empty dict.
``jobmon_max_attempts``
    How many times Jobmon tries each step. The default is :data:`DEFAULT_MAX_ATTEMPTS`,
    one attempt, so a step that fails is not tried again.
``jobmon_resource_scales``
    How much Jobmon raises each named resource after a step fails for lack of it, as a
    fraction, such as ``{"memory": 0.5}``. The default, ``None``, keeps Jobmon's own,
    which raises memory and runtime by half.
``jobmon_timeout``
    How many seconds Jobmon may run the workflow before it stops waiting, as a positive
    whole number. The default, ``None``, takes the time left in the Slurm allocation that
    the build runs in, from its end time ``SLURM_JOB_END_TIME``, less
    ``jobmon_settle_margin``, and outside an allocation keeps Jobmon's own default of 36000
    seconds (10 hours). If the allocation's end time is not in the environment, it takes
    the remaining time that ``squeue`` gives, less a 120 second buffer, as the ``dagger``
    runner does.
``jobmon_settle_margin``
    How many seconds before the Slurm allocation ends the build stops waiting for the
    workflow and settles, as a positive whole number. The default is
    :data:`DEFAULT_SETTLE_MARGIN`. When ``jobmon_timeout`` is not set, a build whose
    allocation has less time left than this is refused before anything is submitted.

For example::

    build(tasks, root, jobmon=True, jobmon_resources={"project": "proj_simscience",
          "queue": "all.q", "memory": 4, "runtime": 3600, "cores": 1})

The process that runs the build waits for the whole workflow. On Slurm it must run on a
compute node with ``/opt/slurm/bin`` on ``PATH``, because Jobmon's Slurm plugin calls
``scontrol``, ``squeue`` and ``scancel`` from that host. The bridge needs the ``cluster``
extra: ``pip install "vivarium-dagger[cluster]"``. If this plugin is not registered, as
after an editable install made before the bridge existed, a build that sets
``jobmon=True`` raises ``ValueError`` before it writes anything
(:func:`~vivarium.dagger.backend.build.check_bridge_registered`), so its steps never run
in the build's own process by mistake.

Only one bridged build (``jobmon=True``, outside the local-only modes) runs on a root at a
time. Such a build holds the run lock on ``<root>/run.lock`` (see
:mod:`~vivarium.dagger.backend.lock`) from before it plans until it has recorded and
settled its run. A second such build on the same root, from another process, fails at once
with pytask's ``ExitCode.FAILED`` and a message that names the run that holds the lock; it
does not wait, and it leaves that run's ``pytask.lock`` and its journal as they are.
``run.lock`` is created writable by its group, so a build by another account in that group
is refused in the same way. A refused build leaves the
:class:`~vivarium.dagger.backend.lock.RunLocked` in its configuration under
:data:`~vivarium.dagger.backend.lock.RUN_REFUSED_KEY`. A build without Jobmon, a preview,
and a build in one of the :data:`LOCAL_ONLY_MODES` take no lock, so they can run beside a
bridge build on the same root, and their writes to ``pytask.lock`` can then interleave
with its writes.

The build records the steps' results in pytask's lockfile only after the workflow stops.
In a Slurm allocation, the build stops waiting for the workflow ``jobmon_settle_margin``
seconds before the allocation ends, through Jobmon's timeout, and settles: it records the
steps whose results are already written, reports every other step as failed or skipped,
and writes pytask's lockfile. The bridge works out this timeout before it binds the
workflow, but Jobmon counts it from when it starts to schedule the workflow's jobs, so a
workflow that takes long to bind stops correspondingly later, and the margin must leave
room for that. Jobmon's timeout needs no signal, so it works however the build was
started. If Jobmon has not returned by half the margin before the end, the build stops
waiting anyway and settles in the same way, and prints a line saying so. When the
build's process gets SIGTERM or SIGHUP, it also stops waiting for the workflow and
settles in the same way. A SIGTERM or SIGHUP that comes again, as Slurm sends SIGTERM
twice at a time limit, is ignored until the build has settled and written the run's state
file. So is one that first arrives while the build settles a run that was not
interrupted, after the workflow finished or Jobmon's timeout stopped it: the build prints
nothing about it and ends as it would have without it. SIGINT (Ctrl-C) and SIGKILL still
stop the build while it settles; after SIGINT, pytask's lockfile journal keeps the steps
recorded so far and the state file keeps the status ``"running"``. When the state file
is written, SIGTERM and SIGHUP get their earlier handling again, by default ending the
process, so a second signal that arrives after a short settlement can still end the
process before pytask prints its summary. A signal that the process already ignores, as
SIGHUP is under ``nohup``, stays ignored. The stop at half the margin uses an alarm
signal, so it and the stop on SIGTERM or SIGHUP work only when the build runs in its
process's main thread. In a Jupyter or IPython kernel, Jobmon waits for the workflow in a thread of its
own, so none of them ends the wait there, and only Jobmon's timeout does. After it
settles, the build ends with pytask's summary and is not killed,
and it fails unless every step was recorded as successful. The bridge does not cancel
the workflow, so its jobs that are already on compute nodes can still be running and
writing outputs, and the next build prints a warning that names the run. The next
build runs every step that was not recorded as successful and every step after one,
and skips any other recorded step whose inputs and code identity are unchanged. With
the default code identity no step counts as unchanged, so every step runs again.
If the process is killed outright, for example once Slurm's grace period after SIGTERM
is over, no step is recorded and the next build runs every step again, including the
steps that had finished. Give that process more time than the whole workflow needs. The
build gets Slurm's SIGTERM only if it is the job's own process: in a batch script, start
it with ``exec`` (for example ``exec python build.py``). Without ``exec``, and for a build
typed into an interactive ``srun --pty`` shell, the build gets no signal at the time limit
and is killed 30 seconds after it, so it relies on the margin above. A build whose
interactive session drops, because its connection closes, is killed at once with no
signal and records nothing. Run a long build in a batch job, or start ``srun`` inside
``tmux`` or ``screen`` on the login node so that the session survives a dropped
connection.
Each run's state file, ``<root>/.pytask/jobmon/<run>/state.json``, gives the run's
Jobmon workflow id even then (see :mod:`~vivarium.dagger.bridge.state`), and the build
leaves the run's final state in its configuration under ``bridge_run``. While the
workflow runs, Jobmon's progress lines, such as ``Workflow 50.0% complete (1/2 tasks)``,
are printed on standard error, or above pytask's live table when standard output is a
terminal, and Jobmon's GUI shows each step.
"""

from typing import Any

from pytask import hookimpl

LOCAL_ONLY_MODES: tuple[str, ...] = ("dry_run", "explain", "pdb", "trace")
"""The configuration flags under which a build stays in its own process even with
``jobmon=True``."""

DEFAULT_CLUSTER = "slurm"
"""The Jobmon cluster that a build runs on when it does not set ``jobmon_cluster``."""

DEFAULT_MAX_ATTEMPTS = 1
"""How many times Jobmon tries each step when a build does not set
``jobmon_max_attempts``."""

DEFAULT_SETTLE_MARGIN = 300
"""How many seconds before a Slurm allocation ends a build stops waiting for the workflow
and settles, when it does not set ``jobmon_settle_margin``."""


def _bridge_defaults() -> dict[str, Any]:
    """Return a new dict of each of the bridge's configuration keys and its default."""
    return {
        "jobmon": False,
        "jobmon_cluster": DEFAULT_CLUSTER,
        "jobmon_resources": {},
        "jobmon_max_attempts": DEFAULT_MAX_ATTEMPTS,
        "jobmon_resource_scales": None,
        "jobmon_timeout": None,
        "jobmon_settle_margin": DEFAULT_SETTLE_MARGIN,
    }


BRIDGE_KEYS: tuple[str, ...] = tuple(_bridge_defaults())
"""The configuration keys that the bridge reads, as this module's description lists them.
:func:`~vivarium.dagger.frontend.execution.run` refuses any other keyword that starts
with ``jobmon``."""


@hookimpl
def pytask_parse_config(config: dict[str, Any]) -> None:
    """Set each of the bridge's configuration keys that the build did not set.

    The defaults are those listed in this module's description. A key that the build
    set keeps its value.

    Parameters
    ----------
    config
        pytask's configuration for the build.
    """
    for key, default in _bridge_defaults().items():
        config.setdefault(key, default)


@hookimpl(trylast=True)
def pytask_post_parse(config: dict[str, Any]) -> None:
    """Stop a dry run from saving pytask's file-hash cache, and register the bridge.

    In a dry run (``config["dry_run"]``), pytask's ``_pytask.build`` hook module is
    unregistered from the build's own plugin manager, ``config["pm"]``. That module has
    already read the cache by then, because this hook runs last, and its only hook still
    to come saves the cache when the session ends, so the dry run reads the cache and
    never writes it. A missing cache entry only means pytask hashes that file again.

    :mod:`~vivarium.dagger.bridge.execute` is registered with ``config["pm"]`` only when
    ``config["jobmon"]`` is true and none of :data:`LOCAL_ONLY_MODES` is. It is imported
    only then, so a build without Jobmon does not import it.

    Parameters
    ----------
    config
        pytask's configuration for the build, after every plugin has parsed it.
    """
    if config.get("dry_run"):
        # pytask's pytask_unconfigure in _pytask.build saves the cache without checking
        # dry_run.
        pytask_build = config["pm"].get_plugin("_pytask.build")
        if pytask_build is not None:
            config["pm"].unregister(pytask_build)
    if not config.get("jobmon") or any(config.get(mode) for mode in LOCAL_ONLY_MODES):
        return
    from vivarium.dagger.bridge import execute

    config["pm"].register(execute)
