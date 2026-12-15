"""Behavioral tests for the harness status line, hooks/statusline.py.

Claude Code runs the status line command after every assistant message and
pipes a JSON document to it on stdin (documented at
code.claude.com/docs/en/statusline; the field set was confirmed by a live
capture on Claude Code 2.1.347). Whatever the script prints becomes the
status line; a non-zero exit or empty output blanks it. These tests feed
sample stdin JSON and fixture project trees (session markers under
.claude/, state files and handbacks under docs/orchestration/) and pin:

1. full input -- model, effort, context bar, cache share and cost all show
   (a key-name drift would otherwise drop an item silently);
2. bar colour bands -- green / yellow / red by fill (a wrong band hides a
   nearly full context);
   context tokens -- used/total in the /context style (60K/200K, 300K/1M)
   from total_input_tokens and context_window_size, the bar on the same
   ratio, no percent text, and the part hidden when either is missing;
   the bar COLOUR by closeness to auto-compact (used_percentage), falling
   back to the full-window share when that is null;
3. missing fields -- the pre-first-reply shape (nulls, no effort) and an
   empty object still print a line (a crash blanks the line at start);
4. malformed JSON / empty stdin -- a minimal line, never a traceback;
5. no plan -- docs/ absent, or docs/ without orchestration: one line only;
6. dispatched-session window -- this session's handback marker picks its
   plan and session number, with the handback's own status;
7. orchestrator window -- an orchestrator marker naming this session picks
   its plan even when another plan is ACTIVE;
8. handback waiting -- a Dispatched row whose handback is terminal shows the
   flag; an OPEN handback does not (no false alarm); a row the ingest
   kept as "Returned ..." is ingested: no flag, never the current session
   while a live row exists, no session label when only such rows remain;
9. terminal plan -- a COMPLETE state file never shows;
10. several active plans, unrelated window -- a count plus the waiting plan;
11. git -- no repo: no branch part; a new file: branch plus mark; clean:
    branch without mark;
12. corrupt marker / unreadable state -- degrades to no plan line.

Every case asserts exit 0 and an empty stderr (no traceback).

Stdlib-only. Run with: python3 -m unittest discover .claude/harness/tests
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

from helpers import HARNESS_ROOT

STATUSLINE = HARNESS_ROOT / "hooks" / "statusline.py"

SESSION_ID = "11111111-2222-3333-4444-555555555555"
OTHER_ID = "99999999-8888-7777-6666-555555555555"

GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
GREY = "\033[90m"
ANSI_RE = re.compile("\033\\[[0-9;]*m")


def full_input(project_dir, **overrides):
    """A stdin payload in the documented shape, after a first reply."""
    data = {
        "session_id": SESSION_ID,
        "transcript_path": "/tmp/none.jsonl",
        "cwd": str(project_dir),
        "model": {"id": "claude-example-1", "display_name": "Example 1"},
        "workspace": {
            "current_dir": str(project_dir),
            "project_dir": str(project_dir),
            "added_dirs": [],
        },
        "version": "2.1.347",
        "cost": {"total_cost_usd": 1.2345},
        "context_window": {
            "context_window_size": 200000,
            "total_input_tokens": 60000,
            "used_percentage": 75,
            "current_usage": {
                "input_tokens": 100,
                "output_tokens": 20,
                "cache_creation_input_tokens": 100,
                "cache_read_input_tokens": 800,
            },
        },
        "effort": {"level": "high"},
    }
    data.update(overrides)
    return data


def state_file(status, dispatched_rows):
    rows = "\n".join(
        "| {0} | docs/prompts/x/{1}.md | {2} | {3} |".format(nn, nn, hb, st)
        for nn, hb, st in dispatched_rows
    )
    return (
        "# Orchestration State: fixture\n\n"
        "Status: {0}\n\n"
        "## Objective\n\nobjective\n\n"
        "## Established\n\n"
        "| ID | Statement | Provenance | Disposition | Revisit trigger |\n"
        "|---|---|---|---|---|\n\n"
        "## Dispatched\n\n"
        "| Session | Prompt path | Handback path | Status |\n"
        "|---|---|---|---|\n"
        "{1}\n\n"
        "## Orchestrator log\n\n- Incarnations: 1\n"
    ).format(status, rows)


class StatuslineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="statusline_test_"))
        self.project = self.tmp / "project"
        (self.project / ".claude").mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ---------------------------------------------------------

    def run_sl(self, stdin_text, cwd=None):
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("CLAUDE") and k != "NO_COLOR"
        }
        proc = subprocess.run(
            [sys.executable, str(STATUSLINE)],
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=str(cwd or self.project),
            env=env,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "", "stderr must stay empty")
        return proc.stdout

    def run_json(self, data):
        return self.run_sl(json.dumps(data))

    def lines(self, out):
        """Non-empty output rows with colour codes stripped (text checks)."""
        plain = ANSI_RE.sub("", out)
        return [ln for ln in plain.splitlines() if ln.strip()]

    # -- 13. colours -------------------------------------------------------

    def test_empty_bar_cells_are_grey(self):
        out = self.run_json(full_input(self.project))  # 60K of 200K -> 3 filled
        self.assertIn(GREY + "░" * 7, out)
        self.assertIn(YELLOW + "█" * 3, out)  # 75% of the way to auto-compact

    def test_parts_get_distinct_colours(self):
        """Model, effort, cache, cost and branch each carry their own
        colour (a regression to one colour for everything is what the
        user asked to fix)."""
        subprocess.run(["git", "-C", str(self.project), "init", "-q", "-b", "trunk"],
                       check=True, capture_output=True)
        out = self.run_json(full_input(self.project))
        codes = {}
        for label in ("Example 1", "high", "cache 80%", "$1.23", "trunk"):
            idx = out.index(label)
            codes[label] = out[:idx][out[:idx].rindex("\033["):]
        self.assertEqual(len(set(codes.values())), 5, codes)

    def test_waiting_flag_and_terminal_status_are_coloured(self):
        self.write_plan(
            "alpha", "ACTIVE", [("08", "dispatched 2026-01-01")],
            handbacks={"08": "COMPLETE"},
        )
        out = self.run_json(full_input(self.project))
        self.assertRegex(out, "\033\\[[0-9;]+mCOMPLETE")
        self.assertRegex(out, "\033\\[[0-9;]+mhandback waiting")

    def write(self, rel, text):
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_plan(self, name, status, rows, handbacks=None):
        """rows: (NN, dispatched-status); handbacks: {NN: handback Status}."""
        full_rows = []
        for nn, st in rows:
            hb = "docs/orchestration/{0}/handbacks/{1}.md".format(name, nn)
            full_rows.append((nn, hb, st))
            if handbacks and nn in handbacks:
                self.write(hb, "Status: {0}\n\nbody\n".format(handbacks[nn]))
        self.write(
            "docs/orchestration/{0}_state.md".format(name),
            state_file(status, full_rows),
        )

    def write_session_marker(self, plan, nn, session_id=SESSION_ID):
        self.write(
            ".claude/handback_{0}_session.json".format(session_id),
            json.dumps(
                {
                    "session_id": session_id,
                    "plan_name": plan,
                    "session_number": nn,
                    "handback_path": "docs/orchestration/{0}/handbacks/{1}.md".format(
                        plan, nn
                    ),
                }
            ),
        )

    def write_orchestrator_marker(self, plan, session_id=SESSION_ID):
        self.write(
            ".claude/orchestrator_{0}_session.json".format(plan),
            json.dumps(
                {
                    "session_id": session_id,
                    "plan_name": plan,
                    "state_path": "docs/orchestration/{0}_state.md".format(plan),
                }
            ),
        )

    def git(self, *args):
        subprocess.run(
            ["git", "-C", str(self.project)] + list(args),
            check=True,
            capture_output=True,
        )

    def init_repo(self):
        self.git("init", "-q", "-b", "trunk")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        (self.project / "a.txt").write_text("a\n")
        (self.project / ".gitignore").write_text(".claude/\ndocs/\n")
        self.git("add", "a.txt", ".gitignore")
        self.git("commit", "-q", "-m", "init")

    # -- 1. full input -----------------------------------------------------

    def test_full_input_shows_every_item(self):
        out = self.run_json(full_input(self.project))
        lines = self.lines(out)
        self.assertEqual(len(lines), 1, out)
        line = lines[0]
        self.assertIn("Example 1", line)
        self.assertIn("high", line)
        self.assertIn("60K/200K", line)
        self.assertIn("cache 80%", line)  # 800 / (100 + 800 + 100)
        self.assertIn("$1.23", line)

    def test_cache_share_falls_back_to_prompt_cache_hit_ratio(self):
        data = full_input(self.project)
        data["context_window"]["current_usage"] = None
        data["prompt_cache"] = {"hit_ratio": 0.42}
        out = self.run_json(data)
        self.assertIn("cache 42%", out)

    # -- 2. colour bands ---------------------------------------------------

    def bar_colour(self, pct):
        """Colour by closeness to auto-compact (used_percentage); the fill
        stays at 60K of 200K whatever the colour."""
        data = full_input(self.project)
        data["context_window"]["used_percentage"] = pct
        out = self.run_json(data)
        idx = out.index("60K/200K")
        prefix = out[:idx]
        found = [(prefix.rfind(c), c) for c in (GREEN, YELLOW, RED)]
        return max(found)[1]

    def test_bar_bands(self):
        self.assertEqual(self.bar_colour(30), GREEN)
        self.assertEqual(self.bar_colour(70), YELLOW)
        self.assertEqual(self.bar_colour(90), RED)

    def test_no_color_env_drops_escapes(self):
        env_out = subprocess.run(
            [sys.executable, str(STATUSLINE)],
            input=json.dumps(full_input(self.project)),
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=str(self.project),
            env=dict(
                [(k, v) for k, v in os.environ.items() if not k.startswith("CLAUDE")]
                + [("NO_COLOR", "1")]
            ),
            timeout=20,
        )
        self.assertEqual(env_out.returncode, 0)
        self.assertNotIn("\033[", env_out.stdout)
        self.assertIn("60K/200K", env_out.stdout)

    # -- 3. missing fields -------------------------------------------------

    def test_pre_first_reply_shape(self):
        data = full_input(self.project)
        del data["effort"]
        data["cost"] = {"total_cost_usd": 0}
        data["context_window"] = {
            "context_window_size": None,
            "total_input_tokens": None,
            "current_usage": None,
            "used_percentage": None,
        }
        data["prompt_cache"] = None
        out = self.run_json(data)
        lines = self.lines(out)
        self.assertEqual(len(lines), 1, out)
        self.assertIn("Example 1", lines[0])
        self.assertNotIn("%", lines[0])
        self.assertNotIn("cache", lines[0])
        self.assertNotIn("/", lines[0])
        self.assertNotIn("░", lines[0])

    def test_live_pre_first_reply_shows_zero_of_window(self):
        """The live 2.1.347 shape before the first reply: tokens 0 (not
        null) and the size present -> an all-grey bar and 0/1M."""
        data = full_input(self.project)
        data["context_window"] = {
            "total_input_tokens": 0,
            "context_window_size": 1000000,
            "current_usage": None,
            "used_percentage": None,
        }
        out = self.run_json(data)
        self.assertIn(GREY + "░" * 10, out)
        self.assertIn("0/1M", self.lines(out)[0])

    # -- 14. context tokens (E022, E025) -----------------------------------

    def context_text(self, total, size, **extra):
        data = full_input(self.project)
        cw = {"current_usage": None, "used_percentage": 50}
        if total is not None:
            cw["total_input_tokens"] = total
        if size is not None:
            cw["context_window_size"] = size
        cw.update(extra)
        data["context_window"] = cw
        out = self.run_json(data)
        return out, self.lines(out)[0]

    def test_fill_follows_tokens_colour_follows_auto_compact(self):
        """used_percentage (auto-compact window) says 75; tokens say 30% of
        the full window -- the fill follows the tokens (E022), the colour
        follows closeness to auto-compact (yellow), not the 30% (green)."""
        out = self.run_json(full_input(self.project))
        self.assertIn(YELLOW + "█" * 3, out)
        self.assertIn(GREY + "░" * 7, out)
        self.assertNotIn(GREEN + "█", out)
        self.assertIn("60K/200K", self.lines(out)[0])

    def test_colour_falls_back_to_full_window_without_used_percentage(self):
        """used_percentage null (e.g. after /compact) while tokens are known:
        colour by the full-window share rather than dropping the bar."""
        out, line = self.context_text(180000, 200000, used_percentage=None)
        self.assertIn(RED + "█" * 9, out)
        self.assertIn("180K/200K", line)

    def test_one_million_window(self):
        out, line = self.context_text(300000, 1000000)
        self.assertIn("300K/1M", line)
        self.assertIn(GREEN + "█" * 3, out)
        self.assertIn(GREY + "░" * 7, out)
        self.assertNotIn("1000K", line)

    def test_missing_window_size_hides_context(self):
        out, line = self.context_text(60000, None)
        self.assertNotIn("/", line)
        self.assertNotIn("░", line)
        self.assertNotIn("█", line)
        self.assertIn("$1.23", line)  # rest of the line still prints

    def test_missing_tokens_hides_context(self):
        out, line = self.context_text(None, 200000)
        self.assertNotIn("/", line)
        self.assertNotIn("░", line)
        self.assertIn("Example 1", line)

    def test_zero_or_wrong_type_window_hides_context(self):
        for size in (0, -5, "200000", True):
            out, line = self.context_text(60000, size)
            self.assertNotIn("/", line, size)
            self.assertNotIn("░", line, size)

    def test_no_percent_sign_in_context_part(self):
        out = self.run_json(full_input(self.project))
        line = self.lines(out)[0]
        context = line.split(" | ")[1]
        self.assertIn("60K/200K", context)
        self.assertNotIn("%", context)

    def test_token_rounding_edges(self):
        self.assertIn("850/200K", self.context_text(850, 200000)[1])
        self.assertIn("1M/1M", self.context_text(999600, 1000000)[1])
        self.assertIn("1.2M/2M", self.context_text(1250000, 2000000)[1])
        self.assertIn("101K/200K", self.context_text(101400, 200000)[1])

    def test_used_above_window_fills_bar_and_keeps_numbers(self):
        out, line = self.context_text(250000, 200000, used_percentage=100)
        self.assertIn("250K/200K", line)
        self.assertIn(RED + "█" * 10, out)

    def test_empty_object(self):
        out = self.run_json({})
        self.assertEqual(len(self.lines(out)), 1, out)

    def test_wrong_types_do_not_crash(self):
        data = {
            "model": "not-a-dict",
            "context_window": {"used_percentage": "lots", "current_usage": [1]},
            "cost": {"total_cost_usd": "free"},
            "effort": None,
            "session_id": 12,
            "workspace": [],
        }
        out = self.run_json(data)
        self.assertGreaterEqual(len(self.lines(out)), 1)

    # -- 4. malformed input ------------------------------------------------

    def test_malformed_json(self):
        out = self.run_sl("{not json")
        self.assertEqual(len(self.lines(out)), 1, out)

    def test_empty_stdin(self):
        out = self.run_sl("")
        self.assertEqual(len(self.lines(out)), 1, out)

    def test_json_not_an_object(self):
        out = self.run_sl("[1, 2, 3]")
        self.assertEqual(len(self.lines(out)), 1, out)

    # -- 5. no plan --------------------------------------------------------

    def test_no_docs_dir(self):
        out = self.run_json(full_input(self.project))
        self.assertEqual(len(self.lines(out)), 1, out)

    def test_docs_without_orchestration(self):
        (self.project / "docs" / "quick").mkdir(parents=True)
        out = self.run_json(full_input(self.project))
        self.assertEqual(len(self.lines(out)), 1, out)

    def test_project_dir_missing_on_disk(self):
        data = full_input(self.tmp / "does-not-exist")
        out = self.run_json(data)
        self.assertEqual(len(self.lines(out)), 1, out)

    # -- 6. dispatched-session window ----------------------------------------

    def test_session_marker_picks_plan_and_session(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("03", "dispatched 2026-01-01"), ("04", "dispatched 2026-01-02")],
            handbacks={"03": "OPEN", "04": "OPEN"},
        )
        self.write_plan("beta", "ACTIVE", [("01", "dispatched 2026-01-01")])
        self.write_session_marker("alpha", "03")
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("alpha", lines[1])
        self.assertIn("s03", lines[1])
        self.assertIn("OPEN", lines[1])
        self.assertNotIn("beta", lines[1])
        self.assertNotIn("waiting", lines[1])

    def test_session_marker_without_handback_file_shows_dispatched(self):
        self.write_plan("alpha", "ACTIVE", [("05", "dispatched 2026-01-01")])
        self.write_session_marker("alpha", "05")
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertIn("s05", lines[1])
        self.assertIn("dispatched", lines[1])

    def test_grill_session_marker_also_counts(self):
        self.write_plan("alpha", "ACTIVE", [("02", "dispatched 2026-01-01")])
        self.write(
            ".claude/grill_handback_{0}_session.json".format(SESSION_ID),
            json.dumps(
                {
                    "session_id": SESSION_ID,
                    "plan_name": "alpha",
                    "session_number": "02",
                    "handback_path": "docs/orchestration/alpha/handbacks/02.md",
                    "requirements_doc_path": None,
                }
            ),
        )
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertIn("alpha", lines[1])
        self.assertIn("s02", lines[1])

    # -- 7. orchestrator window -----------------------------------------------

    def test_orchestrator_marker_picks_its_plan(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("06", "dispatched 2026-01-01"), ("07", "dispatched 2026-01-02")],
            handbacks={"06": "OPEN"},
        )
        self.write_plan("beta", "ACTIVE", [("01", "dispatched 2026-01-01")])
        self.write_orchestrator_marker("alpha")
        self.write_orchestrator_marker("beta", session_id=OTHER_ID)
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("alpha", lines[1])
        self.assertIn("s07", lines[1])  # highest outstanding row
        self.assertNotIn("beta", lines[1])

    def test_plan_with_no_outstanding_session_shows_name_only(self):
        self.write_plan("alpha", "ACTIVE", [])
        self.write_orchestrator_marker("alpha")
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("alpha", lines[1])
        self.assertNotIn(" s0", lines[1])

    # -- 8. handback waiting ----------------------------------------------------

    def test_terminal_handback_raises_waiting_flag(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("08", "dispatched 2026-01-01")],
            handbacks={"08": "COMPLETE"},
        )
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("alpha", lines[1])
        self.assertIn("s08", lines[1])
        self.assertIn("COMPLETE", lines[1])
        self.assertIn("handback waiting", lines[1])

    def test_partial_and_abandoned_also_wait(self):
        for status in ("PARTIAL", "ABANDONED"):
            self.write_plan(
                "alpha",
                "ACTIVE",
                [("09", "dispatched 2026-01-01")],
                handbacks={"09": status},
            )
            lines = self.lines(self.run_json(full_input(self.project)))
            self.assertIn("handback waiting", lines[1], status)

    def test_open_handback_does_not_wait(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("10", "dispatched 2026-01-01")],
            handbacks={"10": "OPEN"},
        )
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertIn("OPEN", lines[1])
        self.assertNotIn("waiting", lines[1])

    # -- 8b. ingested (Returned) rows ---------------------------------------
    # ingest_handback.py KEEPS a PARTIAL or ABANDONED row after ingest and
    # rewrites its status to "Returned <STATUS> <date>.". Such a row is
    # ingested: never waiting, never the current session while a live row
    # exists; with only Returned rows left no session label shows.

    def test_returned_row_does_not_wait(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("03", "Returned PARTIAL 2026-01-01.")],
            handbacks={"03": "PARTIAL"},
        )
        self.write_orchestrator_marker("alpha")
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertEqual(len(lines), 2, lines)
        self.assertNotIn("waiting", lines[1])

    def test_returned_row_with_note_does_not_wait(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("04", "Returned ABANDONED 2026-01-01; closed: nothing outstanding.")],
            handbacks={"04": "ABANDONED"},
        )
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertNotIn("waiting", lines[1])

    def test_live_row_beats_higher_returned_row(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("08", "dispatched 2026-01-02"), ("09", "Returned PARTIAL 2026-01-03.")],
            handbacks={"08": "OPEN", "09": "PARTIAL"},
        )
        self.write_orchestrator_marker("alpha")
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertIn("s08", lines[1])
        self.assertNotIn("s09", lines[1])
        self.assertNotIn("waiting", lines[1])

    def test_only_returned_rows_show_no_session(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("03", "Returned PARTIAL 2026-01-01."), ("05", "Returned ABANDONED 2026-01-02.")],
            handbacks={"03": "PARTIAL", "05": "ABANDONED"},
        )
        self.write_orchestrator_marker("alpha")
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("alpha", lines[1])
        self.assertNotIn(" s0", lines[1])
        self.assertNotIn("waiting", lines[1])

    def test_returned_rows_not_listed_among_several_plans(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("02", "Returned PARTIAL 2026-01-01.")],
            handbacks={"02": "PARTIAL"},
        )
        self.write_plan("beta", "ACTIVE", [])
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertIn("2 plans active", lines[1])
        self.assertNotIn("waiting", lines[1])

    def test_non_returned_terminal_row_still_waits_beside_returned(self):
        self.write_plan(
            "alpha",
            "ACTIVE",
            [("05", "Returned PARTIAL 2026-01-01."), ("06", "dispatched 2026-01-02")],
            handbacks={"05": "PARTIAL", "06": "COMPLETE"},
        )
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertIn("s06", lines[1])
        self.assertIn("COMPLETE", lines[1])
        self.assertIn("handback waiting", lines[1])

    # -- 9. terminal plan ----------------------------------------------------------

    def test_complete_plan_never_shows(self):
        self.write_plan(
            "alpha",
            "COMPLETE",
            [("11", "dispatched 2026-01-01")],
            handbacks={"11": "COMPLETE"},
        )
        out = self.run_json(full_input(self.project))
        self.assertEqual(len(self.lines(out)), 1, out)

    def test_marker_for_terminal_plan_shows_nothing(self):
        self.write_plan("alpha", "ABANDONED", [])
        self.write_orchestrator_marker("alpha")
        out = self.run_json(full_input(self.project))
        self.assertEqual(len(self.lines(out)), 1, out)

    # -- 10. several active plans -----------------------------------------------------

    def test_several_active_plans_count_and_waiting(self):
        self.write_plan("alpha", "ACTIVE", [("01", "dispatched 2026-01-01")])
        self.write_plan(
            "beta",
            "ACTIVE",
            [("02", "dispatched 2026-01-01")],
            handbacks={"02": "COMPLETE"},
        )
        self.write_plan("gamma", "COMPLETE", [])
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("2 plans active", lines[1])
        self.assertIn("handback waiting: beta", lines[1])
        self.assertNotIn("alpha", lines[1])

    def test_several_active_plans_none_waiting(self):
        self.write_plan("alpha", "ACTIVE", [])
        self.write_plan("beta", "ACTIVE", [])
        lines = self.lines(self.run_json(full_input(self.project)))
        self.assertIn("2 plans active", lines[1])
        self.assertNotIn("waiting", lines[1])

    # -- 11. git -----------------------------------------------------------------

    def test_no_git_repo(self):
        out = self.run_json(full_input(self.project))
        self.assertNotIn("trunk", out)
        self.assertIn("Example 1", out)

    def test_clean_repo_shows_branch_without_mark(self):
        self.init_repo()
        line = self.lines(self.run_json(full_input(self.project)))[0]
        self.assertIn("trunk", line)
        self.assertNotIn("trunk*", line)

    def test_new_untracked_file_marks_branch(self):
        self.init_repo()
        (self.project / "new.txt").write_text("n\n")
        line = self.lines(self.run_json(full_input(self.project)))[0]
        self.assertIn("trunk*", line)

    def test_modified_tracked_file_marks_branch(self):
        self.init_repo()
        (self.project / "a.txt").write_text("changed\n")
        line = self.lines(self.run_json(full_input(self.project)))[0]
        self.assertIn("trunk*", line)

    def test_gitignored_file_does_not_mark(self):
        self.init_repo()
        self.write("docs/note.md", "x\n")
        line = self.lines(self.run_json(full_input(self.project)))[0]
        self.assertNotIn("trunk*", line)

    # -- 12. corrupt inputs on disk ------------------------------------------------

    def test_corrupt_session_marker_degrades(self):
        self.write(".claude/handback_{0}_session.json".format(SESSION_ID), "{oops")
        out = self.run_json(full_input(self.project))
        self.assertGreaterEqual(len(self.lines(out)), 1)

    def test_state_file_is_a_directory(self):
        (self.project / "docs" / "orchestration" / "alpha_state.md").mkdir(
            parents=True
        )
        out = self.run_json(full_input(self.project))
        self.assertEqual(len(self.lines(out)), 1, out)

    def test_marker_names_missing_plan(self):
        self.write_session_marker("ghost", "01")
        out = self.run_json(full_input(self.project))
        self.assertEqual(len(self.lines(out)), 1, out)


class BootstrapWiringTest(unittest.TestCase):
    """commands/bootstrap_to_custom_commands.md Step 6 must register the
    status line with the SAME detected-interpreter command shape the hooks
    use, pointing at the script that actually exists (a renamed script or a
    drifted command shape would leave every fresh install with a blank or
    broken status line)."""

    def test_settings_block_wires_statusline_like_the_hooks(self):
        import re

        text = (HARNESS_ROOT / "commands" / "bootstrap_to_custom_commands.md").read_text(
            encoding="utf-8"
        )
        step6 = text.split("### Step 6", 1)[1]
        block = re.search(r"```json\n(.*?)```", step6, re.S).group(1)
        settings = json.loads(block)
        sl = settings["statusLine"]
        self.assertEqual(sl["type"], "command")
        self.assertTrue(STATUSLINE.exists())
        hook_cmd = settings["hooks"]["Stop"][0]["hooks"][0]["command"]
        expected = hook_cmd.replace("enforce_phase_closing.py", "statusline.py")
        self.assertEqual(sl["command"], expected)


if __name__ == "__main__":
    unittest.main()
