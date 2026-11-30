"""Change a file with its size and modification time kept, count the bytes read from it,
and run a script in a child process.

A child process and the tests of the backend and of the frontend all use this module.
"""

import builtins
import io
import json
import os
import stat
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

CHILD_TIMEOUT = 300
"""The most seconds that :func:`run_child` waits for a child process."""

_RESULT = "RESULT "
"""The prefix of the line on which a child of :func:`run_child` prints its result as JSON."""

NOT_ROOT = pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
"""The mark of a test that removes a file's read permission."""

_TICK_SECONDS = 0.05
"""Longer than the kernel's clock tick. On some file systems a change time has the
resolution of that tick, so two changes to one inode within a tick give one change time."""


def run_child(
    script: str, *arguments: str, cwd: Path | None = None, timeout: float = CHILD_TIMEOUT
) -> Any:
    """Run ``script`` with ``python -c`` in a new process and return its ``result``.

    The script assigns ``result``, a value that JSON can hold, at its top level. A line
    that prints it is added to the script; pytask's own output on other lines is ignored.
    AssertionError, with the child's output, is raised if the child fails or prints no
    result, and ``subprocess.TimeoutExpired`` if it takes longer than ``timeout`` seconds.
    """
    printed = f"{script}\nimport json\nprint({_RESULT!r} + json.dumps(result))\n"
    child = subprocess.run(
        [sys.executable, "-c", printed, *arguments],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        cwd=cwd,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    lines = [line for line in child.stdout.splitlines() if line.startswith(_RESULT)]
    assert child.returncode == 0 and len(lines) == 1, f"{child.stdout}\n{child.stderr}"
    return json.loads(lines[0].removeprefix(_RESULT))


def touch(path: Path) -> None:
    """Change the modification time and the mode of the file at ``path``, not its bytes."""
    status = path.stat()
    os.utime(path, ns=(status.st_atime_ns, status.st_mtime_ns + 1_000_000_000))
    path.chmod(stat.S_IMODE(status.st_mode) ^ stat.S_IWGRP)


def replace_keeping_size_and_time(path: Path, content: bytes) -> None:
    """Put a new file of ``content`` at ``path`` with ``os.replace``, with the old file's times.

    ``content`` must have the size of the file at ``path``.
    """
    before = path.stat()
    new = path.with_name(f"{path.name}.new")
    new.write_bytes(content)
    os.utime(new, ns=(before.st_atime_ns, before.st_mtime_ns))
    os.replace(new, path)
    assert path.stat().st_ino != before.st_ino
    _check_kept(path, before)


def rewrite_keeping_time(path: Path, content: bytes) -> None:
    """Write ``content`` to the file at ``path`` in place, then restore its times.

    ``content`` must have the size of the file at ``path``.
    """
    before = path.stat()
    time.sleep(_TICK_SECONDS)
    with path.open("r+b") as file:
        file.write(content)
        file.truncate()
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_ino == before.st_ino
    _check_kept(path, before)


def copy_over_keeping_time(path: Path, content: bytes) -> None:
    """Copy a file of ``content`` over ``path`` with ``cp -p``, after giving it ``path``'s times.

    ``content`` must have the size of the file at ``path``.
    """
    before = path.stat()
    source = path.with_name(f"{path.name}.source")
    source.write_bytes(content)
    os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
    time.sleep(_TICK_SECONDS)
    subprocess.run(["cp", "-p", str(source), str(path)], check=True)
    source.unlink()
    _check_kept(path, before)


def _check_kept(path: Path, before: os.stat_result) -> None:
    """Assert that the file at ``path`` has the size and modification time of ``before``."""
    after = path.stat()
    assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)


@dataclass
class ReadCount:
    """How many bytes a process read from one file."""

    bytes_read: int = 0
    """The bytes read so far."""


class _CountedFile:
    """A binary file that adds the bytes read through it to a count."""

    def __init__(self, file: Any, count: ReadCount) -> None:
        self._file = file
        self._count = count

    def _counted(self, data: Any) -> Any:
        """Add the length of ``data`` to the count; return ``data``."""
        self._count.bytes_read += len(data or b"")
        return data

    def read(self, *args: Any) -> Any:
        """Read as the file does."""
        return self._counted(self._file.read(*args))

    def read1(self, *args: Any) -> Any:
        """Read as the file does."""
        return self._counted(self._file.read1(*args))

    def readall(self) -> Any:
        """Read as the file does."""
        return self._counted(self._file.readall())

    def readline(self, *args: Any) -> Any:
        """Read as the file does."""
        return self._counted(self._file.readline(*args))

    def readlines(self, *args: Any) -> Any:
        """Read as the file does."""
        lines = self._file.readlines(*args)
        self._count.bytes_read += sum(len(line) for line in lines)
        return lines

    def readinto(self, buffer: Any) -> Any:
        """Read as the file does."""
        size = self._file.readinto(buffer)
        self._count.bytes_read += size or 0
        return size

    def readinto1(self, buffer: Any) -> Any:
        """Read as the file does."""
        size = self._file.readinto1(buffer)
        self._count.bytes_read += size or 0
        return size

    def __iter__(self) -> Iterator[Any]:
        for line in self._file:
            yield self._counted(line)

    def __enter__(self) -> "_CountedFile":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._file.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._file, name)


@contextmanager
def counted_reads(path: Path) -> Iterator[ReadCount]:
    """Count the bytes that this process reads from the file at ``path`` inside the block.

    The count covers a file opened in binary mode with ``open``, ``io.open``,
    ``Path.open`` or ``os.fdopen``, whichever path or descriptor it was opened by, and
    ``os.read`` on a descriptor of the file. It does not cover ``io.FileIO`` called
    directly, ``os.pread``, ``mmap`` or a read in another process. Opening the file, or
    reading its attributes, adds nothing.
    """
    count = ReadCount()
    real_io_open, real_builtin_open, real_read = io.open, builtins.open, os.read

    def is_the_file(descriptor: int) -> bool:
        """Return whether ``descriptor`` is open on the file that is now at ``path``."""
        try:
            return os.path.samestat(os.fstat(descriptor), os.stat(path))
        except OSError:
            return False

    def counting_open(*args: Any, **kwargs: Any) -> Any:
        """Open as ``io.open`` does; wrap a binary file that is the counted file."""
        file = real_io_open(*args, **kwargs)
        binary = isinstance(file, (io.BufferedReader, io.BufferedRandom, io.FileIO))
        if binary and is_the_file(file.fileno()):
            return _CountedFile(file, count)
        return file

    def counting_read(descriptor: int, length: int, /) -> bytes:
        """Read as ``os.read`` does; count the bytes if the descriptor is the counted file."""
        data = real_read(descriptor, length)
        if is_the_file(descriptor):
            count.bytes_read += len(data)
        return data

    setattr(io, "open", counting_open)
    setattr(builtins, "open", counting_open)
    setattr(os, "read", counting_read)
    try:
        yield count
    finally:
        setattr(io, "open", real_io_open)
        setattr(builtins, "open", real_builtin_open)
        setattr(os, "read", real_read)
