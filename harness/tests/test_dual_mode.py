"""Dual-mode tests (plugin build B3, E062, E070).

One set of files serves both installs: the plugin `mm` (harness in the plugin
root, $MM_HOME exported by the SessionStart hook) and the `.claude/` clone.
These tests pin what keeps the model's instructions working in both:

1. every command declares `name:` equal to its file name, so the bare
   /<name> works in plugin mode (E057, E070);
2. no command, agent, procedure or template points the model at a harness
   file by a bare `.claude/...` path, outside the named clone-only lines;
3. every `${MM_HOME:-.claude}/<path>` resolves to a real file or folder;
4. no harness file is @-included (an @ to .claude/ attaches nothing in a
   plugin install; @.claude/preferences.md stays, the file stays per project);
5. orchestrator.md Reads the three files its @-includes used to load, before
   Step 1;
6. every command and agent that writes `${MM_HOME:-.claude}` carries the
   one "Harness folder" echo line, since the Read tool cannot expand it;
7. every agent spawn names both `mm:<agent>` and `<agent>` (E057).

Swept: commands/, agents/, harness/procedures/, harness/templates/. Not
swept: hooks and scripts (code; B2 owns hooks), INSTALL.md, USER_MANUAL.md
and the glossary (docs, B5). Each test names the failure it prevents.

Stdlib-only (unittest); pytest collects these classes natively.
"""

import re
import unittest
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parents[2]
COMMANDS = HARNESS_ROOT / "commands"
AGENTS = HARNESS_ROOT / "agents"
SWEPT_DIRS = [
    COMMANDS,
    AGENTS,
    HARNESS_ROOT / "harness" / "procedures",
    HARNESS_ROOT / "harness" / "templates",
]

DUAL = "${MM_HOME:-.claude}"
ECHO_LINE = 'Run `echo "${MM_HOME:-.claude}"` once before reading any harness file'

# Whole files that stay clone-only, with the reason.
EXEMPT_FILES = {
    "commands/bootstrap_to_custom_commands.md":
        "the clone bootstrap: it wires .claude/hooks into settings.json; in a "
        "plugin install it stops and points to /on_board (B4)",
}

# Lines that stay clone-only inside otherwise converted files: (file, regex).
EXEMPT_LINES = [
    # The self-improver edits and commits the CLONE harness repo (spike A').
    ("agents/self-improver.md", r"git -C \.claude"),
    ("agents/self-improver.md", r"^- `\.claude/(commands|agents|harness|hooks)/` -- "),
    ("agents/self-improver.md", r"ls \.claude/commands/"),
    ("agents/self-improver.md", r'grep -rn .* \.claude/commands/'),
    ("agents/self-improver.md", r"`\.claude/VERSION` if present"),
    ("agents/self-improver.md", r"^- \.claude/commands/jira_and_status_update\.md: it discovers"),
    # The project's marker folder, not a harness path: no hooks/ folder there.
    ("harness/procedures/closing_sequence.md", r"do not create a `\.claude/hooks/` subdirectory"),
    # The self-improver's edit target is the clone's own command file.
    ("commands/jira_and_status_update.md", r"\.claude/commands/jira_and_status_update"),
    # Install-tier detection: a clone's harness folder is what is looked for (B4).
    ("commands/on_board.md", r"if `\.claude/harness/` does NOT exist in the project"),
    ("commands/on_board.md", r"If `\.claude/harness/` exists, it is a clone or zip install"),
    # /migrate describes the clone it moves away (B4).
    ("commands/migrate.md", r"`\.claude/commands/` wins the bare name `/migrate`"),
    ("commands/migrate.md", r"step moves \(`\.claude/harness/\.\.\.` and the like\)"),
    ("commands/migrate.md", r"placeholder stays in `\.claude/hooks/`"),
]

HARNESS_PATH_RE = re.compile(r"\.claude/(harness|commands|agents|hooks|VERSION)\b")
DUAL_PATH_RE = re.compile(re.escape(DUAL) + r"/([A-Za-z0-9_./-]+)")
AT_INCLUDE_RE = re.compile(r"@(\.claude/\S*|\$\{\S*)")

HARNESS_AGENTS = [
    "investigator", "experimenter", "garbage_collector", "jira_agent",
    "self-improver", "sim-reviewer",
]
# Every place that spawns a harness agent: (file, agent).
SPAWN_SITES = [
    ("commands/orchestrator.md", "investigator"),
    ("commands/orchestrator.md", "experimenter"),
    ("commands/orchestrator.md", "jira_agent"),
    ("commands/jira_and_status_update.md", "self-improver"),
    ("harness/procedures/self_improvement.md", "self-improver"),
    ("harness/procedures/self_improvement.md", "sim-reviewer"),
    ("harness/procedures/closing_sequence.md", "self-improver"),
    ("harness/procedures/orchestrator/garbage_collection.md", "garbage_collector"),
    ("harness/procedures/orchestrator/self_improver.md", "sim-reviewer"),
]

ORCH_READ_FIRST = {
    DUAL + "/harness/templates/state_schema.md",
    DUAL + "/harness/procedures/git_strategy.md",
    DUAL + "/harness/templates/handback_schema.md",
}


def rel(path):
    return path.relative_to(HARNESS_ROOT).as_posix()


def swept_files():
    for d in SWEPT_DIRS:
        for p in sorted(d.rglob("*.md")):
            yield p


