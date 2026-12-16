#!/usr/bin/env python3
"""Per-project setup and clone-to-plugin switch for the plugin `mm`
(plugin build B4, E058, E062, E063).

Two subcommands, both driven by a harness command that explains each step to
the user and asks before anything moves:

setup   (commands/on_board.md, plugin tier) -- the one-time per-project
        setup without a clone: .claude/preferences.md from the template, a
        starting CLAUDE.md from the skeleton, docs/ and context/, the ignore
        entries, and .claude/settings.json with the .env deny rules, the
        push-delete allow rule and a statusLine pointing at the status line
        copy in the plugin data folder. NO hook wiring: the plugin carries the
        hooks. Never overwrites preferences.md or CLAUDE.md. Refuses (exit 2)
        in a project that still holds a clone harness: that is /mm:migrate's.

migrate (commands/migrate.md) -- the one-time switch of a clone project:
        without --apply it prints the plan and writes nothing. With --apply:
          1. copies the files it will edit into the dated backup folder
             .claude/mm-clone-backup-<date>/originals/;
          2. removes the harness hook entries (".claude/hooks/<file>") from
             settings.json and settings.local.json, keeping the user's own;
          3. repoints a harness statusLine at the plugin data copy (a
             project statusLine that runs the clone copy is always repointed,
             whatever the user level has: its file is about to move);
          4. waits --settle-seconds while the old hook files still exist:
             Claude Code reloads hook settings a few seconds after a change
             (measured, session 16), and until then it still runs the old
             wiring, which would fail on a moved file;
          5. moves the clone's .git and its harness files (tracked by the
             clone, or shipped by the plugin root, plus __pycache__) into the
             backup folder, keeping the user's own files, preferences.md,
             settings.json, settings.local.json, markers and earlier backups;
             then leaves a do-nothing placeholder (hook_layout.PLACEHOLDER)
             under the name of each moved .claude/hooks/*.py, so old wiring
             still loaded exits 0 instead of blocking on a missing file;
          6. rewrites a harness pointer (.claude/harness/..., commands/,
             agents/, hooks/, VERSION) in CLAUDE.md and .claude/preferences.md
             to ${MM_HOME:-.claude}/... only when the plugin ships that path
             and it is not in .claude/ after the move; a pointer to a file the
             project keeps (its own command, agent or hook) is left alone.
        A re-run removes the placeholders once no clone wiring is left (so
        does the plugin's SessionStart hook in a later session). Never deletes
        anything else. After that a run finds nothing to do.

Exit codes: 0 done (or nothing to do), 2 refused (nothing written).
Stdlib only.
"""

import argparse
import datetime
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "hooks"))
import hook_layout  # noqa: E402

DOC_DIRS = (
    "docs/prds", "docs/multi_phase_plans", "docs/learnings", "docs/prompts",
    "docs/quick", "docs/orchestration", "docs/comms/incoming",
    "docs/comms/outgoing", "context",
)
IGNORE_ENTRIES = (".claude/", "CLAUDE.md", "docs/", "context/")
DENY_RULES = ("Read(.env)", "Read(./.env)", "Read(**/.env)")
ALLOW_RULES = ("Bash(git push origin --delete:*)",)

# Per-project files in .claude/ that migrate never moves.
KEEP_NAMES = ("preferences.md", "settings.json", "settings.local.json",
              "phase_closing.json")
KEEP_GLOBS = ("*_session.json", "mm-clone-backup-*")
BACKUP_PREFIX = "mm-clone-backup-"

# A statusLine the harness wrote: the clone copy, or a plugin data copy.
HARNESS_STATUSLINE_RE = re.compile(
    r"(\.claude[/\\]+hooks|[/\\]plugins[/\\]+data[/\\]+[^/\\\"']+)[/\\]+statusline\.py")
CLONE_STATUSLINE_RE = re.compile(r"\.claude[/\\]+hooks[/\\]+statusline\.py")
# A harness path token in prose: .claude/harness/..., not ${MM_HOME:-.claude}/,
# ~/.claude/ or .claude/preferences.md.
POINTER_RE = re.compile(
    r"(?<![\w$~/:.-])\.claude/((?:harness|commands|agents|hooks|VERSION)\b(?:/[\w.-]+)*)")
