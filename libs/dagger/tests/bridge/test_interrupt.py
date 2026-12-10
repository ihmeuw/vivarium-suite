"""Tests for interrupting a bridged build (``bridge.execute``).

The builds here run through ``FakeJobmon``, which interrupts them with a real SIGTERM or
SIGHUP to the test process or with a ``KeyboardInterrupt``, or blocks until the bridge's
alarm before a Slurm allocation ends interrupts them. A test that would end its own process
runs the build in a child Python process instead. Helpers are in ``tests.bridge.helpers``.
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from typing import Any, Literal

import pytest
from pytask import ExitCode, Session, TaskOutcome
from vivarium.cluster_tools.core.cluster import interface as cluster_interface

from tests.bridge import step_targets
from tests.bridge.helpers import (
    JOURNAL,
    LOCKFILE,
    PLAN_ORDER,
    WORKFLOW_ID,
    A,
    B,
    C,
    D,
    at_recording,
    bound_names,
    build_root,
    chain_build,
    journal_ids,
    lockfile_entries,
    make_dir,
    only_state,
    recorded_pids,
    registry,
    remote_failure,
    report_counts,
    report_for,
    squashed,
    stable,
    state_files,
)
from vivarium.dagger.backend.build import build, outcomes
from vivarium.dagger.backend.task import Task
from vivarium.dagger.bridge import execute
from vivarium.dagger.bridge._jobmon_adapter import JobmonBindError, JobmonRun, PlanEntry
from vivarium.dagger.bridge.execute import (
    INTERRUPTED_EXIT_CODE,
    BridgeInterrupted,
    _signals_held,
)
from vivarium.dagger.bridge.plugin import DEFAULT_SETTLE_MARGIN
from vivarium.dagger.bridge.state import (
    RUN_STATE_KEY,
    RUNS_DIR,
    STATE_FILE,
    RunState,
    read_run_state,
    write_run_state,
)
from vivarium.dagger.frontend.python_step import python_step
from vivarium.dagger.harness import FakeJobmon

_INTERRUPTED_OUTCOMES = {
    A: TaskOutcome.SUCCESS,
    D: TaskOutcome.SUCCESS,
    B: TaskOutcome.FAIL,
    C: TaskOutcome.SKIP_PREVIOUS_FAILED,
}
"""The outcomes of a -> b -> c plus d when the run is interrupted after a and d ran."""

_TWO = ("first.parquet", "second.parquet")
"""The steps of the two independent steps that :func:`_two_independent` returns."""

_EARLIER_ID = 9753102
"""The workflow id of an earlier run, which no other output of a build contains."""

_LATER_ID = 8642097
"""The workflow id of a later run, which no other output of a build contains."""

_CHILD_TIMEOUT = 300
"""The most seconds that a child process or a thread of these tests may take."""

_INTERRUPTED_OUTCOME_NAMES = {
    name: outcome.name for name, outcome in _INTERRUPTED_OUTCOMES.items()
}
"""The names of :data:`_INTERRUPTED_OUTCOMES`, as a child process prints them."""

_SECONDS_LEFT = 20
"""How many seconds are left in the allocation when the backstop test's child starts its
build. Its fake Jobmon runs two entries in the time before the alarm."""

_SMALL_MARGIN = 8
"""The ``jobmon_settle_margin`` of the backstop test's child, so its alarm is
``_SECONDS_LEFT - _SMALL_MARGIN / 2`` seconds after the build starts."""

_FAR_END = 1000
"""How many seconds from now the allocation ends in the in-process alarm tests, so that no
alarm fires during them."""

_ALARM_SLACK = 3
"""How many seconds an armed alarm may differ from half the margin before the allocation
ends, for rounding and the time between arming it and reading it."""

_Handler = Callable[[int, FrameType | None], Any]
"""A signal handler that Python calls."""

_ENDING_SIGNALS = (signal.SIGTERM, signal.SIGHUP)
"""The signals that the bridge keeps from ending the process until it has written the
run's final state."""

_BIND_MESSAGE = "ValueError: A queue name must be provided, on purpose."
"""Message of the JobmonBindError that :class:`_RefusingBind` raises."""

_TERM_WHILE_RECORDING = """
import json
import os
import signal
import sys
from pathlib import Path

from tests.bridge import step_targets
from tests.bridge.helpers import LONG_RECORD_INTERVAL, at_recording, registry, stable
from vivarium.dagger.backend.build import build, outcomes
from vivarium.dagger.bridge import execute
from vivarium.dagger.frontend.python_step import python_step
from vivarium.dagger.harness import FakeJobmon


def send_at_second(name):
    if name == "second.parquet":
        os.kill(os.getpid(), signal.SIGTERM)


execute._RECORD_INTERVAL_SECONDS = LONG_RECORD_INTERVAL
tmp_path = Path(sys.argv[1])
artifacts = registry(tmp_path)
tasks = stable(
    [
        python_step(step_targets.constant, inputs={}, outputs=name, registry=artifacts)
        for name in ("first.parquet", "second.parquet")
    ]
)
with FakeJobmon(), at_recording(send_at_second):
    session = build(tasks, tmp_path / "state", jobmon=True)
named = {name: outcome.name for name, outcome in outcomes(session).items()}
print("outcomes", json.dumps(named), flush=True)
print("exit", int(session.exit_code), flush=True)
print("survived", flush=True)
"""
"""A child build of two independent steps that sends itself SIGTERM while the bridge
records the second step. Its recording interval is long, so both steps are recorded after
the workflow has ended, while the bridge still ignores SIGTERM."""

_SIGTERM_AFTER_A_WRAPPED_RUN = """
import os
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from tests.bridge.helpers import chain_and_independent, registry
from vivarium.dagger.backend.build import build
from vivarium.dagger.harness import FakeJobmon


@dataclass
class WrappedRun(FakeJobmon):
    def run(self, jobmon_run, *, seconds_until_timeout=None):
        previous = signal.getsignal(signal.SIGTERM)

        def wrapper(signum, frame):
            try:
                if callable(previous):
                    previous(signum, frame)
            except Exception:
                pass

        signal.signal(signal.SIGTERM, wrapper)
        super().run(jobmon_run, seconds_until_timeout=seconds_until_timeout)


tmp_path = Path(sys.argv[1])
with WrappedRun():
    session = build(
        chain_and_independent(registry(tmp_path)), tmp_path / "state", jobmon=True
    )
print("built", int(session.exit_code), flush=True)
os.kill(os.getpid(), signal.SIGTERM)
time.sleep(10)
print("survived", flush=True)
"""
"""A child build whose run is wrapped by a SIGTERM handler that stays installed, and
which sends itself SIGTERM after the build."""

_SIGTERM_AFTER_A_WRAPPED_RUN_UNDER = """
import json
import signal
import sys
from dataclasses import dataclass
from pathlib import Path

from tests.bridge.helpers import chain_and_independent, registry
from vivarium.dagger.backend.build import build
from vivarium.dagger.harness import FakeJobmon

calls = []
wrappers = []


def earlier(signum, frame):
    calls.append(int(signum))


@dataclass
class WrappedRun(FakeJobmon):
    def run(self, jobmon_run, *, seconds_until_timeout=None):
        previous = signal.getsignal(signal.SIGTERM)

        def wrapper(signum, frame):
            try:
                if callable(previous):
                    previous(signum, frame)
            except Exception:
                pass

        wrappers.append(wrapper)
        signal.signal(signal.SIGTERM, wrapper)
        super().run(jobmon_run, seconds_until_timeout=seconds_until_timeout)


tmp_path = Path(sys.argv[1])
signal.signal(signal.SIGTERM, earlier if sys.argv[2] == "handler" else signal.SIG_IGN)
with WrappedRun():
    session = build(
        chain_and_independent(registry(tmp_path)), tmp_path / "state", jobmon=True
    )
print("built", int(session.exit_code), flush=True)
print("wrapper kept", signal.getsignal(signal.SIGTERM) is wrappers[0], flush=True)
signal.raise_signal(signal.SIGTERM)
print("calls", json.dumps(calls), flush=True)
print("survived", flush=True)
"""
"""A child build whose run is wrapped by a SIGTERM handler that stays installed, under an
earlier Python handler ("handler") or SIG_IGN ("ignored"), as its second argument names,
and which sends itself SIGTERM after the build."""

_SIGKILL_DURING_THE_RUN = """
import os
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from tests.bridge.helpers import (
    SHORT_RECORD_INTERVAL,
    WORKFLOW_ID,
    build_root,
    chain_and_independent,
    journal_holds,
    registry,
    stable,
    wait_until,
)
from vivarium.dagger.backend.build import build
from vivarium.dagger.bridge import execute
from vivarium.dagger.harness import FakeJobmon


@dataclass
class KilledOnceTwoAreRecorded(FakeJobmon):
    def run(self, jobmon_run, *, seconds_until_timeout=None):
        first_two = jobmon_run.plan[:2]
        for entry in first_two:
            subprocess.run(["/bin/sh", "-c", entry.command], check=False)
        names = [entry.name for entry in first_two]
        if not wait_until(lambda: journal_holds(build_root(tmp_path), names)):
            print("not recorded", flush=True)
            os._exit(3)
        os.kill(os.getpid(), signal.SIGKILL)


tmp_path = Path(sys.argv[1])
execute._RECORD_INTERVAL_SECONDS = SHORT_RECORD_INTERVAL
tasks = stable(chain_and_independent(registry(tmp_path)))
with KilledOnceTwoAreRecorded(workflow_id=WORKFLOW_ID):
    build(tasks, build_root(tmp_path), jobmon=True)
print("survived", flush=True)
"""
"""A child build of a -> b -> c plus d with stable code identities and a short recording
interval. Its run runs the first two entries, waits until the lockfile journal holds
both, and then sends itself SIGKILL. If the journal does not hold them within the time
limit, the child prints "not recorded" and exits with status 3 instead."""

