"""Behavioral tests for the D4 handback-ingest script.

ingest_handback.py is the orchestrator's pen for Step 9's mechanical ingest
actions: it parses a handback's Status line and ## Delta / ## Structural
observations sections, applies add/change/retire by row ID to the state
file's ## Established table (stamping ADD IDs from the ## Orchestrator log
counter), appends observation lines to docs/observations.md, updates
## Dispatched, and prints a ~10-line summary. Each test names the failure
it prevents.

Stdlib-only. Run with: python3 -m unittest discover .claude/harness/tests
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import HARNESS_ROOT

INGEST = HARNESS_ROOT / "harness" / "scripts" / "ingest_handback.py"

DATE = "2026-08-14"
PLAN = "example-plan"
SESSION = "03"

STATE_DOC = """# Orchestration State: example-plan

Status: ACTIVE

## Objective

Do the thing. Acceptance: the thing is done.

## Established

| ID | Statement | Provenance | Disposition | Revisit trigger |
|---|---|---|---|---|
| E003 | Gamma invariant holds everywhere. | `inferred` | `invariant` | - |
| E002 | Beta decision with a `code span`. | `reported` | `settled` | If re-opened. |
| E001 | Alpha fact about the system. | `measured` | `fact` | - |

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
| 03 | docs/prompts/x.md | docs/orchestration/example-plan/handbacks/03.md | Dispatched 2026-08-14; outstanding. |

## Orchestrator log

- Incarnations: 1
- Next row ID: E004
"""

OBSERVATIONS_SEED = (
    "2026-08-01 | earlier-plan | - | other | a pre-existing line\n"
)

RECEIPT = (
    "**Handed to this session (read receipt):**\n"
    "- Rows: E001, E002\n"
    "- Prompt-SHA256: " + "0" * 64 + "\n"
)


def handback_text(status="COMPLETE", delta="none", obs="none",
                  advisory="- nothing to hand forward.", scope="none"):
    """scope=None omits the ## Scope changes section (a pre-v3 handback)."""
    scope_block = "" if scope is None else "## Scope changes\n\n{0}\n\n".format(scope)
    return (
        "Status: {0}\n\n{1}\n"
        "{5}"
        "## Delta\n\n{2}\n\n"
        "## For the next session\n\n{3}\n\n"
        "## Structural observations\n\n{4}\n"
    ).format(status, RECEIPT, delta, advisory, obs, scope_block)


