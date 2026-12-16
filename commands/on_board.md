---
name: on_board
description: The single onboarding funnel for a new harness recipient -- the one command to type after cloning or unzipping the harness into a project. Verifies prerequisites (git repo, gh auth, python interpreter with a permission-gated install offer), detects the install tier (clone, zip or plugin), generates the per-project scaffolding (through /bootstrap_to_custom_commands in a clone or zip install, through the plugin setup script in a plugin install), elicits preferences.md values, offers a guided CLAUDE.md fill, gives a short tour, and ends with an install self-check reporting "harness vX.Y installed".
---

**Harness folder.** Run `echo "${MM_HOME:-.claude}"` once before reading any harness file; wherever this file writes `${MM_HOME:-.claude}/`, read that printed folder (`.claude` in a clone, the plugin folder in a plugin install). Shell commands use the spelling as written. Exception: until this command has set the project up, a plugin install does not set `$MM_HOME` yet, so in the plugin tier (Step 2) use `${CLAUDE_PLUGIN_ROOT}` wherever this file writes `${MM_HOME:-.claude}`.

## Purpose

`/on_board` is the ONE command a recipient types after getting the portable harness
into their project (git clone or zip extract -- see `${MM_HOME:-.claude}/harness/INSTALL.md`),
or once per project after installing the plugin `mm` (`/mm:on_board` works too).
It assumes a Claude Code NOVICE by default: explain each step in one or two plain
sentences before doing it, and offer opt-outs rather than assuming expertise. An
experienced user can decline any assist and the funnel still completes.

Run the steps in order. Every step is idempotent; re-running /on_board on an already
onboarded project skips what exists and re-verifies the rest.

## Step 1 -- Prerequisite verification

Check three prerequisites, in order. Report each as pass/fail with a one-line
explanation of why it matters.

**1a. Git repository.** The project root must be a git repo (`git rev-parse
--git-dir`). If not, explain that the harness's whole workflow ends in branches and
pull requests, and ask (AskUserQuestion) whether to run `git init` now. If declined,
stop the funnel: the harness cannot operate without git.

**1b. GitHub CLI auth.** Check `gh` is installed and `gh auth status` shows a logged-in
account. If not: explain that pushes and PRs authenticate through gh (no tokens ever
stored in files), and that `gh auth login` is INTERACTIVE -- the user must run it
themselves in their own terminal window, not through this session. Pause and ask the
user to do so, then re-check. If the user wants to proceed without it, continue with a
note that plan-end PR flows will fail until gh is authenticated (local work is
unaffected).

**1c. Python interpreter.** Detect `python3` -> `python` -> `py`
(first `command -v` hit wins). If found, report the name and move on.

If NONE is found, do NOT silently continue:

1. Explain in UX-friendly terms WHY python is needed: it powers the harness's
   DETERMINISTIC git guardrails -- small stdlib-only scripts that mechanically block
   force pushes, hard resets, branch deletions, and any Claude-initiated merge to
   your protected branch, plus the phase-closing enforcement hook. It is NOT needed
   for the user's own project code.
2. Ask permission (AskUserQuestion) to install it, offering the ONE blessed command
   for their OS: `sudo apt install python3` (Debian/Ubuntu -- note sudo is
   interactive, so give the command for the user to run in their own terminal),
   `brew install python3` (macOS), `winget install Python.Python.3` (Windows);
   manual fallback: download from python.org.
3. If the blessed command fails, TRY OTHER PATHS before giving up: the OS's alternate
   package manager, `pyenv`, a different package name (`python` vs `python3`), or the
   python.org installer -- keep trying reasonable routes as long as the user has
   given permission.
4. **Decline behavior (one-time LOUD warning, nothing persisted):** if the user
   declines, print a clearly-marked warning block stating exactly what they lose --
   DETERMINISTIC ENFORCEMENT IS OFF: force-push/reset-hard/branch-D/clean-f blocking,
   protected-branch enforcement, and phase-closing enforcement all drop to
   prompt-law only (Claude promising to behave, with no mechanical backstop). Say it
   once, loudly, then continue the funnel; do not nag again and do not write any
   flag anywhere.

