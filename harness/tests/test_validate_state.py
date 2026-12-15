"""Behavioral tests for the on-demand state-structure validator.

validate_state.py is a thin CLI wrapper around check_state_structure() in
handback_validation.py: it reads a state file, hands its lines to the pure
validator, and owns the fail-closed exit policy -- exit 0 with an "OK: ..."
line on stdout when the file is well-formed; exit 1 with one
"FAIL state: <detail>" line per finding on stderr; exit 2 with a usage line
on a missing argument. The structure it enforces is a lockstep contract with
harness/templates/state_schema.md. Each test names the malformation it catches;
the control test proves the validator does not false-fail a well-formed file.

Stdlib-only. Run with: python3 -m unittest discover .claude/harness/tests
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import HARNESS_ROOT

VALIDATE_STATE = HARNESS_ROOT / "harness" / "scripts" / "validate_state.py"

# A minimal WELL-FORMED state file: the seven sections in fixed order, a
# ## Established table with two rows in strictly-decreasing E-ID order (five
# cells each), a 5-column ## Open table, and a counter that exceeds the highest
# E-ID. Every malformation test below mutates a COPY of this constant.
WELL_FORMED = """# Orchestration State: example-plan

Status: ACTIVE

## Objective

Do the thing. Acceptance: the thing is done.

## Established

| ID | Statement | Provenance | Disposition | Revisit trigger |
|---|---|---|---|---|
| E002 | Beta decision here. | `reported` | `settled` | If re-opened. |
| E001 | Alpha fact here. | `measured` | `fact` | - |

## Open

| Question | Blocks | Cost to resolve | Who can resolve | Status |
|---|---|---|---|---|
| An open question? | Next step. | Low. | The user. | open |

## Next

One committed session.

## Maybe

- (GUESS) a candidate -- trigger: something becomes true.

## Dispatched

| Session | Prompt path | Handback path | Status |
|---|---|---|---|

## Orchestrator log

- Incarnations: 1
- Next row ID: E003
"""


class ValidateStateEnv(unittest.TestCase):
    """Writes a state fixture to a tempfile and runs validate_state.py on it."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.state = Path(self._tmpdir.name) / "example-plan_state.md"

    def run_validator(self, text):
        self.state.write_text(text, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(VALIDATE_STATE), str(self.state)],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def assert_valid(self, text):
        r = self.run_validator(text)
        self.assertEqual(
            0, r.returncode,
            "expected exit 0; stdout={0!r} stderr={1!r}".format(
                r.stdout, r.stderr),
        )
        self.assertIn("OK:", r.stdout)
        self.assertEqual(
            "", r.stderr,
            "a valid state file must print nothing to stderr; got {0!r}".format(
                r.stderr),
        )
        return r

    def assert_fails(self, text, needle):
        r = self.run_validator(text)
        self.assertEqual(
            1, r.returncode,
            "expected exit 1; stdout={0!r} stderr={1!r}".format(
                r.stdout, r.stderr),
        )
        self.assertIn(
            "FAIL state:", r.stderr,
            "expected a 'FAIL state:' line on stderr; got {0!r}".format(
                r.stderr),
        )
        self.assertIn(
            needle, r.stderr,
            "expected {0!r} on stderr; got {1!r}".format(needle, r.stderr),
        )
        return r


class TestWellFormedControl(ValidateStateEnv):

    def test_well_formed_state_validates(self):
        # The control: proves the validator does not false-fail a file that
        # satisfies all five structure checks (no OK => every mutation test
        # below would be meaningless).
        self.assert_valid(WELL_FORMED)


class TestMalformations(ValidateStateEnv):

    def test_missing_section_maybe_fails(self):
        # Prevents: a state file silently dropping a required section.
        doc = WELL_FORMED.replace(
            "## Maybe\n\n- (GUESS) a candidate -- trigger: something becomes "
            "true.\n\n",
            "",
        )
        self.assert_fails(
            doc, "required section heading '## Maybe' is missing")

    def test_sections_out_of_order_fails(self):
        # Prevents: the seven sections appearing in the wrong order. Swap the
        # ## Next and ## Maybe headings (bodies stay put) via a sentinel.
        doc = (
            WELL_FORMED.replace("## Next", "@@SENTINEL@@")
            .replace("## Maybe", "## Next")
            .replace("@@SENTINEL@@", "## Maybe")
        )
        self.assert_fails(doc, "sections are out of order")

    def test_duplicate_eid_fails(self):
        # Prevents: two ## Established rows sharing an E-ID. (Equal IDs also
        # break the strictly-decreasing check; we assert the duplicate line.)
        doc = WELL_FORMED.replace(
            "| E001 | Alpha fact here.", "| E002 | Alpha fact here.")
        self.assert_fails(doc, "duplicate E-ID E002")

    def test_non_decreasing_eid_order_fails(self):
        # Prevents: ## Established rows not running newest-at-the-top. Swap the
        # two rows so E001 sits above E002.
        doc = WELL_FORMED.replace(
            "| E002 | Beta decision here. | `reported` | `settled` "
            "| If re-opened. |\n"
            "| E001 | Alpha fact here. | `measured` | `fact` | - |",
            "| E001 | Alpha fact here. | `measured` | `fact` | - |\n"
            "| E002 | Beta decision here. | `reported` | `settled` "
            "| If re-opened. |",
        )
        self.assert_fails(doc, "E001 is not strictly greater than E002")

    def test_counter_not_exceeding_highest_eid_fails(self):
        # Prevents: a stale/bad '- Next row ID:' counter that would re-issue a
        # live E-ID. Point it below the highest E-ID (E002).
        doc = WELL_FORMED.replace(
            "- Next row ID: E003", "- Next row ID: E001")
        self.assert_fails(
            doc, "counter E001 does not exceed the highest E-ID E002")

    def test_embedded_pipe_in_established_cell_fails(self):
        # Prevents: a literal pipe in a cell silently reshaping the row (a row
        # that splits into more than five cells).
        doc = WELL_FORMED.replace(
            "Beta decision here.", "Beta | decision here.")
        self.assert_fails(doc, "splits into 6 cells")


