"""Unit tests for the merge guard hook. ``gh`` and ``git`` are replaced by a fake ``run``.

Run from this directory with:
    uv run --with pytest pytest test_merge_guard.py
"""

from __future__ import annotations

import io
import json
from typing import Any

import merge_guard
import pytest

PR_BASES = {"7": "main", "8": "epic/thing", "https://github.com/ihmeuw/repo/pull/7": "main"}


def get_decision(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool_input: dict[str, Any],
    branch: str = "feature",
    tool_name: str = "Bash",
) -> str | None:
    """Run the hook on a tool call and return its reason to ask, if any."""

    def fake_run(*args: str, cwd: str) -> str | None:
        return branch if args[0] == "git" else PR_BASES.get(args[3])

    event = {"tool_name": tool_name, "tool_input": tool_input, "cwd": "."}
    monkeypatch.setattr(merge_guard, "run", fake_run)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(event)))
    merge_guard.main()
    output = capsys.readouterr().out
    if not output:
        return None
    decision = json.loads(output)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "ask"
    return str(decision["permissionDecisionReason"])


@pytest.mark.parametrize(
    "command, branch, asks",
    [
        ("gh pr merge 7 --squash", "feature", True),
        ("git fetch && gh pr merge --squash 7", "feature", True),
        ("gh pr merge https://github.com/ihmeuw/repo/pull/7", "feature", True),
        ("gh pr merge 8", "main", False),
        ("gh pr merge $unreadable", "feature", True),
        ("gh pr view 7", "feature", False),
        ("git push origin main", "feature", True),
        ("git push origin feature:main 2>&1 | tail", "feature", True),
        ("git push origin +HEAD:refs/heads/main", "feature", True),
        ("git push", "main", True),
        ("git push -u origin HEAD", "main", True),
        ('git push origin "$(git branch --show-current)"', "main", True),
        ("git checkout main && git merge feature && git push", "feature", True),
        ("git push", "feature", False),
        ("git push -u origin feature 2>&1", "main", False),
        ("git push origin main:feature", "feature", False),
        ("git push origin fix-main-page", "feature", False),
        ("git commit -m 'Fix main page' && git push origin feature", "feature", False),
        ("git switch -c feature && git push -u origin HEAD", "main", False),
        ("git pull origin main", "main", False),
        ("git stash push", "main", False),
    ],
)
def test_command(
    command: str,
    branch: str,
    asks: bool,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reason = get_decision(monkeypatch, capsys, {"command": command}, branch)
    assert (reason is not None) == asks


@pytest.mark.parametrize("number, asks", [(7, True), (8, False)])
def test_mcp_merge(
    number: int,
    asks: bool,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tool_input = {"owner": "ihmeuw", "repo": "repo", "pullNumber": number}
    tool_name = "mcp__plugin_github_github__merge_pull_request"
    reason = get_decision(monkeypatch, capsys, tool_input, tool_name=tool_name)
    assert reason == ("Merge PR 7 in ihmeuw/repo into main." if asks else None)
