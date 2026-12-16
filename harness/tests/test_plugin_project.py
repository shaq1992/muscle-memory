"""Tests for harness/scripts/plugin_project.py (plugin build B4, E062, E063):
the plugin-mode per-project setup behind /on_board and the clone-to-plugin
switch behind /migrate.

Every project here is a temp folder. The plugin root is a small fake copy of
the files the script reads; the plugin data folder and the user-level settings
file are temp paths too, so nothing on this machine is touched.

Every case states the failure it prevents.

Stdlib-only (unittest); pytest collects these classes natively.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = HARNESS_ROOT / "harness" / "scripts" / "plugin_project.py"
HOOKS_DIR = HARNESS_ROOT / "hooks"
COMMANDS = HARNESS_ROOT / "commands"

sys.path.insert(0, str(HOOKS_DIR))
import hook_layout  # noqa: E402

DATE = "2026-12-16"
BACKUP = "mm-clone-backup-" + DATE

# Files the fake plugin root carries, copied from the source tree.
PLUGIN_FILES = [
    "harness/templates/preferences_template.md",
    "harness/templates/claude_md_skeleton.md",
    "hooks/statusline.py",
    "hooks/hook_layout.py",
    "hooks/git_guardrails.py",
    "harness/procedures/monitoring.md",
    "harness/tests/test_plugin_project.py",
    "commands/orchestrator.md",
    "commands/on_board.md",
    "VERSION",
]

CLONE_HOOK_CMD = ('D="${CLAUDE_PROJECT_DIR:-.}"; command -v python3 >/dev/null 2>&1 '
                  '&& exec python3 "$D/.claude/hooks/%s" || exit 0')
CLONE_STATUSLINE = {"type": "command", "command": CLONE_HOOK_CMD % "statusline.py"}
USER_HOOK = {"type": "command", "command": "echo mine"}


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   cwd=cwd, check=True, capture_output=True)


def all_files(root):
    out = set()
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            out.add(os.path.relpath(os.path.join(dirpath, f), root))
    return out


def snapshot(root):
    snap = {}
    for rel in all_files(root):
        with open(os.path.join(root, rel), "rb") as f:
            snap[rel] = f.read()
    return snap


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mm-plugin-project-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.plugin = self.tmp / "plugin"
        for rel in PLUGIN_FILES:
            dest = self.plugin / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HARNESS_ROOT / rel, dest)
        self.data = self.tmp / "data"
        self.user_settings = self.tmp / "home" / ".claude" / "settings.json"
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        self.claude = self.proj / ".claude"

    def run_script(self, *args, env=None):
        cmd = [sys.executable, str(SCRIPT), *args,
               "--project", str(self.proj),
               "--plugin-root", str(self.plugin),
               "--plugin-data", str(self.data),
               "--user-settings", str(self.user_settings)]
        return subprocess.run(cmd, capture_output=True, text=True, env=env)

    def setup(self):
        return self.run_script("setup")

    def migrate(self, apply=False, env=None):
        args = ["migrate", "--date", DATE]
        if apply:
            args += ["--apply", "--settle-seconds", "0"]
        return self.run_script(*args, env=env)

    def settings(self, name="settings.json"):
        return json.loads((self.claude / name).read_text(encoding="utf-8"))

    def write_settings(self, data, name="settings.json"):
        self.claude.mkdir(exist_ok=True)
        (self.claude / name).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def expected_statusline(self):
        return str(self.data / "statusline.py")


# --------------------------------------------------------------------------
# setup (plugin-mode /on_board)
# --------------------------------------------------------------------------

class Setup(Base):
    def test_fresh_project_gets_the_scaffolding(self):
        # Prevents: a plugin user left with no preferences.md, CLAUDE.md,
        # docs/ or context/ (no clone, so bootstrap cannot make them).
        r = self.setup()
        self.assertEqual(0, r.returncode, r.stderr + r.stdout)
        self.assertEqual(
            (self.plugin / "harness/templates/preferences_template.md").read_text(),
            (self.claude / "preferences.md").read_text())
        claude_md = (self.proj / "CLAUDE.md").read_text()
        self.assertTrue(claude_md.startswith("# CLAUDE.md\n"), claude_md[:80])
        self.assertNotIn("portable template", claude_md)
        for d in ("docs/prds", "docs/multi_phase_plans", "docs/learnings",
                  "docs/prompts", "docs/quick", "docs/orchestration",
                  "docs/comms/incoming", "docs/comms/outgoing", "context"):
            self.assertTrue((self.proj / d).is_dir(), d)
        lines = (self.proj / ".gitignore").read_text().split("\n")
        for entry in (".claude/", "CLAUDE.md", "docs/", "context/"):
            self.assertIn(entry, lines)

    def test_settings_point_statusline_at_data_copy_and_wire_no_hooks(self):
        # Prevents: hook wiring in a plugin project's settings.json, which
        # would fire every hook twice (E062), and a status line left unwired.
        self.setup()
        s = self.settings()
        self.assertNotIn("hooks", s)
        self.assertIn(self.expected_statusline(), s["statusLine"]["command"])
        self.assertNotIn(".claude/hooks", s["statusLine"]["command"])
        for rule in ("Read(.env)", "Read(./.env)", "Read(**/.env)"):
            self.assertIn(rule, s["permissions"]["deny"])
        self.assertIn("Bash(git push origin --delete:*)", s["permissions"]["allow"])

    def test_statusline_copied_into_data_folder(self):
        # Prevents: a status line pointing at a missing file on the very
        # first setup (the SessionStart copy stands down until preferences.md
        # exists, so it has not run yet).
        self.setup()
        self.assertEqual((HARNESS_ROOT / "hooks/statusline.py").read_bytes(),
                         (self.data / "statusline.py").read_bytes())

    def test_rerun_keeps_user_files_and_adds_no_duplicates(self):
        # Prevents: a re-run overwriting the user's filled preferences.md or
        # CLAUDE.md, or growing .gitignore and the permission lists.
        self.setup()
        (self.claude / "preferences.md").write_text("mine\n")
        (self.proj / "CLAUDE.md").write_text("my claude\n")
        r = self.setup()
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertEqual("mine\n", (self.claude / "preferences.md").read_text())
        self.assertEqual("my claude\n", (self.proj / "CLAUDE.md").read_text())
        lines = (self.proj / ".gitignore").read_text().split("\n")
        self.assertEqual(1, lines.count("docs/"))
        s = self.settings()
        self.assertEqual(1, s["permissions"]["deny"].count("Read(.env)"))
        self.assertIn("kept", r.stdout)

    def test_users_own_statusline_is_kept(self):
        # Prevents: setup clobbering a personal status line, in the project's
        # settings, its local settings, or the user's machine-wide settings.
        own = {"type": "command", "command": "my-line.sh"}
        for where in ("settings.json", "settings.local.json", "user"):
            with self.subTest(where=where):
                shutil.rmtree(self.claude, ignore_errors=True)
                if self.user_settings.exists():
                    self.user_settings.unlink()
                if where == "user":
                    self.user_settings.parent.mkdir(parents=True, exist_ok=True)
                    self.user_settings.write_text(json.dumps({"statusLine": own}))
                else:
                    self.write_settings({"statusLine": own}, where)
                r = self.setup()
                self.assertEqual(0, r.returncode, r.stderr)
                s = self.settings()
                if where == "settings.json":
                    self.assertEqual(own, s["statusLine"])
                else:
                    self.assertNotIn("statusLine", s)
                self.assertIn("existing status line kept", r.stdout)

    def test_other_settings_survive(self):
        # Prevents: setup dropping the user's own keys and hooks.
        self.write_settings({"skillOverrides": {"x": 1},
                             "hooks": {"Stop": [{"hooks": [USER_HOOK]}]},
                             "permissions": {"deny": ["Read(secret)"]}})
        self.setup()
        s = self.settings()
        self.assertEqual({"x": 1}, s["skillOverrides"])
        self.assertEqual([{"hooks": [USER_HOOK]}], s["hooks"]["Stop"])
        self.assertIn("Read(secret)", s["permissions"]["deny"])

    def test_refuses_in_a_clone_project(self):
        # Prevents: a half-plugin project where the clone trees shadow the
        # plugin's commands; the clone must go through /mm:migrate.
        (self.claude / "harness").mkdir(parents=True)
        before = snapshot(self.proj)
        r = self.setup()
        self.assertEqual(2, r.returncode)
        self.assertIn("migrate", r.stdout + r.stderr)
        self.assertEqual(before, snapshot(self.proj))

    def test_refuses_without_plugin_root(self):
        # Prevents: the clone's own copy of the command (where
        # ${CLAUDE_PLUGIN_ROOT} stays empty) running setup against nothing.
        r = subprocess.run([sys.executable, str(SCRIPT), "setup",
                            "--project", str(self.proj), "--plugin-root", "",
                            "--plugin-data", ""], capture_output=True, text=True)
        self.assertEqual(2, r.returncode)
        self.assertFalse(self.claude.exists())


# --------------------------------------------------------------------------
# migrate (/mm:migrate)
# --------------------------------------------------------------------------

class Migrate(Base):
    def setUp(self):
        super().setUp()
        c = self.claude
        files = {
            "commands/orchestrator.md": "clone orchestrator\n",
            "commands/on_board.md": "clone on_board\n",
            "agents/investigator.md": "agent\n",
            "hooks/git_guardrails.py": "# hook\n",
            "hooks/statusline.py": "# statusline\n",
            "harness/scripts/a.py": "# script\n",
            "README.md": "readme\n",
            "VERSION": "7.0\n",
            ".gitignore": "/settings.json\n/settings.local.json\n/preferences.md\n"
                          "/*_session.json\n/projects/\n__pycache__/\n",
        }
        for rel, text in files.items():
            (c / rel).parent.mkdir(parents=True, exist_ok=True)
            (c / rel).write_text(text)
        git(c, "init", "-q")
        git(c, "add", "-A")
        git(c, "commit", "-q", "-m", "clone")
        # Untracked, but harness-made or per-project.
        (c / "hooks/__pycache__").mkdir()
        (c / "hooks/__pycache__/git_guardrails.cpython-312.pyc").write_bytes(b"x")
        (c / "commands/my_own.md").write_text("my command\n")
        (c / "preferences.md").write_text(
            "user_name: me\n- suite: `python3 -m unittest discover .claude/harness/tests`\n"
            "- see `.claude/preferences.md` and ~/.claude/settings.json\n")
        (c / "handback_abc_session.json").write_text("{}")
        (c / "phase_closing.json").write_text("{}")
        (c / "projects").mkdir()
        (c / "projects/note.txt").write_text("keep\n")
        self.write_settings({
            "statusLine": CLONE_STATUSLINE,
            "permissions": {"deny": ["Read(.env)"]},
            "hooks": {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [
                        {"type": "command",
                         "command": CLONE_HOOK_CMD % "git_guardrails.py"}]},
                    {"matcher": "Bash", "hooks": [USER_HOOK]},
                ],
                "Stop": [{"hooks": [
                    {"type": "command",
                     "command": CLONE_HOOK_CMD % "enforce_handback.py"}]}],
            },
        })
        self.write_settings({"hooks": {"UserPromptSubmit": [{"hooks": [
            {"type": "command",
             "command": CLONE_HOOK_CMD % "arm_handback_marker.py"}]}]}},
            "settings.local.json")
        (self.proj / "CLAUDE.md").write_text(
            "# CLAUDE.md\n- read `.claude/harness/procedures/monitoring.md` and "
            "`.claude/preferences.md`\n- already `${MM_HOME:-.claude}/harness/x.md`\n"
            "- `git -C .claude pull`\n"
            "- before releasing read `.claude/commands/my_own.md`.\n"
            "- the plan driver is `.claude/commands/orchestrator.md`.\n")

    def test_plan_changes_nothing_and_lists_the_steps(self):
        # Prevents: moving or editing anything before the user said yes.
        before = snapshot(self.proj)
        r = self.migrate()
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertEqual(before, snapshot(self.proj))
        for word in ("git_guardrails.py", "commands", ".git", BACKUP,
                     "statusLine", "CLAUDE.md", "my_own.md"):
            self.assertIn(word, r.stdout)
        self.assertFalse(self.data.exists())

    def test_apply_removes_harness_hooks_and_keeps_user_hooks(self):
        # Prevents: plugin hooks standing down forever (clone wiring left
        # behind) or the user's own hooks being lost with ours.
        r = self.migrate(apply=True)
        self.assertEqual(0, r.returncode, r.stderr + r.stdout)
        s = self.settings()
        self.assertEqual({"PreToolUse": [{"matcher": "Bash", "hooks": [USER_HOOK]}]},
                         s["hooks"])
        self.assertNotIn("hooks", self.settings("settings.local.json"))
        self.assertEqual(set(), hook_layout.clone_wired_files(str(self.proj)))
        self.assertEqual(["Read(.env)"], s["permissions"]["deny"])

    def test_after_apply_a_plugin_hook_no_longer_stands_down(self):
        # Prevents: a migrated project where the plugin hooks still think a
        # clone is in charge, leaving it with no guardrails at all.
        self.migrate(apply=True)
        hook = self.plugin / "hooks" / "git_guardrails.py"
        hook.write_text("#\n")
        old = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        os.environ["CLAUDE_PLUGIN_ROOT"] = str(self.plugin)
        os.environ["CLAUDE_PROJECT_DIR"] = str(self.proj)
        self.assertFalse(hook_layout.stand_down(str(hook)))

    def test_apply_moves_trees_and_keeps_per_project_files(self):
        # Prevents: clone trees left in .claude/ shadowing the plugin's bare
        # command names (spike T2/F4), or per-project files moved away.
        self.migrate(apply=True)
        c, b = self.claude, self.claude / BACKUP
        for rel in ("commands/orchestrator.md", "agents", "hooks", "harness",
                    ".git", "README.md", "VERSION", ".gitignore",
                    "hooks/__pycache__"):
            self.assertTrue((b / rel).exists(), rel)
        for rel in ("agents", "harness", ".git", "README.md", "VERSION",
                    ".gitignore", "commands/orchestrator.md", "commands/on_board.md"):
            self.assertFalse((c / rel).exists(), rel)
        for f in (c / "hooks").iterdir():
            self.assertTrue(hook_layout.is_placeholder(str(f)), f.name)
        for rel in ("preferences.md", "settings.json", "settings.local.json",
                    "handback_abc_session.json", "phase_closing.json",
                    "projects/note.txt"):
            self.assertTrue((c / rel).exists(), rel)
        self.assertTrue((b / "originals/settings.json").exists())
        self.assertTrue((b / "originals/settings.local.json").exists())

    def test_users_own_command_stays_in_place(self):
        # Prevents: a user's own command in .claude/commands/ vanishing from
        # their command list because it sat next to the harness's.
        self.migrate(apply=True)
        self.assertEqual("my command\n",
                         (self.claude / "commands/my_own.md").read_text())
        self.assertFalse((self.claude / BACKUP / "commands/my_own.md").exists())

    def test_statusline_repointed_to_data_copy(self):
        # Prevents: a status line still running the moved clone copy (blank
        # status line after migrate).
        self.migrate(apply=True)
        cmd = self.settings()["statusLine"]["command"]
        self.assertIn(self.expected_statusline(), cmd)
        self.assertTrue((self.data / "statusline.py").exists())

    def test_statusline_added_when_the_clone_had_none(self):
        # Prevents: a clone project set up before the status line existed
        # ending its migration with no status line at all.
        s = self.settings()
        del s["statusLine"]
        self.write_settings(s)
        self.migrate(apply=True)
        self.assertIn(self.expected_statusline(),
                      self.settings()["statusLine"]["command"])

    def test_clone_statusline_repointed_even_with_user_statusline(self):
        # Prevents (code review 05, finding 1): a personal statusLine in
        # ~/.claude/settings.json making migrate keep the project's clone
        # statusLine, whose file then moves into the backup -- project
        # settings win, so every new session runs a missing status line.
        self.user_settings.parent.mkdir(parents=True)
        self.user_settings.write_text(json.dumps(
            {"statusLine": {"type": "command", "command": "my-line.sh"}}))
        plan = self.migrate()
        self.assertIn("statusLine: repoint", plan.stdout)
        self.migrate(apply=True)
        self.assertIn(self.expected_statusline(),
                      self.settings()["statusLine"]["command"])
        self.assertTrue((self.data / "statusline.py").exists())

    def test_users_own_statusline_kept(self):
        # Prevents: migrate clobbering a personal status line.
        s = self.settings()
        s["statusLine"] = {"type": "command", "command": "my-line.sh"}
        self.write_settings(s)
        self.migrate(apply=True)
        self.assertEqual("my-line.sh", self.settings()["statusLine"]["command"])

    def test_old_pointers_rewritten_with_originals_backed_up(self):
        # Prevents: armed pointers in CLAUDE.md and preferences.md pointing
        # at .claude/harness/..., which the move just emptied.
        orig_md = (self.proj / "CLAUDE.md").read_text()
        orig_prefs = (self.claude / "preferences.md").read_text()
        self.migrate(apply=True)
        md = (self.proj / "CLAUDE.md").read_text()
        self.assertIn("`${MM_HOME:-.claude}/harness/procedures/monitoring.md`", md)
        self.assertIn("`.claude/preferences.md`", md)
        self.assertIn("`${MM_HOME:-.claude}/harness/x.md`", md)
        self.assertNotIn("${MM_HOME:-${MM_HOME", md)
        self.assertIn("`git -C .claude pull`", md)
        prefs = (self.claude / "preferences.md").read_text()
        self.assertIn("discover ${MM_HOME:-.claude}/harness/tests", prefs)
        self.assertIn("`.claude/preferences.md` and ~/.claude/settings.json", prefs)
        b = self.claude / BACKUP / "originals"
        self.assertEqual(orig_md, (b / "CLAUDE.md").read_text())
        self.assertEqual(orig_prefs, (b / "preferences.md").read_text())

    def test_pointer_to_users_own_command_not_rewritten(self):
        # Prevents (code review 05, finding 4): a CLAUDE.md pointer to the
        # project's own command rewritten into the plugin folder, where the
        # file does not exist, so the model skips the user's procedure.
        plan = self.migrate()
        self.assertNotIn("my_own.md`.", plan.stdout.split("5. Rewrite")[1])
        self.migrate(apply=True)
        md = (self.proj / "CLAUDE.md").read_text()
        self.assertIn("read `.claude/commands/my_own.md`.", md)
        self.assertNotIn("${MM_HOME:-.claude}/commands/my_own.md", md)

    def test_pointer_to_moved_plugin_file_rewritten(self):
        # Prevents: fix 4 also dropping the rewrite of a pointer to a file the
        # plugin ships and migrate moves (it would point at an emptied path).
        plan = self.migrate()
        self.assertIn("${MM_HOME:-.claude}/commands/orchestrator.md",
                      plan.stdout)
        self.migrate(apply=True)
        md = (self.proj / "CLAUDE.md").read_text()
        self.assertIn("`${MM_HOME:-.claude}/commands/orchestrator.md`", md)

    def test_rerun_rewrites_leftover_pointer_to_already_moved_file(self):
        # Prevents: a pointer added back after the first run (or left by a
        # hand restore of CLAUDE.md) staying broken because the file it names
        # was moved by an earlier run, not this one.
        self.migrate(apply=True)
        self.migrate(apply=True)  # removes the placeholders
        (self.proj / "CLAUDE.md").write_text(
            "see `.claude/harness/procedures/monitoring.md` and "
            "`.claude/commands/my_own.md`\n")
        self.migrate(apply=True)
        md = (self.proj / "CLAUDE.md").read_text()
        self.assertIn("`${MM_HOME:-.claude}/harness/procedures/monitoring.md`", md)
        self.assertIn("`.claude/commands/my_own.md`", md)

    def test_apply_leaves_do_nothing_placeholders(self):
        # Prevents (code review 05, finding 5): a clone hook wiring Claude
        # Code still runs after the move (no reload yet, or a build that
        # keeps its startup snapshot) exiting 2 on a missing file and
        # blocking every tool call and stop.
        self.migrate(apply=True)
        c, b = self.claude, self.claude / BACKUP
        for name in ("git_guardrails.py", "statusline.py"):
            ph = c / "hooks" / name
            self.assertTrue(hook_layout.is_placeholder(str(ph)), name)
            self.assertNotEqual((b / "hooks" / name).read_text(), ph.read_text())
            r = subprocess.run(
                ["bash", "-c", CLONE_HOOK_CMD % name],
                input='{"tool_name": "Bash"}', capture_output=True, text=True,
                env=dict(os.environ, CLAUDE_PROJECT_DIR=str(self.proj)))
            self.assertEqual(0, r.returncode, r.stderr)
            self.assertEqual("", r.stdout)
        self.assertEqual("# hook\n", (b / "hooks/git_guardrails.py").read_text())
        self.assertFalse((c / "hooks/__pycache__").exists())

    def test_rerun_removes_placeholders_then_nothing_to_do(self):
        # Prevents: placeholders lingering forever, or being taken for clone
        # files and moved into a second backup.
        self.migrate(apply=True)
        plan = self.migrate()
        self.assertIn("placeholder", plan.stdout.lower())
        r = self.migrate(apply=True)
        self.assertEqual(0, r.returncode, r.stderr + r.stdout)
        self.assertFalse((self.claude / "hooks").exists())
        self.assertFalse((self.claude / (BACKUP + "-2")).exists())
        before = snapshot(self.proj)
        r = self.migrate(apply=True)
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("nothing to do", r.stdout.lower())
        self.assertEqual(before, snapshot(self.proj))

    def test_rerun_keeps_placeholders_while_clone_wiring_is_back(self):
        # Prevents: a placeholder removed while settings still wire the clone
        # hook (the wiring would then hit a missing file and block).
        self.migrate(apply=True)
        s = self.settings()
        s["hooks"] = {"Stop": [{"hooks": [
            {"type": "command", "command": CLONE_HOOK_CMD % "git_guardrails.py"}]}]}
        self.write_settings(s)
        self.migrate(apply=True)
        self.assertTrue(hook_layout.is_placeholder(
            str(self.claude / "hooks" / "git_guardrails.py")))
        self.assertNotIn("hooks", self.settings())

    def test_setup_not_refused_by_placeholders(self):
        # Prevents: /on_board's plugin setup calling a migrated project
        # "still a clone" because .claude/hooks/ holds placeholders.
        self.migrate(apply=True)
        r = self.setup()
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)

    def test_statusline_uses_python_when_python3_is_missing(self):
        # Prevents (code review 05, finding 3): migrate writing the status
        # line with python3 on a machine that only has python.
        bindir = self.tmp / "bin"
        bindir.mkdir()
        os.symlink(sys.executable, bindir / "python")
        os.symlink(shutil.which("git"), bindir / "git")
        env = dict(os.environ, PATH=str(bindir))
        self.migrate(apply=True, env=env)
        cmd = self.settings()["statusLine"]["command"]
        self.assertIn("exec python ", cmd)
        self.assertNotIn("python3", cmd)

    def test_nothing_is_deleted(self):
        # Prevents: data loss; migrate only moves and copies.
        before = all_files(self.proj)
        self.migrate(apply=True)
        after = all_files(self.proj)
        prefix = os.path.join(".claude", BACKUP) + os.sep
        for rel in before:
            moved = os.path.join(".claude", BACKUP,
                                 os.path.relpath(rel, ".claude"))
            self.assertTrue(rel in after or moved in after, rel)
        self.assertTrue(any(a.startswith(prefix) for a in after))

    def test_second_backup_same_day_gets_a_suffix(self):
        # Prevents: an apply writing into (and mixing with) an earlier backup.
        (self.claude / BACKUP).mkdir()
        self.migrate(apply=True)
        self.assertTrue((self.claude / (BACKUP + "-2") / "hooks").is_dir())

    def test_not_a_clone_project_is_nothing_to_do(self):
        # Prevents: migrate inventing work in a plugin-only project.
        shutil.rmtree(self.claude)
        (self.proj / "CLAUDE.md").unlink()
        self.setup()
        before = snapshot(self.proj)
        r = self.migrate(apply=True)
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("nothing to do", r.stdout.lower())
        self.assertEqual(before, snapshot(self.proj))

    def test_unreadable_settings_refuses(self):
        # Prevents: migrate rewriting a settings.json it could not parse,
        # losing the user's content.
        (self.claude / "settings.json").write_text("{not json")
        before = snapshot(self.proj)
        r = self.migrate(apply=True)
        self.assertEqual(2, r.returncode)
        self.assertEqual(before, snapshot(self.proj))


# --------------------------------------------------------------------------
# The commands that drive the script, and the clone path
# --------------------------------------------------------------------------

class Commands(unittest.TestCase):
    def read(self, name):
        return (COMMANDS / name).read_text(encoding="utf-8")

    def test_migrate_command_plans_then_asks_then_applies(self):
        # Prevents: a /migrate that moves files without showing the plan and
        # asking first, or a clone copy of it running with no plugin.
        text = self.read("migrate.md")
        self.assertIn("name: migrate\n", text)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}", text)
        self.assertIn("${CLAUDE_PLUGIN_DATA}", text)
        self.assertIn("/mm:migrate", text)
        for line in text.splitlines():
            if "plugin_project.py\" migrate" in line:
                self.assertIn("--python", line)
        plan = text.index("plugin_project.py\" migrate")
        ask = text.index("AskUserQuestion")
        apply = text.index("--python <python> --apply")
        self.assertLess(plan, ask)
        self.assertLess(ask, apply)

    def test_on_board_has_the_plugin_tier(self):
        # Prevents: /on_board in a plugin install failing at the clone-only
        # bootstrap, or losing its clone and zip tiers (E004).
        text = self.read("on_board.md")
        self.assertIn("`.claude/.git`", text)
        self.assertIn("zip tier", text)
        self.assertIn("plugin tier", text.lower())
        self.assertIn("plugin_project.py\" setup", text)
        self.assertIn("${CLAUDE_PLUGIN_DATA}", text)

    def test_on_board_plugin_selfcheck_confirms_interpreter(self):
        # Prevents (code review 05, finding 3): the plugin-tier self-check
        # passing with `python` and reporting "guardrails verified working"
        # while every plugin hook finds no interpreter and does nothing.
        text = self.read("on_board.md")
        step7 = text[text.index("## Step 7"):]
        self.assertIn("sys.version_info", step7)
        self.assertIn("no hook can run", step7)
        self.assertIn("never report the guardrails as working", step7)

    def test_on_board_clone_tier_does_not_look_for_the_plugin_root(self):
        # Prevents: a migrate hint that can never show. Live check (B5,
        # session D): in a clone project with the plugin installed, bare
        # /on_board runs the clone's copy, where ${CLAUDE_PLUGIN_ROOT} is
        # always empty, so "if it names a folder, suggest /mm:migrate" was
        # dead text. The plugin's SessionStart notice is what tells the user.
        text = self.read("on_board.md")
        tail = text[text.index("There is no posture question"):text.index("## Step 3")]
        self.assertNotIn("CLAUDE_PLUGIN_ROOT", tail)
        self.assertIn("/mm:migrate", tail)

    def test_bootstrap_stops_and_points_in_a_plugin_install(self):
        # Prevents: the clone bootstrap wiring .claude/hooks into a plugin
        # project's settings.json (double hooks, E062).
        text = self.read("bootstrap_to_custom_commands.md")
        step0 = text[text.index("### Step 0"):text.index("### Step 1")]
        self.assertIn("${CLAUDE_PLUGIN_ROOT}", step0)
        self.assertIn("/on_board", step0)


if __name__ == "__main__":
    unittest.main()
