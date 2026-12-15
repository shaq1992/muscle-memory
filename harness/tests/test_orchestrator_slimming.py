"""Behavioral tests for the orchestrator slimming (harness-v8 scope item 7).

Nine blocks of commands/orchestrator.md moved WORD FOR WORD into on-demand files
under harness/procedures/orchestrator/, each replaced in the core by one
"**On demand:** ..." pointer line naming the file by a BARE path (never @: an @
reference in a command is loaded when the command starts, which would undo the
saving). These tests prove nothing was lost or changed and that every rule is
still reachable. Each test names the failure it prevents.

Layer 1 (byte-identical reassembly) pins the migration itself. The first later
change that deliberately edits the orchestrator's text, in the core or in a
moved file, deletes that one test in the same commit and says so; the other
tests stay.

Stdlib-only. Run with: python3 -m unittest discover .claude/harness/tests
"""

import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import HARNESS_ROOT

CORE = HARNESS_ROOT / "commands" / "orchestrator.md"
MOVED_DIR = HARNESS_ROOT / "harness" / "procedures" / "orchestrator"
INVENTORY = Path(__file__).resolve().parent / "data" / "orchestrator_inventory.tsv"
INGEST = HARNESS_ROOT / "harness" / "scripts" / "ingest_handback.py"

# SHA-256 of commands/orchestrator.md before the cut (1086 lines, 64,906 bytes).
ORIGINAL_SHA256 = "147ae1806758e412b2a0501404df729720cade89db584b30fd8499c643073339"

INSTALLED_PREFIX = ".claude/harness/procedures/orchestrator/"
POINTER_RE = re.compile(
    r"^\s*\*\*On demand:\*\* .*read `"
    + re.escape(INSTALLED_PREFIX)
    + r"([a-z_]+)\.md` first"
)
HEADER_RE = re.compile(
    r'^<!-- Moved word for word from commands/orchestrator\.md "[^"]+"\. '
    r"Read on demand; the core keeps a one-line pointer here\. -->$"
)

EXPECTED_FILES = {
    "init", "grill_dispatch", "worktree_opt_out", "grill_ingest", "sim_steps",
    "garbage_collection", "self_improver", "new_incarnation", "plan_end",
}

STEP_HEADINGS = [
    "## Step 1 -- Parse arguments",
    "## Step 2 -- Detect init vs resume, and write the session marker",
    "## Step 3 -- INIT (no state file exists)",
    "## Step 4 -- RESUME (a state file exists)",
    "## Step 5 -- WRITE-THROUGH (the load-bearing rule)",
    "## Step 6 -- NEVER DISPATCH UNBIDDEN",
    "## Step 7 -- DISPATCH",
    "## Step 8 -- TREE BROKER",
    "## Step 9 -- INGEST a handback",
    "## Step 10 -- The two-strikes notice",
    "## Step 10a -- GARBAGE COLLECTION (user-gated; never auto-runs)",
    "## Step 11 -- Spawning the self-improver (the live improvement path)",
    "## Step 11a -- NEW INCARNATION (handoff on the user's ask)",
    "## Step 12 -- PLAN END",
    "## Delegating to sub-agents (caller-side rules)",
    "## What this command does NOT do",
]


def read(path):
    return path.read_text(encoding="utf-8")


def pointer_lines(core_text):
    """[(line_index, file_stem)] for every pointer line in the core."""
    out = []
    for i, line in enumerate(core_text.split("\n")):
        m = POINTER_RE.match(line)
        if m:
            out.append((i, m.group(1)))
    return out


def moved_body(stem):
    """A moved file's text after its header line and the blank line."""
    text = read(MOVED_DIR / (stem + ".md"))
    header, blank, body = text.split("\n", 2)
    return body


def load_inventory():
    lines = read(INVENTORY).rstrip("\n").split("\n")
    header = lines[0].split("\t")
    assert header == ["id", "target", "anchor", "rule"], header
    return [dict(zip(header, ln.split("\t"))) for ln in lines[1:]]


class ByteIdenticalReassembly(unittest.TestCase):
    """Fails if any byte of a moved block, or of the core, changed in the move."""

    def test_core_plus_moved_files_reproduce_the_original(self):
        # Prevents: a word, line, blank line or indent lost or changed while
        # moving, which would silently change behaviour even though every rule
        # anchor still matches.
        core = read(CORE)
        lines = core.split("\n")
        pointers = dict(pointer_lines(core))
        self.assertTrue(pointers, "no pointer lines in the core")
        rebuilt = []
        for i, line in enumerate(lines):
            if i in pointers:
                body = moved_body(pointers[i])
                self.assertTrue(body.endswith("\n"), pointers[i])
                rebuilt.append(body[:-1])
            else:
                rebuilt.append(line)
        digest = hashlib.sha256("\n".join(rebuilt).encode("utf-8")).hexdigest()
        self.assertEqual(ORIGINAL_SHA256, digest)


