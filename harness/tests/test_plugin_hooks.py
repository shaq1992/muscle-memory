"""Tests for the harness hooks shipped inside the plugin `mm` (plugin build
B2, E063): hooks/hooks.json, the plugin layout, stand-down and silence.

Two layouts are exercised:

- CLONE: hooks at <proj>/.claude/hooks/, wired by the project's settings.json.
  The project is found from the hook's own location, exactly as before.
- PLUGIN: hooks at <plugin>/hooks/, outside the project, with
  CLAUDE_PLUGIN_ROOT=<plugin> and CLAUDE_PROJECT_DIR=<proj>. Markers and
  preferences.md live in <proj>/.claude/.

Every case states the failure it prevents.

Stdlib-only (unittest); pytest collects these classes natively.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parents[2]
HOOKS_DIR = HARNESS_ROOT / "hooks"
SCRIPTS_DIR = HARNESS_ROOT / "harness" / "scripts"
HOOKS_JSON = HOOKS_DIR / "hooks.json"
BOOTSTRAP_MD = HARNESS_ROOT / "commands" / "bootstrap_to_custom_commands.md"

SESSION = "unittest-plugin-hooks-session"

# The registrations bootstrap Step 6 writes, plus the plugin's SessionStart.
HOOK_FILES = (
    "git_guardrails.py",
    "protect_secrets.py",
    "enforce_orchestrator_isolation.py",
    "enforce_phase_closing.py",
    "enforce_handback.py",
    "enforce_grill_handback.py",
    "arm_handback_marker.py",
    "session_start.py",
)

PREFERENCES = (
    "# Preferences (test fixture)\n\n"
    "default_branch: release\n"
    "protected_branch: release\n"
    "integration_branch_prefix: integration/\n"
)

ORCH_BLOCK_PROMPT = (
    "# example-plan session 03 prompt\n\n/grill_and_implement\n\n"
    "Do the work.\n\n"
    "## Orchestration\n\n"
    "- **State file:** docs/orchestration/example-plan_state.md\n"
    "- **Handback:** docs/orchestration/example-plan/handbacks/03.md\n"
    "- **Branch:** example-plan-session-03\n"
    "- **Accumulation branch:** integration/example-plan\n"
    "- **Rows this session must obey:**\n"
)

_CMD_RE = re.compile(r"[\"']?\$\{?CLAUDE_PLUGIN_ROOT\}?[\"']?/hooks/([A-Za-z0-9_]+\.py)")
# Every plugin hook command: python3, else a `python` that is Python 3, else
# silent (code review 05, finding 3).
HOOK_CMD = ('if command -v python3 >/dev/null 2>&1; then exec python3 "{0}"; '
            'elif command -v python >/dev/null 2>&1 && python -c '
            "'import sys; sys.exit(sys.version_info[0] < 3)' >/dev/null 2>&1; "
            'then exec python "{0}"; fi; exit 0')
_BOOT_FILE_RE = re.compile(r"\.claude/hooks/([A-Za-z0-9_]+\.py)")


def _scrubbed_env(**extra):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("CLAUDE_") and k != "MM_HOME"}
    env.update({k: str(v) for k, v in extra.items()})
    return env


def _registrations(hooks_block, file_re):
    """{(event, matcher, file)} from a settings/hooks.json 'hooks' object."""
    out = set()
    for event, groups in hooks_block.items():
        for group in groups:
            matcher = group.get("matcher", "")
            for hook in group.get("hooks", []):
                m = file_re.search(hook.get("command", ""))
                out.add((event, matcher, m.group(1) if m else None))
    return out


def _bootstrap_settings():
    text = BOOTSTRAP_MD.read_text(encoding="utf-8")
    step6 = text[text.index("### Step 6"):]
    block = step6[step6.index("```json") + len("```json"):]
    block = block[:block.index("```")]
    return json.loads(block)


def hook_layout_text():
    sys.path.insert(0, str(HOOKS_DIR))
    try:
        import hook_layout
    finally:
        sys.path.pop(0)
    return hook_layout.PLACEHOLDER


class HooksJsonTest(unittest.TestCase):
    def test_hooks_json_matches_bootstrap(self):
        # Prevents: a plugin install silently missing a guardrail the clone
        # wires, or wiring it to the wrong tools, because hooks.json drifted
        # from bootstrap Step 6.
        plugin = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
        self.assertIn("hooks", plugin, "hooks.json needs the top-level 'hooks' key")
        got = _registrations(plugin["hooks"], _CMD_RE)
        want = _registrations(_bootstrap_settings()["hooks"], _BOOT_FILE_RE)
        want.add(("SessionStart", "", "session_start.py"))
        self.assertEqual(want, got)

    def commands(self):
        plugin = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
        for groups in plugin["hooks"].values():
            for group in groups:
                for hook in group["hooks"]:
                    yield hook

    def test_every_command_runs_plugin_copy_behind_python_guard(self):
        # Prevents: a hook that fails the session where no Python 3 is
        # found, or runs a clone copy from the plugin's registration.
        for hook in self.commands():
            cmd = hook["command"]
            self.assertEqual("command", hook.get("type"))
            m = _CMD_RE.search(cmd)
            self.assertTrue((HOOKS_DIR / m.group(1)).is_file(), cmd)
            self.assertEqual(
                HOOK_CMD.format("${CLAUDE_PLUGIN_ROOT}/hooks/" + m.group(1)), cmd)

    def run_with_path(self, bindir):
        """Run every hooks.json command against a fake plugin root whose hook
        files print 'ran', with PATH holding only `bindir`."""
        tmp = Path(tempfile.mkdtemp(prefix="mm-hookcmd-"))
        self.addCleanup(shutil.rmtree, str(tmp), ignore_errors=True)
        (tmp / "hooks").mkdir()
        results = []
        for hook in self.commands():
            name = _CMD_RE.search(hook["command"]).group(1)
            (tmp / "hooks" / name).write_text(
                "import sys\nsys.stdout.write('ran')\n", encoding="utf-8")
            r = subprocess.run(
                ["/bin/bash", "-c", hook["command"]], input="{}",
                capture_output=True, text=True, timeout=30,
                env={"PATH": str(bindir), "CLAUDE_PLUGIN_ROOT": str(tmp)})
            results.append((name, r))
        return results

    def bindir(self, **names):
        d = Path(tempfile.mkdtemp(prefix="mm-bin-"))
        self.addCleanup(shutil.rmtree, str(d), ignore_errors=True)
        for name, target in names.items():
            if target is None:
                (d / name).write_text(
                    "#!/bin/sh\n[ \"$1\" = -c ] && exit 1\necho ran-py2\n")
                (d / name).chmod(0o755)
            else:
                os.symlink(target, str(d / name))
        return d

    def test_hook_command_runs_with_python3(self):
        # Prevents: the fallback breaking the ordinary python3 machine.
        for name, r in self.run_with_path(self.bindir(python3=sys.executable)):
            self.assertEqual((0, "ran"), (r.returncode, r.stdout), name + r.stderr)

    def test_hook_command_falls_back_to_python3_only_python(self):
        # Prevents (code review 05, finding 3): every guardrail silently off
        # on a machine whose only interpreter is `python` (Python 3).
        for name, r in self.run_with_path(self.bindir(python=sys.executable)):
            self.assertEqual((0, "ran"), (r.returncode, r.stdout), name + r.stderr)

    def test_hook_command_silent_with_python2_only(self):
        # Prevents: a Python 2 `python` running (and crashing) every hook.
        for name, r in self.run_with_path(self.bindir(python=None)):
            self.assertEqual((0, ""), (r.returncode, r.stdout), name + r.stderr)

    def test_hook_command_silent_without_python(self):
        # Prevents: a machine with no Python failing every tool call.
        for name, r in self.run_with_path(self.bindir()):
            self.assertEqual((0, ""), (r.returncode, r.stdout), name + r.stderr)


class LayoutEnv(unittest.TestCase):
    """A temp plugin root (a copy of hooks/ and harness/scripts/) and a temp
    project with .claude/preferences.md."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = Path(self._tmpdir.name)
        self.plugin = self.tmp / "plugin"
        shutil.copytree(str(HOOKS_DIR), str(self.plugin / "hooks"))
        shutil.copytree(str(SCRIPTS_DIR), str(self.plugin / "harness" / "scripts"))
        self.proj = self.tmp / "proj"
        self.claude_dir = self.proj / ".claude"
        self.claude_dir.mkdir(parents=True)
        self.prefs = self.claude_dir / "preferences.md"
        self.prefs.write_text(PREFERENCES, encoding="utf-8")
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.data = self.tmp / "plugin-data"

    def plugin_env(self, **extra):
        return _scrubbed_env(CLAUDE_PLUGIN_ROOT=self.plugin,
                             CLAUDE_PROJECT_DIR=self.proj,
                             HOME=self.home, USERPROFILE=self.home, **extra)

    def run_hook(self, hook_file, payload, env=None, cwd=None, args=()):
        return subprocess.run(
            [sys.executable, str(hook_file)] + list(args),
            input=json.dumps(payload), capture_output=True, text=True,
            timeout=30, cwd=str(cwd or self.proj),
            env=env if env is not None else self.plugin_env())

    def plugin_hook(self, name):
        return self.plugin / "hooks" / name

    def wire_clone(self, *names, settings="settings.json"):
        hooks = {"Stop": [{"hooks": [{
            "type": "command",
            "command": 'D="${{CLAUDE_PROJECT_DIR:-.}}"; command -v python3 '
                       '>/dev/null 2>&1 && exec python3 "$D/.claude/hooks/{0}" '
                       '|| exit 0'.format(n)}]} for n in names]}
        (self.claude_dir / settings).write_text(
            json.dumps({"hooks": hooks}), encoding="utf-8")

    # -- would-act scenarios: payloads that make each hook block or deny ----

    def arm_handback_marker(self, plan="example-plan", session_number=7):
        path = self.claude_dir / "handback_{0}_session.json".format(SESSION)
        path.write_text(json.dumps({
            "session_id": SESSION, "plan_name": plan,
            "session_number": session_number,
            "handback_path": "docs/orchestration/{0}/handbacks/{1:02d}.md"
                             .format(plan, session_number)}), encoding="utf-8")
        return path

    def arm_grill_marker(self):
        path = self.claude_dir / "grill_handback_{0}_session.json".format(SESSION)
        path.write_text(json.dumps({
            "session_id": SESSION, "plan_name": "example-plan",
            "session_number": 7,
            "handback_path": "docs/orchestration/example-plan/handbacks/07.md",
            "requirements_doc_path": "docs/orchestration/example-plan/"
                                     "requirements/07.md"}), encoding="utf-8")
        return path

    def arm_phase_marker(self):
        path = self.claude_dir / "phase_closing.json"
        path.write_text(json.dumps({
            "session_id": SESSION, "plan_name": "example-plan", "phase": 3,
            "learnings_path": "docs/learnings/x_learnings.md"}), encoding="utf-8")
        return path

    def arm_orchestrator_marker(self):
        path = self.claude_dir / "orchestrator_example-plan_session.json"
        path.write_text(json.dumps({
            "session_id": SESSION, "plan_name": "example-plan",
            "state_path": "docs/orchestration/example-plan_state.md"}),
            encoding="utf-8")
        return path

    def scenario(self, name):
        """(payload, armer) making hook `name` block or deny in this project."""
        stop = {"session_id": SESSION, "hook_event_name": "Stop",
                "cwd": str(self.proj)}
        if name == "enforce_handback.py":
            return stop, self.arm_handback_marker
        if name == "enforce_grill_handback.py":
            return stop, self.arm_grill_marker
        if name == "enforce_phase_closing.py":
            return stop, self.arm_phase_marker
        if name == "enforce_orchestrator_isolation.py":
            return ({"session_id": SESSION, "tool_name": "Write",
                     "tool_input": {"file_path": str(self.proj / "src" / "x.py")},
                     "cwd": str(self.proj)}, self.arm_orchestrator_marker)
        if name == "git_guardrails.py":
            # cwd outside any project: only CLAUDE_PROJECT_DIR names the
            # protected branch 'release'.
            elsewhere = self.tmp / "elsewhere"
            elsewhere.mkdir(exist_ok=True)
            return ({"session_id": SESSION, "tool_name": "Bash",
                     "tool_input": {"command": "git push origin release"},
                     "cwd": str(elsewhere)}, lambda: None)
        if name == "protect_secrets.py":
            return ({"session_id": SESSION, "tool_name": "Read",
                     "tool_input": {"file_path": str(self.proj / ".env")},
                     "cwd": str(self.proj)}, lambda: None)
        raise KeyError(name)

    def assert_acts(self, result):
        self.assertEqual(0, result.returncode, result.stderr)
        out = json.loads(result.stdout) if result.stdout.strip() else {}
        acted = (out.get("decision") == "block" or out.get(
            "hookSpecificOutput", {}).get("permissionDecision") == "deny")
        self.assertTrue(acted, "expected a block or deny; got {0!r} {1!r}"
                        .format(result.stdout, result.stderr))

    def assert_silent(self, result):
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stdout.strip())
        self.assertNotIn("Traceback", result.stderr)


