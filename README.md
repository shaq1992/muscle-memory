# The Workflow Harness

A portable, self-installing workflow system for Claude Code -- built for real
multi-session engineering work, by someone who runs it every day.

Claude Code out of the box is a brilliant single session. This harness makes it a
**system**. Its primary flow is `/orchestrator <plan_name>`: one durable state file
drives the plan, one session at a time is dispatched and handed back, each handback
is ingested before the next move, and the whole plan ends in one PR you merge -- even
when later steps can't be known in advance. For plans whose phases are all knowable
up front, the alternative lane runs structured planning interviews that write PRDs
and phased plans, then compiled phase prompts so every implementation session starts
sharp. Underneath both: deterministic git guardrails that make destructive operations
and protected-branch pushes mechanically impossible, and a closing sequence that
carries learnings forward so session N+1 is smarter than session N. Three properties
do the heavy lifting:

- **Self-improving.** Structural friction discovered mid-session routes through a
  self-improver agent that edits the harness's own command files -- one reviewed,
  committed change at a time. The system you use next month is better than the one
  you installed.
- **Self-reconciling.** The orchestrator's state file is reconciled on every
  handback ingest: the session's delta rows are applied verbatim, duplicates and
  contradictions are flagged rather than silently kept, and the dispatch and
  next-session sections are brought current. In the phased-plan lane, phase closes
  merge learnings into a current-truth ledger and gate PRD/plan amendments through
  you. Either way, documents stay TRUE at every session start instead of silently
  drifting from reality.
- **Self-installing.** One command, `/on_board`, takes you from clone-or-unzip to a
  verified install: prerequisites checked, hooks wired to an interpreter that exists
  on your machine, preferences elicited, and the guardrail test suite run green on
  your box.

**Version:** see `VERSION` (git tags are the releases).

## Opinionated about topology, configurable about surface details

The harness is two layers, split on exactly that line. The **law** is portable and
opinionated: `commands/`, `agents/`, `hooks/`, and `harness/` are tracked in this
repo and shipped verbatim to every recipient -- the integration-branch topology, the
PR-merged-by-you rule, the closing sequence. The **opinion** is yours and
per-project: `preferences.md` and `settings.json` are gitignored here, generated
from templates at install, and edited only by you -- your branch names, your
interpreter, your test command, your encoding rules. Upgrades pull new law and can
never touch your opinion.

## Prerequisites

- A git repository (or willingness to `git init` -- /on_board offers).
- GitHub CLI (`gh`) authenticated -- the workflow ends in PRs you merge.
- `python3` (stdlib only) for the deterministic guardrails -- /on_board can install
  it for you, with your permission.

## Install -- the plugin (recommended)

The harness is also a Claude Code plugin, `mm`, from the marketplace `muscle-memory`
in this repo. You install it **once per laptop**, then set up each project.

**1. Once per laptop**, in your own terminal:

```
claude plugin marketplace add shaq1992/muscle-memory
claude plugin install mm@muscle-memory
```

(Inside a Claude Code session the same two steps are `/plugin marketplace add
shaq1992/muscle-memory` and `/plugin install mm@muscle-memory`.) The plugin is
installed for your user, so it is there in every project. In a project you have not
set up, its hooks stay silent.

**2. Once per project**, open a Claude Code session at the project root and type
`/on_board`. In a plugin install it writes `.claude/preferences.md`, a root
`CLAUDE.md`, `docs/`, `context/`, the `.gitignore` lines and `.claude/settings.json`
(the secret-file read blocks and the status line); it never overwrites a file you
already have, and it adds no hook lines, because the plugin carries the hooks. Then
start a **new session** in the project: that is when the status line appears and the
harness folder (`$MM_HOME`) is set. (`/bootstrap_to_custom_commands` belongs to the
clone install; in a plugin install it only points you to `/on_board`.)

**Command names stay short.** Type `/orchestrator`, `/grill_and_implement`,
`/on_board` and the rest as before. Agents show up as `mm:investigator` and so on; the
commands that start them already use either name, so there is nothing to change.

**Updating.** Auto-update is off by default for this marketplace, so new versions
arrive when you ask for them:

```
claude plugin marketplace update muscle-memory
claude plugin update mm@muscle-memory
```

then start a new session. A release reaches you only when its version number
changes. To get updates automatically instead, run `/plugin` in a session, open
**Marketplaces**, pick `muscle-memory` and turn auto-update on.

**When the plugin is blocked.** An organization can stop outside marketplaces
through managed settings; you then see a "blocked by enterprise policy" message when
adding the marketplace. The clone install (Path A below) is not a marketplace and
keeps working there.

## Switching a clone project to the plugin