class EveryRuleReachable(unittest.TestCase):
    """Fails if an inventory rule is missing, misplaced or duplicated."""

    def test_inventory_shape(self):
        # Prevents: a truncated or hand-edited inventory quietly checking fewer
        # rules than the approved 139.
        rows = load_inventory()
        self.assertEqual(139, len(rows))
        self.assertEqual(99, sum(1 for r in rows if r["target"] == "core"))
        self.assertEqual(
            EXPECTED_FILES, {r["target"] for r in rows} - {"core"})

    def test_each_anchor_occurs_exactly_once_in_its_file(self):
        # Prevents: a rule landing in the wrong file (the orchestrator never
        # reads it when its step happens), dropped, or left in two places.
        texts = {"core": read(CORE)}
        for stem in EXPECTED_FILES:
            texts[stem] = read(MOVED_DIR / (stem + ".md"))
        bad = []
        for r in load_inventory():
            n = texts[r["target"]].count(r["anchor"])
            if n != 1:
                bad.append("rule {0}: {1} occurrences in {2}".format(
                    r["id"], n, r["target"]))
        self.assertEqual([], bad)


class PointersResolve(unittest.TestCase):
    """Fails if a pointer leads nowhere, or a file has no pointer."""

    def test_nine_pointers_one_per_file_each_file_exists(self):
        # Prevents: a misspelled pointer (the orchestrator Reads nothing when
        # the trigger fires) or an orphan file no pointer leads to.
        stems = [s for _, s in pointer_lines(read(CORE))]
        self.assertEqual(9, len(stems))
        self.assertEqual(len(stems), len(set(stems)), "a file named twice")
        on_disk = {p.stem for p in MOVED_DIR.glob("*.md")}
        self.assertEqual(EXPECTED_FILES, set(stems))
        self.assertEqual(EXPECTED_FILES, on_disk)
        for stem in stems:
            self.assertTrue((MOVED_DIR / (stem + ".md")).is_file(), stem)

    def test_no_pointer_uses_an_at_reference(self):
        # Prevents: an @ pointer, which Claude Code loads when the command
        # starts, so the on-demand file would be preloaded and nothing saved.
        lines = read(CORE).split("\n")
        for i, _ in pointer_lines(read(CORE)):
            self.assertNotIn("@", lines[i])
        for line in lines:
            self.assertNotIn("@" + INSTALLED_PREFIX, line)


class StructureKept(unittest.TestCase):
    """Fails if a step heading left the core or a moved file lost its header."""

    def test_every_step_heading_stays_in_the_core(self):
        # Prevents: outside references that cite a step by heading (sessions,
        # schemas, the manual) pointing at a heading that no longer exists.
        core_lines = read(CORE).split("\n")
        for h in STEP_HEADINGS:
            self.assertEqual(1, core_lines.count(h), h)

    def test_each_moved_file_starts_with_the_fixed_header(self):
        # Prevents: a moved file that does not say where it came from, or whose
        # first lines would be fed into the reassembly as rule text.
        for stem in EXPECTED_FILES:
            header, blank, _ = read(MOVED_DIR / (stem + ".md")).split("\n", 2)
            self.assertRegex(header, HEADER_RE)
            self.assertEqual("", blank, stem)


STATE_DOC = """# Orchestration State: example-plan

Status: ACTIVE

## Objective

Do the thing. Acceptance: the thing is done.

## Established

| ID | Statement | Provenance | Disposition | Revisit trigger |
|---|---|---|---|---|
| E001 | Alpha fact about the system. | `measured` | `fact` | - |

## Open

| Question | Blocks | Cost to resolve | Who can resolve | Status |
|---|---|---|---|---|

## Next

One committed session.

## Maybe

## Dispatched

| Session | Prompt path | Handback path | Status |
|---|---|---|---|
| 02 | docs/prompts/x.md | docs/orchestration/example-plan/handbacks/02.md | Dispatched 2026-08-14; outstanding. |

## Orchestrator log

- Incarnations: 1
- Next row ID: E002
"""

GRILL_HANDBACK = """Status: COMPLETE

**Handed to this session (read receipt):**
- Rows: E001
- Prompt-SHA256: {0}

## Requirements doc
docs/orchestration/example-plan/requirements/02_widget.md
The widget export format and its limits.

## Decisions at a glance
- Export is CSV only (doc: Format)

## Open questions
- none

## For the orchestrator
- Next session: implement the export.

## Structural observations
none
""".format("0" * 64)


class GrillIngestBackstop(unittest.TestCase):
    """Pins the M4 backstop: the mechanical ingest refuses a grill handback.

    Green from the start by design (it pins behaviour the cut plan measured
    before the move), so a missed on-demand trigger costs a FAIL, never a
    wrong ingest.
    """

    def test_ingest_script_refuses_a_grill_handback_and_leaves_state(self):
        # Prevents: the orchestrator missing the grill-ingest trigger and the
        # mechanical script applying a grill handback to the state file.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        orch = tmp / "docs" / "orchestration"
        hb_dir = orch / "example-plan" / "handbacks"
        hb_dir.mkdir(parents=True)
        state = orch / "example-plan_state.md"
        state.write_text(STATE_DOC, encoding="utf-8")
        before = hashlib.sha256(state.read_bytes()).hexdigest()
        hb = hb_dir / "02.md"
        hb.write_text(GRILL_HANDBACK, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(INGEST), "--state", str(state), str(hb),
             "--date", "2026-08-14"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(1, result.returncode,
                         result.stdout + result.stderr)
        self.assertEqual(before, hashlib.sha256(state.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
