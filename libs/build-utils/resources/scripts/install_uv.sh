#!/bin/bash
# Install uv into a directory once, and reuse it on later calls.
#
# Jenkins keeps uv in a fixed directory (UV_BIN_DIR in reusable_pipeline) and installs
# it once per directory: one per build node under /svc-simsci, and one shared directory
# for Slurm builds. A build downloads uv only when that directory has no working uv.
# Jenkins never updates uv after the first install. To get a newer uv, delete the
# directory, and the next build installs the latest release.
#
# Usage:
#   install_uv.sh <dir>
#
# If <dir>/uv exists and `<dir>/uv --version` succeeds, the script reuses it and
# downloads nothing. Otherwise it creates <dir> if needed, downloads Astral's install
# script with `curl`, which writes it to stdout, from the unversioned URL
# https://astral.sh/uv/install.sh (the latest uv release). It runs that script with
# `sh`, with UV_UNMANAGED_INSTALL set to a new temporary directory inside <dir>.
# UV_UNMANAGED_INSTALL makes the install script put uv and uvx in that directory
# only: it writes no install receipt and does not change PATH. The script then moves
# uv and uvx into <dir> with a rename, which is atomic, and removes the temporary
# directory. Before the rename, it removes a <dir>/uv or <dir>/uvx that is not a
# regular file, such as the package directory that `pip install --target` leaves.
#
# The rename lets several builds call the script on one directory at the same time.
# Each build sees either no uv or a complete one, never a partly written file.
#
# Output:
#   stdout  The output of `<dir>/uv --version`.
#   stderr  One line that says whether uv was reused or installed.
#
# Returns:
#   0 if <dir>/uv runs when the script ends
#   1 if <dir> is not given
#   non-zero if the download or the install fails. <dir>/uv is then unchanged, and no
#   temporary directory is left in <dir>.

set -euo pipefail

if [ -z "${1:-}" ]; then
    echo "Usage: install_uv.sh <dir>" >&2
    exit 1
fi
dir="$1"

# Reuse a uv that already runs.
if [ -x "$dir/uv" ] && version="$("$dir/uv" --version 2>/dev/null)"; then
    echo "$version"
    echo "Reused uv at $dir/uv" >&2
    exit 0
fi

mkdir -p "$dir"
tmp="$(mktemp -d "$dir/.install-uv.XXXXXX")"
# Remove the temporary directory on success and on failure.
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM

curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$tmp" sh -s -- --quiet

if [ ! -f "$tmp/uv" ]; then
    echo "The uv install script did not create $tmp/uv" >&2
    exit 1
fi

# A uv or uvx path that is not a regular file, such as the package directory that
# `pip install --target` leaves, would make `mv` move the new file into it instead of
# replacing it. Remove that path, so the rename below puts the new file in its place.
for name in uv uvx; do
    if [ -e "$dir/$name" ] && [ ! -f "$dir/$name" ]; then
        rm -rf "${dir:?}/$name"
    fi
done

# Move uvx first, so a build that finds the new uv also finds uvx.
if [ -f "$tmp/uvx" ]; then
    mv -f "$tmp/uvx" "$dir/uvx"
fi
mv -f "$tmp/uv" "$dir/uv"

"$dir/uv" --version
echo "Installed uv at $dir/uv" >&2
