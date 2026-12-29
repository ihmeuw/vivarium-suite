**0.35.0 - 12/29/26**

- Add a ``PreToolUse`` hook that asks for approval before Claude merges a PR into
  ``main`` or pushes to it
- ``team-conventions``: never merge to ``main`` without human approval

**0.34.4 - 12/29/26**

- ``team-conventions``: add a rule for short ticket titles, and refer to it from
  ``brainstorming`` and ``ticket-triage``

**0.34.3 - 12/16/26**

- ``environments``, ``make-commands``, ``framework-clis`` and ``continuous-integration``:
  describe the uv venv that ``make build-env`` and Jenkins build for the monorepo
  libraries, which no longer use conda

**0.34.2 - 12/15/26**

- ``team-conventions``: add a comment with the PR's link to its Jira ticket when a
  new PR is opened

**0.34.1 - 12/09/26**

- ``framework-clis``: point ``update_gbd_round`` at its new entry point,
  ``vivarium.inputs.round_updates.cli``
- ``continuous-integration``: add the ``vivarium-internal`` Jenkins job layout

**0.34.0 - 12/02/26**

- ``environments``: add a first section for repos with a committed ``uv.lock``, which use
  the checkout's ``.venv`` through ``make build-env`` or ``uv sync --locked``
- ``make-commands``, ``framework-clis`` and ``model-development``: describe how uv repos
  build and activate their environment
- ``environments``: drop ``make build-shared-env``, since shared environments are retired

**0.32.3 - 11/30/26**

- ``team-conventions``: post a PR's test summaries when the PR is opened, refresh
  them after every push to it, and read the skill before a push
- Move ``_test_summarizer`` here from ``simsci``

**0.32.2 - 11/25/26**

- ``framework-clis``: drop the ``type=simulation`` argument, since model repos now
  build one environment

**0.32.1 - 11/19/26**

- ``model-development``: fetch from the remote in Setup, base the feature branch
  on the fetched base branch, and pass the base to ``_finalize-core``

**0.32.0 - 11/19/26**

- ``team-conventions``: apply the hub page's rules for the epic or fix version, labels,
  and story points to every ticket draft, and ask the user before changing a ticket's
  story points

**0.31.2 - 11/10/26**

- ``team-conventions`` and ``brainstorming``: write a ticket's acceptance criteria only
  from the user, or from a settled design with an explicit yes on the criteria, and
  otherwise leave a human TODO line in their place

**0.31.1 - 10/29/26**

- ``model-development`` and ``_vv_writer``: describe the verification checks as built on
  ``vivarium.interactive.Simulation``, which replaced ``InteractiveContext`` in
  vivarium-engine 6

**0.31.0 - 10/28/26**

- ``model-development``: pass the iteration plan's change list and quantitative
  expectations, and the verification checks, to ``simsci:_finalize-core`` for the
  test summary (requires ``simsci`` 0.5.0)

**0.30.0 - 10/27/26**

- ``team-conventions``: after a PR leaves draft and is posted to
  ``#vivarium_dev``, move its MIC ticket to Ready for Review

**0.29.0 - 10/26/26**

- ``team-conventions``, ``ticket-triage``, ``_duplicate_finder``, and
  ``_claim_auditor``: use the ``jira`` MCP server from ``simsci`` 0.4.0 instead
  of IHME Infra's ``mcp-jira`` plugin
  (`MIC-7348 <https://jira.ihme.washington.edu/browse/MIC-7348>`_)
- ``plugin-setup``: add the setup steps for the ``jira`` MCP server
- ``ticket-triage``: set the epic in the ``create_issue`` call instead of asking
  the user to place the ticket after creation

**0.28.0 - 10/13/26**

- Add a ``SessionStart`` hook that adds a short plain-English writing text, based
  on ASD-STE100 Simplified Technical English, to each session. Set
  ``SIMSCI_WRITING_STYLE=off`` to disable it (`MIC-7606 <https://jira.ihme.washington.edu/browse/MIC-7606>`_)
- Add the one-line plain-English writing rule from ``simsci`` 0.3.0 to
  ``_vv_writer``, ``_claim_auditor``, and ``_duplicate_finder``

**0.27.1 - 09/22/26**

- ``make-commands``: document that ``build-env`` fails fast and tears down the
  partially-built environment unless ``keep_env=yes``
- ``README``: add the previously-undocumented ``make-commands`` skill

**0.27.0 - 09/03/26**