## Step 2 -- Install-tier detection (deterministic)

First, if `.claude/harness/` does NOT exist in the project, run
`echo "plugin=${CLAUDE_PLUGIN_ROOT}"`:

- **`plugin=` names a folder -> plugin tier.** The harness is the Claude Code plugin
  `mm`, installed once per laptop; this project keeps only its own files in `.claude/`
  (preferences.md, settings.json, markers). State the consequences: updates come through
  `claude plugin update mm@muscle-memory` (no `git pull`); the plugin carries the hooks,
  so the project's settings.json gets no hook wiring; the self-improver, which edits a
  clone, is not available here. Continue at Step 3, plugin tier.
- **`plugin=` is empty -> no harness found.** Neither a clone nor the plugin is here.
  Point the user at `README.md`'s install paths and STOP.

If `.claude/harness/` exists, it is a clone or zip install; check for `.claude/.git`:

- **Present -> clone tier (local-only versioning).** State the consequences: the
  clone's `.git` IS the versioning -- full upstream history plus any local commits
  (e.g. self-improver commits); upgrades are `git pull` followed by re-running
  /bootstrap_to_custom_commands; there is no push story and no fork -- recipients
  never push the harness (the push guard fails closed without the author-only
  `harness_push_remote` key).
- **Absent -> zip tier (no git).** State the consequences: no version history;
  upgrade = re-extract a newer zip over `.claude/` and re-run
  /bootstrap_to_custom_commands; the self-improver still works but reports old/new
  excerpts instead of git diffs.

There is no posture question to ask -- the install method IS the choice. In a clone
or zip tier, add one line: if the user also installs the plugin `mm`, `/mm:migrate`
switches this project to it (one time, asks first, keeps a backup), and from the next
session on the plugin shows a one-line reminder. This copy of the command cannot see
the plugin itself, so do not try to detect it; continue with the clone.

## Step 3 -- Generate the scaffolding

**Plugin tier.** Bootstrap is the clone's step and stops in a plugin install; run the
plugin setup script instead, from the project root, with the Step-1c interpreter:

```
python3 "${CLAUDE_PLUGIN_ROOT}/harness/scripts/plugin_project.py" setup --plugin-root "${CLAUDE_PLUGIN_ROOT}" --plugin-data "${CLAUDE_PLUGIN_DATA}"
```