_SIGNAL_DURING_THE_RUN = """
import json
import os
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from tests.bridge.helpers import B, WORKFLOW_ID, chain_and_independent, registry, report_for
from vivarium.dagger.backend.build import build, outcomes
from vivarium.dagger.harness import FakeJobmon

SIGNAL = signal.Signals[sys.argv[2]]


@dataclass
class SignalAfterTwo(FakeJobmon):
    def run(self, jobmon_run, *, seconds_until_timeout=None):
        for entry in jobmon_run.plan[:2]:
            subprocess.run(["/bin/sh", "-c", entry.command], check=False)
        os.kill(os.getpid(), SIGNAL)
        raise RuntimeError(f"{SIGNAL.name}'s handler returned without raising.")


tmp_path = Path(sys.argv[1])
with SignalAfterTwo(workflow_id=WORKFLOW_ID):
    session = build(
        chain_and_independent(registry(tmp_path)), tmp_path / "state", jobmon=True
    )
named = {name: outcome.name for name, outcome in outcomes(session).items()}
report = report_for(session, B)
message = None if report.exc_info is None else str(report.exc_info[1])
print("outcomes", json.dumps(named), flush=True)
print("exit", int(session.exit_code), flush=True)
print("message", json.dumps(message), flush=True)
print("survived", flush=True)
"""
"""A child build of a -> b -> c plus d whose run handles a and d and then sends its own
process the signal that its second argument names, such as ``SIGHUP``."""

_RUN_THAT_DOES_NOT_RETURN = """
import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from tests.bridge.helpers import (
    LONG_RECORD_INTERVAL,
    WORKFLOW_ID,
    at_recording,
    chain_and_independent,
    registry,
)
from vivarium.dagger.backend.build import build, outcomes
from vivarium.dagger.bridge import execute
from vivarium.dagger.harness import FakeJobmon

execute._RECORD_INTERVAL_SECONDS = LONG_RECORD_INTERVAL
tmp_path = Path(sys.argv[1])
end = int(time.time()) + int(sys.argv[2])
margin = int(sys.argv[3])
while_recording = [signal.Signals[name] for name in sys.argv[4:]]


def earlier(signum, frame):
    pass


def send_signals(name):
    for signum in while_recording:
        os.kill(os.getpid(), signum)


@dataclass
class DoesNotReturn(FakeJobmon):
    def run(self, jobmon_run, *, seconds_until_timeout=None):
        for entry in jobmon_run.plan[:2]:
            subprocess.run(["/bin/sh", "-c", entry.command], check=False)
        # Bounded, so that a build without the backstop still ends.
        while time.time() < end + 5:
            time.sleep(0.1)


os.environ["SLURM_JOB_ID"] = "4321"
os.environ["SLURM_JOB_END_TIME"] = str(end)
signal.signal(signal.SIGALRM, earlier)
print("end", end, flush=True)
with DoesNotReturn(workflow_id=WORKFLOW_ID), at_recording(send_signals):
    session = build(
        chain_and_independent(registry(tmp_path)),
        tmp_path / "state",
        jobmon=True,
        jobmon_settle_margin=margin,
    )
print("settled", time.time(), flush=True)
named = {name: outcome.name for name, outcome in outcomes(session).items()}
print("outcomes", json.dumps(named), flush=True)
print("alarm_after", json.dumps(signal.getitimer(signal.ITIMER_REAL)), flush=True)
print("sigalrm_kept", signal.getsignal(signal.SIGALRM) is earlier, flush=True)
"""
"""A child build of a -> b -> c plus d in a Slurm allocation that ends as many seconds
from its start as its second argument says, with its third argument as
``jobmon_settle_margin``, under an earlier Python handler for SIGALRM. Its run handles a
and d and then does not return until five seconds after the allocation ends. It sends its
own process each signal that a further argument names, such as ``SIGTERM``, when the bridge
starts to record each step. Its recording interval is long, so that is after the alarm has
stopped the wait for the run."""

_SIGNAL_WHILE_IGNORED = """
import json
import os
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from tests.bridge.helpers import WORKFLOW_ID, chain_and_independent, registry
from vivarium.dagger.backend.build import build, outcomes
from vivarium.dagger.harness import FakeJobmon

SIGNAL = signal.Signals[sys.argv[2]]


@dataclass
class SignalThenRun(FakeJobmon):
    def run(self, jobmon_run, *, seconds_until_timeout=None):
        os.kill(os.getpid(), SIGNAL)
        time.sleep(0.5)
        super().run(jobmon_run, seconds_until_timeout=seconds_until_timeout)


tmp_path = Path(sys.argv[1])
signal.signal(SIGNAL, signal.SIG_IGN)
with SignalThenRun(workflow_id=WORKFLOW_ID):
    session = build(
        chain_and_independent(registry(tmp_path)), tmp_path / "state", jobmon=True
    )
named = {name: outcome.name for name, outcome in outcomes(session).items()}
print("outcomes", json.dumps(named), flush=True)
print("exit", int(session.exit_code), flush=True)
print("ignored_after", signal.getsignal(SIGNAL) == signal.SIG_IGN, flush=True)
print("survived", flush=True)
"""
"""A child build of a -> b -> c plus d with SIG_IGN for the signal that its second argument
names, as under ``nohup`` for SIGHUP, whose run sends that signal to its own process before
it runs the whole plan."""

_TWO_SIGTERMS_WHILE_THE_RUN_WAITS = """
import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from tests.bridge.helpers import (
    LONG_RECORD_INTERVAL,
    WORKFLOW_ID,
    at_recording,
    chain_and_independent,
    registry,
    report_counts,
)
from vivarium.dagger.backend.build import build, outcomes
from vivarium.dagger.bridge import execute
from vivarium.dagger.harness import FakeJobmon

execute._RECORD_INTERVAL_SECONDS = LONG_RECORD_INTERVAL
GAP = float(sys.argv[2])
LIMIT = 120
waiting = threading.Event()
both_sent = threading.Event()


def send_twice():
    waiting.wait(LIMIT)
    os.kill(os.getpid(), signal.SIGTERM)
    time.sleep(GAP)
    os.kill(os.getpid(), signal.SIGTERM)
    both_sent.set()


def hold_until_both_sent(name):
    # The second SIGTERM then never arrives after the bridge has written the final state.
    both_sent.wait(LIMIT)


@dataclass
class WaitsAfterTwo(FakeJobmon):
    def run(self, jobmon_run, *, seconds_until_timeout=None):
        for entry in jobmon_run.plan[:2]:
            subprocess.run(["/bin/sh", "-c", entry.command], check=False)
        waiting.set()
        # Bounded, so that a build that no signal interrupts still ends.
        deadline = time.monotonic() + LIMIT
        while time.monotonic() < deadline:
            time.sleep(0.01)
        raise RuntimeError("No SIGTERM interrupted the run.")


tmp_path = Path(sys.argv[1])
threading.Thread(target=send_twice, daemon=True).start()
with WaitsAfterTwo(workflow_id=WORKFLOW_ID), at_recording(hold_until_both_sent):
    session = build(
        chain_and_independent(registry(tmp_path)), tmp_path / "state", jobmon=True
    )
named = {name: outcome.name for name, outcome in outcomes(session).items()}
print("both_sent", both_sent.is_set(), flush=True)
print("outcomes", json.dumps(named), flush=True)
print("reports", json.dumps(report_counts(session)), flush=True)
print("exit", int(session.exit_code), flush=True)
print("survived", flush=True)
"""
"""A child build of a -> b -> c plus d whose run handles a and d and then waits. While it
waits, a thread sends the process SIGTERM twice, as many seconds apart as the second
argument says, and the bridge does not record a step before both are sent. Its recording
interval is long, so no step is recorded while the run waits."""


@pytest.fixture(autouse=True)
def _node_imports(node_pythonpath: None) -> None:
    """Let every node runner in this module import ``tests.bridge.step_targets``."""


@pytest.fixture(autouse=True)
def _sigterm_kept() -> Iterator[None]:
    """Restore SIGTERM's handler after each test, whatever the test left installed."""
    previous = signal.getsignal(signal.SIGTERM)
    yield
    signal.signal(signal.SIGTERM, previous)


@pytest.fixture(autouse=True)
def _signals_kept(sighup_and_alarm_kept: None) -> None:
    """Cancel any alarm and restore SIGHUP's and SIGALRM's handlers after each test."""


def _send_sigterm() -> None:
    """Send SIGTERM to this thread, but only while Python handles or ignores it."""
    _send_signal(signal.SIGTERM)


