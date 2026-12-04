"""Tests for ``resources/scripts/install_uv.sh`` and the Jenkins steps that use it.

The script installs uv into a fixed directory once and reuses it on later builds.
These tests run it with a stub ``curl`` on ``PATH``, so nothing touches the network.
"""
import os
import re
import shlex
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from vivarium.build_utils.resources import get_resources_path

ROOT = Path(__file__).parents[1]
SCRIPT = Path(get_resources_path()) / "scripts" / "install_uv.sh"
VARS = ROOT / "vars"
JENKINSFILE_CLEANUP = ROOT / "Jenkinsfile.cleanup"

INSTALL_URL = "https://astral.sh/uv/install.sh"
STUB_VERSION = "uv 9.9.9 (stub)"
VERSIONED_URL = re.compile(r"astral\.sh/uv/\d")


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


def _is_executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _write_broken_uv(directory: Path) -> Path:
    """Put an executable uv in ``directory`` whose ``--version`` exits non-zero."""
    directory.mkdir(parents=True, exist_ok=True)
    uv = directory / "uv"
    _write_executable(uv, "#!/bin/sh\necho 'broken uv' >&2\nexit 1\n")
    return uv


class TestInstall:
    def test_installs_into_empty_directory(self, tmp_path: Path, fake_curl: FakeCurl) -> None:
        """An empty directory gets one download, and then has executable uv and uvx."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0, result.stderr
        assert len(fake_curl.calls()) == 1
        assert _is_executable_file(uv_dir / "uv")
        assert _is_executable_file(uv_dir / "uvx")
        assert _uv_version(uv_dir / "uv").stdout.strip() == STUB_VERSION

    def test_creates_missing_directory(self, tmp_path: Path, fake_curl: FakeCurl) -> None:
        """A directory that does not exist yet is created, and uv is installed in it."""
        uv_dir = tmp_path / "does" / "not" / "exist"
        assert not uv_dir.exists()

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0, result.stderr
        assert uv_dir.is_dir()
        assert _is_executable_file(uv_dir / "uv")
        assert _uv_version(uv_dir / "uv").returncode == 0

    def test_prints_uv_version_on_stdout(self, tmp_path: Path, fake_curl: FakeCurl) -> None:
        """Stdout is the output of ``<dir>/uv --version`` after an install."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0, result.stderr
        version = _uv_version(uv_dir / "uv")
        assert version.returncode == 0
        assert result.stdout == version.stdout
        assert result.stdout.strip() == STUB_VERSION

    def test_downloads_from_unversioned_url(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """The download uses https://astral.sh/uv/install.sh, with no version in the URL."""
        uv_dir = tmp_path / "uv-bin"

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0, result.stderr
        calls = fake_curl.calls()
        assert len(calls) == 1
        assert INSTALL_URL in calls[0].split()
        assert not VERSIONED_URL.search(calls[0])

    def test_installer_gets_unmanaged_install_directory(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """The install script runs with UV_UNMANAGED_INSTALL set, and not to <dir> itself."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0, result.stderr
        seen = fake_curl.unmanaged_dirs()
        assert len(seen) == 1, "the install script did not see UV_UNMANAGED_INSTALL"
        resolved_dir = uv_dir.resolve()
        assert seen[0] != resolved_dir
        # The contract puts the temporary directory inside <dir>, so the rename is atomic.
        assert resolved_dir in seen[0].parents


class TestReuse:
    def test_reuses_working_uv_without_download(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """A directory with a working uv is reused: no download, exit 0, version on stdout."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()
        preinstalled = "uv 1.2.3 (preinstalled)"
        _write_executable(
            uv_dir / "uv",
            f'#!/bin/sh\nif [ "$1" = "--version" ]; then echo {shlex.quote(preinstalled)}; fi\n',
        )

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0, result.stderr
        assert fake_curl.calls() == []
        assert result.stdout.strip() == preinstalled

    def test_second_run_after_install_does_not_download(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """Two runs in a row on one directory download uv once, as two builds on one node do."""
        uv_dir = tmp_path / "uv-bin"

        first = _run(fake_curl, uv_dir)
        second = _run(fake_curl, uv_dir)

        assert first.returncode == 0, first.stderr
        assert second.returncode == 0, second.stderr
        assert len(fake_curl.calls()) == 1
        assert second.stdout.strip() == STUB_VERSION

    def test_replaces_uv_that_does_not_run(self, tmp_path: Path, fake_curl: FakeCurl) -> None:
        """A uv whose ``--version`` fails is replaced by a fresh install."""
        uv_dir = tmp_path / "uv-bin"
        uv = _write_broken_uv(uv_dir)
        assert _uv_version(uv).returncode != 0

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0, result.stderr
        assert len(fake_curl.calls()) == 1
        version = _uv_version(uv_dir / "uv")
        assert version.returncode == 0
        assert version.stdout.strip() == STUB_VERSION
        assert result.stdout.strip() == STUB_VERSION


FAILURE_MODES = ["curl-fail", "installer-fail"]


class TestFailure:
    def test_missing_directory_argument_exits_1(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """Running the script with no directory exits 1 and downloads nothing."""
        result = _run(fake_curl, cwd=tmp_path)

        assert result.returncode == 1
        assert fake_curl.calls() == []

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

    def test_success_leaves_no_temporary_directory(
        self, tmp_path: Path, fake_curl: FakeCurl
    ) -> None:
        """After an install, the directory holds uv and uvx and nothing else."""
        uv_dir = tmp_path / "uv-bin"
        uv_dir.mkdir()

        result = _run(fake_curl, uv_dir)

        assert result.returncode == 0, result.stderr
        assert sorted(p.name for p in uv_dir.iterdir()) == ["uv", "uvx"]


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


def _groovy_function_body(source: str, name: str) -> str:
    """Return the body of top-level ``def <name>(...)`` in groovy ``source``."""
    pattern = rf"^def {re.escape(name)}\([^)]*\)\s*\{{(.*?)^\}}"
    match = re.search(pattern, source, re.MULTILINE | re.DOTALL)
    assert match, f"{name}() not found"
    return match.group(1)


def _if_condition(text: str) -> str:
    """Return the parenthesized condition of the first ``if (...)`` in ``text``."""
    match = re.search(r"\bif\s*\(", text)
    assert match, f"no if condition in: {text}"
    depth = 1
    for i in range(match.end(), len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[match.end() : i]
    raise AssertionError(f"unbalanced if condition in: {text}")


_INSTALL_INTO_UV_BIN_DIR = re.compile(r"\binstall_uv\(\s*env\.UV_BIN_DIR\s*\)")


def _uv_bin_dir_names(body: str) -> list[str]:
    """Return ``UV_BIN_DIR`` and any local variable assigned from ``env.UV_BIN_DIR``."""
    aliases = re.findall(r"\b(\w+)\s*=\s*env\.UV_BIN_DIR\b", body)
    return ["UV_BIN_DIR", *aliases]


def _assert_does_not_delete_uv_bin_dir(body: str) -> None:
    names = _uv_bin_dir_names(body)
    for line in body.splitlines():
        if not re.search(r"\brm\s+-", line):
            continue
        for name in names:
            mentions = name == "UV_BIN_DIR" and "UV_BIN_DIR" in line
            mentions = mentions or bool(re.search(rf"\$\{{?{re.escape(name)}\b", line))
            assert not mentions, f"deletes the uv directory: {line.strip()}"


class TestJenkinsWiring:
    def test_install_uv_step_runs_the_script(self) -> None:
        """``install_uv.groovy`` runs ``libraryResource('scripts/install_uv.sh')`` and returns ``<dir>/uv``."""
        source = (VARS / "install_uv.groovy").read_text()
        body = _groovy_function_body(source, "call")
        assert re.search(
            r"""libraryResource\(\s*(['"])scripts/install_uv\.sh\1\s*\)""", body
        ), "install_uv does not load scripts/install_uv.sh"
        assert re.search(r"\bsh\b", body), "install_uv does not run a sh step"
        assert re.search(
            r'"\$\{dir\}/uv"|"\$dir/uv"', body
        ), "install_uv does not return <dir>/uv"

    def test_no_uv_version_pin_in_build_utils(self) -> None:
        """No file under vars/, resources/ or the Jenkinsfiles pins a uv version or a versioned install URL."""
        files = [
            *sorted(VARS.glob("*.groovy")),
            *sorted(p for p in (ROOT / "resources").rglob("*") if p.is_file()),
            *sorted(p for p in ROOT.glob("Jenkinsfile*") if p.is_file()),
        ]
        assert files
        assignment = re.compile(r"\bUV_VERSION\b\s*=(?!=)")
        offenders = []
        for path in files:
            for lineno, line in enumerate(path.read_text().splitlines(), start=1):
                if assignment.search(line) or VERSIONED_URL.search(line):
                    offenders.append(f"{path.relative_to(ROOT)}:{lineno}: {line.strip()}")
        assert not offenders, "uv version pins found:\n" + "\n".join(offenders)

    def test_pipeline_sets_uv_bin_dir_for_both_build_kinds(self) -> None:
        """``reusable_pipeline`` sets UV_BIN_DIR to a /svc-simsci path, and to a /mnt/team path for Slurm builds."""
        source = (VARS / "reusable_pipeline.groovy").read_text()
        assert re.search(
            r"""\buv_bin_dir\s*=\s*use_slurm\s*\?\s*(['"])/mnt/team/[^'"]+\1\s*:\s*(['"])/svc-simsci/[^'"]+\2""",
            source,
        ), "uv_bin_dir is not /mnt/team/... for Slurm and /svc-simsci/... otherwise"
        assert re.search(r"\bUV_BIN_DIR\s*:\s*uv_bin_dir\b", source)

    def test_sync_environment_installs_into_uv_bin_dir(self) -> None:
        """``syncEnvironment`` calls ``install_uv`` with UV_BIN_DIR and does not delete that directory."""
        source = (VARS / "build_stages.groovy").read_text()
        body = _groovy_function_body(source, "syncEnvironment")
        assert _INSTALL_INTO_UV_BIN_DIR.search(
            body
        ), "syncEnvironment does not call install_uv(env.UV_BIN_DIR)"
        calls = re.findall(r"\binstall_uv\(([^)]*)\)", body)
        assert all(re.fullmatch(r"\s*env\.UV_BIN_DIR\s*", arg) for arg in calls), calls
        _assert_does_not_delete_uv_bin_dir(body)

    def test_conda_path_links_shared_uv_into_env(self) -> None:
        """``buildEnvironment`` installs into UV_BIN_DIR and links uv into the env's bin, so ACTIVATE finds it."""
        source = (VARS / "build_stages.groovy").read_text()
        body = _groovy_function_body(source, "buildEnvironment")
        assert _INSTALL_INTO_UV_BIN_DIR.search(
            body
        ), "buildEnvironment does not call install_uv(env.UV_BIN_DIR)"
        calls = re.findall(r"\binstall_uv\(([^)]*)\)", body)
        assert all(re.fullmatch(r"\s*env\.UV_BIN_DIR\s*", arg) for arg in calls), calls
        _assert_does_not_delete_uv_bin_dir(body)

        # The link source is the shared uv: UV_BIN_DIR (or an alias of it), or the
        # path that install_uv(env.UV_BIN_DIR) returned.
        sources = _uv_bin_dir_names(body) + re.findall(
            r"\b(\w+)\s*=\s*install_uv\(\s*env\.UV_BIN_DIR\s*\)", body
        )
        lines = body.splitlines()
        link_lines = [
            i
            for i, line in enumerate(lines)
            if re.search(r"\bln\b(\s+-[A-Za-z]+)*\s+-[A-Za-z]*s", line)
            and re.search(r"CONDA_ENV_PATH\}?/bin", line)
            and any(
                (name == "UV_BIN_DIR" and "UV_BIN_DIR" in line)
                or re.search(rf"\$\{{?{re.escape(name)}\b", line)
                for name in sources
            )
        ]
        assert (
            link_lines
        ), "buildEnvironment does not ln -s the shared uv into ${CONDA_ENV_PATH}/bin"
        # Removing the env after linking would remove the link too.
        env_removals = [
            i
            for i, line in enumerate(lines)
            if re.search(r"\brm\s+-", line) and "CONDA_ENV_PATH" in line
        ]
        assert all(i < min(link_lines) for i in env_removals)

    def test_cleanup_uses_fixed_uv_directory(self) -> None:
        """``Jenkinsfile.cleanup`` calls ``install_uv`` with /svc-simsci/uv-bin, not a workspace directory."""
        source = JENKINSFILE_CLEANUP.read_text()
        body = _groovy_function_body(source, "manageUvCache")
        assert re.search(
            r"""\binstall_uv\(\s*(['"])/svc-simsci/uv-bin\1\s*\)""", body
        ), "manageUvCache does not call install_uv('/svc-simsci/uv-bin')"
        assert not re.search(r"\binstall_uv\([^)]*WORKSPACE", source)

    def test_cleanup_installs_uv_only_after_cache_and_day_check(self) -> None:
        """``manageUvCache`` returns before ``install_uv`` when there is no cache or it is not the cleaning day, and its cache-check log lines go to stderr.

        The return comes before the first ``install_uv`` call, inside an ``if`` whose
        condition names both ``cacheDir`` and ``cleanToday``.
        """
        source = JENKINSFILE_CLEANUP.read_text()
        lines = _groovy_function_body(source, "manageUvCache").splitlines()

        install_lines = [i for i, line in enumerate(lines) if "install_uv(" in line]
        assert install_lines, "manageUvCache does not call install_uv"
        return_lines = [i for i, line in enumerate(lines) if re.search(r"\breturn\b", line)]
        assert (
            return_lines and return_lines[0] < install_lines[0]
        ), "manageUvCache does not return before install_uv"

        # That return sits in an if whose condition checks both the cache directory and
        # the cleaning day. The if opens on the nearest line at or above the return.
        if_lines = [
            i
            for i in range(return_lines[0], -1, -1)
            if re.match(r"(\}\s*else\s+)?if\b", lines[i].strip())
        ]
        assert if_lines, "the return before install_uv is not inside an if"
        condition = _if_condition("\n".join(lines[if_lines[0] : return_lines[0] + 1]))
        assert re.search(r"\bcacheDir\b", condition) and re.search(
            r"\bcleanToday\b", condition
        ), "manageUvCache does not check both the cache and the cleaning day before install_uv"

        # The cache-check shell step comes before the first return. Its stdout must
        # hold only the cache directory, so every other echo writes to stderr.
        cache_dir_echo = re.compile(r"""echo\s+(["']?)\\?\$\{?cache_dir\}?\1""")
        stdout_echoes = []
        for line in lines[: return_lines[0]]:
            stripped = line.strip()
            if not re.match(r"echo\b", stripped):
                continue
            if stripped.endswith(">&2"):
                continue
            assert cache_dir_echo.fullmatch(
                stripped
            ), f"cache-check echo writes to stdout: {stripped}"
            stdout_echoes.append(stripped)
        assert (
            len(stdout_echoes) == 1
        ), f"expected one echo of the cache directory on stdout, got {stdout_echoes}"
