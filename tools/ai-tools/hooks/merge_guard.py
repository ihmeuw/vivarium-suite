"""Ask for human approval before Claude merges a PR into main or pushes to main."""

from __future__ import annotations

import json
import re
import subprocess
import sys

MAIN_BRANCH = "main"
JIRA_URL = "https://jira.ihme.washington.edu/browse/"
MERGE = re.compile(r"\bgh\s+pr\s+merge\b([^;&|\n]*)")
API_MERGE = re.compile(
    r"\bgh\s+api\b[^;&|\n]*\brepos/([^/\s]+/[^/\s]+)/pulls/([^/\s]+)/merge\b"
)
PUSH = re.compile(r"\bgit(?:\s+-[Cc]\s+\S+|\s+-\S+)*\s+push\b([^;&|\n]*)")
SWITCH = re.compile(r"\bgit\s+(?:checkout|switch)\s+(?:-\w+\s+)?([\w./][\w./-]*)")
TICKET = re.compile(r"\bMIC-\d+", re.IGNORECASE)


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
    fields = "baseRefName,headRefName,body,url"
    output = run("gh", "pr", "view", *args, "--json", fields, cwd=cwd)
    if output is None:
        name = f"PR {pr or 'of the current branch'}" + (f" in {repo}" if repo else "")
        return f"Do you want to merge {name}? Its target branch could not be read."
    details = json.loads(output)
    if details["baseRefName"] != MAIN_BRANCH:
        return None
    ticket = TICKET.search(f"{details['headRefName']} {details['body']}")
    return (
        f'Do you want to merge "{details["headRefName"]}" into {MAIN_BRANCH}?\n'
        f"PR: {details['url']}\n"
        f"Jira ticket: {JIRA_URL + ticket[0].upper() if ticket else 'not found'}"
    )


def check_push(words: list[str], switched_to: str | None, cwd: str) -> str | None:
    """Return a reason to ask if a push targets main."""
    current = switched_to or run("git", "branch", "--show-current", cwd=cwd) or ""
    # The first word is the remote. A push that names no branch pushes the current one.
    for ref in words[1:] or ["HEAD"]:
        target = re.sub(r"^\+?(refs/heads/)?", "", ref.split(":")[-1])
        if target in {"HEAD", "@"} or "$" in target:
            target = current
        if target == MAIN_BRANCH:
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
    for repo_name, number in API_MERGE.findall(command):
        # gh fills in "{owner}/{repo}" from the current directory.
        reason = check_merge(number, None if "{" in repo_name else repo_name, cwd)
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