def _send_signal(signum: signal.Signals) -> None:
    """Send ``signum`` to this thread, but only while Python handles or ignores it."""
    handler = signal.getsignal(signum)
    # Under the default disposition the signal would end the test run itself.
    assert handler is signal.SIG_IGN or callable(handler), (signum, handler)
    signal.raise_signal(signum)


def _recording_handler(calls: list[int]) -> _Handler:
    """Return a SIGTERM handler that appends each signal it gets to ``calls``."""

    def handler(signum: int, frame: FrameType | None) -> None:
        """Note the signal."""
        calls.append(signum)

    return handler


@contextmanager
def _sigterm_handler(handler: _Handler) -> Iterator[None]:
    """Install ``handler`` for SIGTERM in the block, and restore the earlier one after."""
    with _signal_handler(signal.SIGTERM, handler):
        yield


@contextmanager
def _signal_handler(signum: signal.Signals, handler: _Handler) -> Iterator[None]:
    """Install ``handler`` for ``signum`` in the block, and restore the earlier one after."""
    previous = signal.signal(signum, handler)
    try:
        yield
    finally:
        signal.signal(signum, previous)


def _handlers() -> dict[signal.Signals, object]:
    """Return SIGTERM's and SIGHUP's handlers, as :func:`signal.getsignal` gives them."""
    return {signum: signal.getsignal(signum) for signum in _ENDING_SIGNALS}


@contextmanager
def _earlier_handlers(
    handlers: Mapping[signal.Signals, _Handler | signal.Handlers]
) -> Iterator[None]:
    """Install ``handlers`` in the block, and restore the ones from before it after."""
    previous = {
        signum: signal.signal(signum, handler) for signum, handler in handlers.items()
    }
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def _printed(child: subprocess.CompletedProcess[str], key: str) -> str:
    """Return the rest of the one line that ``child`` printed starting with ``key``."""
    values = [
        line.removeprefix(f"{key} ")
        for line in child.stdout.splitlines()
        if line.startswith(f"{key} ")
    ]
    assert len(values) == 1, (key, child.stdout, child.stderr[-4000:])
    return values[0]


def _assert_alarm_for(
    alarm: tuple[float, float], read_at: float, end: int, margin: int
) -> None:
    """Assert that ``alarm``, read at ``read_at``, fires half of ``margin`` before ``end``."""
    expected = end - margin / 2 - read_at
    assert abs(alarm[0] - expected) <= _ALARM_SLACK, (alarm, expected)


def _interrupted_build(
    tmp_path: Path,
    interrupt_with: Literal["sigterm", "keyboard_interrupt"] = "sigterm",
    workflow_id: int = WORKFLOW_ID,
) -> Session:
    """Build a -> b -> c plus d, interrupted in the way named once a and d have run."""
    jobmon = FakeJobmon(
        interrupt_after=2, interrupt_with=interrupt_with, workflow_id=workflow_id
    )
    return chain_build(tmp_path, jobmon)


def _two_independent(tmp_path: Path) -> list[Task]:
    """Return two independent steps with stable code identities, as the child builds them."""
    artifacts = registry(tmp_path)
    return stable(
        [
            python_step(step_targets.constant, inputs={}, outputs=name, registry=artifacts)
            for name in _TWO
        ]
    )


