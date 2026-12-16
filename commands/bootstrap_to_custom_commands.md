---
name: bootstrap_to_custom_commands
description: In-place install/upgrade step for the portable workflow harness. Generates the per-project scaffolding around the portable tree already present at .claude/ (from a git clone or an extracted zip): .claude/preferences.md from the single template, a root CLAUDE.md from the skeleton template, docs/ + context/ directories, .gitignore entries, and settings.json wired with the DETECTED python interpreter. Idempotent -- re-running refreshes wiring and NEVER overwrites an existing preferences.md or an existing CLAUDE.md. Recipients normally reach this through /on_board, which wraps it.
---

## Purpose

`/bootstrap_to_custom_commands` is the harness's install-only scaffolding step. It runs
IN PLACE, with no arguments: the portable harness trees are already sitting at the
project's `.claude/` -- put there by a `git clone` of the harness repo or by extracting
the curated distribution zip (see `.claude/harness/INSTALL.md`). Bootstrap's ONE job is
to generate the per-project scaffolding around that portable tree.

- **Install** (fresh project): generates every per-project file and directory listed
  below.
- **Upgrade** (re-run on a project that already has them): creates anything missing,
  skips anything present. The SAME steps serve both; every step is idempotent.

There is no cross-directory copy mode. Moving the harness between projects or machines
is done by git clone or by the zip -- see INSTALL.md's install paths and owner-port
recipe -- never by this command copying files across directories.

### The two-layer split (context for what this generates)

- **Portable law** (already present, NOT touched by bootstrap): `.claude/harness/`,
  `.claude/commands/`, `.claude/agents/`, `.claude/hooks/` -- tracked in the harness
  repo, shipped verbatim.
- **Per-project opinion** (what bootstrap GENERATES): `.claude/preferences.md`, root
  `CLAUDE.md`, `docs/` + `context/` directories, project `.gitignore` entries,
  `.claude/settings.json`. Gitignored inside the harness repo; edited only by the user.

## Execution steps (all idempotent -- safe to re-run)

### Step 0 -- Verify the portable tree is present

**Plugin install: stop and point.** This command is the CLONE and zip install's step:
it wires `.claude/hooks/` into settings.json, which a plugin install must not have
(both copies would fire). If `.claude/harness/` does not exist, run
`echo "plugin=${CLAUDE_PLUGIN_ROOT}"`; if it names a folder, this is the plugin `mm`:
say in one line "In a plugin install the per-project setup is /on_board -- run that
instead." and STOP, writing nothing.

Confirm all four portable trees exist: `.claude/harness/`, `.claude/commands/`,
`.claude/agents/`, `.claude/hooks/`. If any is missing, STOP and report which -- the
harness has not been cloned/extracted at the project root correctly (see INSTALL.md's
"Zip rooting" note). Do not generate scaffolding around a partial tree.

### Step 1 -- Detect the python interpreter

Detect the interpreter that will run the deterministic hooks, in this order:
`python3` -> `python` -> `py` (first hit of `command -v <name>` wins). Record the
detected name for Step 6.

If NONE is found: report it loudly -- the generated hooks will not fire until a python
interpreter exists (the hook commands fail open by design). Do NOT offer an install
here; the interpreter install flow (permission ask, per-OS blessed command, decline
warning) lives in /on_board, which runs its prerequisite step BEFORE invoking this
command. Continue scaffolding with `python3` as the written default so a later install
needs no rewiring.

### Step 2 -- Generate preferences.md from the single template

- If `.claude/preferences.md` does NOT exist, copy
  `.claude/harness/templates/preferences_template.md` to `.claude/preferences.md`
  verbatim.
- If it already exists, leave it byte-for-byte untouched -- NEVER overwrite a
  preferences file -- and the completion report MUST state:
  "existing preferences.md detected -- kept". (This is what makes the owner-port
  recipe in INSTALL.md safe: clone, copy your preferences.md in, run /bootstrap.)
- The template ships working git defaults (the machine-parseable key lines the
  guardrail hook reads), so the hook works before the user customizes anything.
  `harness_push_remote` is deliberately absent -- recipients never set it.
- Report: created-from-template / existing-detected-and-kept.

### Step 3 -- Generate root CLAUDE.md from the skeleton template