ACTING_HOOKS = (
    "enforce_handback.py",
    "enforce_grill_handback.py",
    "enforce_phase_closing.py",
    "enforce_orchestrator_isolation.py",
    "git_guardrails.py",
    "protect_secrets.py",
)


class PluginLayoutTest(LayoutEnv):
    def test_plugin_copies_find_the_project(self):
        # Prevents: a plugin copy looking for its markers or preferences
        # inside the plugin cache, finding none and silently allowing what it
        # must block.
        for name in ACTING_HOOKS:
            with self.subTest(hook=name):
                payload, arm = self.scenario(name)
                arm()
                self.assert_acts(self.run_hook(self.plugin_hook(name), payload))

    def test_plugin_arm_writes_marker_into_project(self):
        # Prevents: the arming hook writing its marker inside the plugin
        # folder, where enforce_handback never looks.
        prompt = self.proj / "docs" / "prompts" / "p.md"
        prompt.parent.mkdir(parents=True)
        prompt.write_text(ORCH_BLOCK_PROMPT, encoding="utf-8")
        r = self.run_hook(self.plugin_hook("arm_handback_marker.py"), {
            "session_id": SESSION, "cwd": str(self.proj),
            "prompt": "@docs/prompts/p.md"})
        self.assert_silent(r)
        marker = self.claude_dir / "handback_{0}_session.json".format(SESSION)
        self.assertTrue(marker.is_file(), "marker not written into the project")
        self.assertEqual([], [p.name for p in self.plugin.rglob("*_session.json")])
        self.assertEqual("03", json.loads(marker.read_text())["session_number"])