def _run_child(code: str, tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run ``code`` in a child Python process, with arguments ``tmp_path`` and ``args``.

    The child gets this process's environment, so its own node runners can import
    ``tests.bridge.step_targets``. Its temporary directory is ``tmp_path / "child_tmp"``:
    a build that a signal ends cannot remove the temporary directory of its database, so
    that directory must be where pytest removes it.
    """
    child_tmp = tmp_path / "child_tmp"
    child_tmp.mkdir(exist_ok=True)
    return subprocess.run(
        [sys.executable, "-c", code, str(tmp_path), *args],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        timeout=_CHILD_TIMEOUT,
        check=False,
        env={**os.environ, "TMPDIR": str(child_tmp)},
    )


def _in_a_thread(target: Callable[[], None]) -> list[BaseException]:
    """Run ``target`` in a new thread and wait for it; return what it raised."""
    raised: list[BaseException] = []

    def run() -> None:
        """Call ``target`` and keep anything that it raises."""
        try:
            target()
        except BaseException as error:
            raised.append(error)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(timeout=_CHILD_TIMEOUT)
    assert not thread.is_alive()
    return raised


@dataclass
class _SigtermInBind(FakeJobmon):
    """Stand in for Jobmon, and send SIGTERM while binding, before bind returns."""

    def bind(
        self,
        plan: Sequence[PlanEntry],
        *,
        cluster: str,
        default_resources: Mapping[str, Any],
        max_attempts: int,
        resource_scales: Mapping[str, float] | None,
        workflow_name: str,
    ) -> JobmonRun:
        """Bind as FakeJobmon does, then send SIGTERM before returning the run."""
        jobmon_run = super().bind(
            plan,
            cluster=cluster,
            default_resources=default_resources,
            max_attempts=max_attempts,
            resource_scales=resource_scales,
            workflow_name=workflow_name,
        )
        _send_sigterm()
        return jobmon_run


@dataclass
class _SigtermTwice(FakeJobmon):
    """Stand in for Jobmon, and send SIGTERM twice: once, then again while it propagates."""

    second_ignored: bool = field(default=False, init=False)
    """Whether the second SIGTERM raised nothing."""

    def run(self, jobmon_run: JobmonRun, *, seconds_until_timeout: int | None = None) -> None:
        """Send SIGTERM, and send it again while the first one's error propagates."""
        try:
            _send_sigterm()
        except BridgeInterrupted:
            _send_sigterm()
            self.second_ignored = True
            raise


@dataclass
class _WrappedRun(FakeJobmon):
    """Stand in for Jobmon, and put a SIGTERM handler in front of the bridge's, as Jobmon's
    logging setup does: it calls the earlier handler and ignores an Exception from it."""

    def run(self, jobmon_run: JobmonRun, *, seconds_until_timeout: int | None = None) -> None:
        """Install the wrapping handler, then run as FakeJobmon does."""
        previous = signal.getsignal(signal.SIGTERM)

        def wrapper(signum: int, frame: FrameType | None) -> None:
            """Call the earlier handler, ignoring an Exception from it."""
            try:
                if callable(previous):
                    previous(signum, frame)
            except Exception:
                pass

        signal.signal(signal.SIGTERM, wrapper)
        super().run(jobmon_run, seconds_until_timeout=seconds_until_timeout)


@dataclass
class _RefusingBind(FakeJobmon):
    """Stand in for Jobmon, keep SIGTERM's and SIGHUP's handlers at bind, and refuse it."""

    handlers: list[dict[signal.Signals, object]] = field(default_factory=list, init=False)
    """SIGTERM's and SIGHUP's handlers when each bind started, in the order called."""

    def bind(
        self,
        plan: Sequence[PlanEntry],
        *,
        cluster: str,
        default_resources: Mapping[str, Any],
        max_attempts: int,
        resource_scales: Mapping[str, float] | None,
        workflow_name: str,
    ) -> JobmonRun:
        """Keep the handlers, then refuse the plan as the adapter does with no queue."""
        self.handlers.append(_handlers())
        raise JobmonBindError(_BIND_MESSAGE)


@dataclass
class _OutputAtBind(FakeJobmon):
    """Stand in for Jobmon, and keep what the build has printed when it binds."""

    capsys: pytest.CaptureFixture[str] | None = None
    """The test's output capture, which this object reads at each bind."""
    printed: list[str] = field(default_factory=list, init=False)
    """What the build printed before each bind."""

    def bind(
        self,
        plan: Sequence[PlanEntry],
        *,
        cluster: str,
        default_resources: Mapping[str, Any],
        max_attempts: int,
        resource_scales: Mapping[str, float] | None,
        workflow_name: str,
    ) -> JobmonRun:
        """Keep the output so far, then bind as FakeJobmon does."""
        if self.capsys is not None:
            captured = self.capsys.readouterr()
            self.printed.append(captured.out + captured.err)
        return super().bind(
            plan,
            cluster=cluster,
            default_resources=default_resources,
            max_attempts=max_attempts,
            resource_scales=resource_scales,
            workflow_name=workflow_name,
        )


@dataclass
class _SignalsAtRun(FakeJobmon):
    """Stand in for Jobmon, and keep SIGHUP's and SIGALRM's handlers and the alarm per run.

    With :attr:`hang_up_after` set, the run handles that many entries and then sends SIGHUP.
    """

    hang_up_after: int | None = None
    """How many entries, in plan order, the run handles before it sends SIGHUP. ``None``
    runs the whole plan as FakeJobmon does."""
    sighup_handlers: list[object] = field(default_factory=list, init=False)
    """SIGHUP's handler when each run started, in the order called."""
    sigalrm_handlers: list[object] = field(default_factory=list, init=False)
    """SIGALRM's handler when each run started, in the order called."""
    alarms: list[tuple[float, float]] = field(default_factory=list, init=False)
    """The real-time interval timer, as :func:`signal.getitimer` gives it, when each run
    started, in the order called."""
    started: list[float] = field(default_factory=list, init=False)
    """The time since the epoch at which each entry of :attr:`alarms` was read."""

    def run(self, jobmon_run: JobmonRun, *, seconds_until_timeout: int | None = None) -> None:
        """Keep the signal state, then run, or run some entries and send SIGHUP."""
        self.sighup_handlers.append(signal.getsignal(signal.SIGHUP))
        self.sigalrm_handlers.append(signal.getsignal(signal.SIGALRM))
        self.started.append(time.time())
        self.alarms.append(signal.getitimer(signal.ITIMER_REAL))
        if self.hang_up_after is None:
            super().run(jobmon_run, seconds_until_timeout=seconds_until_timeout)
            return
        for entry in jobmon_run.plan[: self.hang_up_after]:
            subprocess.run(["/bin/sh", "-c", entry.command], check=False)
        _send_signal(signal.SIGHUP)
        raise RuntimeError("SIGHUP's handler returned without raising.")


@dataclass
class _HangUpThenAgain(FakeJobmon):
    """Stand in for Jobmon, and send SIGHUP, then :attr:`second` while the first one's
    error propagates."""

    second: signal.Signals = signal.SIGHUP
    """The signal that the run sends while the first SIGHUP's error propagates."""
    second_ignored: bool = field(default=False, init=False)
    """Whether the second signal raised nothing."""

    def run(self, jobmon_run: JobmonRun, *, seconds_until_timeout: int | None = None) -> None:
        """Send SIGHUP, and send the second signal while the first one's error propagates."""
        try:
            _send_signal(signal.SIGHUP)
        except BridgeInterrupted:
            _send_signal(self.second)
            self.second_ignored = True
            raise


# BridgeInterrupted


def test_bridge_interrupted_is_a_system_exit_with_exit_code_143() -> None:
    """BridgeInterrupted is a subclass of SystemExit and not of Exception, and an instance raised by the bridge's SIGTERM handler has code INTERRUPTED_EXIT_CODE, 143."""
    assert issubclass(BridgeInterrupted, SystemExit)
    assert not issubclass(BridgeInterrupted, Exception)
    assert INTERRUPTED_EXIT_CODE == 143

    with pytest.raises(BridgeInterrupted) as info:
        with _signals_held() as wait, wait(None, 0):
            _send_sigterm()

    assert info.value.code == INTERRUPTED_EXIT_CODE


def test_a_signal_before_the_wait_raises_once_when_the_wait_starts() -> None:
    """A SIGTERM and a SIGHUP sent inside _signals_held before its wait is entered raise nothing then; entering the wait raises one BridgeInterrupted before its body runs, and a signal sent after that is ignored."""
    entered: list[bool] = []

    with _signals_held() as wait:
        waiting = wait(None, 0)
        for signum in _ENDING_SIGNALS:
            _send_signal(signum)
        with pytest.raises(BridgeInterrupted) as info:
            with waiting:
                entered.append(True)
        _send_sigterm()

    assert info.value.code == INTERRUPTED_EXIT_CODE
    assert entered == []


def test_a_signal_after_the_wait_does_not_interrupt_a_later_wait() -> None:
    """A SIGTERM sent inside _signals_held after its wait has ended is ignored: it raises nothing then, and nothing when a wait is entered again."""
    entered: list[bool] = []

    with _signals_held() as wait:
        with wait(None, 0):
            pass
        _send_sigterm()
        with wait(None, 0):
            entered.append(True)

    assert entered == [True]


def test_a_signal_while_the_alarms_interrupt_unwinds_is_ignored() -> None:
    """In a wait of _signals_held whose alarm goes off within two seconds, a SIGTERM and a SIGHUP sent while the alarm's BridgeInterrupted propagates raise nothing, and that BridgeInterrupted leaves the wait."""
    sent: list[signal.Signals] = []

    with _signals_held() as wait:
        with pytest.raises(BridgeInterrupted):
            with wait(int(time.time()) + 2, 0):
                try:
                    # Bounded, so that a wait without the alarm still ends.
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline:
                        time.sleep(0.01)
                except BridgeInterrupted:
                    for signum in _ENDING_SIGNALS:
                        _send_signal(signum)
                        sent.append(signum)
                    raise

    assert sent == list(_ENDING_SIGNALS)


# SIGTERM during the run


def test_sigterm_during_the_run_records_settles_and_writes_the_lockfile(
    tmp_path: Path,
) -> None:
    """End to end: with FakeJobmon(interrupt_after=2, workflow_id=4242), a bridged build of a -> b -> c plus d returns normally; a and d are SUCCESS with pytask.lock entries, b is FAIL, c is SKIP_PREVIOUS_FAILED, each step has one report, pytask.lock.journal is gone, and no output records the test process's pid."""
    root = build_root(tmp_path)

    session = _interrupted_build(tmp_path)

    assert outcomes(session) == _INTERRUPTED_OUTCOMES
    assert report_counts(session) == dict.fromkeys(PLAN_ORDER, 1)
    assert set(lockfile_entries(root)) == {A, D}
    assert not (root / JOURNAL).exists()
    assert os.getpid() not in recorded_pids(registry(tmp_path), PLAN_ORDER)


def test_sigterm_gives_each_step_without_a_result_a_fail_saying_the_build_was_interrupted(
    tmp_path: Path,
) -> None:
    """After that interrupted build, b's RemoteTaskFailed message names b, says that the build was interrupted (not that it was interrupted before the workflow was bound), and gives task status 'unknown', workflow 4242 and workflow status 'unknown'."""
    session = _interrupted_build(tmp_path)

    error = remote_failure(report_for(session, B))
    message = str(error)
    assert B in message, message
    assert "the build was interrupted" in message.lower(), message
    # The clause for an interrupt before bind says "before the Jobmon workflow was bound".
    assert "bound" not in message, message
    assert message.count("unknown") >= 2, message
    assert str(WORKFLOW_ID) in message, message
    assert (error.exc_type, error.exc_message, error.node_traceback) == (None, None, None)


def test_an_interrupted_build_ends_with_pytasks_failed_exit_code(
    tmp_path: Path,
) -> None:
    """After that interrupted build, which returned without raising, session.exit_code is ExitCode.FAILED; a build interrupted only after every step wrote its result has every step SUCCESS and session.exit_code ExitCode.OK."""
    early = tmp_path / "early"
    late = tmp_path / "late"
    every_step_ran = FakeJobmon(interrupt_after=len(PLAN_ORDER), workflow_id=WORKFLOW_ID)

    interrupted = _interrupted_build(early)
    interrupted_late = chain_build(late, every_step_ran)

    assert outcomes(interrupted) == _INTERRUPTED_OUTCOMES
    assert interrupted.exit_code == ExitCode.FAILED
    assert outcomes(interrupted_late) == dict.fromkeys(PLAN_ORDER, TaskOutcome.SUCCESS)
    assert interrupted_late.exit_code == ExitCode.OK
    assert set(lockfile_entries(build_root(late))) == set(PLAN_ORDER)
    state = only_state(build_root(late))
    assert state.status == "interrupted"
    assert state.pending == ()


def test_sigterm_leaves_an_interrupted_state_with_the_workflow_id_and_pending_steps(
    tmp_path: Path,
) -> None:
    """After that interrupted build, the state file and session.config[RUN_STATE_KEY] have status 'interrupted', workflow id 4242, workflow_status None, error None and pending (b, c)."""
    session = _interrupted_build(tmp_path)

    state = only_state(build_root(tmp_path))
    assert state.status == "interrupted"
    assert state.workflow_id == WORKFLOW_ID
    assert state.workflow_status is None
    assert state.error is None
    assert state.pending == (B, C)
    assert session.config[RUN_STATE_KEY] == state


def test_the_sigterm_handler_is_the_bridges_during_the_run_and_restored_after(
    tmp_path: Path,
) -> None:
    """With a sentinel Python handler installed for SIGTERM before the build, FakeJobmon(interrupt_after=1).sigterm_handlers holds a handler other than the sentinel, and after the build signal.getsignal(SIGTERM) is the sentinel again; the same holds for a build that is not interrupted."""
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    interrupted = FakeJobmon(interrupt_after=1)
    finished = FakeJobmon()

    with _sigterm_handler(sentinel):
        chain_build(tmp_path / "interrupted", interrupted)
        after_interrupt = signal.getsignal(signal.SIGTERM)
        chain_build(tmp_path / "finished", finished)
        after_finish = signal.getsignal(signal.SIGTERM)

    for jobmon in (interrupted, finished):
        [during] = jobmon.sigterm_handlers
        assert during is not sentinel
        assert callable(during), during
    assert after_interrupt is sentinel
    assert after_finish is sentinel
    assert calls == []
    assert only_state(tmp_path / "interrupted" / "state").status == "interrupted"


def test_keyboard_interrupt_during_the_run_has_the_same_outcome_as_sigterm(
    tmp_path: Path,
) -> None:
    """With FakeJobmon(interrupt_after=2, interrupt_with='keyboard_interrupt'), a bridged build of a -> b -> c plus d returns normally with the same outcomes, pytask.lock entries and 'interrupted' state as the SIGTERM build."""
    by_signal = tmp_path / "sigterm"
    by_keyboard = tmp_path / "keyboard_interrupt"

    signalled = _interrupted_build(by_signal)
    session = _interrupted_build(by_keyboard, interrupt_with="keyboard_interrupt")

    assert outcomes(session) == outcomes(signalled) == _INTERRUPTED_OUTCOMES
    assert report_counts(session) == dict.fromkeys(PLAN_ORDER, 1)
    for directory in (by_signal, by_keyboard):
        assert set(lockfile_entries(build_root(directory))) == {A, D}
        state = only_state(build_root(directory))
        assert state.status == "interrupted"
        assert state.workflow_id == WORKFLOW_ID
        assert state.pending == (B, C)


def test_the_next_build_after_an_interrupt_runs_exactly_the_pending_steps(
    tmp_path: Path,
) -> None:
    """With stable code identities, after the interrupted build, the next bridged build binds a plan of exactly b and c and reports a and d SKIP_UNCHANGED."""
    chain_build(tmp_path, FakeJobmon(interrupt_after=2), stable_ids=True)
    jobmon = FakeJobmon()

    session = chain_build(tmp_path, jobmon, stable_ids=True)

    assert bound_names(jobmon) == [[B, C]]
    reported = outcomes(session)
    assert reported[A] == TaskOutcome.SKIP_UNCHANGED
    assert reported[D] == TaskOutcome.SKIP_UNCHANGED


# SIGTERM at other moments


def test_sigterm_during_bind_fails_every_step_and_leaves_a_state_without_a_workflow_id(
    tmp_path: Path,
) -> None:
    """With a FakeJobmon subclass whose bind sends SIGTERM to the process before it returns, the build returns normally, every submitted step is FAIL or SKIP_PREVIOUS_FAILED, each FAIL's message says the build was interrupted before the Jobmon workflow was bound, and the state file is 'interrupted' with workflow_id None and every submitted step pending."""
    jobmon = _SigtermInBind(workflow_id=WORKFLOW_ID)

    session = chain_build(tmp_path, jobmon)

    assert bound_names(jobmon) == [list(PLAN_ORDER)]
    assert outcomes(session) == {
        A: TaskOutcome.FAIL,
        D: TaskOutcome.FAIL,
        B: TaskOutcome.SKIP_PREVIOUS_FAILED,
        C: TaskOutcome.SKIP_PREVIOUS_FAILED,
    }
    for name in (A, D):
        message = str(remote_failure(report_for(session, name)))
        assert name in message, message
        assert "interrupted" in message.lower(), message
        assert "bound" in message, message
    state = only_state(build_root(tmp_path))
    assert state.status == "interrupted"
    assert state.workflow_id is None
    assert state.pending == PLAN_ORDER
    assert not any(registry(tmp_path).path_for(name).exists() for name in PLAN_ORDER)


def test_a_second_sigterm_while_the_first_unwinds_is_ignored(tmp_path: Path) -> None:
    """With a FakeJobmon subclass whose run sends SIGTERM and sends a second SIGTERM while the first one's BridgeInterrupted propagates, the build returns normally, each step has exactly one report, and the state file is 'interrupted'."""
    jobmon = _SigtermTwice(workflow_id=WORKFLOW_ID)

    session = chain_build(tmp_path, jobmon)

    assert jobmon.second_ignored
    assert report_counts(session) == dict.fromkeys(PLAN_ORDER, 1)
    assert only_state(build_root(tmp_path)).status == "interrupted"


def test_sigterm_while_recording_a_finished_run_is_ignored_and_the_build_completes(
    tmp_path: Path,
) -> None:
    """In a child Python process, a bridged build of two independent steps whose recording of the second step sends SIGTERM to the process still returns normally with exit status 0: both steps are recorded as successful, pytask.lock is written, and the state file is 'finished'."""
    root = build_root(tmp_path)

    child = _run_child(_TERM_WHILE_RECORDING, tmp_path)

    assert child.returncode == 0, (child.returncode, child.stderr[-4000:])
    assert "survived" in child.stdout.splitlines(), child.stdout
    succeeded = dict.fromkeys(_TWO, TaskOutcome.SUCCESS.name)
    assert json.loads(_printed(child, "outcomes")) == succeeded
    assert _printed(child, "exit") == str(int(ExitCode.OK))
    assert set(lockfile_entries(root)) == set(_TWO)
    assert not (root / JOURNAL).exists()
    assert only_state(root).status == "finished"
    with FakeJobmon() as jobmon:
        session = build(_two_independent(tmp_path), root, jobmon=True)
    assert jobmon.plans == []
    assert outcomes(session) == dict.fromkeys(_TWO, TaskOutcome.SKIP_UNCHANGED)


def test_a_handler_installed_over_the_bridges_still_lets_sigterm_reach_it(
    tmp_path: Path,
) -> None:
    """With a FakeJobmon subclass whose run first installs a SIGTERM handler that calls the previous handler inside 'except Exception: pass', as Jobmon's logging setup does, and then sends SIGTERM, the build is interrupted and settled as without that handler."""
    jobmon = _WrappedRun(interrupt_after=2, workflow_id=WORKFLOW_ID)

    session = chain_build(tmp_path, jobmon)

    assert outcomes(session) == _INTERRUPTED_OUTCOMES
    assert report_counts(session) == dict.fromkeys(PLAN_ORDER, 1)
    assert set(lockfile_entries(build_root(tmp_path))) == {A, D}
    state = only_state(build_root(tmp_path))
    assert state.status == "interrupted"
    assert state.workflow_id == WORKFLOW_ID
    assert state.pending == (B, C)


def test_after_a_wrapped_run_a_later_sigterm_gets_the_earlier_handling(
    tmp_path: Path,
) -> None:
    """In a child Python process whose run is wrapped by such a handler, which stays installed after the build, a SIGTERM sent after the build ends the process with return code -15."""
    child = _run_child(_SIGTERM_AFTER_A_WRAPPED_RUN, tmp_path)

    printed = child.stdout.splitlines()
    assert "built 0" in printed, (child.stdout, child.stderr[-4000:])
    assert "survived" not in printed, child.stdout
    assert child.returncode == -signal.SIGTERM, (child.returncode, child.stderr[-4000:])


@pytest.mark.parametrize("earlier", ["handler", "ignored"])
def test_after_a_wrapped_run_the_wrapper_stays_and_reaches_the_earlier_handling(
    tmp_path: Path, earlier: str
) -> None:
    """In a child Python process whose run is wrapped by such a handler, under an earlier Python handler or SIG_IGN, the wrapper is still SIGTERM's handler after the build, and a SIGTERM sent then calls the earlier handler once, or is ignored, and the process goes on."""
    child = _run_child(_SIGTERM_AFTER_A_WRAPPED_RUN_UNDER, tmp_path, earlier)

    printed = child.stdout.splitlines()
    assert child.returncode == 0, (child.returncode, child.stderr[-4000:])
    assert "built 0" in printed, (child.stdout, child.stderr[-4000:])
    assert "wrapper kept True" in printed, child.stdout
    calls: list[int] = [int(signal.SIGTERM)] if earlier == "handler" else []
    assert f"calls {json.dumps(calls)}" in printed, child.stdout
    assert "survived" in printed, child.stdout


def test_off_the_main_thread_no_handler_is_installed_and_the_build_settles(
    tmp_path: Path,
) -> None:
    """A bridged build run in a thread other than the main thread, through a FakeJobmon whose run fails one step, raises no ValueError from signal.signal, leaves SIGTERM's handler unchanged during the run and after, and reports every step once."""
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    jobmon = FakeJobmon()
    sessions: list[Session] = []

    with _sigterm_handler(sentinel):
        raised = _in_a_thread(
            lambda: sessions.append(chain_build(tmp_path, jobmon, failing=(B,)))
        )
        after = signal.getsignal(signal.SIGTERM)

    assert raised == []
    assert jobmon.sigterm_handlers == [sentinel]
    assert after is sentinel
    [session] = sessions
    assert report_counts(session) == dict.fromkeys(PLAN_ORDER, 1)
    assert outcomes(session) == {
        A: TaskOutcome.SUCCESS,
        D: TaskOutcome.SUCCESS,
        B: TaskOutcome.FAIL,
        C: TaskOutcome.SKIP_PREVIOUS_FAILED,
    }


def test_signals_held_is_a_no_op_off_the_main_thread() -> None:
    """Entering and leaving _signals_held and its wait in a thread other than the main thread leaves signal.getsignal(SIGTERM) unchanged and raises nothing."""
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    seen: list[object] = []

    def enter_and_leave() -> None:
        """Note SIGTERM's handler inside the block."""
        with _signals_held() as wait, wait(None, 0):
            seen.append(signal.getsignal(signal.SIGTERM))

    with _sigterm_handler(sentinel):
        raised = _in_a_thread(enter_and_leave)
        after = signal.getsignal(signal.SIGTERM)

    assert raised == []
    assert seen == [sentinel]
    assert after is sentinel


# SIGKILL


def test_a_sigkilled_build_keeps_the_steps_that_finished(tmp_path: Path) -> None:
    """In a child Python process, a bridged build with stable code identities through a FakeJobmon subclass whose run waits until the lockfile journal holds its first two entries and then sends SIGKILL to the process ends with return code -9; the state file is 'running' with the fake's workflow id and every submitted step pending, the journal holds exactly those two steps, and the next bridged build in this process reports those two as SKIP_UNCHANGED and binds a plan of the other two."""
    root = build_root(tmp_path)

    child = _run_child(_SIGKILL_DURING_THE_RUN, tmp_path)

    printed = child.stdout.splitlines()
    assert "not recorded" not in printed, (child.stdout, child.stderr[-4000:])
    assert "survived" not in printed, (child.stdout, child.stderr[-4000:])
    assert child.returncode == -signal.SIGKILL, (child.returncode, child.stderr[-4000:])
    state = only_state(root)
    assert state.status == "running"
    assert state.workflow_id == WORKFLOW_ID
    assert state.pending == PLAN_ORDER
    assert journal_ids(root) == {A, D}
    jobmon = FakeJobmon()
    session = chain_build(tmp_path, jobmon, stable_ids=True)
    reported = outcomes(session)
    assert reported[A] == TaskOutcome.SKIP_UNCHANGED
    assert reported[D] == TaskOutcome.SKIP_UNCHANGED
    assert bound_names(jobmon) == [[B, C]]


# The warning about an unfinished run


@pytest.mark.parametrize("earlier", ["interrupted", "running"])
def test_the_next_build_warns_naming_the_workflow_id_of_an_unfinished_run(
    tmp_path: Path, earlier: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """When the latest state under the root is 'interrupted' (after an interrupted build) or 'running' (written by hand, as a killed build leaves it), the next bridged build prints, before it binds, a warning that names that run's workflow id and run directory and says its jobs may still be running."""
    root = build_root(tmp_path)
    if earlier == "interrupted":
        _interrupted_build(tmp_path, workflow_id=_EARLIER_ID)
        [path] = state_files(root)
        earlier_run = path.parent
    else:
        earlier_run = root / RUNS_DIR / "20261104-120000-abcdef"
        earlier_run.mkdir(parents=True)
        write_run_state(
            RunState(
                workdir=earlier_run,
                status="running",
                workflow_id=_EARLIER_ID,
                workflow_status=None,
                error=None,
                pending=PLAN_ORDER,
            )
        )
    assert read_run_state(earlier_run / STATE_FILE).status == earlier
    jobmon = _OutputAtBind(workflow_id=_LATER_ID, capsys=capsys)
    capsys.readouterr()

    chain_build(tmp_path, jobmon)

    [before_bind] = jobmon.printed
    printed = squashed(before_bind)
    assert str(_EARLIER_ID) in printed, before_bind
    assert squashed(str(earlier_run)) in printed, before_bind
    assert "still" in before_bind.lower(), before_bind


def test_no_warning_after_a_finished_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """After a bridged build whose state is 'finished' with no error, also one with failed steps, the next bridged build prints no warning about an unfinished run."""
    failed = chain_build(tmp_path, FakeJobmon(workflow_id=_EARLIER_ID), failing=(B,))
    failed_state = failed.config[RUN_STATE_KEY]
    assert isinstance(failed_state, RunState)
    assert failed_state.status == "finished"
    after_failed = _OutputAtBind(workflow_id=_LATER_ID, capsys=capsys)
    capsys.readouterr()
    clean = chain_build(tmp_path, after_failed)
    clean_state = clean.config[RUN_STATE_KEY]
    assert isinstance(clean_state, RunState)
    assert clean_state.status == "finished"
    after_clean = _OutputAtBind(workflow_id=WORKFLOW_ID, capsys=capsys)
    capsys.readouterr()

    chain_build(tmp_path, after_clean)

    checks = [(after_failed, failed_state), (after_clean, clean_state)]
    for jobmon, earlier in checks:
        [before_bind] = jobmon.printed
        printed = squashed(before_bind)
        assert str(earlier.workflow_id) not in printed, before_bind
        assert earlier.workdir.name not in printed, before_bind


def test_no_warning_after_a_build_interrupted_while_binding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """After a build interrupted while binding, whose state has no workflow id, and no earlier run, the next bridged build prints no warning about an unfinished run."""
    chain_build(tmp_path, _SigtermInBind(workflow_id=_EARLIER_ID))
    [path] = state_files(build_root(tmp_path))
    assert read_run_state(path).workflow_id is None
    jobmon = _OutputAtBind(workflow_id=_LATER_ID, capsys=capsys)
    capsys.readouterr()

    chain_build(tmp_path, jobmon)

    [before_bind] = jobmon.printed
    printed = squashed(before_bind)
    assert path.parent.name not in printed, before_bind
    assert "still be running" not in printed, before_bind


def test_a_build_interrupted_while_binding_does_not_hide_an_earlier_unfinished_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """When an earlier run's state is 'running' (written by hand, as a killed build leaves it) and a later build was interrupted while binding, the next bridged build still warns before it binds, naming the earlier run's workflow id and run directory."""
    root = build_root(tmp_path)
    earlier_run = root / RUNS_DIR / "20261104-120000-abcdef"
    earlier_run.mkdir(parents=True)
    write_run_state(
        RunState(
            workdir=earlier_run,
            status="running",
            workflow_id=_EARLIER_ID,
            workflow_status=None,
            error=None,
            pending=PLAN_ORDER,
        )
    )
    os.utime(earlier_run / STATE_FILE, (1_000_000_000, 1_000_000_000))
    chain_build(tmp_path, _SigtermInBind(workflow_id=WORKFLOW_ID))
    statuses = sorted((read_run_state(path).status for path in state_files(root)))
    assert statuses == ["interrupted", "running"]
    jobmon = _OutputAtBind(workflow_id=_LATER_ID, capsys=capsys)
    capsys.readouterr()

    chain_build(tmp_path, jobmon)

    [before_bind] = jobmon.printed
    printed = squashed(before_bind)
    assert str(_EARLIER_ID) in printed, before_bind
    assert squashed(str(earlier_run)) in printed, before_bind
    assert "still" in before_bind.lower(), before_bind


@pytest.mark.parametrize("error_after", [1, len(PLAN_ORDER)], ids=["early", "after_all"])
def test_the_next_build_warns_naming_the_workflow_id_and_error_of_a_run_jobmon_stopped_with_an_error(
    tmp_path: Path, error_after: int, capsys: pytest.CaptureFixture[str]
) -> None:
    """When the latest state under the root is 'finished' with its error set (as after a Jobmon timeout), the next bridged build prints, before it binds, a warning that names that run's workflow id and run directory, gives the error, and says its jobs may still be running."""
    stopped = chain_build(
        tmp_path, FakeJobmon(error_after=error_after, workflow_id=_EARLIER_ID)
    )
    earlier = stopped.config[RUN_STATE_KEY]
    assert isinstance(earlier, RunState)
    assert earlier.status == "finished"
    assert earlier.error is not None
    [path] = state_files(build_root(tmp_path))
    message = f"FakeJobmon stopped the workflow after {error_after} entries"
    jobmon = _OutputAtBind(workflow_id=_LATER_ID, capsys=capsys)
    capsys.readouterr()

    chain_build(tmp_path, jobmon)

    [before_bind] = jobmon.printed
    printed = squashed(before_bind)
    assert str(_EARLIER_ID) in printed, before_bind
    assert squashed(str(path.parent)) in printed, before_bind
    assert squashed(message) in printed, before_bind
    assert "still" in before_bind.lower(), before_bind


def test_an_unreadable_latest_state_gives_a_warning_naming_the_file_and_the_build_goes_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """When the latest state file under the root holds text that is not JSON, the next bridged build prints a warning naming that file, then binds and runs its plan as usual."""
    spoiled = build_root(tmp_path) / RUNS_DIR / "20261104-120000-abcdef" / STATE_FILE
    spoiled.parent.mkdir(parents=True)
    spoiled.write_text("{ this is not JSON", encoding="utf-8")
    jobmon = _OutputAtBind(workflow_id=WORKFLOW_ID, capsys=capsys)
    capsys.readouterr()

    session = chain_build(tmp_path, jobmon)

    [before_bind] = jobmon.printed
    assert squashed(str(spoiled)) in squashed(before_bind), before_bind
    assert bound_names(jobmon) == [list(PLAN_ORDER)]
    assert outcomes(session) == dict.fromkeys(PLAN_ORDER, TaskOutcome.SUCCESS)


# SIGHUP and the backstop before a Slurm allocation ends (MIC-7800)


def test_sighup_during_the_run_records_settles_and_writes_the_lockfile(
    tmp_path: Path,
) -> None:
    """A controller in a child process under the fake Jobmon that receives SIGHUP while the workflow runs records the steps whose results exist, reports the others as failed saying the build was interrupted, writes pytask's lockfile and an interrupted run state, and exits as on SIGTERM."""
    children: dict[str, subprocess.CompletedProcess[str]] = {}
    for name in ("SIGHUP", "SIGTERM"):
        children[name] = _run_child(_SIGNAL_DURING_THE_RUN, make_dir(tmp_path / name), name)

    for name, child in children.items():
        assert child.returncode == 0, (name, child.returncode, child.stderr[-4000:])
        assert "survived" in child.stdout.splitlines(), (name, child.stdout)
    hung_up = children["SIGHUP"]
    terminated = children["SIGTERM"]
    assert json.loads(_printed(hung_up, "outcomes")) == _INTERRUPTED_OUTCOME_NAMES
    message = json.loads(_printed(hung_up, "message"))
    assert isinstance(message, str), message
    assert "the build was interrupted" in message.lower(), message
    root = build_root(tmp_path / "SIGHUP")
    assert set(lockfile_entries(root)) == {A, D}
    assert not (root / JOURNAL).exists()
    state = only_state(root)
    assert state.status == "interrupted"
    assert state.pending == (B, C)
    assert _printed(hung_up, "outcomes") == _printed(terminated, "outcomes")
    assert _printed(hung_up, "exit") == _printed(terminated, "exit")


def test_the_sighup_handler_is_the_bridges_during_the_run_and_restored_after(
    tmp_path: Path,
) -> None:
    """During the run SIGHUP's handler is the bridge's; after the build, SIGHUP's earlier handler is back."""
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    interrupted = _SignalsAtRun(hang_up_after=1)
    finished = _SignalsAtRun()

    with _signal_handler(signal.SIGHUP, sentinel):
        chain_build(tmp_path / "interrupted", interrupted)
        after_interrupt = signal.getsignal(signal.SIGHUP)
        chain_build(tmp_path / "finished", finished)
        after_finish = signal.getsignal(signal.SIGHUP)

    for jobmon in (interrupted, finished):
        [during] = jobmon.sighup_handlers
        assert during is not sentinel
        assert callable(during), during
    assert after_interrupt is sentinel
    assert after_finish is sentinel
    assert calls == []
    assert only_state(tmp_path / "interrupted" / "state").status == "interrupted"


def test_a_second_sighup_or_a_sigterm_after_a_sighup_is_ignored_while_settling(
    tmp_path: Path,
) -> None:
    """After a first SIGHUP during the run, a second SIGHUP, or a SIGTERM, before the run has stopped does not interrupt the settling, and the build settles once."""
    for second in (signal.SIGHUP, signal.SIGTERM):
        directory = tmp_path / second.name
        jobmon = _HangUpThenAgain(second=second, workflow_id=WORKFLOW_ID)

        session = chain_build(directory, jobmon)

        assert jobmon.second_ignored, second.name
        assert report_counts(session) == dict.fromkeys(PLAN_ORDER, 1), second.name
        assert only_state(build_root(directory)).status == "interrupted", second.name


def test_a_jobmon_run_that_has_not_returned_before_the_allocation_ends_is_interrupted(
    tmp_path: Path,
) -> None:
    """A controller in a child process under a fake Jobmon whose run does not return, with SLURM_JOB_ID set, SLURM_JOB_END_TIME set a few seconds ahead and jobmon_settle_margin small, settles before the end time and not before half the margin before it: the steps whose results exist are recorded, the others are reported, an interrupted state is written, and its output has a line saying Jobmon had not returned and when the allocation ends. Afterwards no alarm is pending and SIGALRM's earlier handler is back."""
    root = build_root(tmp_path)

    child = _run_child(
        _RUN_THAT_DOES_NOT_RETURN, tmp_path, str(_SECONDS_LEFT), str(_SMALL_MARGIN)
    )

    assert child.returncode == 0, (child.returncode, child.stderr[-4000:])
    end = int(_printed(child, "end"))
    settled = float(_printed(child, "settled"))
    # One second of slack below the alarm, for rounding of its time.
    assert end - _SMALL_MARGIN / 2 - 1 <= settled < end, (settled, end)
    assert json.loads(_printed(child, "outcomes")) == _INTERRUPTED_OUTCOME_NAMES
    assert set(lockfile_entries(root)) == {A, D}
    state = only_state(root)
    assert state.status == "interrupted"
    assert state.pending == (B, C)
    output = child.stdout + child.stderr
    assert squashed("had not returned") in squashed(output), output
    assert "allocation" in output.lower(), output
    assert json.loads(_printed(child, "alarm_after")) == [0.0, 0.0]
    assert _printed(child, "sigalrm_kept") == "True"


def test_no_alarm_is_left_after_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a bridged build in an allocation with a known end time returns normally, no alarm is pending (signal.getitimer of ITIMER_REAL is zero) and SIGALRM's handler is as before the build."""
    monkeypatch.setenv("SLURM_JOB_ID", "4321")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + _FAR_END))
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    jobmon = _SignalsAtRun()

    with _signal_handler(signal.SIGALRM, sentinel):
        session = chain_build(tmp_path, jobmon)
        after = signal.getsignal(signal.SIGALRM)
        alarm_after = signal.getitimer(signal.ITIMER_REAL)

    assert outcomes(session) == dict.fromkeys(PLAN_ORDER, TaskOutcome.SUCCESS)
    # Without an alarm during the run, there would be nothing to have cleared.
    [alarm_during] = jobmon.alarms
    assert alarm_during[0] > 0, alarm_during
    assert alarm_after == (0.0, 0.0)
    assert after is sentinel
    assert calls == []


