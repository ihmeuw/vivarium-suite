"""Ask for human approval before Claude merges a PR into main or pushes to main."""

from __future__ import annotations

import json
import re
import subprocess
import sys

MAIN_BRANCHES = {"main", "master"}
MERGE = re.compile(r"\bgh\s+pr\s+merge\b([^;&|\n]*)")
PUSH = re.compile(r"\bgit(?:\s+-[Cc]\s+\S+|\s+-\S+)*\s+push\b([^;&|\n]*)")
SWITCH = re.compile(r"\bgit\s+(?:checkout|switch)\s+(?:-\w+\s+)?([\w./][\w./-]*)")


def run(*args: str, cwd: str) -> str | None:
    """Return a command's output, or None if it fails."""
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def check_merge(pr: str | None, repo: str | None, cwd: str) -> str | None:
    """Return a reason to ask if a PR targets main or its target cannot be read."""
    args = [pr] if pr else []
    args += ["--repo", repo] if repo else []
    base = run(
        "gh", "pr", "view", *args, "--json", "baseRefName", "-q", ".baseRefName", cwd=cwd
    )
    if base is not None and base not in MAIN_BRANCHES:
        return None
    name = f"PR {pr or 'of the current branch'}" + (f" in {repo}" if repo else "")
    return f"Merge {name} into {base or 'a branch that could not be read'}."


def check_push(words: list[str], switched_to: str | None, cwd: str) -> str | None:
    """Return a reason to ask if a push targets main."""
    current = switched_to or run("git", "branch", "--show-current", cwd=cwd) or ""
    # The first word is the remote. A push that names no branch pushes the current one.
    for ref in words[1:] or ["HEAD"]:
        target = re.sub(r"^\+?(refs/heads/)?", "", ref.split(":")[-1])
        if target in {"HEAD", "@"} or "$" in target:
            target = current
        if target in MAIN_BRANCHES:
            return f"Push directly to {target}, without a PR."
    return None


def check_command(command: str, cwd: str) -> str | None:
    """Return a reason to ask if a shell command merges or pushes to main."""
    command = command.replace("\\\n", " ")
    for merge in MERGE.finditer(command):
        words = [word.strip("'\"()") for word in merge[1].split()]
        numbers = [word for word in words if word.isdigit() or word.startswith("https://")]
        names = [word for word in words[:1] if not word.startswith("-")]
        repo = re.search(r"(?:-R|--repo)[\s=]*(\S+)", merge[1])
        reason = check_merge(next(iter(numbers + names), None), repo and repo[1], cwd)
        if reason:
            return reason
    for push in PUSH.finditer(command):
        words = [word.strip("'\"()") for word in push[1].split()]
        words = [word for word in words if word and word[0] != "-" and ">" not in word]
        switches = SWITCH.findall(command[: push.start()])
        reason = check_push(words, switches[-1] if switches else None, cwd)
        if reason:
            return reason
    return None


def main() -> None:
    """Read a tool call from stdin and print an ``ask`` decision if it changes main."""
    event = json.load(sys.stdin)
    args, cwd = event["tool_input"], event["cwd"]
    if event["tool_name"].startswith("mcp__"):
        reason = check_merge(str(args["pullNumber"]), f"{args['owner']}/{args['repo']}", cwd)
    else:
        reason = check_command(args["command"], cwd)
    if reason:
        output = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }
        print(json.dumps({"hookSpecificOutput": output}))


if __name__ == "__main__":
    main()
