# INSTALL.md -- Recipient Install Guide

How to get the portable workflow harness into your project. Three install paths, one
onboarding command. This guide is project-agnostic; the deep reference is
`harness/USER_MANUAL.md`, and the landing-page overview is the repo's `README.md`.

## Prerequisites

- A **git repository** at your project root (`git init` if new -- /on_board offers
  to do this).
- The **GitHub CLI** (`gh`), authenticated via `gh auth login` (interactive -- run it
  yourself in a terminal). Needed for the PR-based workflow, not for local work.
- **python3** (stdlib only, no packages). Powers the deterministic git guardrails.
  If it is missing, /on_board explains, asks permission, and installs it for you.

## Plugin install (recommended)

The harness ships as the Claude Code plugin `mm`, from the marketplace
`muscle-memory` that lives in the harness repo.

1. **Once per laptop**, in your own terminal:
   ```
   claude plugin marketplace add shaq1992/muscle-memory
   claude plugin install mm@muscle-memory
   ```
   (In a session: `/plugin marketplace add shaq1992/muscle-memory`, then
   `/plugin install mm@muscle-memory`.) The plugin is installed for your user, so
   every project sees it; its hooks stay silent in a project that has no
   `.claude/preferences.md`.
2. **Once per project**, open a Claude Code session at the project root and run:
   ```
   /on_board
   ```
   It detects the plugin tier and runs the plugin's setup script instead of
   `/bootstrap_to_custom_commands` (which, in a plugin install, only points you
   here). The script writes `.claude/preferences.md`, a root `CLAUDE.md`, `docs/`,
   `context/`, the `.gitignore` lines and `.claude/settings.json` -- the secret-file
   read blocks, the branch-delete allowance and a status line pointing at the
   plugin's copy (a status line of your own is kept). It never overwrites an
   existing file and adds no hook lines: the plugin carries the hooks. It refuses
   if the project still has a harness clone in `.claude/` (see "Switching a clone
   project to the plugin" below).
3. Start a **new session** in the project. The plugin's SessionStart hook sets
   `$MM_HOME` to the plugin's folder (commands read harness files through
   `${MM_HOME:-.claude}/...`), and the status line appears.

**Short names.** Commands keep their bare names (`/orchestrator`,
`/grill_and_implement`, `/on_board`, ...): type those. Agents are listed as `mm:<agent>` (for example
`mm:investigator`); the commands name both forms, so nothing changes for you.

**Updating.** Auto-update is off by default for this marketplace. To update:
```
claude plugin marketplace update muscle-memory
claude plugin update mm@muscle-memory
```
then start a new session. Only a release whose version number changed reaches you.
To have updates arrive on their own, run `/plugin`, open **Marketplaces**, select
`muscle-memory` and turn auto-update on.

**Blocked by policy.** Managed settings (set by an organization, also from claude.ai
by an org Owner) can block outside marketplaces and plugin loading; you then see a
"blocked by enterprise policy" message. Use the clone install below: it is not a
marketplace, and it keeps working.

## Switching a clone project to the plugin

A project with a clone install keeps working after you install the plugin: while the
clone's hooks are wired, the plugin's hooks stand down, so no hook runs twice, and a
new session shows a one-line notice suggesting the switch. To switch, open a session
at the project root and type `/mm:migrate` (a bare `/migrate` there reaches the
clone's copy, which only tells you to type `/mm:migrate`). It prints a plan and
writes nothing until you say yes. Then it:

1. copies every file it will change into `.claude/mm-clone-backup-<date>/originals/`;
2. removes the harness hook lines from `.claude/settings.json` and
   `.claude/settings.local.json` (your own hooks stay) and points the status line at
   the plugin's copy (your own status line is kept);
3. waits about 20 seconds, so Claude Code reloads its hook settings while the old
   hook files still exist;
4. moves the clone's `commands/`, `agents/`, `hooks/`, `harness/`, its `.git` (with
   any local commits) and its other tracked files into
   `.claude/mm-clone-backup-<date>/`; files of your own inside those folders stay. A
   do-nothing stand-in stays under each moved hook file's name in `.claude/hooks/`,
   so a hook Claude Code still runs from the old settings exits quietly instead of
   blocking; the plugin removes the stand-ins in a later session, once no clone
   wiring is left;
5. rewrites old harness pointers (`.claude/harness/...`, `.claude/commands/...` and
   the like) in `CLAUDE.md` and `.claude/preferences.md` to `${MM_HOME:-.claude}/...`,
   but only for files the plugin ships and this step moves; a pointer to your own
   command, agent or hook stays as it is.

`preferences.md`, the settings files, session markers, `CLAUDE.md`, `docs/` and
`context/` stay where they are. Nothing is deleted except the stand-ins; re-running
clears any stand-ins left, then finds nothing to do.
Start a **new session** afterwards. Delete the backup folder by hand once the plugin
works for you, or move items back out of it to undo. Updates then come from
`claude plugin update`, not `git pull`.

## Path A -- Clone install (works everywhere, including where the plugin is blocked)

1. At your project root:
   ```
   git clone <harness-repo-url> .claude
   ```
2. Open a Claude Code session at the project root and run:
   ```
   /on_board
   ```

That is the whole install. The clone's `.git` IS your versioning tier: full upstream
history, local commits (e.g. self-improver improvements) accumulate on your clone,
and upgrading is `git pull` in `.claude/` followed by re-running
`/bootstrap_to_custom_commands` (idempotent -- picks up any new wiring, overwrites
nothing of yours). There is no fork and no push story: a recipient's harness cannot
push (the push guard fails closed without the author-only `harness_push_remote` key).

