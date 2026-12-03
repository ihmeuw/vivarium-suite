"""Create uv.lock in the generated project.

Cookiecutter runs this hook in the new project's directory after it renders the
files. The project builds its environment with `uv sync --locked`, which needs a
committed uv.lock, and the lock depends on the versions available when the project
is created, so the template cannot ship one.

If uv is missing or locking fails (for example off the IHME network, where the
artifactory-only packages cannot be resolved), print what to run later instead of
failing: the project files are already written by then.
"""

import shutil
import subprocess
import sys

LATER = "Then run 'make lock-versions' in the new project and commit uv.lock."

if shutil.which("uv") is None:
    sys.stderr.write(
        "WARNING: uv is not on PATH, so uv.lock was not created. Install uv with\n"
        "  curl -LsSf https://astral.sh/uv/0.13.6/install.sh | sh\n"
        f"{LATER}\n"
    )
    sys.exit(0)

result = subprocess.run(["uv", "lock"])
if result.returncode != 0:
    sys.stderr.write(
        "WARNING: 'uv lock' failed, so uv.lock was not created. Check that you are on\n"
        f"the IHME network. {LATER}\n"
    )