class CloneLayoutTest(LayoutEnv):
    def setUp(self):
        super(CloneLayoutTest, self).setUp()
        shutil.copytree(str(HOOKS_DIR), str(self.claude_dir / "hooks"))
        shutil.copytree(str(SCRIPTS_DIR),
                        str(self.claude_dir / "harness" / "scripts"))
        self.wire_clone(*HOOK_FILES)
        # A second, foreign project the env vars point at.
        self.other = self.tmp / "other"
        (self.other / ".claude").mkdir(parents=True)

    def clone_hook(self, name):
        return self.claude_dir / "hooks" / name

    def test_clone_copy_acts_with_its_own_wiring(self):
        # Prevents: a clone copy standing itself down because its own
        # settings.json wires it (stand-down is for plugin copies only).
        for name in ACTING_HOOKS:
            with self.subTest(hook=name):
                payload, arm = self.scenario(name)
                if name == "git_guardrails.py":
                    payload["cwd"] = str(self.proj)
                    payload["tool_input"]["command"] = "git push origin release"
                arm()
                self.assert_acts(self.run_hook(
                    self.clone_hook(name), payload,
                    env=_scrubbed_env(CLAUDE_PROJECT_DIR=self.proj,
                                      HOME=self.home)))

    def test_clone_copy_ignores_foreign_env(self):
        # Prevents: a clone hook following a stray CLAUDE_PROJECT_DIR or
        # CLAUDE_PLUGIN_ROOT and reading another project's markers.
        payload, arm = self.scenario("enforce_handback.py")
        arm()
        env = _scrubbed_env(CLAUDE_PROJECT_DIR=self.other,
                            CLAUDE_PLUGIN_ROOT=self.plugin, HOME=self.home)
        self.assert_acts(self.run_hook(
            self.clone_hook("enforce_handback.py"), payload, env=env,
            cwd=self.other))
        # And the clone arming hook still writes beside itself.
        prompt = self.proj / "docs" / "prompts" / "p.md"
        prompt.parent.mkdir(parents=True)
        prompt.write_text(ORCH_BLOCK_PROMPT, encoding="utf-8")
        self.run_hook(self.clone_hook("arm_handback_marker.py"), {
            "session_id": "s2", "cwd": str(self.proj),
            "prompt": "@{0}".format(prompt)}, env=env, cwd=self.other)
        self.assertTrue((self.claude_dir / "handback_s2_session.json").is_file())
        self.assertFalse((self.other / ".claude" /
                          "handback_s2_session.json").exists())