def test_no_alarm_is_set_outside_an_allocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without SLURM_JOB_ID, or with SLURM_JOB_ID but no SLURM_JOB_END_TIME, no alarm is set while the workflow runs."""

    def get_workflow_timeout_seconds() -> int:
        """Stand in for the Slurm timeout lookup."""
        return 1234

    monkeypatch.setattr(
        cluster_interface, "get_workflow_timeout_seconds", get_workflow_timeout_seconds
    )
    without_job_id = _SignalsAtRun()
    without_end_time = _SignalsAtRun()

    monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + _FAR_END))
    chain_build(tmp_path / "without_job_id", without_job_id)
    monkeypatch.setenv("SLURM_JOB_ID", "4321")
    monkeypatch.delenv("SLURM_JOB_END_TIME")
    chain_build(tmp_path / "without_end_time", without_end_time)

    for jobmon in (without_job_id, without_end_time):
        [alarm] = jobmon.alarms
        assert alarm == (0.0, 0.0)


def test_the_alarm_is_set_for_half_the_margin_before_the_allocation_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In an allocation with a known end time, the alarm pending while the workflow runs fires half of jobmon_settle_margin before the end, with the default margin and with jobmon_settle_margin=100."""
    end = int(time.time()) + _FAR_END
    monkeypatch.setenv("SLURM_JOB_ID", "4321")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(end))
    margins = {"default": DEFAULT_SETTLE_MARGIN, "set": 100}

    for case, margin in margins.items():
        jobmon = _SignalsAtRun()
        options: dict[str, Any] = {}
        if case != "default":
            options["jobmon_settle_margin"] = margin

        chain_build(tmp_path / case, jobmon, **options)

        [alarm] = jobmon.alarms
        [read_at] = jobmon.started
        _assert_alarm_for(alarm, read_at, end, margin)