POINTER_FILES = ("CLAUDE.md", os.path.join(".claude", "preferences.md"))


class Refused(Exception):
    pass


# --------------------------------------------------------------------------
# small file helpers
# --------------------------------------------------------------------------

def read_json(path, missing=None):
    """Parsed JSON object, `missing` when the file is absent; Refused when it
    exists but is not a JSON object (never rewrite what we cannot read)."""
    if not os.path.exists(path):
        return missing
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise Refused("cannot read {0} as JSON ({1}); fix it by hand first".format(path, e))
    if not isinstance(data, dict):
        raise Refused("{0} is not a JSON object; fix it by hand first".format(path))
    return data


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".mm.", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def write_json(path, data):
    write_text(path, json.dumps(data, indent=2) + "\n")


def default_python():
    """The interpreter name the status line runs with, by the plugin hooks'
    rule: python3 when it is on PATH, else python when that is Python 3
    (code review 05, finding 3); python3 when neither is found."""
    if shutil.which("python3"):
        return "python3"
    python = shutil.which("python")
    if python:
        try:
            r = subprocess.run(
                [python, "-c", "import sys; sys.exit(sys.version_info[0] < 3)"],
                capture_output=True, timeout=10)
            if r.returncode == 0:
                return "python"
        except (OSError, subprocess.SubprocessError):
            pass
    return "python3"


def statusline_command(python, data_dir):
    target = os.path.join(data_dir, "statusline.py")
    return ('command -v {0} >/dev/null 2>&1 && exec {0} "{1}" || exit 0'
            .format(python, target))


def copy_statusline(plugin_root, data_dir):
    os.makedirs(data_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".statusline.", dir=data_dir)
    os.close(fd)
    try:
        shutil.copyfile(os.path.join(plugin_root, "hooks", "statusline.py"), tmp)
        os.replace(tmp, os.path.join(data_dir, "statusline.py"))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def default_user_settings():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude")
    return os.path.join(base, "settings.json")


def check_plugin(args):
    if not args.plugin_root or not os.path.isdir(args.plugin_root):
        raise Refused(
            "no plugin folder given: this is not the plugin's copy of the "
            "command. Install the plugin (mm@muscle-memory), then use /mm:"
            + args.command + ".")
    if not args.plugin_data:
        raise Refused("no plugin data folder given (${CLAUDE_PLUGIN_DATA}).")


# --------------------------------------------------------------------------
# status line (shared by setup and migrate)
# --------------------------------------------------------------------------

def statusline_owner(project, user_settings, loaded):
    """'user' when any settings file carries a statusLine the harness did not
    write (it always wins); else None."""
    sources = [loaded.get("settings.json"), loaded.get("settings.local.json"),
               read_json(user_settings)]
    for data in sources:
        if not isinstance(data, dict) or "statusLine" not in data:
            continue
        sl = data.get("statusLine")
        cmd = sl.get("command") if isinstance(sl, dict) else None
        if not (isinstance(cmd, str) and HARNESS_STATUSLINE_RE.search(cmd)):
            return "user"
    return None


def plan_statusline(loaded, owner, wanted, add_if_absent):
    """{settings file name: new statusLine} for the harness status line, and
    a one-line result."""
    if owner == "user":
        return {}, "existing status line kept"
    changes = {}
    present = False
    for name in hook_layout.SETTINGS_FILES:
        data = loaded.get(name)
        if not isinstance(data, dict) or "statusLine" not in data:
            continue
        present = True
        if data["statusLine"] != wanted:
            changes[name] = wanted
    if not present and add_if_absent:
        changes["settings.json"] = wanted
        return changes, "status line added"
    return changes, "status line refreshed" if changes else "status line already current"


# --------------------------------------------------------------------------
# setup
# --------------------------------------------------------------------------

def clone_present(project):
    claude = os.path.join(project, ".claude")
    if os.path.isdir(os.path.join(claude, "harness")):
        return True
    hooks = os.path.join(claude, "hooks")
    if os.path.isdir(hooks) and not hook_layout.only_placeholders(hooks):
        return True
    return bool(set(hook_layout.HARNESS_HOOK_FILES)
                & hook_layout.clone_wired_files(project))