def read(path):
    return path.read_text(encoding="utf-8")


def frontmatter(text):
    if not text.startswith("---\n"):
        return {}
    end = text.index("\n---\n", 4)
    out = {}
    for line in text[4:end].split("\n"):
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2).strip().strip("'\"")
    return out


class CommandNames(unittest.TestCase):
    def test_every_command_declares_its_file_name(self):
        # Prevents: a plugin command without `name:` answers only to
        # /mm:<name>, so the bare /orchestrator silently stops working (E070).
        files = sorted(COMMANDS.glob("*.md"))
        self.assertTrue(files)
        for p in files:
            fm = frontmatter(read(p))
            self.assertIn("name", fm, rel(p) + " has no name: in frontmatter")
            self.assertEqual(p.stem, fm["name"], rel(p))


class PathSweep(unittest.TestCase):
    def test_no_bare_claude_harness_path(self):
        # Prevents: a plugin-mode session told to run or read
        # .claude/harness/... finds nothing there (the harness is the plugin
        # root). Per-project files (preferences, settings, markers) and
        # ~/.claude are not matched by the pattern.
        bad = []
        for p in swept_files():
            r = rel(p)
            if r in EXEMPT_FILES:
                continue
            rules = [rx for f, rx in EXEMPT_LINES if f == r]
            for n, line in enumerate(read(p).split("\n"), 1):
                stripped = line.replace(DUAL + "/", "").replace("~/.claude/", "")
                if not HARNESS_PATH_RE.search(stripped):
                    continue
                if any(re.search(rx, line) for rx in rules):
                    continue
                bad.append("%s:%d: %s" % (r, n, line.strip()))
        self.assertEqual([], bad)

    def test_exempt_lines_still_exist(self):
        # Prevents: a stale exemption silently widening the allowed set.
        for f, rx in EXEMPT_LINES:
            text = read(HARNESS_ROOT / f)
            self.assertTrue(
                any(re.search(rx, ln) for ln in text.split("\n")), (f, rx))

    def test_converted_paths_resolve(self):
        # Prevents: a typo in a conversion that points the model at a file
        # that exists in neither install.
        missing = []
        for p in swept_files():
            for m in DUAL_PATH_RE.finditer(read(p)):
                target = m.group(1).rstrip(".")
                if not (HARNESS_ROOT / target).exists():
                    missing.append("%s: %s" % (rel(p), target))
        self.assertEqual([], missing)


class NoHarnessIncludes(unittest.TestCase):
    def test_only_preferences_is_at_included(self):
        # Prevents: @.claude/harness/... attaching nothing in a plugin install
        # (or a stale clone copy), with no error to show it.
        bad = []
        for p in swept_files():
            for n, line in enumerate(read(p).split("\n"), 1):
                for m in AT_INCLUDE_RE.finditer(line):
                    if not m.group(1).startswith(".claude/preferences.md"):
                        bad.append("%s:%d: %s" % (rel(p), n, m.group(0)))
        self.assertEqual([], bad)


class OrchestratorReadsFirst(unittest.TestCase):
    def test_read_step_before_step_1_names_the_three_files(self):
        # Prevents: the orchestrator starting without state_schema,
        # git_strategy and handback_schema in context, which its @-includes
        # used to guarantee (E045).
        text = read(COMMANDS / "orchestrator.md")
        head = text[: text.index("## Step 1 --")]
        para = [b for b in head.split("\n\n") if b.startswith("**Read first.**")]
        self.assertEqual(1, len(para), "no single **Read first.** paragraph")
        named = set(re.findall(re.escape(DUAL) + r"/[A-Za-z0-9_./-]+\.md", para[0]))
        self.assertEqual(ORCH_READ_FIRST, named)


class HarnessFolderLine(unittest.TestCase):
    def test_every_dual_mode_command_and_agent_has_the_echo_line(self):
        # Prevents: a model Reading the literal ${MM_HOME:-.claude} path, or
        # guessing .claude in a plugin install, because nothing told it to
        # resolve the folder first.
        missing = []
        for d in (COMMANDS, AGENTS):
            for p in sorted(d.glob("*.md")):
                text = read(p)
                if DUAL in text and ECHO_LINE not in text:
                    missing.append(rel(p))
        self.assertEqual([], missing)


class AgentsNamedBothWays(unittest.TestCase):
    def test_each_spawn_site_names_both(self):
        # Prevents: a plugin-mode spawn of the bare name, which does not exist
        # there (plugin agents are always mm:<agent>, E057).
        for f, agent in SPAWN_SITES:
            text = read(HARNESS_ROOT / f)
            self.assertIn("mm:" + agent, text, f)
            self.assertRegex(text, r"(?<!mm:)\b" + re.escape(agent) + r"\b", f)

    def test_every_subagent_type_of_a_harness_agent_has_the_mm_form(self):
        # Prevents: a new spawn site added later with only the clone name.
        bad = []
        for p in swept_files():
            text = read(p)
            for agent in HARNESS_AGENTS:
                rx = r'subagent_type\s*[=:]\s*["`\']?' + re.escape(agent) + r'\b'
                if re.search(rx, text) and ("mm:" + agent) not in text:
                    bad.append("%s: %s" % (rel(p), agent))
        self.assertEqual([], bad)


if __name__ == "__main__":
    unittest.main()