class StandDownTest(LayoutEnv):
    def test_plugin_copy_stands_down_when_clone_wired(self):
        # Prevents: the same hook running twice (a settings.json hook and a
        # plugin hook both fire, no dedup): double blocks, double markers.
        for name in ACTING_HOOKS:
            with self.subTest(hook=name):
                self.wire_clone(name)
                payload, arm = self.scenario(name)
                arm()
                self.assert_silent(self.run_hook(self.plugin_hook(name), payload))

    def test_stand_down_reads_settings_local_too(self):
        # Prevents: a clone hook wired in settings.local.json running twice.
        self.wire_clone("enforce_handback.py", settings="settings.local.json")
        payload, arm = self.scenario("enforce_handback.py")
        arm()
        self.assert_silent(self.run_hook(
            self.plugin_hook("enforce_handback.py"), payload))

    def test_other_hook_wired_does_not_stand_this_one_down(self):
        # Prevents: a half-migrated project losing a guardrail: a plugin
        # copy stands down only for its OWN file.
        self.wire_clone("enforce_handback.py")
        payload, arm = self.scenario("protect_secrets.py")
        self.assert_acts(self.run_hook(
            self.plugin_hook("protect_secrets.py"), payload))

    def test_plugin_arm_stands_down_when_clone_wired(self):
        # Prevents: two arming hooks racing to write the same marker.
        self.wire_clone("arm_handback_marker.py")
        prompt = self.proj / "docs" / "prompts" / "p.md"
        prompt.parent.mkdir(parents=True)
        prompt.write_text(ORCH_BLOCK_PROMPT, encoding="utf-8")
        r = self.run_hook(self.plugin_hook("arm_handback_marker.py"), {
            "session_id": SESSION, "cwd": str(self.proj),
            "prompt": "@docs/prompts/p.md"})
        self.assert_silent(r)
        self.assertFalse((self.claude_dir / "handback_{0}_session.json"
                          .format(SESSION)).exists())