def run_setup(args):
    check_plugin(args)
    project = os.path.abspath(args.project)
    claude = os.path.join(project, ".claude")
    if clone_present(project):
        raise Refused(
            "this project still has a harness clone in .claude/ (or settings "
            "that wire it). Switch it with /mm:migrate instead of setup.")
    loaded = {n: read_json(os.path.join(claude, n), {}) for n in hook_layout.SETTINGS_FILES}
    owner = statusline_owner(project, args.user_settings, loaded)
    report = []
    templates = os.path.join(args.plugin_root, "harness", "templates")

    prefs = os.path.join(claude, "preferences.md")
    if os.path.exists(prefs):
        report.append("preferences.md: existing preferences.md detected -- kept")
    else:
        os.makedirs(claude, exist_ok=True)
        shutil.copyfile(os.path.join(templates, "preferences_template.md"), prefs)
        report.append("preferences.md: created from the template")

    claude_md = os.path.join(project, "CLAUDE.md")
    if os.path.exists(claude_md):
        report.append("CLAUDE.md: already exists -- kept")
    else:
        with open(os.path.join(templates, "claude_md_skeleton.md"), encoding="utf-8") as f:
            skeleton = f.read()
        body = skeleton.split("\n---\n", 1)[1].lstrip("\n")
        write_text(claude_md, body)
        report.append("CLAUDE.md: created from the skeleton")

    made = [d for d in DOC_DIRS if not os.path.isdir(os.path.join(project, d))]
    for d in DOC_DIRS:
        os.makedirs(os.path.join(project, d), exist_ok=True)
    report.append("folders: created " + (", ".join(made) if made else "nothing (all present)"))

    gi = os.path.join(project, ".gitignore")
    text = ""
    if os.path.exists(gi):
        with open(gi, encoding="utf-8") as f:
            text = f.read()
    have = {ln.strip() for ln in text.split("\n")}
    missing = [e for e in IGNORE_ENTRIES if e not in have]
    if missing:
        if text and not text.endswith("\n"):
            text += "\n"
        write_text(gi, text + "\n".join(missing) + "\n")
        report.append(".gitignore: added " + ", ".join(missing))
    else:
        report.append(".gitignore: entries already present")

    settings = loaded["settings.json"]
    added = []
    perms = settings.setdefault("permissions", {})
    for key, rules in (("deny", DENY_RULES), ("allow", ALLOW_RULES)):
        lst = perms.setdefault(key, [])
        for rule in rules:
            if rule not in lst:
                lst.append(rule)
                added.append(rule)
    wanted = {"type": "command", "command": statusline_command(args.python, args.plugin_data)}
    changes, sl_result = plan_statusline(loaded, owner, wanted, add_if_absent=True)
    for name, value in changes.items():
        if name == "settings.json":
            settings["statusLine"] = value
        else:
            loaded[name]["statusLine"] = value
            write_json(os.path.join(claude, name), loaded[name])
    write_json(os.path.join(claude, "settings.json"), settings)
    report.append("settings.json: " + ("added " + ", ".join(added) if added
                                       else "permissions already present")
                  + "; no hook wiring (the plugin carries the hooks)")
    if owner != "user":
        copy_statusline(args.plugin_root, args.plugin_data)
    report.append("status line: " + sl_result)
    print("Plugin project setup done:")
    for line in report:
        print("- " + line)
    return 0


# --------------------------------------------------------------------------
# migrate
# --------------------------------------------------------------------------

def is_kept(name):
    return name in KEEP_NAMES or any(fnmatch.fnmatch(name, g) for g in KEEP_GLOBS)