class TestCodeReviewLine(ValidateStateEnv):
    """The optional '- Last code review:' line in ## Orchestrator log: the
    orchestrator's durable record of the last reviewed commit and the count
    of code-merging sessions since (state_schema.md)."""

    def with_line(self, line):
        return WELL_FORMED.replace(
            "- Next row ID: E003\n", "- Next row ID: E003\n" + line + "\n")

    def test_state_without_code_review_line_validates(self):
        # Prevents: every state file written before the line existed failing
        # validation (E004 backward compatibility). WELL_FORMED has no line.
        self.assertNotIn("Last code review", WELL_FORMED)
        self.assert_valid(WELL_FORMED)

    def test_code_review_line_forms_validate(self):
        # Prevents: the two legal forms (seeded, and after a review) being
        # rejected.
        self.assert_valid(self.with_line(
            "- Last code review: none; sessions since: 0"))
        self.assert_valid(self.with_line(
            "- Last code review: 4e41731; sessions since: 3"))
        self.assert_valid(self.with_line(
            "- Last code review: " + "a" * 40 + "; sessions since: 12"))

    def test_malformed_code_review_line_fails(self):
        # Prevents: a hand-mangled line passing, which a resumed orchestrator
        # could not parse after compaction (wrong reviewed point or count).
        for bad in (
            "- Last code review: 4e41731; sessions since: many",
            "- Last code review: HEAD; sessions since: 2",
            "- Last code review: 4e41731",
        ):
            self.assert_fails(
                self.with_line(bad), "unparseable '- Last code review:' line")

    def test_duplicate_code_review_line_fails(self):
        # Prevents: two conflicting last-reviewed points in one log.
        doc = self.with_line(
            "- Last code review: none; sessions since: 0\n"
            "- Last code review: 4e41731; sessions since: 1")
        self.assert_fails(doc, "'- Last code review:' appears 2 times")


class TestCodeReviewSha256(TestCodeReviewLine):
    """Code review 01 finding 5 (E042): a repo using SHA-256 object IDs
    writes a 64-hex commit in the code-review line."""

    def test_code_review_line_accepts_sha256(self):
        # Prevents: check 6 reporting 'unparseable' on every validation after
        # the first review in a `git init --object-format=sha256` repo.
        self.assert_valid(self.with_line(
            "- Last code review: " + "b" * 64 + "; sessions since: 0"))

    def test_code_review_sha_length_bounds(self):
        # Prevents: the widened pattern accepting any hex run.
        for bad in ("b" * 65, "b" * 6):
            self.assert_fails(
                self.with_line("- Last code review: " + bad +
                               "; sessions since: 0"),
                "unparseable '- Last code review:' line")


class TestAddendaIngestedLine(TestCodeReviewLine):
    """The optional '- Addenda ingested: <NN>-add<k>, ...' line in
    ## Orchestrator log: the ingest's durable mark of every addendum it
    applied, so a second ingest of one is refused (code review 01
    finding 1, E042)."""

    def test_state_without_addenda_line_validates(self):
        # Prevents: older state files failing validation (E004).
        self.assertNotIn("Addenda ingested", WELL_FORMED)
        self.assert_valid(WELL_FORMED)

    def test_addenda_line_forms_validate(self):
        # Prevents: the one- and many-entry forms being rejected.
        self.assert_valid(self.with_line("- Addenda ingested: 06-add1"))
        self.assert_valid(self.with_line(
            "- Addenda ingested: 06-add1, 06-add2, 112-add10"))

    def test_malformed_addenda_line_fails(self):
        # Prevents: a hand-mangled mark that the ingest cannot read, which
        # would silently re-allow a double ingest.
        for bad in (
            "- Addenda ingested: 06",
            "- Addenda ingested: 06-add0",
            "- Addenda ingested: 06-add1 06-add2",
            "- Addenda ingested:",
        ):
            self.assert_fails(
                self.with_line(bad), "unparseable '- Addenda ingested:' line")

    def test_duplicate_addenda_line_fails(self):
        # Prevents: two mark lines, of which the ingest would read only one.
        doc = self.with_line(
            "- Addenda ingested: 06-add1\n- Addenda ingested: 07-add1")
        self.assert_fails(doc, "'- Addenda ingested:' appears 2 times")


class TestUsage(ValidateStateEnv):

    def test_missing_argument_exits_2(self):
        # Prevents: an argument-less invocation exiting as if the (absent) file
        # were valid or as a structure failure.
        r = subprocess.run(
            [sys.executable, str(VALIDATE_STATE)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(
            2, r.returncode,
            "expected exit 2; stdout={0!r} stderr={1!r}".format(
                r.stdout, r.stderr),
        )
        self.assertIn("Usage:", r.stdout)
        self.assertIn("validate_state.py", r.stdout)


if __name__ == "__main__":
    unittest.main()