- If `<project root>/CLAUDE.md` already exists, do NOT overwrite it. Report
  "CLAUDE.md already exists -- skipped."
- Otherwise, read `.claude/harness/templates/claude_md_skeleton.md`, DROP the
  instruction preamble (everything above the `---` separator / the `# CLAUDE.md`
  marker line), and write the remaining skeleton body to `<project root>/CLAUDE.md`.
  The generated file is the thin protective skeleton with `[...]` placeholders the
  user then fills -- the deliberate anti-`/init`. Do NOT auto-fill placeholders from
  the filesystem (guided, user-confirmed filling is /on_board's CLAUDE.md assist).
- Report created-from-skeleton / skipped.

### Step 4 -- Create per-project directories

Create (idempotent) at the project root:
```
mkdir -p docs/prds docs/multi_phase_plans docs/learnings docs/prompts docs/quick
mkdir -p docs/orchestration
mkdir -p docs/comms/incoming docs/comms/outgoing
mkdir -p context
```
Report which were created and which already existed. Do NOT seed context/ files -- the
domain glossary/architecture/decisions are written by real sessions, not bootstrap.

### Step 5 -- .gitignore (all AI-facing scaffolding stays local)

Check `<project root>/.gitignore`. Ensure each of these entries is present (one per
line, append any missing, never duplicate; if the file is absent, create it):
```
.claude/
CLAUDE.md
docs/
context/
```
Report created / entries-appended / already-present.

### Step 6 -- settings.json (permissions + hook registration)

Target file: `.claude/settings.json`. Substitute the Step 1 detected interpreter for
BOTH `python3` occurrences in each hook command below and in the `statusLine` command
(the `command -v` guard and the `exec`) so registered hooks and the status line always
invoke an interpreter that exists on this machine.

- If it does NOT exist, create it with this content (shown with the `python3` default):
  ```json
  {
    "statusLine": {
      "type": "command",
      "command": "D=\"${CLAUDE_PROJECT_DIR:-.}\"; command -v python3 >/dev/null 2>&1 && exec python3 \"$D/.claude/hooks/statusline.py\" || exit 0"
    },
    "permissions": {
      "allow": [
        "Bash(git push origin --delete:*)"
      ],
      "deny": [
        "Read(.env)",
        "Read(./.env)",
        "Read(**/.env)"
      ]
    },
    "hooks": {
      "PreToolUse": [
        { "matcher": "Bash",
          "hooks": [ { "type": "command", "command": "D=\"${CLAUDE_PROJECT_DIR:-.}\"; command -v python3 >/dev/null 2>&1 && exec python3 \"$D/.claude/hooks/git_guardrails.py\" || exit 0" } ] },
        { "matcher": "Read|Edit|Grep|Bash",
          "hooks": [ { "type": "command", "command": "D=\"${CLAUDE_PROJECT_DIR:-.}\"; command -v python3 >/dev/null 2>&1 && exec python3 \"$D/.claude/hooks/protect_secrets.py\" || exit 0" } ] },
        { "matcher": "Edit|Write|NotebookEdit",
          "hooks": [ { "type": "command", "command": "D=\"${CLAUDE_PROJECT_DIR:-.}\"; command -v python3 >/dev/null 2>&1 && exec python3 \"$D/.claude/hooks/enforce_orchestrator_isolation.py\" || exit 0" } ] }
      ],
      "Stop": [
        { "hooks": [ { "type": "command", "command": "D=\"${CLAUDE_PROJECT_DIR:-.}\"; command -v python3 >/dev/null 2>&1 && exec python3 \"$D/.claude/hooks/enforce_phase_closing.py\" || exit 0" } ] },
        { "hooks": [ { "type": "command", "command": "D=\"${CLAUDE_PROJECT_DIR:-.}\"; command -v python3 >/dev/null 2>&1 && exec python3 \"$D/.claude/hooks/enforce_handback.py\" || exit 0" } ] },
        { "hooks": [ { "type": "command", "command": "D=\"${CLAUDE_PROJECT_DIR:-.}\"; command -v python3 >/dev/null 2>&1 && exec python3 \"$D/.claude/hooks/enforce_grill_handback.py\" || exit 0" } ] }
      ],
      "UserPromptSubmit": [
        { "hooks": [ { "type": "command", "command": "D=\"${CLAUDE_PROJECT_DIR:-.}\"; command -v python3 >/dev/null 2>&1 && exec python3 \"$D/.claude/hooks/arm_handback_marker.py\" || exit 0" } ] }
      ]
    }
  }
  ```
- The `Read|Edit|Grep|Bash` registration exists because `protect_secrets.py`
  deterministically denies reads of `.env`-family files (allowing `.env.example`),
  environment dumps, and recursive searches not scoped to tracked files or to
  plain-extension `--include` globs. The `Read(.env)` deny rules below do not cover Bash scripts or recursive grep; this
  hook does.
- The `UserPromptSubmit` registration exists because `arm_handback_marker.py`
  deterministically arms the handback marker that `enforce_handback.py` keys off.
- The third `Stop` registration exists because `enforce_grill_handback.py` enforces
  the orchestrated grilling session's handback (`commands/orchestrated_grill.md`,
  `harness/templates/grill_handback_schema.md`); unregistered, that hook is inert.
