---
name: migrate
description: One-time switch of a project from the .claude/ harness clone to the mm plugin. Shows the plan, asks, then removes the clone's hook wiring from .claude/settings.json, moves the clone's harness folders and its git folder into a dated backup inside .claude/, repoints the status line at the plugin's copy and rewrites old harness pointers in CLAUDE.md and preferences.md. Keeps preferences.md, settings, markers and your own files. Never deletes; safe to re-run.
---

**Harness folder.** Run `echo "${MM_HOME:-.claude}"` once before reading any harness file; wherever this file writes `${MM_HOME:-.claude}/`, read that printed folder (`.claude` in a clone, the plugin folder in a plugin install). This command itself runs the plugin's copy only: its folder is `${CLAUDE_PLUGIN_ROOT}`.

## Purpose

`/migrate` (`/mm:migrate`) switches ONE project that runs the harness as a git clone at
`.claude/` over to the plugin `mm`, which must already be installed. The per-project
files stay: `.claude/preferences.md`, `.claude/settings.json`,
`.claude/settings.local.json`, the session markers, root `CLAUDE.md`, `docs/`,
`context/`. Explain each step to the user in plain words; ask before anything moves.

All the file work is done by one tested script,
`${MM_HOME:-.claude}/harness/scripts/plugin_project.py` (`migrate`). It never deletes
anything, and a second run finds nothing to do.

## Step 1 -- This must be the plugin's copy

Run `echo "plugin=${CLAUDE_PLUGIN_ROOT} data=${CLAUDE_PLUGIN_DATA}"`.

- If `plugin=` is empty, this is the CLONE's own copy of the command (a clone's
  `.claude/commands/` wins the bare name `/migrate`). Tell the user, in one short
  paragraph: install the plugin first if they have not (`claude plugin marketplace add
  shaq1992/muscle-memory`, then `claude plugin install mm@muscle-memory`, in their own
  terminal), then type `/mm:migrate`. STOP.
- Otherwise go on.

## Step 2 -- Show the plan (writes nothing)

First find the interpreter the plugin's hooks use: run
`command -v python3 || { python -c 'import sys; sys.exit(sys.version_info[0] < 3)' && echo python; }`.
If it prints nothing, there is no Python 3: tell the user the plugin's hooks cannot
run on this machine until Python 3 is installed, and STOP. Otherwise use that name
(`python3` or `python`) for `<python>` in both commands below, in both places.

From the project root run:

```
<python> "${CLAUDE_PLUGIN_ROOT}/harness/scripts/plugin_project.py" migrate --plugin-root "${CLAUDE_PLUGIN_ROOT}" --plugin-data "${CLAUDE_PLUGIN_DATA}" --python <python>
```

If it prints
"Nothing to do", say the project is already on the plugin and STOP. If it prints
"Clean-up plan", an earlier run already switched the project and only its do-nothing
placeholders are left: say so, and on the user's yes run the same command with
`--apply`, then STOP. If it prints "Refused", show the reason and STOP.

Otherwise retell the plan in plain words, keeping its numbered steps:
1. a dated backup folder inside `.claude/` keeps a copy of every file that changes;
2. the harness hook lines come out of the settings (the plugin carries the hooks;
   while both are wired, the plugin's hooks stay silent);
3. the status line points at the plugin's copy (a personal status line is kept);
4. the clone's folders (`commands/`, `agents/`, `hooks/`, `harness/`), its git
   history (including any local commits) and its other files move into the backup,
   and any of the user's own files inside those folders stay where they are; under
   each moved hook's name a do-nothing placeholder stays in `.claude/hooks/`, so a
   hook Claude Code still runs from the old wiring cannot block; the plugin removes
   the placeholders in a later session (or a re-run of `/migrate` does);
5. old pointers in CLAUDE.md and preferences.md to files the plugin ships and this
   step moves (`.claude/harness/...` and the like) become `${MM_HOME:-.claude}/...`,
   which works in both installs; pointers to the project's own commands, agents or
   hooks stay as they are (show the listed lines).

## Step 3 -- Ask

Ask through AskUserQuestion: "Migrate this project to the plugin now?" with
"Migrate (Recommended)" (describe: moves, never deletes, about 20 seconds) and
"Not now". On "Not now", STOP with nothing changed.

## Step 4 -- Apply, as the LAST tool call of the turn

Run the same command with `--apply` added:

```
<python> "${CLAUDE_PLUGIN_ROOT}/harness/scripts/plugin_project.py" migrate --plugin-root "${CLAUDE_PLUGIN_ROOT}" --plugin-data "${CLAUDE_PLUGIN_DATA}" --python <python> --apply
```

It removes the hook wiring first, waits about 20 seconds so Claude Code reloads its
hook settings while the old hook files still exist, and only then moves the folders,
leaving the do-nothing placeholders behind, so no timing is relied on.
Make no further tool call after it. Report its result and tell the user:

- start a NEW session in this project: the plugin's commands, hooks, `$MM_HOME` and
  status line take over from the next session;
- the backup folder named in the output holds everything that moved; delete it by
  hand once the plugin works for them, or move items back to undo;
- `git -C .claude pull` no longer applies here: plugin updates come through
  `claude plugin update mm@muscle-memory`.