A project that already runs the harness as a clone in `.claude/` keeps working as it
is: while the clone is wired, the plugin's hooks stand down, so nothing runs twice.
To switch it, install the plugin (step 1 above), open a session at the project root
and type `/mm:migrate` (the one place the `mm:` prefix is needed: in a clone project a
bare `/migrate` reaches the clone's own copy). It shows the plan and asks before
anything moves. On your yes it:

- copies every file it will change into a dated backup, `.claude/mm-clone-backup-<date>/`
  (the originals go to its `originals/` folder);
- takes the harness hook lines out of `.claude/settings.json` and
  `.claude/settings.local.json` (your own hooks stay) and points the status line at
  the plugin's copy (a status line of your own is kept);
- waits about 20 seconds, so Claude Code lets go of the old hooks;
- moves the clone's `commands/`, `agents/`, `hooks/`, `harness/`, its git folder and
  its other files into the backup; your own files inside those folders stay put. A
  do-nothing stand-in stays under each moved hook's name, so a hook Claude Code still
  runs from the old settings cannot block; the plugin removes them in your next session;
- rewrites old `.claude/harness/...`-style pointers in `CLAUDE.md` and
  `.claude/preferences.md` to `${MM_HOME:-.claude}/...`, which works in both installs,
  for files the plugin ships; pointers to your own commands, agents or hooks stay.

Your `preferences.md`, settings, `CLAUDE.md`, `docs/` and `context/` stay. Nothing is
deleted (except those stand-ins), and running it again only clears any stand-ins
left; after that it finds nothing to do. Then start a **new session** in the
project. Once the plugin works for you, delete the backup folder by hand (or move
items back from it to undo). From then on, updates come from `claude plugin update`,
not `git -C .claude pull`.

## Install -- Path A: clone

```
git clone <this-repo-url> .claude    # at your project root
/on_board                            # in a Claude Code session at that root
```

The clone IS your version tier: full history, local commits welcome, upgrade =
`git pull` + re-run `/bootstrap_to_custom_commands`. No fork, no push -- a
recipient's harness cannot push by design. The clone install keeps working alongside
the plugin, and it is the way in where managed settings block the plugin marketplace.

## Install -- Path B: zip

```
unzip harness_portable.zip           # at your project root -> .claude/ + INSTALL.md
/on_board                            # in a Claude Code session at that root
```

The no-git, no-access hand-off: same harness, no history; upgrade = re-extract +
re-run `/bootstrap_to_custom_commands`. Produced only by
`harness/scripts/make_portable_zip.sh`, so no per-project file can ride along.

## Upgrading to 8.1 (the plugin release)

### What is new in 8.1

- **The harness as a Claude Code plugin, `mm`.** Install it once per laptop and run
  `/on_board` once per project; see "Install -- the plugin" above. Updates come from
  `claude plugin update`. The clone install keeps working, and stays the way in where
  managed settings block plugin marketplaces.
- **`/migrate` switches a clone project to the plugin**, one time, with a plan you
  approve first and a backup of everything it moves; see "Switching a clone project to
  the plugin" above.
- **Commands find the harness wherever it is installed.** Harness files are read as
  `${MM_HOME:-.claude}/...`: `.claude/` in a clone, the plugin's folder in a plugin
  install.
- **The plugin's hooks run on `python3`, or on `python` when that is Python 3**, and
  the `/on_board` self-check says so plainly when neither is there.

### How to upgrade

- **Staying on the clone:** `git -C .claude pull` in each project. That is all: the
  hook wiring has not changed since 8.0, so re-running `/bootstrap_to_custom_commands`
  is harmless but not needed. Coming from 7.x, also follow "Upgrading to 8.0" below.
- **Moving to the plugin:** install it (once per laptop), then type `/mm:migrate` in
  each clone project.
- **Zip installs:** re-extract the new zip over `.claude/`.

Plans already in progress carry on as they are, in either install.

## Upgrading to 8.0 (existing clone installs)

### What is new in 8.0

- **Cheaper reading agents.** The agents that mostly read and summarize (the
  investigator, the state-file garbage collector and the Jira agent) now run on
  Sonnet. The agents that write or judge harness changes stay on your session's model.
- **A status line.** Under the prompt: model and effort, a context bar that turns
  yellow then red as the session nears auto-compact, and the plan and session you are
  in -- including a note when a session's handback is waiting to be ingested.
- **Loop proposals.** When you keep asking the orchestrator for the same check, it may
  propose a `/loop` for it, with a stop condition and a time or pass limit. It never
  starts one without your yes.
- **Sessions tell the orchestrator they are done.** A finished session whose handback
  passes its checks asks you, then sends the orchestrator one "Handback ready" line; the
  orchestrator re-checks and ingests it. The next session still waits for your word.
  Extra work you ask for after that goes in a small addendum handback, ingested once on
  its own. If the orchestrator is closed, you tell it yourself, as before.
- **A code review every 5 sessions.** After every fifth session that merged code, the
  orchestrator starts Claude Code's built-in `/code-review` in the background, and runs
  one last review before the plan's PR. Findings are fixed in the next session or listed
  in the PR body.
- **Tests run in CI** on the harness repo itself (a tests-only GitHub Action; no secrets,
  no AI reviewer). This affects contributors, not your install.
- **A slimmer orchestrator.** Steps it rarely needs now load only when used, so each
  orchestrator session starts with less to read.

### How to upgrade

In each project with a clone install, with no harness session running:

1. `git -C .claude pull` -- updates the harness. Your `preferences.md`,
   `settings.json` and `CLAUDE.md` are not tracked, so the pull never touches them.
2. Re-run `/bootstrap_to_custom_commands` in a Claude Code session at the project root.
   **This step is required for the status line:** a plain pull ships the script but
   does not switch it on. Bootstrap adds it to `.claude/settings.json` -- unless you
   already have a status line (in that file, in `.claude/settings.local.json`, or in
   `~/.claude/settings.json`), which it keeps and reports as "existing status line kept".
   Nothing else in your settings changes.

Plans already in progress carry on as they are: their state files and handbacks stay
valid, and the new behaviour (status line, "Handback ready" messages, review cadence)
applies from the next orchestrator session after the upgrade. Session-to-orchestrator
messages need a recent Claude Code (tested on 2.1.347); without one, you tell the
orchestrator a session is done, as before. Zip installs: re-extract the new zip, then
step 2.

## Read more

`INSTALL.md` (in `harness/`) -- the plugin, clone and zip installs in detail, the owner-port recipe, and
upgrades. `harness/USER_MANUAL.md` -- the deep reference for every command,
procedure, and hook.