The clone install keeps working next to the plugin, and it is the fallback where
managed settings block the plugin marketplace (see "Blocked by policy" above).

## Path B -- Zip install (no git, no repo access needed)

1. Get the curated archive (produced by `harness/scripts/make_portable_zip.sh`) and
   extract it at your project root. It must expand so the trees land at
   `.claude/harness/`, `.claude/commands/`, `.claude/agents/`, `.claude/hooks/`,
   with `INSTALL.md` (this file) at the archive root. If it double-nests
   (e.g. `harness_portable/.claude/...`), move `.claude/` up to the project root.
2. Open a Claude Code session at the project root and run:
   ```
   /on_board
   ```

The zip tier has no git inside `.claude/`: no history, and upgrading is re-extract a
newer zip over `.claude/` + re-run `/bootstrap_to_custom_commands`. The self-improver
still works, reporting old/new excerpts instead of git diffs.

## What /on_board does

The single funnel after any path: verifies the prerequisites above (with a
permission-gated python install offer if needed), detects your install tier
(`.claude/.git` present = clone, `.claude/harness/` without git = zip, neither but
the plugin present = plugin) and states its consequences, generates the per-project
scaffolding (through `/bootstrap_to_custom_commands` in a clone or zip install,
through the plugin's setup script in a plugin install), elicits your
`preferences.md` values, offers a guided (opt-in, never silent) CLAUDE.md fill,
gives a short tour, and ends with a self-check run of the guardrail test suite plus
"harness vX.Y installed".

## What you get vs. what you fill in

The harness is two layers, and the install respects the boundary:

- **You GET the portable law** -- `commands/`, `agents/`, `hooks/`, `harness/`
  (procedures, templates, scripts, tests). Tracked in the harness repo, shipped
  verbatim to every recipient, evolved upstream via the self-improver. You never
  need to edit these.
- **You FILL IN the per-project opinion** -- `.claude/preferences.md` and
  `.claude/settings.json` (generated from templates at install), plus your root
  `CLAUDE.md`. These are gitignored inside the harness repo, so they never travel
  with it and a `git pull` upgrade can never clobber them. They are edited only by
  you (with /on_board's help), never by the self-improvement loop.

## Same-machine porting and the owner-port recipe

Moving the harness to another project on a machine that already has it is just a
local git clone -- git itself preserves the capability, zero special tooling:

```
git clone /path/to/other-project/.claude .claude
```

Then run `/on_board` as usual.

**Owner-port recipe** (you are the harness owner carrying YOUR opinions to a new
project -- no /on_board needed):

1. `git clone /path/to/other-project/.claude .claude` at the new project root.
2. Manually copy your filled `preferences.md` into the new `.claude/` -- it is
   gitignored, so it never travels via git.
3. Run `/bootstrap_to_custom_commands`. It is idempotent: it detects your copied
   preferences.md and keeps it (the completion report says so), generating only the
   rest of the scaffolding.
4. Review the per-project keys in the copied file -- `interpreter`, `test_command`,
   `default_branch` / `protected_branch` -- they carry the OLD project's values and
   usually need updating.

## Upgrading

- **Plugin:** `claude plugin marketplace update muscle-memory`, then
  `claude plugin update mm@muscle-memory`, then a new session (see "Updating" above).
- **Clone tier:** `cd .claude && git pull`, then re-run
  `/bootstrap_to_custom_commands` (idempotent) to pick up any new wiring. Your
  preferences.md, settings.json, and CLAUDE.md are never overwritten.
- **Zip tier:** re-extract a newer zip over `.claude/`, then re-run
  `/bootstrap_to_custom_commands`.

**Upgrading to 8.1 (plugin).** 8.1 is the plugin release. A clone install upgrades
with `git -C .claude pull` alone: the hook wiring has not changed since 8.0, so the
bootstrap re-run is harmless but not needed. To move a clone project to the plugin
instead, install the plugin and type `/mm:migrate` there (see "Switching a clone
project to the plugin"). What is new in 8.1 is in `README.md` "Upgrading to 8.1".

**Upgrading to 8.0 (status line).** 8.0 ships a status line,
`.claude/hooks/statusline.py`. The re-run of `/bootstrap_to_custom_commands` above is
the whole upgrade step: it adds `statusLine` to `.claude/settings.json`, unless you
already have a status line (in that file, in `.claude/settings.local.json`, or in
`~/.claude/settings.json`), which it keeps and reports as "existing status line kept".
Without the re-run nothing changes: the script sits unused. What else is new in 8.0,
and how plans already in progress carry on, is in `README.md` "Upgrading to 8.0".

## What the zip contains vs. must NOT contain

**IN the zip:** the four portable trees under `.claude/` (`harness/`, `commands/`,
`agents/`, `hooks/`), plus `README.md` and `VERSION` at `.claude/`, plus `INSTALL.md`
at the archive root for immediate reading.

**OUT of the zip (and why):** `.claude/.git/` (the zip tier is the no-git tier); any
filled `preferences.md` or `settings.json` (another project's opinion and
machine-specific wiring -- bootstrap regenerates both); root `CLAUDE.md`, `docs/`,
`context/` (project-specific); `phase_closing.json`, `projects/`, `__pycache__`
(transient/local state); `.env` (secrets, never distributed).

Always produce the zip with `harness/scripts/make_portable_zip.sh` -- it stages an
explicit include list (it cannot leak per-project files), prunes transient state,
and roots the archive correctly.