- ``design-doc``: create new design docs in the ``_ Draft and Exploratory`` Hub
  subdirectory instead of directly under ``Design documents``

**0.26.0 - 08/17/26**

- Add a TL;DR section to every created Jira ticket

**0.25.0 - 08/06/26**

- Replace references to ``/simsci:code-reviewer`` with ``/simsci:pr-prep``
- ``model-development``: delegate the finalize sequence to ``simsci``'s new shared
  ``_finalize-core`` skill, keeping only the model-specific steps
- Bugfix (``model-development``): post the verification traces after the PR exists, not before
- Bugfix (``model-development``): open the PR with the GitHub MCP, not ``gh pr create``

**0.24.0 - 07/27/26**

- Split the plugin in two and rename both halves (MIC-7220): the generic
tooling moves to the new ``simsci`` plugin (``tools/ai-tools-public``), and
this plugin — formerly ``viv`` — is now ``simsci-internal`` and declares
``simsci`` as a dependency. Installing ``simsci-internal`` still installs
everything, but every entry point changes namespace. Migration table:

- ``/viv:code-reviewer`` → ``/simsci:code-reviewer``
- ``/viv:git-rescue`` → ``/simsci:git-rescue``
- ``/viv:type-hinter`` → ``/simsci:type-hinter``
- ``/viv:model-regression-debugger`` → ``/simsci:regression-debugger``
- ``/viv:framework-development`` → ``/simsci:framework-development``
- ``commit-splitter``, ``change-propagation``, ``workflow-assessment``, and
  ``_review-core`` skills (and their sub-agents, plus the ``_review_*``,
  ``_split_proposer``, ``_type_hint_file``, ``_diff_analyzer``,
  ``_hypothesis_tester``, ``_trace_extractor``, ``_propagate_target``,
  ``_feature_implementer``, ``_test_writer``, and ``_validator`` agents) now
  live in ``simsci``
- every skill remaining in this plugin changes prefix ``/viv:`` →
  ``/simsci-internal:`` (e.g. ``/viv:model-development`` →
  ``/simsci-internal:model-development``)
- Moved components are neutralized for any-team use; their deferrals to team
  skills (ticket-triage, team-conventions, design-doc, environments) are now
  optional seams that resolve automatically when ``simsci-internal`` is
  installed
