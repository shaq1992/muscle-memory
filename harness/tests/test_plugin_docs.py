"""Tests for the plugin notes in the user-facing docs (plugin build B5).

The README, INSTALL guide and user manual tell a colleague the exact terminal
commands that install, update and switch to the plugin. These tests pin:

1. every `claude plugin ...` command line in those docs (and in the
   /migrate and /on_board command texts that repeat them) names the
   marketplace and plugin that .claude-plugin/ actually declares, and the
   repo shorthand the marketplace is added from;
2. the README and INSTALL guide keep the plugin install, update, switch and
   clone-fallback notes, and the README keeps its "Upgrading to 8.0"
   section and its "Upgrading to 8.1" notes (with INSTALL); the manual and
   glossary keep their plugin entries;
3. README, INSTALL and the manual steer users to the short command names and
   name a /mm: form only for /mm:migrate (E088).

Stdlib-only (unittest); pytest collects these classes natively.
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())["name"]
MARKET = json.loads(
    (ROOT / ".claude-plugin" / "marketplace.json").read_text())["name"]
REPO = "shaq1992/muscle-memory"

README = ROOT / "README.md"
INSTALL = ROOT / "harness" / "INSTALL.md"
MANUAL = ROOT / "harness" / "USER_MANUAL.md"
GLOSSARY = ROOT / "harness" / "harness_glossary.md"
DOCS = [README, INSTALL, MANUAL,
        ROOT / "commands" / "migrate.md", ROOT / "commands" / "on_board.md"]

# A `claude plugin` or in-session `/plugin` command and its first arguments.
CMD = re.compile(
    r"(?:claude plugin|/plugin) (marketplace add|marketplace update|install|update)"
    r" ([^\s`]+)")


def _commands(path):
    return CMD.findall(path.read_text(encoding="utf-8"))


class PluginCommandsInDocs(unittest.TestCase):
    def test_every_plugin_command_names_the_real_plugin(self):
        # Prevents: a renamed plugin or marketplace leaving the docs on a dead
        # install command (a colleague's `claude plugin install` fails with
        # "plugin not found", and /migrate's own hint points nowhere).
        for path in DOCS:
            for verb, arg in _commands(path):
                with self.subTest(doc=path.name, command=f"{verb} {arg}"):
                    if verb == "marketplace add":
                        self.assertEqual(arg, REPO)
                    elif verb == "marketplace update":
                        self.assertEqual(arg, MARKET)
                    else:
                        self.assertEqual(arg, f"{PLUGIN}@{MARKET}")

    def test_readme_and_install_give_install_and_update(self):
        # Prevents: the docs losing the install or update commands, which
        # would make test 1 pass on an empty list.
        for path in (README, INSTALL):
            verbs = {verb for verb, _ in _commands(path)}
            with self.subTest(doc=path.name):
                self.assertLessEqual(
                    {"marketplace add", "install", "marketplace update", "update"},
                    verbs)


class PluginSectionsInDocs(unittest.TestCase):
    def read(self, path):
        return path.read_text(encoding="utf-8")

    def test_readme_and_install_keep_the_plugin_notes(self):
        # Prevents: a later edit dropping how to set up a project, switch a
        # clone project, or fall back to the clone where policy blocks the
        # marketplace -- the three things a colleague cannot guess.
        for path in (README, INSTALL):
            text = self.read(path)
            with self.subTest(doc=path.name):
                self.assertIn("/on_board", text)
                self.assertIn("/mm:migrate", text)
                self.assertIn("mm-clone-backup-", text)
                self.assertIn("new session", text)
                self.assertIn("managed settings", text)
                self.assertIn("auto-update", text)

    def test_readme_keeps_upgrading_to_8_0(self):
        # Prevents: the plugin notes replacing the 8.0 upgrade steps that
        # clone installs still need.
        self.assertIn("## Upgrading to 8.0", self.read(README))

    def test_readme_and_install_have_upgrading_to_8_1(self):
        # Prevents: the 8.1 release (E085) shipping with no upgrade note, so a
        # clone user cannot tell what changes for them.
        self.assertIn("## Upgrading to 8.1", self.read(README))
        self.assertIn("Upgrading to 8.1", self.read(INSTALL))

    def test_docs_steer_to_short_command_names(self):
        # Prevents (E088): docs presenting /mm:<name> as an equal choice,
        # which users would type and the handback marker hook does not see
        # (code review 05, finding 2, not fixed). /mm:migrate stays where it
        # is needed: from a clone project the bare name reaches the clone's
        # own copy (E083).
        for path in (README, INSTALL, MANUAL):
            text = self.read(path)
            with self.subTest(doc=path.name):
                self.assertEqual([], re.findall(r"/mm:(?!migrate\b)[\w<]*", text))
                self.assertNotIn("also work", text)
                self.assertNotIn("also answer", text)
        for path in (README, INSTALL):
            self.assertIn("/mm:migrate", self.read(path))

    def test_manual_and_glossary_cover_the_plugin(self):
        # Prevents: /migrate missing from the commands reference, or the
        # plugin tier missing from the install-tier definition.
        manual = self.read(MANUAL)
        self.assertIn("| /migrate |", manual)
        self.assertIn("Plugin tier", manual)
        glossary = self.read(GLOSSARY)
        self.assertIn("**plugin install**", glossary)
        self.assertIn("**MM_HOME**", glossary)


if __name__ == "__main__":
    unittest.main()