- If it DOES exist, parse it as JSON and MERGE idempotently: apply the status line
  rule below; add the seven hook
  registrations only if an equivalent entry is not already present (in particular,
  a re-run on a settings.json written before the `UserPromptSubmit`, the
  `enforce_grill_handback.py` `Stop` or the `protect_secrets.py` `PreToolUse` entry
  existed adds each missing entry without
  duplicating anything -- match on the hook script's filename); add each
  `permissions.deny` and `permissions.allow` rule only if absent (create the `allow`
  list if the file has none). Preserve every other existing key and every
  user-added entry (`skillOverrides`, extra allow/deny rules, etc.) untouched. Do
  not rewrite an existing hook command's interpreter -- an already-wired project
  keeps its wiring.
- **The status line** (`statusLine`, `hooks/statusline.py`): one or two rows under the
  prompt -- model and effort, a green / yellow / red context-fill bar, cache-hit share,
  session cost, git branch with `*` for uncommitted changes, and, while a plan is
  active, the plan name, session number and status plus a "handback waiting" flag
  (detection rules in the script's docstring). It reads only the JSON Claude Code
  pipes in and local files, never the network, and on any error prints a minimal
  line, never a traceback. A user's own status line always wins:
  - If a `statusLine` key already exists in `.claude/settings.json`,
    `.claude/settings.local.json` or the user's `~/.claude/settings.json`, and its
    `command` does NOT run `.claude/hooks/statusline.py`, leave every file's
    `statusLine` untouched and report "existing status line kept". (A project-level
    `statusLine` would hide the user's machine-wide one, so a user-level one counts
    too.)
  - Else, if the `statusLine` in `.claude/settings.json` runs
    `.claude/hooks/statusline.py`, it is the harness's own: replace it with the
    current form above (detected interpreter substituted) and report "status line
    refreshed".
  - Otherwise add it and report "status line added".
  Never write `statusLine` into `settings.local.json` or `~/.claude/settings.json`.
- The `.env` deny rules are load-bearing security invariants -- they must end up
  present.
- The `git push origin --delete` allow rule exists so the orchestrated per-work-unit
  close (git_strategy.md step 4: delete the work-unit branch, remote and local) can
  complete autonomously -- the auto-mode permission classifier otherwise flags the
  remote delete as destructive and blocks it. It is safe because the
  `git_guardrails.py` PreToolUse hook independently denies every push form that
  deletes the protected branch (`--delete main`, `-d`, `:main`, `refs/heads/main`),
  so the allowlist can never open a path to deleting main.
- Report: created-fresh (naming the interpreter written) / merged (list what was
  added) / already-complete -- plus the status line result (added / refreshed /
  existing status line kept).

### Step 7 -- Completion report

Report a summary:
- Whether this was a fresh install or an upgrade/no-op re-run.
- Detected interpreter (or "none found -- hooks inert until python is installed").
- preferences.md: created-from-template, or "existing preferences.md detected -- kept".
- CLAUDE.md: created-from-skeleton or skipped (already existed).
- Directories created; .gitignore result; settings.json result (including the status
  line: added / refreshed / existing status line kept).
- Next step: "Run /on_board for the guided setup (preferences elicitation, CLAUDE.md
  assist, tour, self-check) -- or, if you have already onboarded, fill in CLAUDE.md
  and .claude/preferences.md, then run /orchestrator <plan_name> to start your first
  piece of work."