class NoPreferencesSilenceTest(LayoutEnv):
    def test_plugin_hooks_silent_without_preferences(self):
        # Prevents: a user-scope install changing behaviour in an unrelated
        # project (denying a read, blocking a stop) that never opted in.
        self.prefs.unlink()
        for name in ACTING_HOOKS:
            with self.subTest(hook=name):
                payload, arm = self.scenario(name)
                arm()
                self.assert_silent(self.run_hook(self.plugin_hook(name), payload))

    def test_plugin_arm_writes_nothing_without_preferences(self):
        self.prefs.unlink()
        prompt = self.proj / "docs" / "prompts" / "p.md"
        prompt.parent.mkdir(parents=True)
        prompt.write_text(ORCH_BLOCK_PROMPT, encoding="utf-8")
        self.assert_silent(self.run_hook(
            self.plugin_hook("arm_handback_marker.py"),
            {"session_id": SESSION, "cwd": str(self.proj),
             "prompt": "@docs/prompts/p.md"}))
        self.assertEqual([], list(self.claude_dir.iterdir()))


class SessionStartTest(LayoutEnv):
    def setUp(self):
        super(SessionStartTest, self).setUp()
        self.env_file = self.tmp / "session-env" / "env.sh"
        self.env_file.parent.mkdir()
        self.env_file.write_text("", encoding="utf-8")

    def start(self, source="startup", **extra):
        env = self.plugin_env(CLAUDE_ENV_FILE=self.env_file,
                              CLAUDE_PLUGIN_DATA=self.data, **extra)
        return self.run_hook(self.plugin_hook("session_start.py"), {
            "session_id": SESSION, "hook_event_name": "SessionStart",
            "source": source, "cwd": str(self.proj)}, env=env)

    def place_placeholders(self):
        hooks = self.claude_dir / "hooks"
        hooks.mkdir()
        for name in ("git_guardrails.py", "statusline.py"):
            (hooks / name).write_text(hook_layout_text(), encoding="utf-8")
        return hooks

    def test_placeholders_removed_on_startup_and_resume(self):
        # Prevents (code review 05, finding 5): migrate's do-nothing
        # placeholders staying in .claude/hooks/ forever once no clone
        # wiring is left.
        for source in ("startup", "resume"):
            with self.subTest(source=source):
                hooks = self.place_placeholders()
                self.assert_silent(self.start(source))
                self.assertFalse(hooks.exists())

    def test_placeholders_kept_on_clear_and_compact(self):
        # Prevents: a placeholder removed inside the migrating session itself
        # (/clear, /compact), which may still run the old clone wiring.
        hooks = self.place_placeholders()
        for source in ("clear", "compact"):
            self.assert_silent(self.start(source))
        self.assertEqual(2, len(list(hooks.iterdir())))

    def test_placeholders_kept_while_clone_wired(self):
        # Prevents: removing the placeholder a still-wired clone hook runs.
        hooks = self.place_placeholders()
        self.wire_clone("enforce_handback.py")
        self.start()
        self.assertEqual(2, len(list(hooks.iterdir())))

    def test_users_own_hook_file_never_removed(self):
        # Prevents: the clean-up deleting a file that is not migrate's own.
        hooks = self.place_placeholders()
        (hooks / "mine.py").write_text("print('mine')\n", encoding="utf-8")
        self.assert_silent(self.start())
        self.assertEqual(["mine.py"], [p.name for p in hooks.iterdir()])

    def test_exports_mm_home_and_copies_statusline(self):
        # Prevents: the Bash tool not finding the harness scripts (MM_HOME
        # unset) and a stale or missing status line after an update.
        self.data.mkdir()
        (self.data / "statusline.py").write_text("old\n", encoding="utf-8")
        r = self.start()
        self.assert_silent(r)
        out = subprocess.run(
            ["bash", "-c", '. "$1"; printf %s "$MM_HOME"', "_",
             str(self.env_file)], capture_output=True, text=True)
        self.assertEqual(str(self.plugin), out.stdout)
        self.assertEqual(
            (HOOKS_DIR / "statusline.py").read_bytes(),
            (self.data / "statusline.py").read_bytes())

    def test_export_survives_spaces_and_quotes(self):
        # Prevents: a plugin root with a space or quote breaking the
        # sourced env file for every later Bash call.
        odd = self.tmp / "odd dir's"
        shutil.copytree(str(self.plugin), str(odd))
        self.plugin = odd
        self.assert_silent(self.start())
        out = subprocess.run(
            ["bash", "-c", '. "$1"; printf %s "$MM_HOME"', "_",
             str(self.env_file)], capture_output=True, text=True)
        self.assertEqual(str(odd), out.stdout)

    def test_clone_wiring_prints_notice_and_exports_nothing(self):
        # Prevents: MM_HOME pointing at the plugin while the clone's own
        # commands still win the bare names, and a user never learning that
        # the plugin is standing down.
        self.wire_clone("enforce_handback.py")
        r = self.start()
        self.assertEqual(0, r.returncode, r.stderr)
        out = json.loads(r.stdout)
        self.assertIn("clone detected", out["systemMessage"])
        self.assertIn("/mm:migrate", out["systemMessage"])
        self.assertEqual("", self.env_file.read_text(encoding="utf-8"))
        self.assertFalse(self.data.exists())

    def test_silent_without_preferences(self):
        # Prevents: a user-scope install exporting variables or printing in
        # projects that are not harness projects.
        self.prefs.unlink()
        self.assert_silent(self.start())
        self.assertEqual("", self.env_file.read_text(encoding="utf-8"))
        self.assertFalse(self.data.exists())

    def test_missing_env_file_and_data_dir_fail_open(self):
        # Prevents: a session failing to start because a variable is unset.
        env = self.plugin_env()
        r = self.run_hook(self.plugin_hook("session_start.py"),
                          {"session_id": SESSION, "cwd": str(self.proj)},
                          env=env)
        self.assert_silent(r)


if __name__ == "__main__":
    unittest.main()