def test_the_alarm_is_set_also_with_an_explicit_jobmon_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In an allocation with a known end time, a build that sets jobmon_timeout still has an alarm pending while the workflow runs, for half of the default margin before the end."""
    end = int(time.time()) + _FAR_END
    monkeypatch.setenv("SLURM_JOB_ID", "4321")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(end))
    jobmon = _SignalsAtRun()

    chain_build(tmp_path, jobmon, jobmon_timeout=77)

    assert jobmon.timeouts == [77]
    [alarm] = jobmon.alarms
    [read_at] = jobmon.started
    _assert_alarm_for(alarm, read_at, end, DEFAULT_SETTLE_MARGIN)


def test_after_an_interrupted_build_no_alarm_is_left_and_sigalrm_is_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a bridged build in an allocation with a known end time that SIGTERM or SIGHUP interrupts during the run, no alarm is pending and SIGALRM's handler is as before the build."""
    monkeypatch.setenv("SLURM_JOB_ID", "4321")
    monkeypatch.setenv("SLURM_JOB_END_TIME", str(int(time.time()) + _FAR_END))
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    fakes = {
        "SIGTERM": _SignalsAtRun(interrupt_after=2, workflow_id=WORKFLOW_ID),
        "SIGHUP": _SignalsAtRun(hang_up_after=2, workflow_id=WORKFLOW_ID),
    }

    for name, jobmon in fakes.items():
        with _signal_handler(signal.SIGALRM, sentinel):
            chain_build(tmp_path / name, jobmon)
            after = signal.getsignal(signal.SIGALRM)
            alarm_after = signal.getitimer(signal.ITIMER_REAL)

        assert only_state(build_root(tmp_path / name)).status == "interrupted", name
        [alarm_during] = jobmon.alarms
        assert alarm_during[0] > 0, (name, alarm_during)
        assert alarm_after == (0.0, 0.0), name
        assert after is sentinel, name
    assert calls == []


