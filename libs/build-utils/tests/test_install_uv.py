"""Tests for the failure, recovery and concurrency paths of ``scripts/install_uv.sh``.

The script installs uv into a fixed directory once and reuses it on later builds.
Real Jenkins builds show the normal install and reuse, so these tests cover only what
a build cannot reproduce on demand: a failed download or install, a directory where
uv should be, and two installs at the same time. They run the script with a stub
``curl`` on ``PATH``, so nothing touches the network.
"""
import os
import shlex
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from vivarium.build_utils.resources import get_resources_path

SCRIPT = Path(get_resources_path()) / "scripts" / "install_uv.sh"

STUB_VERSION = "uv 9.9.9 (stub)"


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(0o755)


@dataclass
class FakeCurl:
    """A stub ``curl`` that prints a stub uv install script to stdout.

    ``mode`` selects the behavior: ``ok`` prints an install script that puts an
    executable ``uv`` and ``uvx`` in ``$UV_UNMANAGED_INSTALL``; ``curl-fail`` makes
    curl exit non-zero with no output; ``installer-fail`` prints an install script
    that exits non-zero without writing uv. ``delay`` makes curl sleep first.
    """

    bin_dir: Path
    state_dir: Path
    log: Path
    unmanaged_record: Path

    def set_mode(self, mode: str) -> None:
        assert mode in ("ok", "curl-fail", "installer-fail")
        (self.state_dir / "mode").write_text(mode)

    def set_delay(self, seconds: float) -> None:
        (self.state_dir / "delay").write_text(str(seconds))

    def calls(self) -> list[str]:
        """Return one line of space-joined arguments per curl invocation."""
        if not self.log.exists():
            return []
        return self.log.read_text().splitlines()

    def unmanaged_dirs(self) -> list[Path]:
        """Return the physical UV_UNMANAGED_INSTALL paths the install script saw."""
        if not self.unmanaged_record.exists():
            return []
        return [Path(line) for line in self.unmanaged_record.read_text().splitlines()]

    def env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.pop("UV_UNMANAGED_INSTALL", None)
        env["PATH"] = f"{self.bin_dir}{os.pathsep}{env.get('PATH', '')}"
        return env


@pytest.fixture
def fake_curl(tmp_path: Path) -> FakeCurl:
    bin_dir = tmp_path / "stub-bin"
    state_dir = tmp_path / "stub-state"
    bin_dir.mkdir()
    state_dir.mkdir()
    log = state_dir / "curl.log"
    record = state_dir / "unmanaged.log"

    fake_uv = state_dir / "fake-uv"
    _write_executable(
        fake_uv,
        "#!/bin/sh\n"
        f'if [ "$1" = "--version" ]; then echo {shlex.quote(STUB_VERSION)}; fi\n'
        "exit 0\n",
    )
    fake_uvx = state_dir / "fake-uvx"
    _write_executable(fake_uvx, "#!/bin/sh\nexit 0\n")

    ok_installer = state_dir / "installer-ok.sh"
    ok_installer.write_text(
        "#!/bin/sh\n"
        "set -e\n"
        'if [ -z "$UV_UNMANAGED_INSTALL" ]; then\n'
        '    echo "stub installer: UV_UNMANAGED_INSTALL is not set" >&2\n'
        "    exit 3\n"
        "fi\n"
        'mkdir -p "$UV_UNMANAGED_INSTALL"\n'
        f'(cd "$UV_UNMANAGED_INSTALL" && pwd -P) >> {shlex.quote(str(record))}\n'
        f'cp {shlex.quote(str(fake_uv))} "$UV_UNMANAGED_INSTALL/uv"\n'
        f'cp {shlex.quote(str(fake_uvx))} "$UV_UNMANAGED_INSTALL/uvx"\n'
        'chmod 755 "$UV_UNMANAGED_INSTALL/uv" "$UV_UNMANAGED_INSTALL/uvx"\n'
    )
    fail_installer = state_dir / "installer-fail.sh"
    fail_installer.write_text(
        "#!/bin/sh\n"
        'if [ -n "$UV_UNMANAGED_INSTALL" ]; then\n'
        f'    (cd "$UV_UNMANAGED_INSTALL" 2>/dev/null && pwd -P) >> {shlex.quote(str(record))}\n'
        "fi\n"
        'echo "stub installer: failing" >&2\n'
        "exit 1\n"
    )

    q = shlex.quote
    _write_executable(
        bin_dir / "curl",
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >> {q(str(log))}\n'
        f"delay=$(cat {q(str(state_dir / 'delay'))})\n"
        'if [ "$delay" != "0" ]; then sleep "$delay"; fi\n'
        f"case \"$(cat {q(str(state_dir / 'mode'))})\" in\n"
        "    curl-fail)\n"
        '        echo "curl: (22) stub download failure" >&2\n'
        "        exit 22\n"
        "        ;;\n"
        "    installer-fail)\n"
        f"        cat {q(str(fail_installer))}\n"
        "        ;;\n"
        "    *)\n"
        f"        cat {q(str(ok_installer))}\n"
        "        ;;\n"
        "esac\n",
    )

    fake = FakeCurl(bin_dir=bin_dir, state_dir=state_dir, log=log, unmanaged_record=record)
    fake.set_mode("ok")
    fake.set_delay(0)
    return fake


