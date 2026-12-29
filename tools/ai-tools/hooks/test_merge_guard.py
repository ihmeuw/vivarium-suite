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

URL = "https://github.com/ihmeuw/repo/pull/7"
PR = {
    "baseRefName": "main",
    "headRefName": "someone/mic-1234/thing",
    "body": "",
    "url": URL,
}
PRS = {
    "7": PR,
    URL: PR,
    "8": {**PR, "baseRefName": "epic/thing"},
    "9": {**PR, "headRefName": "thing", "body": "*JIRA issue*: browse/MIC-5678"},
    "10": {**PR, "headRefName": "thing"},
}


def get_decision(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool_input: dict[str, Any],
    branch: str = "feature",
    tool_name: str = "Bash",
) -> str | None:
    """Run the hook on a tool call and return its reason to ask, if any."""

    def fake_run(*args: str, cwd: str) -> str | None:
        if args[0] == "git":
            return branch
        return json.dumps(PRS[args[3]]) if args[3] in PRS else None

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
        ("gh api -X PUT repos/ihmeuw/repo/pulls/7/merge", "feature", True),
        ("gh api --method PUT '/repos/{owner}/{repo}/pulls/7/merge'", "feature", True),
        ("gh api -X PUT repos/ihmeuw/repo/pulls/$unreadable/merge", "feature", True),
        ("gh api -X PUT repos/ihmeuw/repo/pulls/8/merge", "feature", False),
        ("gh api repos/ihmeuw/repo/pulls/7/comments -f body='merge it'", "feature", False),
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
    assert (reason is not None) == asks


@pytest.mark.parametrize(
    "number, branch, ticket",
    [
        ("7", "someone/mic-1234/thing", "https://jira.ihme.washington.edu/browse/MIC-1234"),
        ("9", "thing", "https://jira.ihme.washington.edu/browse/MIC-5678"),
        ("10", "thing", "not found"),
    ],
)
def test_merge_prompt(
    number: str,
    branch: str,
    ticket: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reason = get_decision(monkeypatch, capsys, {"command": f"gh pr merge {number}"})
    assert reason == (
        f'Do you want to merge "{branch}" into main?\n'
        f"PR: {URL}\n"
        f"Jira ticket: {ticket}"
    )
