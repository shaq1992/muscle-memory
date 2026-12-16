"""Where a harness hook is running from, and which project it serves.

Imported by every harness hook (stdlib only, no side effects on import).

The harness hooks ship in two layouts:

- CLONE: the harness is a git clone at <project>/.claude/ and the project's
  .claude/settings.json wires each hook as
  "$CLAUDE_PROJECT_DIR/.claude/hooks/<file>". The project is two folders above
  the hooks folder, exactly as before the plugin existed; nothing here changes
  that.
- PLUGIN: the harness is the Claude Code plugin `mm`, its hooks registered by
  hooks/hooks.json and run from the plugin cache. A hook is a PLUGIN COPY when
  CLAUDE_PLUGIN_ROOT is set and the hook file sits inside that folder. Its
  project is then CLAUDE_PROJECT_DIR (Claude Code sets it for every hook), else
  the process cwd (a hook runs with cwd = project). Markers and preferences.md
  live in <project>/.claude/; the hook's own harness/scripts imports stay
  relative to the hook file, because the plugin root keeps the same tree.

STAND-DOWN (plugin copies only; a clone copy never stands down):
1. a project without .claude/preferences.md is not a harness project, so at
   user scope every plugin hook stays silent there;
2. while the project's .claude/settings.json or settings.local.json still wires
   the clone copy of the SAME hook file (".claude/hooks/<file>"), the clone copy
   is in charge and the plugin copy exits silently. Claude Code runs a settings
   hook and a plugin hook both, with no dedup, so without this every hook would
   run twice until /mm:migrate removes the clone wiring.
"""

import json
import os
import re

# The hook files a clone's settings.json may wire (bootstrap Step 6, plus the
# SessionStart hook). session_start.py uses this to detect clone wiring.
HARNESS_HOOK_FILES = (
    "git_guardrails.py",
    "protect_secrets.py",
    "enforce_orchestrator_isolation.py",
    "enforce_phase_closing.py",
    "enforce_handback.py",
    "enforce_grill_handback.py",
    "arm_handback_marker.py",
    "session_start.py",
)

SETTINGS_FILES = ("settings.json", "settings.local.json")
_WIRED_RE = re.compile(r"\.claude[/\\]+hooks[/\\]+([A-Za-z0-9_.-]+\.py)")


def _inside(path, root):
    try:
        root = os.path.realpath(root)
        return os.path.commonpath([root, os.path.realpath(path)]) == root
    except ValueError:
        return False


def is_plugin_copy(hook_file):
    """True when hook_file runs from the plugin root CLAUDE_PLUGIN_ROOT."""
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if not isinstance(root, str) or not root.strip():
        return False
    return _inside(hook_file, root)


def project_dir(hook_file, clone_default):
    """The project this hook serves. A plugin copy: CLAUDE_PROJECT_DIR, else
    the cwd. A clone copy: clone_default, the value the hook computed from its
    own location before the plugin existed (returned untouched)."""
    if not is_plugin_copy(hook_file):
        return clone_default
    env_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    if isinstance(env_dir, str) and env_dir.strip():
        return os.path.abspath(env_dir)
    return os.getcwd()


def claude_dir(hook_file, clone_default):
    """The folder holding markers and preferences.md. A plugin copy:
    <project>/.claude. A clone copy: clone_default (the hook's own harness
    folder, as before), untouched."""
    if not is_plugin_copy(hook_file):
        return clone_default
    return os.path.join(project_dir(hook_file, None), ".claude")


def _commands(node):
    """Every string value under a "command" key, at any depth."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "command" and isinstance(value, str):
                yield value
            else:
                for c in _commands(value):
                    yield c
    elif isinstance(node, list):
        for item in node:
            for c in _commands(item):
                yield c


def clone_wired_files(project):
    """Hook file names the project's settings files wire as clone copies
    (".claude/hooks/<file>" in a hook command). Unreadable files count as
    wiring nothing."""
    wired = set()
    for name in SETTINGS_FILES:
        path = os.path.join(project, ".claude", name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for command in _commands(data.get("hooks")):
            wired.update(_WIRED_RE.findall(command))
    return wired


def has_preferences(project):
    return os.path.isfile(os.path.join(project, ".claude", "preferences.md"))


def stand_down(hook_file):
    """True when this copy must exit silently (see the module docstring).
    Never true for a clone copy; fails open to False on any surprise only
    after the preferences check, so a plugin copy in a non-harness project
    always stays silent."""
    if not is_plugin_copy(hook_file):
        return False
    project = project_dir(hook_file, None)
    if not has_preferences(project):
        return True
    try:
        return os.path.basename(hook_file) in clone_wired_files(project)
    except Exception:
        return False
