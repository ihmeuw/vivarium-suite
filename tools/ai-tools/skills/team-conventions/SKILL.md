---
name: team-conventions
description: SimSci Engineering team conventions for everyday git/Jira/PR mechanics — branch naming from a MIC ticket, interacting with Jira, opening a PR with the repo's `.github/pull_request_template.md` via the GitHub MCP and linking it from its Jira ticket, flagging the PR for team review in `#vivarium_dev`, and refreshing its test summaries. Use it before every push to a branch (`git push`, a force-push, or a GitHub MCP push), because a push leaves the PR's test summaries stale, and whenever the user asks to "make a branch", "name this branch", "create a ticket", "write a Jira ticket", "point this ticket", "open a PR", "flag a PR for review", "merge a PR", "post my PR", "refresh the test summaries", or anything similar where the team convention is the answer.
---

# SimSci Engineering team conventions

The workflows below are the team-standard ways to start a change, file the ticket that justifies it, ship the resulting PR, flag it for review, and keep it current. Follow them exactly — drift here makes branches, tickets, and PRs harder to cross-reference in tooling later.

## 1. Naming a branch

Format: `<username>/<library>/mic-####/short-desc`

- `<username>`: the user's active git config user name.
- `<library>`: the monorepo sub-tree being changed, lower-case (e.g. `config-tree` or `ai-tools`, not `Config-tree` or `AI-Tools`). If the change is happening outside the monorepo,
this section can be omitted — e.g. `user/mic-XXXX/desc`
- `mic-####`: the Jira ticket key, lower-case (`mic-6973`, not `MIC-6973`).
- `short-desc`: 2–5 hyphenated words summarizing the change.

Examples that match: `pnast/public-health/mic-6973/team-conventions`, `sbachmei/config-tree/mic-7010/iter`.

Special cases:
- **Epics or non-ticketed work:** `epic/<short-desc>` (e.g. `epic/monorepo`). Use this only when the branch is the long-lived integration target for an epic, *not* for individual sub-tickets that land on it.
- **Release branches:** `release-candidate-x.x.x` (e.g. `release-candidate-1.2.0`). Used by the release flow, not for everyday changes.
- When in doubt, explicitly ask the user how to structure the branch name rather than guessing. In particular, if the user doesn't specify a ticket, ask if they want to file one first (see §2) and use that for the branch name.

Edge cases:
- **No MIC ticket yet.** Ask the user to file one first (see §2). Branches without a ticket are hard to track in sprint reporting.
- **Multiple tickets.** Pick the primary one for the branch name; reference the others in the PR body.
- **Existing branch with the wrong name.** Rename with `git branch -m <new>` before pushing. If already pushed, rename then `git push -u origin <new>` and delete the old remote with `git push origin --delete <old>` — but only with explicit user confirmation, since the old name may be referenced in PRs or CI.

## 2. Writing a Jira ticket

The team's canonical "what belongs on a ticket" doc lives on the IHME hub (Confluence).

Pull it via the hub MCP server when the user asks to write a ticket:

```
mcp__plugin_mcp-hub_mcp-hub__get_page(page_id="178128092")
```

That page (title: *Make a Jira Ticket*, space: SSE) lists the required and optional sections, the epic or fix version, labels, and story points to set, and when ticket creation is expected. Read it, then draft the ticket using its structure verbatim — overview, acceptance criteria (see the rules below), the optional fields when they apply, and the epic or fix version, labels, and story points. Show the user the draft for review before creating the ticket.

Format the draft in **Jira wiki markup** — not Markdown, not RST.

Write the ticket title as a label, not a sentence. Use at most 40 characters. Name the
specific thing that changes, so that the title is clear in a backlog list. Put the reason,
the scope, and the conditions in the overview.

- `Check source values once`, not `Check each source value once in the resolve stage`
- `Clear _parent on child delete`, not `Deleting a ConfigTree child leaves its _parent
  link, so the detached subtree still resolves paths through its old tree`

That page marks the `TL;DR` as human-written - it is the one section you never draft.
What that means in practice: open the description with this, left exactly as written:

```
h3. TL;DR
_TODO (human): 1-2 sentences in your own words - what and why._
```

This holds when the user tells you to fill in every section, says they don't want to
write anything themselves, or asks for a ticket they can paste in unedited. Those
instructions cover the rest of the description, not this line - draft everything else
in full, leave the line alone, and say why. The only thing that ever replaces it is
the user's own wording, quoted exactly; never your summary of it, however obvious that
summary seems from the body you just drafted.

So before calling `create_issue`, read the description you are about to send. It either
still carries the `_TODO (human)...` line verbatim, or it carries content the user
gave you word for word. Anything else is your writing - put the line back. Say which of
the two it is when you show the draft and when you report the created key.

The acceptance criteria are the other section you never fill on your own. An engineer
builds toward them, so a wrong criterion does more harm than a missing one. Each draft
takes one of three paths. If the request does not make the path clear, ask the user
before you draft:

- **The user gives the criteria.** Use them. You may fix the format but not the meaning.
- **You propose the criteria.** Do this only when the design is settled, for example
  after a brainstorm or from a design doc that the user names. Show the criteria as
  their own list and get an explicit yes on that list. A yes on the whole draft is not
  a yes on the criteria. Ask for the yes on the criteria as its own question, before
  you ask to create the ticket.
- **The design is not settled.** This is normal for a quick ticket that records an idea
  or a problem. Do not invent criteria to fill the section. Leave this in its place:

  ```
  h3. Acceptance criteria
  _TODO (human): not yet defined - design the work before it starts._
  ```

Say which path the criteria took when you show the draft and when you report the
created key.

Once the user approves the draft, create the ticket via the `simsci` plugin's Jira MCP:

```
mcp__plugin_simsci_jira__create_issue(project="MIC", summary="<title>", description="<wiki-markup body>", issue_type="<Task|Bug|Story|...>")
```

The same call also takes `priority`, `labels`, `fix_versions`, `story_points`, `epic`,
`assignee`, `sprint`, and `links`. Set only the values that the user gave or approved in
the draft. If the ticket needs an epic and the user does not name one, search for open
epics (`project = MIC AND issuetype = Epic AND status not in (Done, "Won't Do",
Duplicate)`) and propose one. If it needs a fix version and the user does not name one,
propose one from the hub page's list. If you cannot tell whether it needs an epic or a
fix version, or no fix version fits, ask the user. Do not make up a new fix version.

After a ticket exists, never change its story points unless the user gives you the new
value. If the points need to change, ask the user how many points to give the ticket. Do
not round a `.01` estimate or pick a number yourself.

Report the resulting `MIC-####` key back to the user so it can flow into the branch name (§1) and PR body (§3).

If the hub MCP fetch fails, tell the user and link them to `https://hub.ihme.washington.edu/spaces/SSE/pages/178128092/Make+a+Jira+Ticket` — do not improvise a substitute structure from memory.

## 3. Submitting a pull request

Use the GitHub MCP `create_pull_request` tool and the repo's PR template — not a hand-written PR body. Always open the PR as a **draft** (`draft: true`): the team files PRs in draft and only marks them ready for review when flagging them in `#vivarium_dev` (§4).

1. Confirm the PR template exists: `.github/pull_request_template.md` at the repo root. If it doesn't exist, fall back to the repo's `CONTRIBUTING.md` or ask the user — don't invent a template.
2. Read the template's section headings (e.g. *Title*, *Description*, *Category*, *JIRA issue*, *Changes and notes*, *Testing*). Fill each one based on the actual diff, not on what the section heading sounds like — the HTML comments in the template are field-specific instructions (character limits, category enums) that must be followed.
3. **Push the branch first.** The GitHub MCP opens a PR between refs that already exist on the remote — it cannot push a local commit graph. So push the branch with `git push -u origin <branch>` (this one step still uses git, not the MCP), then call the GitHub MCP `create_pull_request` tool with `draft: true`.

```
### Description
- *Category*: feature
- *JIRA issue*: https://jira.ihme.washington.edu/browse/MIC-####

### Changes and notes
...

### Testing
...
```

