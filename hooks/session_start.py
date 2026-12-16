#!/usr/bin/env python3
"""SessionStart hook: hand the harness location to the session (plugin build
B2, E058, E062).

Registered by the plugin's hooks/hooks.json (every SessionStart source). What
it does, in order:

1. Stand-down (hook_layout): a plugin copy does nothing in a project without
   .claude/preferences.md, or while the project's settings wire the clone copy
   of this same file.
2. Clone detected: a plugin copy in a project whose settings still wire any
   clone harness hook (".claude/hooks/<file>") prints ONE line to the user,
   as the JSON "systemMessage" field, and does nothing else: the clone's
   hooks stay in charge and its commands keep the bare names, so MM_HOME must
   not point at the plugin.
3. Otherwise it appends "export MM_HOME=<harness root>" to CLAUDE_ENV_FILE,
   so every later Bash tool call can run "${MM_HOME:-.claude}/harness/...".
   The harness root is the folder holding this hooks/ folder: the plugin root
   for the plugin, .claude/ for a clone.
4. A plugin copy started fresh or resumed (source "startup" or "resume",
   never "clear" or "compact", which run inside a session that may still
   hold the old clone wiring) removes the do-nothing placeholders /mm:migrate
   left in .claude/hooks/, once no clone wiring is left
   (hook_layout.remove_placeholders; code review 05, finding 5).
5. A plugin copy also copies statusline.py to CLAUDE_PLUGIN_DATA/statusline.py
   (a path that survives plugin updates, refreshed every session); a plugin
   cannot ship a statusLine itself, so the project's settings point there.

Every error fails open: a session never fails to start because of this hook.
Stdlib only.
"""

import json
import os
import shlex
import shutil
import sys
import tempfile

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
HARNESS_DIR = os.path.dirname(HOOK_DIR)
sys.path.insert(0, HOOK_DIR)
import hook_layout  # noqa: E402

NOTICE = ("muscle-memory: harness clone detected in .claude/ -- the mm "
          "plugin's hooks stand down in this project until you run "
          "/mm:migrate.")


def _export_mm_home():
    env_file = os.environ.get("CLAUDE_ENV_FILE")
    if not env_file:
        return
    with open(env_file, "a", encoding="utf-8") as f:
        f.write("export MM_HOME={0}\n".format(shlex.quote(HARNESS_DIR)))


def _copy_statusline():
    data_dir = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not data_dir:
        return
    os.makedirs(data_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".statusline.", suffix=".tmp",
                               dir=data_dir)
    os.close(fd)
    try:
        shutil.copyfile(os.path.join(HOOK_DIR, "statusline.py"), tmp)
        os.replace(tmp, os.path.join(data_dir, "statusline.py"))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


FRESH_SOURCES = ("startup", "resume")


def _source(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data.get("source") if isinstance(data, dict) else None


def main():
    try:
        raw = sys.stdin.read()
    except (OSError, ValueError):
        raw = ""
    if hook_layout.stand_down(__file__):
        return
    plugin = hook_layout.is_plugin_copy(__file__)
    if plugin:
        project = hook_layout.project_dir(__file__, None)
        if set(hook_layout.HARNESS_HOOK_FILES) & hook_layout.clone_wired_files(
                project):
            print(json.dumps({"systemMessage": NOTICE}))
            return
    if plugin and _source(raw) in FRESH_SOURCES:
        try:
            hook_layout.remove_placeholders(project)
        except Exception:
            pass
    for step in ([_export_mm_home, _copy_statusline] if plugin
                 else [_export_mm_home]):
        try:
            step()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