class IngestEnv(unittest.TestCase):
    """Temp docs/ tree: state file, seeded observations, handback 03."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        tmp = Path(self._tmpdir.name)
        self.docs = tmp / "docs"
        self.orch = self.docs / "orchestration"
        self.handbacks = self.orch / PLAN / "handbacks"
        self.handbacks.mkdir(parents=True)
        self.state = self.orch / "{0}_state.md".format(PLAN)
        self.state.write_text(STATE_DOC, encoding="utf-8")
        self.observations = self.docs / "observations.md"
        self.observations.write_text(OBSERVATIONS_SEED, encoding="utf-8")
        self.handback = self.handbacks / "{0}.md".format(SESSION)

    def run_ingest(self, hb_text, *extra):
        self.handback.write_text(hb_text, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(INGEST), "--state", str(self.state),
             str(self.handback), "--date", DATE] + list(extra),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def state_text(self):
        return self.state.read_text(encoding="utf-8")

    def obs_text(self):
        return self.observations.read_text(encoding="utf-8")

    def assert_ok(self, result):
        self.assertEqual(
            0, result.returncode,
            "expected exit 0; stdout={0!r} stderr={1!r}".format(
                result.stdout, result.stderr),
        )

    def assert_failed_untouched(self, result):
        """Exit 1 and neither the state file nor observations changed."""
        self.assertEqual(
            1, result.returncode,
            "expected exit 1; stdout={0!r} stderr={1!r}".format(
                result.stdout, result.stderr),
        )
        self.assertEqual(STATE_DOC, self.state_text(),
                         "a failed ingest must leave the state file untouched")
        self.assertEqual(OBSERVATIONS_SEED, self.obs_text(),
                         "a failed ingest must leave observations untouched")


class TestDeltaApply(IngestEnv):

    def test_add_stamps_ids_and_bumps_counter(self):
        # Prevents: ID reuse or a stale counter after an ingest.
        delta = (
            "ADD (two rows, ID cell is the orchestrator's `-` placeholder):\n"
            "| - | New fact one. | `measured` | `fact` | - |\n"
            "| - | New fact two. | `reported` | `settled` | - |"
        )
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        text = self.state_text()
        self.assertIn("| E004 | New fact one. | `measured` | `fact` | - |",
                      text)
        self.assertIn("| E005 | New fact two. | `reported` | `settled` | - |",
                      text)
        self.assertIn("- Next row ID: E006", text)
        self.assertNotIn("- Next row ID: E004", text)
        self.assertIn("E004", r.stdout)
        # New rows land inside ## Established, before ## Open.
        self.assertLess(text.index("New fact two."), text.index("## Open"))
        # POSITION: stamped ADD rows insert immediately below the header
        # separator, highest ID topmost -- ## Established is strictly
        # decreasing E-ID order (ingest_handback.py apply_established,
        # commit 8d8e169). A regression to bottom-append fails here.
        sep = text.index("|---|---|---|---|---|")
        self.assertLess(sep, text.index("| E005 |"))
        self.assertLess(text.index("| E005 |"), text.index("| E004 |"))
        self.assertLess(text.index("| E004 |"), text.index("| E003 |"))

    def test_change_replaces_row_and_keeps_id(self):
        # Prevents: a change silently re-keying or duplicating a row.
        delta = (
            "CHANGE (row E002 -- refined):\n"
            "| E002 | Beta decision, refined wording. | `reported` "
            "| `settled` | If re-opened. |"
        )
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        text = self.state_text()
        self.assertIn("Beta decision, refined wording.", text)
        self.assertNotIn("Beta decision with a `code span`.", text)
        self.assertEqual(1, text.count("| E002 |"))
        # Order preserved: E002 still sits between E003 and E001
        # (decreasing-ID order, newest at the top).
        self.assertLess(text.index("| E003 |"), text.index("| E002 |"))
        self.assertLess(text.index("| E002 |"), text.index("| E001 |"))
        self.assertIn("- Next row ID: E004", text)

    def test_retire_hard_deletes_and_summary_names_ids(self):
        # Prevents: tombstone clutter, counter drift, or an unnamed deletion.
        delta = "RETIRE (E001): superseded by the refined beta row."
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        text = self.state_text()
        self.assertNotIn("| E001 |", text)
        self.assertNotIn("Alpha fact", text)
        self.assertIn("| E002 |", text)
        self.assertIn("- Next row ID: E004", text)
        self.assertIn("E001", r.stdout)

    def test_retire_ids_in_reason_are_ignored(self):
        # Prevents: an ID mentioned in the free-text reason being deleted.
        delta = "RETIRE (E001): superseded by E003 which stays."
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        text = self.state_text()
        self.assertNotIn("| E001 |", text)
        self.assertIn("| E003 |", text)

    def test_handback02_on_disk_shape_parses(self):
        # Prevents: a grammar that breaks the existing handback corpus (02).
        delta = (
            "ADD (one row, ID cell is the orchestrator's `-` placeholder):\n"
            "| - | D-something shipped (session 02, merge abc123): details. "
            "| `measured` | `fact` | - |\n"
            "\n"
            "CHANGE (row E002 -- test-count sentence only; quote of the "
            "current tail: \"with a `code span`.\"):\n"
            "| E002 | Beta decision with an amended tail. | `reported` "
            "| `settled` | If re-opened. |"
        )
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        text = self.state_text()
        self.assertIn("| E004 | D-something shipped", text)
        self.assertIn("Beta decision with an amended tail.", text)


class TestFailClosed(IngestEnv):

    def test_unmarked_delta_row_fails_closed(self):
        # Prevents: a half-applied ingest from an ambiguous delta.
        delta = "| - | A row with no marker line above it. | `measured` | `fact` | - |"
        self.assert_failed_untouched(self.run_ingest(handback_text(delta=delta)))

    def test_prose_line_in_delta_fails_closed(self):
        # Prevents: silently skipping content the script cannot classify
        # (handback 01's legacy prose shape is exactly this).
        delta = (
            "All rows are ADD, written in the v1 table shape.\n"
            "| A legacy ID-less row. | `measured` | `fact` | - |"
        )
        self.assert_failed_untouched(self.run_ingest(handback_text(delta=delta)))

    def test_change_on_missing_id_fails_closed(self):
        # Prevents: applying a delta to a row that does not exist.
        delta = (
            "CHANGE (row E099):\n"
            "| E099 | No such row. | `measured` | `fact` | - |"
        )
        self.assert_failed_untouched(self.run_ingest(handback_text(delta=delta)))

    def test_retire_on_missing_id_fails_closed(self):
        # Prevents: a retire silently doing nothing on a typo'd ID.
        delta = "RETIRE (E099): no such row."
        self.assert_failed_untouched(self.run_ingest(handback_text(delta=delta)))

    def test_add_row_with_nonplaceholder_id_fails_closed(self):
        # Prevents: a session pre-stamping its own IDs (counter is the
        # orchestrator's alone).
        delta = (
            "ADD (one row):\n"
            "| E050 | A row that names its own ID. | `measured` | `fact` | - |"
        )
        self.assert_failed_untouched(self.run_ingest(handback_text(delta=delta)))

    def test_change_and_retire_same_id_fails_closed(self):
        # Prevents: an ambiguous delta applying in file order by accident.
        delta = (
            "CHANGE (row E002):\n"
            "| E002 | Changed beta. | `reported` | `settled` | - |\n"
            "\n"
            "RETIRE (E002): also retired."
        )
        self.assert_failed_untouched(self.run_ingest(handback_text(delta=delta)))

    def test_complete_without_delta_section_fails_closed(self):
        # Prevents: a malformed terminal handback being half-ingested.
        hb = (
            "Status: COMPLETE\n\n" + RECEIPT +
            "\n## For the next session\n\nnothing\n\n"
            "## Structural observations\n\nnone\n"
        )
        self.assert_failed_untouched(self.run_ingest(hb))

    def test_bad_status_value_fails_closed(self):
        # Prevents: an open-ended Status vocabulary.
        self.assert_failed_untouched(self.run_ingest(handback_text(status="DONE")))


class TestFlagsAndWarnings(IngestEnv):

    def test_exact_duplicate_statement_flagged_not_resolved(self):
        # Prevents: silent duplicate accumulation AND silent resolution --
        # the script flags, the orchestrator judges.
        delta = (
            "ADD (one row):\n"
            "| - | Alpha fact about the system. | `measured` | `fact` | - |"
        )
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        self.assertIn("FLAG", r.stdout)
        self.assertIn("E001", r.stdout)
        # Still applied: resolution is the orchestrator's judgement.
        self.assertIn("| E004 | Alpha fact about the system.",
                      self.state_text())

    def test_overlong_incoming_row_warns_and_applies(self):
        # Prevents: a hard-block D7 that was never ratified (warn, never block).
        long_statement = "Very long statement. " * 40  # ~840 bytes
        delta = (
            "ADD (one row):\n"
            "| - | {0} | `measured` | `fact` | - |".format(long_statement.strip())
        )
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        self.assertIn("WARN", r.stdout)
        self.assertIn("600", r.stdout)
        self.assertIn("| E004 |", self.state_text())

    def test_threshold_trips_on_row_count(self):
        # Prevents: the GC trigger never firing on the row bound.
        rows = "\n".join(
            "| E{0:03d} | Fact number {0}. | `measured` | `fact` | - |".format(n)
            for n in range(81, 0, -1)
        )
        doc = STATE_DOC.replace(
            "| E003 | Gamma invariant holds everywhere. | `inferred` | `invariant` | - |\n"
            "| E002 | Beta decision with a `code span`. | `reported` | `settled` | If re-opened. |\n"
            "| E001 | Alpha fact about the system. | `measured` | `fact` | - |",
            rows,
        ).replace("- Next row ID: E004", "- Next row ID: E082")
        self.state.write_text(doc, encoding="utf-8")
        r = self.run_ingest(handback_text())
        self.assert_ok(r)
        self.assertIn("OVER", r.stdout)
        self.assertIn("81", r.stdout)

    def test_threshold_trips_on_byte_size(self):
        # Prevents: the GC trigger never firing on the byte bound.
        huge = "x" * 50000
        doc = STATE_DOC.replace("Alpha fact about the system.", huge)
        self.state.write_text(doc, encoding="utf-8")
        r = self.run_ingest(handback_text())
        self.assert_ok(r)
        self.assertIn("OVER", r.stdout)

    def test_within_threshold_reports_ok(self):
        # Prevents: a threshold report that cries wolf on a healthy file.
        r = self.run_ingest(handback_text())
        self.assert_ok(r)
        self.assertIn("3 rows", r.stdout)
        self.assertNotIn("OVER", r.stdout)


class TestObservations(IngestEnv):

    def test_observation_appends_in_fixed_shape(self):
        # Prevents: shape drift in the append-only observations file.
        obs = "- prompt-underspecified | the prompt omitted the test path"
        r = self.run_ingest(handback_text(obs=obs))
        self.assert_ok(r)
        expected = (
            OBSERVATIONS_SEED +
            "2026-08-14 | example-plan | 03 | prompt-underspecified "
            "| the prompt omitted the test path\n"
        )
        self.assertEqual(expected, self.obs_text())

    def test_prints_observation_line_numbers(self):
        # Prevents: a SIM link citing the wrong docs/observations.md line.
        obs = ("- prompt-underspecified | the prompt omitted the test path\n"
               "- hook-friction | the stop hook fired while waiting")
        r = self.run_ingest(handback_text(obs=obs), "--check")
        self.assert_ok(r)
        self.assertIn("Observations appended: 2 (L2, L3)", r.stdout)
        self.assertEqual(OBSERVATIONS_SEED, self.obs_text())
        r = self.run_ingest(handback_text(obs=obs))
        self.assert_ok(r)
        self.assertIn("Observations appended: 2 (L2, L3)", r.stdout)
        lines = self.obs_text().splitlines()
        self.assertIn("prompt-underspecified", lines[1])
        self.assertIn("hook-friction", lines[2])

    def test_observations_none_appends_nothing(self):
        # Prevents: fabricated filler lines in the observations file.
        r = self.run_ingest(handback_text(obs="none"))
        self.assert_ok(r)
        self.assertEqual(OBSERVATIONS_SEED, self.obs_text())

    def test_unknown_observation_tag_fails_closed(self):
        # Prevents: erosion of the closed tag vocabulary.
        obs = "- bogus-tag | not a real tag"
        self.assert_failed_untouched(self.run_ingest(handback_text(obs=obs)))

    def test_new_tags_accepted(self):
        # Prevents: the E024 vocabulary failing ingest closed -- every one of
        # these lines would otherwise have to be filed as `other`.
        tags = ["hook-friction", "scope-drift", "sources-conflict",
                "step-unexecutable", "step-misbehaves", "mode-missing",
                "marker-misarmed", "lockstep-missed", "gate-leaked",
                "session-split"]
        obs = "\n".join("- {0} | example".format(t) for t in tags)
        r = self.run_ingest(handback_text(obs=obs))
        self.assert_ok(r)
        for t in tags:
            self.assertIn("| 03 | {0} | example\n".format(t), self.obs_text())

    def test_retired_and_reserved_tags_fail_closed(self):
        # Prevents: the retired handback-thin tag coming back, and a closing
        # line smuggled into the observations file through a handback
        # (`disposition` is written only by close_observations.py).
        for tag in ["handback-thin", "disposition"]:
            with self.subTest(tag=tag):
                self.state.write_text(STATE_DOC, encoding="utf-8")
                self.observations.write_text(OBSERVATIONS_SEED,
                                             encoding="utf-8")
                obs = "- {0} | x".format(tag)
                self.assert_failed_untouched(
                    self.run_ingest(handback_text(obs=obs)))


class TestDispatchedTransitions(IngestEnv):

    def test_complete_clears_dispatched_row(self):
        # Prevents: a finished session lingering as an outstanding expectation.
        r = self.run_ingest(handback_text(status="COMPLETE"))
        self.assert_ok(r)
        self.assertNotIn("| 03 |", self.state_text())

    def test_partial_updates_dispatched_status(self):
        # Prevents: a partial return reading as still-outstanding on resume.
        delta = (
            "ADD (one row):\n"
            "| - | Partial progress landed. | `measured` | `fact` | - |"
        )
        r = self.run_ingest(handback_text(status="PARTIAL", delta=delta))
        self.assert_ok(r)
        text = self.state_text()
        self.assertIn("| 03 |", text)
        self.assertIn("PARTIAL", text)
        self.assertIn(DATE, text)
        self.assertIn("| E004 | Partial progress landed.", text)

    def test_minimal_abandoned_handback_ingests(self):
        # Prevents: the ~3-line abandon escape hatch getting more expensive.
        hb = "Status: ABANDONED\n\nBlocked on credentials; nothing was changed.\n"
        r = self.run_ingest(hb)
        self.assert_ok(r)
        text = self.state_text()
        self.assertIn("ABANDONED", text)
        self.assertIn("| E001 |", text)
        self.assertIn("| E003 |", text)
        self.assertEqual(OBSERVATIONS_SEED, self.obs_text())

    def test_open_stub_changes_nothing(self):
        # Prevents: ingesting a dead session's placeholder stub as content.
        hb = (
            "Status: OPEN\n\n" + RECEIPT +
            "\n## Delta\n\n(not yet finalized)\n\n"
            "## For the next session\n\n(not yet finalized)\n\n"
            "## Structural observations\n\n(not yet finalized)\n"
        )
        r = self.run_ingest(hb)
        self.assert_ok(r)
        self.assertEqual(STATE_DOC, self.state_text())
        self.assertEqual(OBSERVATIONS_SEED, self.obs_text())
        self.assertIn("OPEN", r.stdout)


class TestModes(IngestEnv):

    def test_check_mode_writes_nothing(self):
        # Prevents: a dry-run that isn't.
        delta = (
            "ADD (one row):\n"
            "| - | Would be added. | `measured` | `fact` | - |"
        )
        obs = "- other | would be appended"
        r = self.run_ingest(handback_text(delta=delta, obs=obs), "--check")
        self.assert_ok(r)
        self.assertEqual(STATE_DOC, self.state_text())
        self.assertEqual(OBSERVATIONS_SEED, self.obs_text())
        self.assertIn("check", r.stdout.lower())

    def test_open_manual_block_counted_not_applied(self):
        # Prevents: the script writing ## Open (orchestrator-manual scope).
        delta = (
            "ADD (one row):\n"
            "| - | An established fact. | `measured` | `fact` | - |\n"
            "\n"
            "OPEN (orchestrator-manual):\n"
            "| A new open question? | The next step. | Low. | The user. | open |"
        )
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        text = self.state_text()
        self.assertNotIn("A new open question?", text)
        self.assertIn("| E004 | An established fact.", text)
        self.assertIn("1", r.stdout)
        self.assertIn("manual", r.stdout.lower())

    def test_missing_dispatched_row_warns_but_applies(self):
        # Prevents: a hand-tidied ## Dispatched blocking a valid ingest.
        doc = STATE_DOC.replace(
            "| 03 | docs/prompts/x.md | docs/orchestration/example-plan/handbacks/03.md | Dispatched 2026-08-14; outstanding. |\n",
            "",
        )
        self.state.write_text(doc, encoding="utf-8")
        delta = (
            "ADD (one row):\n"
            "| - | Applies anyway. | `measured` | `fact` | - |"
        )
        r = self.run_ingest(handback_text(delta=delta))
        self.assert_ok(r)
        self.assertIn("WARN", r.stdout)
        self.assertIn("| E004 | Applies anyway.", self.state_text())


SCOPE_LINES = (
    '- "also do the README" | overrides: prompt item 2 | README rewrite is in scope\n'
    '- "drop item 3" | overrides: E017 | split close moves to session 03'
)


class TestScopeChanges(IngestEnv):
    def test_scope_changes_surface_first_and_are_not_applied(self):
        # Prevents: a re-scope buried under the Added/Changed lines where the
        # orchestrator skims past it -- or silently written into state.
        result = self.run_ingest(handback_text(scope=SCOPE_LINES))
        self.assert_ok(result)
        out = result.stdout
        self.assertIn("Scope changes", out)
        self.assertIn('"also do the README"', out)
        self.assertIn('"drop item 3"', out)
        self.assertLess(out.index("Scope changes"), out.index("OK"))
        self.assertNotIn("also do the README", self.state_text())

    def test_none_prints_nothing_alarming(self):
        result = self.run_ingest(handback_text())
        self.assert_ok(result)
        self.assertIn("Scope changes: none", result.stdout)

    def test_pre_v3_handback_without_section_still_ingests(self):
        # Prevents: a handback written before the section existed becoming
        # un-ingestable.
        result = self.run_ingest(handback_text(scope=None))
        self.assert_ok(result)
        self.assertIn("no ## Scope changes section", result.stdout)

    def test_malformed_scope_line_fails_closed(self):
        # Prevents: an unparseable scope note slipping through with state
        # already partly applied.
        result = self.run_ingest(
            handback_text(delta="ADD\n| - | x | - | `fact` | - |",
                          scope="- the user dropped item 3")
        )
        self.assert_failed_untouched(result)
        self.assertIn("FAIL scope:", result.stdout)


if __name__ == "__main__":
    unittest.main()


ADD_ROW = "| - | Addendum fact from extra work. | `measured` | `fact` | - |"
FIRST_ROW = "| - | First handback fact. | `measured` | `fact` | - |"


def addendum_text(status="COMPLETE", link=None, delta=None,
                  scope='- "also do the extra thing" | overrides: prompt '
                        'item 2 | extra work added after the send'):
    """An addendum handback: Status, the Addendum to: link, the receipt
    copied from the first handback, then the same four sections."""
    if link is None:
        link = "docs/orchestration/{0}/handbacks/{1}.md".format(PLAN, SESSION)
    link_line = "" if link is False else "Addendum to: {0}\n".format(link)
    if delta is None:
        delta = "ADD\n\n" + ADD_ROW
    return (
        "Status: {0}\n{1}\n{2}\n"
        "## Scope changes\n\n{3}\n\n"
        "## Delta\n\n{4}\n\n"
        "## For the next session\n\n- nothing more.\n\n"
        "## Structural observations\n\nnone\n"
    ).format(status, link_line, RECEIPT, scope, delta)


class TestAddendumHandback(IngestEnv):
    """Scope item 4 (E028, E030): extra work asked after a session already
    reported goes in <NN>-add<k>.md, ingested on its own."""

    def setUp(self):
        super(TestAddendumHandback, self).setUp()
        self.addendum = self.handbacks / "{0}-add1.md".format(SESSION)

    def write_first(self, text=None):
        self.handback.write_text(
            text or handback_text(delta="ADD\n\n" + FIRST_ROW),
            encoding="utf-8")

    def run_addendum(self, text, *extra):
        self.addendum.write_text(text, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(INGEST), "--state", str(self.state),
             str(self.addendum), "--date", DATE] + list(extra),
            capture_output=True, text=True, timeout=30,
        )

    def test_addendum_applies_rows_and_leaves_dispatched_alone(self):
        # Prevents: an addendum being refused by the <NN>.md filename rule,
        # or clearing / rewriting a ## Dispatched row it does not own.
        self.write_first()
        r = self.run_addendum(addendum_text())
        self.assert_ok(r)
        state = self.state_text()
        self.assertIn("| E004 | Addendum fact from extra work.", state)
        self.assertIn("- Next row ID: E005", state)
        self.assertIn("| 03 | docs/prompts/x.md |", state,
                      "an addendum must never touch ## Dispatched")
        self.assertIn("addendum 1", r.stdout)
        self.assertIn("extra work added after the send", r.stdout,
                      "the addendum's scope change must surface first")

    def test_second_ingest_reads_only_the_addendum(self):
        # Prevents: a second ingest re-reading or re-applying the first
        # handback (E030) -- after the first is ingested, its Delta is
        # corrupted on disk; the addendum ingest must still pass and add
        # only its own row.
        self.write_first()
        first = subprocess.run(
            [sys.executable, str(INGEST), "--state", str(self.state),
             str(self.handback), "--date", DATE],
            capture_output=True, text=True, timeout=30)
        self.assert_ok(first)
        self.assertIn("| E004 | First handback fact.", self.state_text())
        self.write_first(handback_text(
            delta="| not | a | marker | block | row |"))
        r = self.run_addendum(addendum_text())
        self.assert_ok(r)
        state = self.state_text()
        self.assertIn("| E005 | Addendum fact from extra work.", state)
        self.assertEqual(1, state.count("First handback fact."),
                         "the first handback's row must not be re-applied")
        self.assertIn("- Next row ID: E006", state)

    def test_unlinked_or_early_addendum_fails_closed(self):
        # Prevents: an orphan addendum, one pointing at another session's
        # handback, or one written while the first handback is missing or
        # still OPEN (an early, incomplete report -- E028) being ingested.
        cases = [
            ("no link line", addendum_text(link=False), True),
            ("wrong target", addendum_text(
                link="docs/orchestration/{0}/handbacks/02.md".format(PLAN)),
             True),
            ("first missing", addendum_text(), False),
        ]
        for label, text, write_first in cases:
            with self.subTest(case=label):
                if self.handback.exists():
                    self.handback.unlink()
                if write_first:
                    self.write_first()
                r = self.run_addendum(text)
                self.assert_failed_untouched(r)
                self.assertIn("FAIL addendum", r.stdout)
        with self.subTest(case="first still OPEN"):
            self.write_first(handback_text(status="OPEN"))
            r = self.run_addendum(addendum_text())
            self.assert_failed_untouched(r)
            self.assertIn("FAIL addendum", r.stdout)
            self.assertIn("OPEN", r.stdout)

    def abandoned_addendum(self, link=None):
        link = link or "docs/orchestration/{0}/handbacks/{1}.md".format(
            PLAN, SESSION)
        return "Status: ABANDONED\nAddendum to: {0}\n\nStopped.\n".format(link)

    def test_abandoned_addendum_first_missing_or_open_ingests_with_warning(self):
        # Code review 02 finding 2 (E052). Prevents: the ingest refusing an
        # ABANDONED addendum the Stop hook allowed (the hook no longer reads
        # the first handback on the abandon path), so the plan is stuck with
        # an addendum no one can fix.
        for label, first in (("missing", None), ("OPEN", "OPEN")):
            with self.subTest(case=label):
                if self.handback.exists():
                    self.handback.unlink()
                if first:
                    self.write_first(handback_text(status=first))
                self.addendum = self.handbacks / "{0}-add{1}.md".format(
                    SESSION, 1 if first is None else 2)
                r = self.run_addendum(self.abandoned_addendum())
                self.assert_ok(r)
                self.assertIn("WARN", r.stdout)
                self.assertIn("{0}.md".format(SESSION), r.stdout)
                self.assertNotIn("FAIL", r.stdout)

    def test_abandoned_addendum_with_delta_first_missing_or_open_fails(self):
        # Code review 03 finding 1 (E054). Prevents: an ABANDONED addendum's
        # Delta rows being applied when its first handback is missing (rows
        # for a session never ingested) or OPEN (the reopened first handback
        # later ingested with the same work, so the rows land twice).
        for label, first in (("missing", None), ("OPEN", "OPEN")):
            with self.subTest(case=label):
                if self.handback.exists():
                    self.handback.unlink()
                if first:
                    self.write_first(handback_text(status=first))
                r = self.run_addendum(addendum_text(status="ABANDONED"))
                self.assert_failed_untouched(r)
                self.assertIn("FAIL addendum", r.stdout)
                self.assertIn("{0}.md".format(SESSION), r.stdout)

    def test_abandoned_addendum_delta_none_first_missing_warns(self):
        # Prevents: the fix treating a written-out '## Delta' holding only
        # 'none' as rows, so a sectioned abandon is refused like one with rows.
        r = self.run_addendum(addendum_text(status="ABANDONED", delta="none"))
        self.assert_ok(r)
        self.assertIn("WARN addendum", r.stdout)
        self.assertNotIn("FAIL", r.stdout)

    def test_non_utf8_first_handback_never_crashes(self):
        # Code review 04 finding 3 (E056). Prevents: a first handback with a
        # pasted Windows-1252 quote crashing the ingest with a traceback.
        # Unreadable counts like missing: the three-line abandon ingests with
        # a warning, an addendum with rows fails closed, both saying UTF-8.
        self.handback.write_bytes(b"Status: COMPLETE\n\x93quoted\x94\n")
        r = self.run_addendum(self.abandoned_addendum(), "--check")
        self.assert_ok(r)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("WARN addendum", r.stdout)
        self.assertIn("UTF-8", r.stdout)
        self.addendum = self.handbacks / "{0}-add2.md".format(SESSION)
        r = self.run_addendum(addendum_text(status="ABANDONED"))
        self.assert_failed_untouched(r)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("UTF-8", r.stdout)

    def test_non_utf8_handback_fails_without_traceback(self):
        # Code review 04 finding 3, the same gap in the ingest's own read of
        # the handback. Prevents: a traceback instead of a FAIL line.
        self.write_first()
        self.addendum.write_bytes(b"Status: ABANDONED\n\x93x\x94\n")
        r = subprocess.run(
            [sys.executable, str(INGEST), "--state", str(self.state),
             str(self.addendum), "--date", DATE],
            capture_output=True, text=True, timeout=30)
        self.assert_failed_untouched(r)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("FAIL read", r.stdout)

    def test_abandoned_addendum_wrong_link_still_fails(self):
        # Prevents: the relaxation dropping the link-line check, so an
        # abandoned addendum naming another session's handback is accepted.
        self.write_first()
        r = self.run_addendum(self.abandoned_addendum(
            link="docs/orchestration/{0}/handbacks/02.md".format(PLAN)))
        self.assert_failed_untouched(r)
        self.assertIn("FAIL addendum", r.stdout)

    def test_partial_addendum_first_missing_still_fails(self):
        # Prevents: the ABANDONED relaxation leaking onto PARTIAL, which
        # carries rows and must wait for a finalized first handback.
        r = self.run_addendum(addendum_text(status="PARTIAL"))
        self.assert_failed_untouched(r)
        self.assertIn("FAIL addendum", r.stdout)

    def test_other_suffixes_still_fail_the_filename_rule(self):
        # Prevents: loosening the <NN>.md rule beyond the one addendum
        # shape -- a stray 03-extra.md is not a handback.
        self.write_first()
        stray = self.handbacks / "03-extra.md"
        stray.write_text(addendum_text(), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(INGEST), "--state", str(self.state),
             str(stray), "--date", DATE],
            capture_output=True, text=True, timeout=30)
        self.assert_failed_untouched(r)
        self.assertIn("FAIL args", r.stdout)


class TestAddendumIngestedOnce(TestAddendumHandback):
    """Code review 01 finding 1 (E042): an addendum ingested twice stamped
    its ADD rows twice. The ingest now leaves a durable mark in the state
    file's ## Orchestrator log -- '- Addenda ingested: <NN>-add<k>, ...' --
    in the same atomic write, and refuses a second ingest of a marked one."""

    def ingest_twice(self, *extra):
        self.write_first()
        first = self.run_addendum(addendum_text())
        self.assert_ok(first)
        after_first = self.state_text()
        second = self.run_addendum(addendum_text(), *extra)
        return after_first, second

    def test_addendum_second_ingest_refused(self):
        # Prevents: a held SendMessage arriving after the user already told
        # the orchestrator by hand, so 03-add1.md is ingested twice and its
        # row is stamped as both E004 and E005.
        after_first, second = self.ingest_twice()
        self.assertIn("- Addenda ingested: 03-add1", after_first,
                      "the first ingest must leave the durable mark")
        self.assertEqual(1, second.returncode, second.stdout)
        self.assertIn("FAIL addendum", second.stdout)
        self.assertIn("already ingested", second.stdout)
        self.assertEqual(after_first, self.state_text(),
                         "a refused second ingest must leave state untouched")
        self.assertEqual(1, self.state_text().count("Addendum fact from extra"))

    def test_addendum_second_ingest_refused_in_check_mode(self):
        # Prevents: --check printing OK for an already-ingested addendum, so
        # the session's own check and the orchestrator's lock (b) pass it.
        after_first, second = self.ingest_twice("--check")
        self.assertEqual(1, second.returncode, second.stdout)
        self.assertIn("already ingested", second.stdout)
        self.assertEqual(after_first, self.state_text())

    def test_addendum_ingest_appends_to_existing_mark(self):
        # Prevents: a second, different addendum overwriting the mark (so the
        # first could be ingested again) or writing a second mark line.
        self.write_first()
        self.assert_ok(self.run_addendum(addendum_text()))
        add2 = self.handbacks / "{0}-add2.md".format(SESSION)
        add2.write_text(addendum_text(), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(INGEST), "--state", str(self.state),
             str(add2), "--date", DATE],
            capture_output=True, text=True, timeout=30)
        self.assert_ok(r)
        state = self.state_text()
        self.assertEqual(1, state.count("- Addenda ingested:"))
        self.assertIn("- Addenda ingested: 03-add1, 03-add2", state)

    def test_abandoned_addendum_is_marked_too(self):
        # Prevents: an ABANDONED addendum (no rows) being re-ingestable --
        # every non-OPEN addendum ingest is marked.
        self.write_first()
        text = ("Status: ABANDONED\nAddendum to: docs/orchestration/{0}/"
                "handbacks/{1}.md\n\nStopped; nothing more was "
                "changed.\n").format(PLAN, SESSION)
        self.assert_ok(self.run_addendum(text))
        self.assertIn("- Addenda ingested: 03-add1", self.state_text())
        self.assertEqual(1, self.run_addendum(text).returncode)

    def test_first_handback_ingest_never_writes_the_mark(self):
        # Prevents: the mark appearing for a plain <NN>.md ingest.
        r = self.run_ingest(handback_text(delta="ADD\n\n" + FIRST_ROW))
        self.assert_ok(r)
        self.assertNotIn("Addenda ingested", self.state_text())