def test_a_signal_ignored_before_the_build_stays_ignored_and_does_not_interrupt_it(
    tmp_path: Path,
) -> None:
    """In a child process that sets SIG_IGN for SIGHUP before the build, as nohup does, or for SIGTERM, that signal sent while Jobmon's run is waiting does not interrupt the build: every step succeeds, the state is finished, and the signal is still ignored after the build."""
    for name in ("SIGHUP", "SIGTERM"):
        directory = make_dir(tmp_path / name)

        child = _run_child(_SIGNAL_WHILE_IGNORED, directory, name)

        assert child.returncode == 0, (name, child.returncode, child.stderr[-4000:])
        assert "survived" in child.stdout.splitlines(), (name, child.stdout)
        succeeded = dict.fromkeys(PLAN_ORDER, TaskOutcome.SUCCESS.name)
        assert json.loads(_printed(child, "outcomes")) == succeeded, name
        assert _printed(child, "exit") == str(int(ExitCode.OK)), name
        assert _printed(child, "ignored_after") == "True", name
        assert only_state(build_root(directory)).status == "finished", name


# A second signal while the bridge records and settles (MIC-7800 follow-up)


@pytest.mark.parametrize("gap", [0.0, 0.01, 0.2])
def test_two_sigterms_close_together_still_record_and_settle(
    tmp_path: Path, gap: float
) -> None:
    """In a child Python process under a fake Jobmon whose run waits, two SIGTERMs sent to the process ``gap`` seconds apart do not end it: the build settles once, the steps whose results exist are recorded, pytask.lock is written, the state file is 'interrupted', and the process exits as for one SIGTERM."""
    root = build_root(tmp_path)

    child = _run_child(_TWO_SIGTERMS_WHILE_THE_RUN_WAITS, tmp_path, str(gap))

    assert child.returncode == 0, (child.returncode, child.stderr[-4000:])
    assert "survived" in child.stdout.splitlines(), child.stdout
    assert _printed(child, "both_sent") == "True"
    assert json.loads(_printed(child, "outcomes")) == _INTERRUPTED_OUTCOME_NAMES
    assert json.loads(_printed(child, "reports")) == dict.fromkeys(PLAN_ORDER, 1)
    assert _printed(child, "exit") == str(int(ExitCode.FAILED))
    assert set(lockfile_entries(root)) == {A, D}
    assert not (root / JOURNAL).exists()
    state = only_state(root)
    assert state.status == "interrupted"
    assert state.workflow_id == WORKFLOW_ID
    assert state.pending == (B, C)