def tracked_files(claude):
    if not os.path.isdir(os.path.join(claude, ".git")):
        return set()
    try:
        out = subprocess.run(["git", "-C", claude, "ls-files", "-z"],
                             capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return set()
    return {p for p in out.decode("utf-8", "replace").split("\0") if p}


def plan_moves(claude, plugin_root):
    """(moves, kept_user_files): relative paths under .claude/ to move whole,
    and the user's own files left in place inside harness folders."""
    tracked = tracked_files(claude)

    def harness_file(rel):
        parts = rel.split("/")
        if "__pycache__" in parts:
            return True
        return rel in tracked or os.path.isfile(os.path.join(plugin_root, rel))

    def classify(rel):
        """'all', 'none' or 'mixed' for a folder; collects moves/keeps."""
        full = os.path.join(claude, rel)
        if os.path.isfile(full) or os.path.islink(full):
            if hook_layout.is_placeholder(full):
                return "skip"
            return "all" if harness_file(rel) else "none"
        if os.path.basename(rel) == "__pycache__":
            return "all"
        kinds = {}
        for child in sorted(os.listdir(full)):
            kind = classify(rel + "/" + child)
            if kind != "skip":
                kinds[child] = kind
        values = set(kinds.values())
        if not values:
            if os.listdir(full):
                return "skip"  # migrate placeholders only
            return "all" if os.path.isdir(os.path.join(plugin_root, rel)) else "none"
        if values == {"all"}:
            return "all"
        if values == {"none"}:
            return "none"
        return ("mixed", kinds)

    moves, keeps = [], []

    def collect(rel, kind):
        if kind == "all":
            moves.append(rel)
        elif kind == "none":
            full = os.path.join(claude, rel)
            if os.path.isdir(full):
                for dirpath, _d, files in os.walk(full):
                    for f in files:
                        if hook_layout.is_placeholder(os.path.join(dirpath, f)):
                            continue
                        keeps.append(os.path.relpath(os.path.join(dirpath, f), claude)
                                     .replace(os.sep, "/"))
            else:
                keeps.append(rel)
        else:
            for child, k in kind[1].items():
                collect(rel + "/" + child, k)

    if not os.path.isdir(claude):
        return [], []
    for name in sorted(os.listdir(claude)):
        if is_kept(name):
            continue
        if name == ".git":
            moves.append(name)
            continue
        kind = classify(name)
        if kind in ("none", "skip"):
            continue  # a top-level entry of the user's own: not inside a harness tree
        collect(name, kind)
    return moves, keeps


def strip_clone_hooks(data):
    """(new settings, removed handler descriptions)."""
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return data, []
    removed = []
    new_hooks = {}
    for event, groups in hooks.items():
        if not isinstance(groups, list):
            new_hooks[event] = groups
            continue
        new_groups = []
        for group in groups:
            handlers = group.get("hooks") if isinstance(group, dict) else None
            if not isinstance(handlers, list):
                new_groups.append(group)
                continue
            keep = []
            for h in handlers:
                cmd = h.get("command") if isinstance(h, dict) else None
                files = hook_layout._WIRED_RE.findall(cmd) if isinstance(cmd, str) else []
                ours = [f for f in files if f in hook_layout.HARNESS_HOOK_FILES]
                if ours:
                    removed.append("{0}: {1}".format(event, ", ".join(ours)))
                else:
                    keep.append(h)
            if keep:
                g = dict(group)
                g["hooks"] = keep
                new_groups.append(g)
        if new_groups:
            new_hooks[event] = new_groups
    out = dict(data)
    if new_hooks:
        out["hooks"] = new_hooks
    else:
        out.pop("hooks", None)
    return out, removed


def plan_placeholders(claude, moves):
    """Names of the .claude/hooks/*.py files this run moves: each gets a
    do-nothing placeholder under the same name."""
    names = []
    hooks = os.path.join(claude, "hooks")
    for rel in moves:
        if rel == "hooks" and os.path.isdir(hooks):
            names.extend(n for n in sorted(os.listdir(hooks))
                         if n.endswith(".py") and os.path.isfile(os.path.join(hooks, n)))
        elif rel.startswith("hooks/") and rel.count("/") == 1 and rel.endswith(".py"):
            names.append(rel[len("hooks/"):])
    return sorted(set(names))


def plan_pointers(project, claude, plugin_root, moves):
    """{relative file: (old text, new text, [changed lines])}. A pointer is
    rewritten only when the plugin ships its path and the path is not in
    .claude/ after the move (moved now, or gone already)."""
    def gone_after(rel):
        if any(rel == m or rel.startswith(m + "/") for m in moves):
            return True
        return not os.path.lexists(os.path.join(claude, rel))

    def sub(m):
        token = m.group(1)
        rel = token.rstrip("./")
        if not rel:
            return m.group(0)
        if not (os.path.exists(os.path.join(plugin_root, rel)) and gone_after(rel)):
            return m.group(0)
        return "${MM_HOME:-.claude}/" + rel + token[len(rel):]

    out = {}
    for rel in POINTER_FILES:
        path = os.path.join(project, rel)
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", newline="") as f:
            old = f.read()
        new = POINTER_RE.sub(sub, old)
        if new != old:
            lines = [ln.strip() for ln in new.split("\n")
                     if ln not in old.split("\n")]
            out[rel] = (old, new, lines)
    return out


def backup_dir(claude, date):
    base = os.path.join(claude, BACKUP_PREFIX + date)
    if not os.path.exists(base):
        return base
    n = 2
    while os.path.exists("{0}-{1}".format(base, n)):
        n += 1
    return "{0}-{1}".format(base, n)


def run_migrate(args):
    check_plugin(args)
    project = os.path.abspath(args.project)
    claude = os.path.join(project, ".claude")
    loaded = {n: read_json(os.path.join(claude, n), None) for n in hook_layout.SETTINGS_FILES}

    new_settings, removed = {}, {}
    for name, data in loaded.items():
        if data is None:
            continue
        stripped, gone = strip_clone_hooks(data)
        if gone:
            new_settings[name] = stripped
            removed[name] = gone

    owner = statusline_owner(project, args.user_settings,
                             {k: v or {} for k, v in loaded.items()})
    wanted = {"type": "command", "command": statusline_command(args.python, args.plugin_data)}
    clone_statusline = False
    for data in loaded.values():
        sl = data.get("statusLine") if isinstance(data, dict) else None
        cmd = sl.get("command") if isinstance(sl, dict) else None
        if isinstance(cmd, str) and CLONE_STATUSLINE_RE.search(cmd):
            clone_statusline = True

    moves, keeps = plan_moves(claude, args.plugin_root)
    pointers = plan_pointers(project, claude, args.plugin_root, moves)
    placeholders = plan_placeholders(claude, moves)
    # Placeholders an earlier run left: removed only when this run finds no
    # clone wiring at all (wiring this run removes may still be loaded).
    stale = [os.path.basename(p) for p in hook_layout.placeholder_files(project)]
    remove_stale = bool(stale) and not removed

    if not (removed or clone_statusline or moves or pointers or stale):
        print("Nothing to do: this project has no harness clone left to migrate.")
        return 0
    if not (removed or clone_statusline or moves or pointers):
        # Only an earlier run's placeholders are left, and no wiring.
        print("Clean-up plan (writes nothing until --apply): remove the do-nothing "
              "placeholders an earlier migrate left in .claude/hooks/ ({0}); no "
              "clone wiring is left.".format(", ".join(stale)))
        if args.apply:
            gone = hook_layout.remove_placeholders(project)
            print("Removed: " + (", ".join(gone) if gone else "nothing"))
        return 0

    # Same owner rule as setup and bootstrap: a harness status line is
    # repointed (or added when there is none); a user's own is kept.
    sl_changes, _sl_result = plan_statusline(
        {k: v or {} for k, v in loaded.items()}, owner, wanted, add_if_absent=True)
    # A project statusLine that runs the clone copy is repointed whatever the
    # user level has: the file it runs moves into the backup (finding 1).
    for name, data in loaded.items():
        sl = data.get("statusLine") if isinstance(data, dict) else None
        cmd = sl.get("command") if isinstance(sl, dict) else None
        if isinstance(cmd, str) and CLONE_STATUSLINE_RE.search(cmd):
            sl_changes[name] = wanted

    date = args.date or datetime.date.today().isoformat()
    backup = backup_dir(claude, date)
    brel = os.path.relpath(backup, project).replace(os.sep, "/")

    print("Migration plan (writes nothing until --apply):")
    print("1. Back up into {0}/: the files below that change are copied to "
          "originals/ first; the moved files keep their paths.".format(brel))
    print("2. Remove the harness hook entries (the plugin carries the hooks):")
    if removed:
        for name, gone in removed.items():
            for g in gone:
                print("   - .claude/{0}: {1}".format(name, g))
    else:
        print("   - none wired")
    print("3. statusLine: " + (
        "repoint to {0}".format(wanted["command"]) if sl_changes
        else "existing status line kept" if owner == "user" else "no change"))
    print("4. Move the clone harness into the backup ({0} entries):".format(len(moves)))
    for rel in moves:
        print("   - .claude/" + rel)
    if keeps:
        print("   Your own files inside those folders stay where they are:")
        for rel in keeps:
            print("   - .claude/" + rel)
    print("   Kept in place: preferences.md, settings.json, settings.local.json, "
          "markers, earlier backups.")
    if placeholders:
        print("   A do-nothing placeholder stays under each moved hook's name in "
              ".claude/hooks/ ({0}), so old wiring still loaded cannot block; it "
              "is removed in a later session.".format(", ".join(placeholders)))
    if remove_stale:
        print("   Remove the do-nothing placeholders an earlier run left in "
              ".claude/hooks/ ({0}): no clone wiring is left.".format(", ".join(stale)))
    elif stale:
        print("   Keep the placeholders an earlier run left in .claude/hooks/ "
              "({0}) until a later run or session.".format(", ".join(stale)))
    print("5. Rewrite old harness pointers to files the plugin ships to "
          "${MM_HOME:-.claude}/... :")
    if pointers:
        for rel, (_o, _n, lines) in pointers.items():
            for ln in lines:
                print("   - {0}: {1}".format(rel, ln))
    else:
        print("   - none found")

    if not args.apply:
        return 0

    # 1. originals (no backup folder when a run only removes placeholders)
    orig = os.path.join(backup, "originals")
    for name in set(new_settings) | set(sl_changes):
        if os.path.exists(os.path.join(claude, name)):
            os.makedirs(orig, exist_ok=True)
            shutil.copy2(os.path.join(claude, name), os.path.join(orig, name))
    for rel in pointers:
        os.makedirs(orig, exist_ok=True)
        shutil.copy2(os.path.join(project, rel), os.path.join(orig, os.path.basename(rel)))
    # 2-3. settings
    for name in set(new_settings) | set(sl_changes):
        data = new_settings.get(name, loaded[name] or {})
        if name in sl_changes:
            data = dict(data)
            data["statusLine"] = sl_changes[name]
        write_json(os.path.join(claude, name), data)
    if sl_changes:
        copy_statusline(args.plugin_root, args.plugin_data)
    # 4. let Claude Code reload the hook settings before the old files go
    if removed and args.settle_seconds > 0:
        print("Waiting {0}s for Claude Code to reload the hook settings...".format(
            args.settle_seconds))
        sys.stdout.flush()
        time.sleep(args.settle_seconds)
    # 5. moves
    for rel in moves:
        dest = os.path.join(backup, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.rename(os.path.join(claude, rel), dest)
    for name in placeholders:
        write_text(os.path.join(claude, "hooks", name), hook_layout.PLACEHOLDER)
    # 6. pointers
    for rel, (_old, new, _lines) in pointers.items():
        write_text(os.path.join(project, rel), new)
    # placeholders from an earlier run, once no clone wiring is left
    if remove_stale:
        gone = hook_layout.remove_placeholders(project)
        if gone:
            print("Removed the placeholders an earlier run left: " + ", ".join(gone))
    if not os.path.isdir(backup):
        print("Done. Nothing else to migrate.")
        return 0
    print("Migration applied. Backup: {0}/. Start a new session so the plugin's "
          "commands, hooks and status line take over.".format(brel))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("setup", "migrate"):
        s = sub.add_parser(name)
        s.add_argument("--project", default=".")
        s.add_argument("--plugin-root", default="")
        s.add_argument("--plugin-data", default="")
        s.add_argument("--python", default=None)
        s.add_argument("--user-settings", default=None)
        if name == "migrate":
            s.add_argument("--apply", action="store_true")
            s.add_argument("--settle-seconds", type=int, default=20)
            s.add_argument("--date", default=None)
    args = p.parse_args(argv)
    if args.user_settings is None:
        args.user_settings = default_user_settings()
    if not args.python:
        args.python = default_python()
    try:
        return run_setup(args) if args.command == "setup" else run_migrate(args)
    except Refused as e:
        print("Refused, nothing changed: " + str(e))
        return 2


if __name__ == "__main__":
    sys.exit(main())