- The five ``commands/*.md`` convert to ``skills/`` (the current plugin layout)

**0.23.1 - 07/23/26**

- Fix references to the packages split out of ``vivarium-testing-utils``: the pytest plugin is now ``pytest-vivarium`` and ``FuzzyChecker`` lives in ``vivarium-fuzzy-checker``

**0.23.0 - 07/06/26**

- Add ``model-development`` skill (``/viv:model-development``) for an end-to-end model iteration loop

**0.22.2 - 06/30/26**

- Fix drifted references found by ``/viv:repo-maintenance``

**0.22.1 - 06/30/26**

- ``code-reviewer``: run the five review agents on Sonnet, then independently score every finding for confidence (0-100) with a per-finding ``_review_scorer`` Haiku sub-agent and drop findings below 50; survivors show their score

**0.22.0 - 06/25/26**

- Add ``change-propagation`` skill to copy boilerplate across libs

**0.21.0 - 06/25/26**

- Add ``workflow-assessment`` skill to investigate workflow correctness post-hoc

**0.20.1 - 06/23/26**

- Document running two GitHub MCP identities in the ``plugin-setup`` skill

**0.20.0 - 06/23/26**

- Add ``/viv:repo-maintenance`` skill and ``_claim_auditor`` sub-agent

**0.19.0 - 06/22/26**

- Drop GitHub Copilot support

**0.18.1 - 06/22/26**

- Fix stale references in the plugin docs and ``CLAUDE.md`` flagged by the ``repo-maintenance`` audit (MIC-7235)

**0.18.0 - 06/22/26**

- Add ``framework-development`` slash command for an end-to-end, black-box-TDD design→implement→verify→PR loop on a well-scoped framework feature.

**0.17.0 - 06/16/26**

- Add ``ticket-triage`` skill and associated plumbing

**0.16.1 - 06/16/26**

- Update ``team-conventions`` to file pull requests as drafts and only mark them ready for review when flagging in ``#vivarium_dev``

**0.16.0 - 06/16/26**

- Extract the multi-lens review fan-out from ``code-reviewer`` into a shared internal ``_review-core`` skill

**0.15.1 - 06/11/26**

- ``/viv:type-hinter``: when adding ``py.typed``, also add the matching ``[tool.setuptools.package-data]`` entry to the package's ``pyproject.toml`` so the marker ships in the wheel (PEP 561)

**0.15.0 - 06/11/26**

- Add the ``github`` plugin as a dependency and document GitHub MCP server setup
- recommend the GitHub MCP instead of the ``gh`` CLI
- Document the recommended Bash-sandbox configuration in the README security section 

**0.14.1 - 06/11/26**

- Add a scope-tightening pass to the ``brainstorming`` skill (intent vs. literal acceptance criteria, uniformity check, defer single-caller abstractions)
- Document test organization in the ``pytest`` skill (parallel test/src files; test classes with shared setup and one requirement per test)
- Document in ``team-conventions`` that PR review threads are left for the comment's author to resolve

**0.14.0 - 06/09/26**

- Code reviewer now checks model-repo PRs against the relevant research documentation.

**0.13.0 - 06/08/26**

- Add ``/viv:type-hinter`` slash command and ``_type_hint_file`` teammate for type-hinting a target (a package, sub-folder, or individual files) under one package until ``make mypy`` passes. The command runs as the lead of an agent team: it resolves the inter-file dependency graph, spawns one autonomous teammate per file, and the teammates coordinate shared type contracts directly via the team mailbox. Adds ``py.typed`` only if the whole package ends mypy-clean, and hands the resulting diff to ``/viv:commit-splitter``. Requires Claude Code agent teams (``CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1``, v2.1.32+)

**0.12.1 - 06/03/26**

- Add `make check` guidance to CLAUDE.md

**0.12.0 - 06/03/26**

- Add ``commit-splitter`` skill and ``_split_proposer`` specialist sub-agent for doling out a bulk uncommitted diff into reviewable commits and PR-sized branches

**0.11.1 - 06/01/26**

- Update ``git-rescue`` skill to run `make check` and summarize changes before pushing

**0.11.0 - 06/01/26**

- Add ``git-rescue`` slash command for diagnosing and untangling messy git histories (stuck rebases, stacked-branch squash-merge conflicts, divergent history) with mandatory backup refs and per-step confirmation

**0.10.0 - 05/28/26**

- Add ``brainstorming`` skill for structured design exploration that produces a Jira plan comment, a new Jira ticket, or a Confluence design doc; ships a browser-based Mermaid diagramming companion
- Update ``plugin-setup`` skill with a section covering Node.js install for the brainstorming visual companion

**0.9.1 - 05/28/26**

- Update ``team-conventions`` skill to use the Jira MCP for ticket creation now that it has write access

**0.9.0 - 05/27/26**

- Add ``environments`` skill covering env discovery and creation across vivarium repos

**0.8.0 - 05/27/26**

- Add ``vivarium-research`` skill for searching the Vivarium Research documentation via the Read the Docs API

**0.7.0 - 05/26/26**

- Add ``design-doc`` skill for drafting a design document on the IHME hub

**0.6.0 - 05/20/26**

- Add ``pytest`` skill covering vivarium pytest conventions, markers, and scope expansion
- Add ``framework-clis`` skill covering vivarium console scripts on PATH in a model-repo env

**0.5.1 - 05/19/26**

- Add LICENSE file
- Remove .gitignore file

**0.5.0 - 05/18/26**

- Add ``team-conventions`` skill covering SimSci Engineering conventions
- Add dependency for anthropic slack plugin
- Add make command skill

**0.4.0 - 05/13/26**

- Add ``continuous-integration`` and ``plugin-setup`` skills covering install and interaction
with the SimSci Jenkins MCP server.

**0.3.2- 05/13/26**

- Put the marketplace at the repo root
- Add dependency for anthropic skill-creator

**0.3.1 - 05/13/26**

- Fix marketplace directory path for monorepo

**0.3.0 - 05/12/26**

- Migrate from standalone ``ihmeuw/vivarium_ai_tools`` repo into the
``vivarium-suite`` monorepo under ``tools/ai-tools/``. Plugin marketplace
install path has changed; see README for new instructions.

**0.2.0**

- Restructure as a Claude Code plugin with a self-hosted marketplace.
- Better restrict tool invocation frontmatter
- Restructure sub-agent delegation to match claude and copilot-specific architecture

**0.1.0 - 7/29/25**

- Initial repository setup