def test_a_signal_while_settling_after_the_backstop_alarm_is_ignored(tmp_path: Path) -> None:
    """In a child Python process whose fake Jobmon run does not return, with an allocation end a few seconds ahead, a SIGTERM and a SIGHUP sent when the bridge starts to record each step do not end the process: it settles and writes an 'interrupted' state."""
    root = build_root(tmp_path)

    child = _run_child(
        _RUN_THAT_DOES_NOT_RETURN,
        tmp_path,
        str(_SECONDS_LEFT),
        str(_SMALL_MARGIN),
        *(signum.name for signum in _ENDING_SIGNALS),
    )

    assert child.returncode == 0, (child.returncode, child.stderr[-4000:])
    output = child.stdout + child.stderr
    assert squashed("had not returned") in squashed(output), output
    assert json.loads(_printed(child, "outcomes")) == _INTERRUPTED_OUTCOME_NAMES
    assert set(lockfile_entries(root)) == {A, D}
    state = only_state(root)
    assert state.status == "interrupted"
    assert state.pending == (B, C)


def test_a_signal_while_settling_after_jobmons_timeout_is_ignored(tmp_path: Path) -> None:
    """When the fake Jobmon's run returns with a timeout error (the run was not interrupted) and a SIGTERM arrives while the hook records and settles, the process is not ended: the steps are recorded or reported, and the state file is 'finished' with the error."""
    root = build_root(tmp_path)
    calls: list[int] = []
    recorded: list[str] = []

    def send_sigterm(name: str) -> None:
        """Send SIGTERM while the bridge records a step."""
        recorded.append(name)
        _send_sigterm()

    with _sigterm_handler(_recording_handler(calls)), at_recording(send_sigterm):
        session = chain_build(tmp_path, FakeJobmon(error_after=2, workflow_id=WORKFLOW_ID))

    assert {A, D} <= set(recorded)
    assert calls == []
    assert outcomes(session) == _INTERRUPTED_OUTCOMES
    assert report_counts(session) == dict.fromkeys(PLAN_ORDER, 1)
    assert set(lockfile_entries(root)) == {A, D}
    state = only_state(root)
    assert state.status == "finished"
    assert state.error is not None
    assert "FakeJobmon stopped the workflow after 2 entries" in state.error, state.error
    assert session.config[RUN_STATE_KEY] == state


def test_the_earlier_sigterm_and_sighup_handlers_are_back_only_after_the_final_state(
    tmp_path: Path,
) -> None:
    """While the hook records and settles (seen from inside the recording of a step), SIGTERM's and SIGHUP's handlers are not the ones from before the build; after the build returns, normally or interrupted, they are the earlier ones again; a signal the process ignored before the build is still ignored afterwards."""
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    sentinels = dict.fromkeys(_ENDING_SIGNALS, sentinel)
    ignored = dict.fromkeys(_ENDING_SIGNALS, signal.SIG_IGN)
    seen: dict[str, list[dict[signal.Signals, object]]] = {}
    after: dict[str, dict[signal.Signals, object]] = {}
    fakes = {
        "finished": FakeJobmon(),
        "interrupted": FakeJobmon(interrupt_after=2),
        "ignored": FakeJobmon(),
    }

    for case, jobmon in fakes.items():
        seen[case] = []

        def keep_handlers(
            name: str, kept: list[dict[signal.Signals, object]] = seen[case]
        ) -> None:
            """Keep the handlers in effect while the bridge records a step."""
            kept.append(_handlers())

        earlier = ignored if case == "ignored" else sentinels
        with _earlier_handlers(earlier), at_recording(keep_handlers):
            chain_build(tmp_path / case, jobmon)
            after[case] = _handlers()

    for case in ("finished", "interrupted"):
        assert seen[case], case
        for during in seen[case]:
            for signum in _ENDING_SIGNALS:
                assert during[signum] is not sentinel, (case, signum)
        assert after[case] == sentinels, case
        assert only_state(build_root(tmp_path / case)).status == case
    assert seen["ignored"]
    assert all(during == ignored for during in seen["ignored"])
    assert after["ignored"] == ignored
    assert calls == []


@pytest.mark.parametrize("case", ["finished", "interrupted"])
def test_sigterm_and_sighup_at_the_final_state_write_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    """With the hook's write_run_state wrapped to send SIGTERM and SIGHUP just before and just after it writes the final state, in a build that finishes and in one that is interrupted, the earlier handlers are not in effect at the write and are not called, and the state file has the final status."""
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    during: list[dict[signal.Signals, object]] = []

    def write_and_signal(state: RunState) -> None:
        """Write ``state``; around a final state, keep the handlers and send the signals."""
        if state.status == "running":
            write_run_state(state)
            return
        during.append(_handlers())
        for signum in _ENDING_SIGNALS:
            _send_signal(signum)
        write_run_state(state)
        for signum in _ENDING_SIGNALS:
            _send_signal(signum)

    monkeypatch.setattr(execute, "write_run_state", write_and_signal)
    jobmon = FakeJobmon(interrupt_after=2 if case == "interrupted" else None)

    with _earlier_handlers(dict.fromkeys(_ENDING_SIGNALS, sentinel)):
        chain_build(tmp_path, jobmon)

    [handlers] = during
    for signum in _ENDING_SIGNALS:
        assert handlers[signum] is not sentinel, signum
    assert calls == []
    assert only_state(build_root(tmp_path)).status == case


@pytest.mark.parametrize("case", ["finished", "interrupted"])
def test_sigterm_while_recording_behind_a_handler_installed_over_the_bridges_is_ignored(
    tmp_path: Path, case: str
) -> None:
    """With a FakeJobmon subclass whose run installs a SIGTERM handler that calls the previous handler, as Jobmon's logging setup does, a SIGTERM sent when the bridge starts to record each step, after a run that finished or one that SIGTERM interrupted, does not reach the handler from before the build and does not interrupt the recording."""
    root = build_root(tmp_path)
    calls: list[int] = []
    recorded: list[str] = []
    interrupted = case == "interrupted"

    def send_sigterm(name: str) -> None:
        """Send SIGTERM while the bridge records a step."""
        recorded.append(name)
        _send_sigterm()

    jobmon = _WrappedRun(interrupt_after=2 if interrupted else None, workflow_id=WORKFLOW_ID)
    with _sigterm_handler(_recording_handler(calls)), at_recording(send_sigterm):
        session = chain_build(tmp_path, jobmon)

    succeeded = dict.fromkeys(PLAN_ORDER, TaskOutcome.SUCCESS)
    assert {A, D} <= set(recorded)
    assert calls == []
    assert outcomes(session) == (_INTERRUPTED_OUTCOMES if interrupted else succeeded)
    assert report_counts(session) == dict.fromkeys(PLAN_ORDER, 1)
    assert set(lockfile_entries(root)) == ({A, D} if interrupted else set(PLAN_ORDER))
    assert only_state(root).status == case


def test_the_earlier_handlers_are_back_when_the_hook_leaves_with_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """When binding fails (the fake Jobmon refuses to bind), the build fails with the bind error and SIGTERM's and SIGHUP's earlier handlers are in effect again."""
    calls: list[int] = []
    sentinel = _recording_handler(calls)
    sentinels = dict.fromkeys(_ENDING_SIGNALS, sentinel)
    jobmon = _RefusingBind()

    with _earlier_handlers(sentinels):
        capsys.readouterr()
        session = chain_build(tmp_path, jobmon)
        captured = capsys.readouterr()
        after = _handlers()
        for signum in _ENDING_SIGNALS:
            _send_signal(signum)

    output = captured.out + captured.err
    assert session.exit_code == ExitCode.FAILED
    assert squashed(_BIND_MESSAGE) in squashed(output), output
    [during] = jobmon.handlers
    for signum in _ENDING_SIGNALS:
        # Without a handler of the bridge's at bind, there would be nothing to restore.
        assert during[signum] is not sentinel, signum
    assert after == sentinels
    assert calls == [int(signum) for signum in _ENDING_SIGNALS]
