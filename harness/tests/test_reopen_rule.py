"""Text tests for the reopen-to-OPEN rule (code review 01 finding 3, E042).

In manual hand-off mode (no 'Orchestrator session:' field) the user tells
the orchestrator directly, so a session cannot know whether its terminal
handback was already ingested. Reopening an ingested handback re-feeds its
old ADD rows at the next ingest, stamping them twice. The rule therefore
asks the user before reopening and uses an addendum when unsure. Both the
command (owner of the session's steps) and the handback schema (owner of
the reopen / frozen rule) must say so, in lockstep.

Stdlib-only. Run with: python3 -m unittest discover .claude/harness/tests
"""

import re
import unittest

from helpers import HARNESS_ROOT

GRILL = HARNESS_ROOT / "commands" / "grill_and_implement.md"
SCHEMA = HARNESS_ROOT / "harness" / "templates" / "handback_schema.md"


def section(text, start, stop):
    i = text.index(start)
    j = text.index(stop, i + len(start))
    return " ".join(text[i:j].split())


class TestReopenAsksInManualMode(unittest.TestCase):

    def test_grill_reopen_rule_asks_and_defaults_to_addendum(self):
        # Prevents: a manual-mode session reopening and re-finalizing a
        # handback the orchestrator already ingested (its rows then land
        # twice at the next ingest).
        text = section(GRILL.read_text(encoding="utf-8"),
                       "**More work asked before the report",
                       "### Tell the orchestrator")
        self.assertIn("Orchestrator session:", text)
        self.assertIn("AskUserQuestion", text)
        self.assertRegex(text, r"(?i)not sure")
        self.assertRegex(text, r"(?i)addendum")
        # The safe answer comes first and is the recommended one.
        self.assertRegex(
            text, r"Already told, or not sure: use an addendum.{0,40}"
                  r"\(recommended.{0,200}Not told yet: reopen")

    def test_schema_reopen_rule_matches(self):
        # Prevents: the schema still allowing a silent reopen while the
        # command asks first (a lockstep miss).
        text = section(SCHEMA.read_text(encoding="utf-8"),
                       "## Reopening, the report, and the frozen handback",
                       "## Addendum handbacks")
        self.assertIn("Orchestrator session:", text)
        self.assertRegex(text, r"(?i)asks the user")
        self.assertRegex(text, r"(?i)not sure.{0,80}addendum")


class TestReopenAsksUnlessSent(unittest.TestCase):
    """Code review 02 finding 1 (E052): with the 'Orchestrator session:'
    field the rule said no question was needed, but PARTIAL and ABANDONED
    never send, and a send can fail or be held -- the user then tells the
    orchestrator by hand, it ingests, and a silent reopen stamps the old
    ADD rows twice. The question is now skipped only when the session knows
    the answer: it sent "Handback ready" itself (addendum, frozen) or the
    user just chose "More work" at its own pre-send question."""

    def grill_rule(self):
        return section(GRILL.read_text(encoding="utf-8"),
                       "**More work asked before the report",
                       "### Tell the orchestrator")

    def test_grill_no_longer_exempts_the_field(self):
        # Prevents: a session with the field reopening an already-ingested
        # PARTIAL / ABANDONED handback without asking.
        text = self.grill_rule()
        self.assertNotIn("With the field, no question is needed", text)
        self.assertIn("Handback ready", text)
        for case in ("PARTIAL", "ABANDONED", "failed", "held"):
            self.assertIn(case, text, case)

    def test_grill_sent_means_addendum(self):
        # Prevents: a session that did send reopening the frozen handback.
        text = self.grill_rule()
        self.assertRegex(
            text, r"(?i)sen[dt] \"Handback ready\".{0,40}frozen.{0,40}"
                  r"addendum")

    def test_schema_matches(self):
        # Prevents: a lockstep miss -- the schema keeping the narrower
        # "without the field" wording while the command asks more often.
        text = section(SCHEMA.read_text(encoding="utf-8"),
                       "## Reopening, the report, and the frozen handback",
                       "## Addendum handbacks")
        self.assertIn("Handback ready", text)
        for case in ("PARTIAL", "ABANDONED", "failed", "held"):
            self.assertIn(case, text, case)


if __name__ == "__main__":
    unittest.main()