4. If the GitHub MCP is unavailable, `gh pr create --draft` with the body passed via a HEREDOC is the fallback method.
5. Once the PR exists, post its test summaries by §6.
6. Once the PR exists, add a comment with the PR's link to its MIC ticket. Do this without asking. The ticket is the one in the PR body's *JIRA issue* line. If the PR has no such line, use the key in the branch name (§1). If the PR names more than one ticket, comment on each one. If no ticket can be found, ask the user which ticket to use.

   ```
   mcp__plugin_simsci_jira__add_comment(issue_key="MIC-####", body="PR: https://github.com/ihmeuw/<repo>/pull/<number>")
   ```

   The body is Jira wiki markup, and a bare URL renders as a link. Comment only when a new PR is opened. A push to an existing PR does not get a new comment. If the comment fails, tell the user and give them the PR link to add by hand.

## 4. Flagging a PR for review

A Slack message in `#vivarium_dev` (private channel, ID `GCF5T9TDM`) is the team's primary signal that a PR is ready for review. Open the PR (§3) and take it out of draft (`update_pull_request` with `draft: false`, or `gh pr ready <number>`) first, then post.

Format: `<short description> PR <github-link>` — e.g. `AI Tools Team Conventions PR https://github.com/ihmeuw/vivarium-suite/pull/41`. Keep the description to a handful of words.

After the post, move the PR's MIC ticket to **Ready for Review**. The ticket is the one in the PR body's *JIRA issue* line. If the PR has no such line, use the key in the branch name (§1). If the PR names more than one ticket, move only the primary one, unless the user says otherwise.

First read the ticket's status with `mcp__plugin_simsci_jira__get_issue`. MIC's workflow allows a move to Ready for Review from every status, so the status decides what to do:

- **Ready for Review**: do nothing, and tell the user the ticket is already there. Another move only adds a meaningless entry to the ticket's history.
- **Done, Won't Do, or Duplicate**: do not move it, because that reopens a closed ticket. Ask the user whether to reopen it or to leave it.
- **Any other status**: move it:

  ```
  mcp__plugin_simsci_jira__transition_issue(issue_key="MIC-####", to_status="Ready for Review")
  ```

If the transition fails because the ticket's workflow has no path to Ready for Review, report the available transitions from the error and ask the user which to use. Do not pick one yourself.

## 5. Responding to review comments

Address a review comment by making the change and pushing it. **Do not resolve the review thread yourself** — the team leaves each thread for its author (the reviewer who raised it) to resolve once they're satisfied. The author resolving their own comment is the signal that it's settled. Replying on the thread is fine; resolving it is not your call. Instead, to show that you have made a change to address the substance of the comment, use the "rocket ship" emoji reaction on the comment.

## 6. Keeping PR test summaries current

Post a PR's test summaries when the PR is opened. They go stale when the PR changes, so after every push to a branch with an open PR, and when asked, refresh them. The refresh is part of the push, so do it without asking. Skip a closed or merged PR.

1. Make sure the working tree matches the PR head. Run `simsci-internal:_test_summarizer` on the PR's full diff (`gh pr diff`), with any testing strategy and verification checks from the current workflow, and replace each `{sha}` with the head SHA. Every test that the PR adds must appear in a summary.
2. Your summaries are your own file comments that start with the summarizer's ``**Test summary for `<file>`**`` line. Never touch any other comment.
3. Keep a summary only if it was posted at the head commit (`original_commit_id`) and its file is still in the diff, and edit it if its text changed. Delete every other summary. Then post a file comment (`subject_type=file`) at the head commit on each changed file that has no summary.
4. Pass each comment body inline (`gh api ... -f body='...'`). Do not write it to a temp file, because a session without write permission stops there.

## 7. Merging to main

Never merge a PR into `main`, or push to `main`, without the user's approval of that merge. An approved PR or a finished task is not approval. When you ask, show the PR's title, link, base branch, approvals, and check status. If the user says no or the merge guard hook's prompt is denied, stop and do not merge another way.