(substitute the detected interpreter name for `python3`; the script itself writes the
status line with the interpreter the plugin's hooks use: `python3`, else a Python 3
`python`). It creates
`.claude/preferences.md` from the template and `CLAUDE.md` from the skeleton (never
overwriting existing ones), the docs/ + context/ folders and the .gitignore entries,
and writes `.claude/settings.json` with the secret-file deny rules, the branch-delete
allow rule and a `statusLine` pointing at the status line copy in the plugin's data
folder (a status line of the user's own is kept) -- and no hook wiring. If it prints
"Refused", show the reason and STOP (a project still holding a clone goes through
`/mm:migrate`). Surface its report, then continue at Step 4.

**Clone and zip tiers.** Run the steps of `/bootstrap_to_custom_commands` (its own command file is the
authoritative procedure; follow it, do not restate it). It verifies the portable
tree, writes settings.json with the Step-1c detected interpreter, generates
preferences.md from the template and CLAUDE.md from the skeleton (never overwriting
existing ones), creates the docs/ + context/ directories, and appends the .gitignore
entries. Surface its completion report to the user -- including whether an existing
preferences.md was detected and kept.

## Step 4 -- Preferences elicitation

If preferences.md was just generated from the template (not an existing kept file),
fill its machine key block FROM THE USER'S ANSWERS via AskUserQuestion -- never guess
a value. Elicit, with one line on what each key drives downstream:

- `user_name` -- how commands address you at runtime.
- `default_branch` / `protected_branch` -- confirm the shipped `main` default or take
  the project's actual branch name (the branch the guardrails will defend).
- `interpreter` -- the PROJECT code's interpreter/runtime (venv path, node, etc.) --
  distinct from the harness's own stdlib python3.
- `test_command` -- the full project test-suite command implementation phases run.
- `encoding_constraint` -- any console/encoding limits sessions must respect (offer
  "UTF-8 throughout, no constraint" as the common answer).

**Jira group (optional).** Ask whether the project tracks work in Jira. These four
`jira_*` keys are read by `agents/jira_agent.md` (the Jira sub-agent behind
/jira_and_status_update and the orchestrator's Jira delegation), and `jira_site` is
REQUIRED for it to run -- it halts without making a Jira call if the key is absent or its
value still begins with `[` (unfilled placeholder).

- **If yes**, elicit and write all four:
  - `jira_site` -- the Atlassian Cloud hostname (e.g. `yoursite.atlassian.net`);
    passed as the `cloudId` to every Jira MCP call.
  - `jira_project_key` -- the Jira project key: default JQL scope and the project
    every new issue is created in.
  - `jira_epic_key` -- the parent epic key for new issues.
  - `jira_default_issue_type` -- confirm the shipped default `Story` or take the
    project's issue type.
- **If no**, DELETE the four `jira_*` lines from the key block entirely -- the
  template (`harness/templates/preferences_template.md`) says to omit the whole Jira
  group, and a bracketed placeholder left in `jira_site` makes agents/jira_agent.md halt
  on every dispatch. Do not leave blank values.

Either way the block stays contiguous (one `key: value` per line, no prose, no
blank line inside it) so it remains machine-parseable.

Batch related keys into single AskUserQuestion calls (max 4 questions per call) with
sensible defaults as the recommended options. Leave the remaining git-topology keys
at their shipped working defaults unless the user objects; edit the file with the
answers. If an existing preferences.md was kept, skip elicitation and instead flag
the per-project keys (interpreter, test_command, default/protected branch,
jira_site, jira_project_key, jira_epic_key) for the user to review -- they may
carry another project's values (owner-port case), and on Jira keys that means
another project's site, board, and epic.

## Step 5 -- CLAUDE.md assist (opt-in, novice-by-default)

If CLAUDE.md was just generated (placeholders present), offer to help fill it NOW,
with per-aspect opt-outs (the user can accept help for some sections and skip
others). Never silently auto-fill -- every written line is user-confirmed.

- For each skeleton section (Role, Hard constraints, Project purpose, Project state,
  security invariants, directory map), explain in ONE line the downstream value --
  e.g. "Role and Hard constraints are re-read every turn: they are what keeps
  sessions on-rails when context runs long."
- **If the project has code or docs** (a README, docs/ content, an existing
  codebase): derive interview-style SUGGESTIONS from them ("From your README
  this looks like a payments API in Go -- shall I put that in Project purpose?").
  Suggestions are proposals the user confirms or edits -- never written silently.
- **If starting purely from scratch:** ask 1-line-answer questions per section,
  minimizing friction; accept "skip" freely.
- End by stating CLAUDE.md's state plainly: which sections are filled and which
  still hold `[...]` placeholders for later.

If CLAUDE.md already existed, state that and skip the assist.

## Step 6 -- Guided tour

A short (~15 line) tour, novice-appropriate:

- **The two layers, in two lines:** everything under `commands/`, `agents/`,
  `hooks/`, and `harness/` is portable LAW -- shipped verbatim, evolved upstream via
  the self-improver. `preferences.md`, `settings.json`, and your root CLAUDE.md are
  YOUR project's OPINION -- generated from templates, edited only by you.
- **The workflow arc:** `/orchestrator <plan_name>` starts (or resumes) a plan kept
  in one state file. The loop: on your word it writes a session prompt -> open a fresh
  session and paste it into `/grill_and_implement` -- or into `/orchestrated_grill` if
  it is a requirements-grilling dispatch (its `## Orchestration` block carries a
  `Requirements doc:` field; its first line under the title is `/orchestrated_grill`)
  -> the session does the work and writes a handback -> back in the orchestrator
  (told by you, or by the session's own one-line message when the dispatch named the
  orchestrator's session), it ingests the handback and proposes the next session -> repeat. Implementation
  sessions merge into the plan's accumulation branch (`integration/<plan_name>` by
  default) and open no PR of their own onto it (only an onward PR the prompt or a
  handed row directs, e.g. onto a deploy branch, which you merge in that session with
  `! gh pr merge <n> --merge`; owner: `harness/procedures/git_strategy.md`,
  "Orchestrated sessions open NO PR of their own"); grilling sessions write a
  requirements doc and touch no branch. When you declare the plan done, the
  orchestrator pushes the accumulation branch and opens ONE pull request that YOU
  merge (Claude has no path to your protected branch -- enforced by the hooks
  verified in Step 7); if a session's directed onward PR already targets the
  accumulation branch's base, that PR is the plan PR and no second one is opened
  (owner: `git_strategy.md`, Plan-end PR flow step 1).
- **The phased-plan lane (alternative):** for a plan whose phases are all knowable up
  front -- `/grilling_session <plan>` writes a PRD + phased plan -> `/write_prompt
  <plan> <N>` compiles each phase prompt -> paste it into a fresh session; it also
  ends in a PR you merge, and yields a stakeholder-readable spec.
- **The quick lane:** `/grill_and_implement <slug> <task>` on its own, for tasks too
  small for a plan; it opens its own PR.
- **The status line:** the row(s) under the prompt are the harness's
  (`${MM_HOME:-.claude}/hooks/statusline.py`): model and effort, a green / yellow / red
  context-fill bar, cache share, session cost, branch with `*` for uncommitted
  changes, and while a plan runs its name, session number and status, with
  "handback waiting" when a finished session's handback is ready to ingest. If you
  already had your own status line, bootstrap kept it (Step 3 says which).
- **Where to read more:** README.md (pitch + install paths) -> harness/INSTALL.md
  (install detail) -> harness/USER_MANUAL.md (deep reference).

## Step 7 -- Install self-check

1. **Plugin tier: confirm the hooks' interpreter first.** The plugin's hooks run
   `python3`, else `python` when it is Python 3, else they do nothing. Run
   `command -v python3 || { python -c 'import sys; sys.exit(sys.version_info[0] < 3)' && echo python; }`.
   If it prints nothing, no hook can run: report "guardrails NOT running -- no Python 3
   for the plugin's hooks", give the Step 1c install routes, skip the suite, and
   never report the guardrails as working. Otherwise run the suite below with exactly that
   interpreter (it may differ from the Step-1c one).
   Run the harness suite with the detected interpreter:
   `python3 -m unittest discover ${MM_HOME:-.claude}/harness/tests` (substitute the detected
   name; in the plugin tier the folder is `${CLAUDE_PLUGIN_ROOT}`). Green = "guardrails verified working on your machine." If python was
   declined in Step 1c, state the self-check is SKIPPED and enforcement is off
   (do not re-print the full warning).
2. Read `${MM_HOME:-.claude}/VERSION` and close with the install report:
   "harness v<VERSION> installed" -- plus the tier (clone/zip/plugin), the interpreter
   wired into the hooks (plugin tier: the one the check above printed), the status
   line (added / refreshed / existing status line kept, from bootstrap's or the setup
   script's report), preferences.md state (elicited / kept / placeholders),
   CLAUDE.md state, and the suggested first step: run `/orchestrator <plan_name>`
   when ready to start your first piece of work. In the plugin tier, add: start a new
   session in this project first, so the plugin's SessionStart hook sets `$MM_HOME`
   and the status line appears.