def _run(
    fake_curl: FakeCurl, *args: Path | str, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *map(str, args)],
        env=fake_curl.env(),
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def _uv_version(uv: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(uv), "--version"], capture_output=True, text=True)


def _write_broken_uv(directory: Path) -> Path:
    """Put an executable uv in ``directory`` whose ``--version`` exits non-zero."""
    directory.mkdir(parents=True, exist_ok=True)
    uv = directory / "uv"
    _write_executable(uv, "#!/bin/sh\necho 'broken uv' >&2\nexit 1\n")
    return uv


FAILURE_MODES = ["curl-fail", "installer-fail"]


class TestFailure:
    def test_download_failure_exits_nonzero_and_leaves_no_uv(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """A failed download exits non-zero, and the empty directory still has no uv."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()
        fake_curl.set_mode("curl-fail")

        result = _run(fake_curl, uv_dir)

        assert result.returncode != 0
        assert len(fake_curl.calls()) == 1
        assert not (uv_dir / "uv").exists()

    def test_installer_failure_exits_nonzero_and_leaves_no_uv(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """An install script that fails exits non-zero, and the directory still has no uv."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()
        fake_curl.set_mode("installer-fail")

        result = _run(fake_curl, uv_dir)

        assert result.returncode != 0
        assert len(fake_curl.calls()) == 1
        assert not (uv_dir / "uv").exists()

    @pytest.mark.parametrize("mode", FAILURE_MODES)
    def test_failure_keeps_existing_uv_unchanged(
        self, tmp_path: Path, fake_curl: FakeCurl, mode: str
    ) -> None:
        """A failed reinstall over a uv that does not run leaves that uv file unchanged."""
        uv_dir = tmp_path / "uv-bin"
        uv = _write_broken_uv(uv_dir)
        before_bytes = uv.read_bytes()
        before_mode = stat.S_IMODE(uv.stat().st_mode)
        fake_curl.set_mode(mode)

        result = _run(fake_curl, uv_dir)

        assert result.returncode != 0
        assert len(fake_curl.calls()) == 1
        assert uv.is_file()
        assert uv.read_bytes() == before_bytes
        assert stat.S_IMODE(uv.stat().st_mode) == before_mode

    @pytest.mark.parametrize("mode", FAILURE_MODES)
    def test_failure_leaves_no_temporary_directory(
        self, tmp_path: Path, fake_curl: FakeCurl, mode: str
    ) -> None:
        """After a failed install, the directory holds nothing the script created."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()
        fake_curl.set_mode(mode)

        result = _run(fake_curl, uv_dir)

        assert result.returncode != 0
        assert len(fake_curl.calls()) == 1
        assert sorted(p.name for p in uv_dir.iterdir()) == []


class TestRecovery:
    def test_install_replaces_directory_at_uv_path(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """A directory at <dir>/uv, as `pip install --target` leaves, is replaced by uv."""
        uv_dir = tmp_path / "uv-bin"
        stale = uv_dir / "uv"
        stale.mkdir(parents=True)
        (stale / "__init__.py").write_text("")
        fake_curl.set_mode("ok")

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0
        assert (uv_dir / "uv").is_file()
        assert result.stdout.strip() == STUB_VERSION


class TestConcurrency:
    def test_parallel_installs_into_empty_directory_both_succeed(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """Two runs started together on one empty directory both exit 0 and leave a working uv."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()
        # curl sleeps before printing the install script, so neither run has installed
        # uv yet when the other checks for it. Both pass the reuse check and download.
        fake_curl.set_delay(0.5)

        procs = [
            subprocess.Popen(
                ["bash", str(SCRIPT), str(uv_dir)],
                env=fake_curl.env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(2)
        ]
        outputs = [proc.communicate(timeout=60) for proc in procs]

        for proc, (stdout, stderr) in zip(procs, outputs):
            assert proc.returncode == 0, stderr
            assert stdout.strip() == STUB_VERSION
        # Two downloads show the runs overlapped. A second run that started after the
        # first finished would have reused uv and not downloaded.
        assert len(fake_curl.calls()) == 2
        version = _uv_version(uv_dir / "uv")
        assert version.returncode == 0
        assert version.stdout.strip() == STUB_VERSION
