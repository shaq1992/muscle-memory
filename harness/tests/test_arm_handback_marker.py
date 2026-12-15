"""Behavioral tests for the handback-marker ARMING hook.

hooks/arm_handback_marker.py is the UserPromptSubmit companion to
enforce_handback.py: the moment a dispatched prompt carrying the
"## Orchestration" block with a "- **Handback:**" field is submitted, it
writes .claude/handback_session.json deterministically, before the model
has read a word of the prompt. These tests pin the three-file marker
contract (arm_handback_marker.py writes it, enforce_handback.py reads it,
commands/grill_and_implement.md Step 0a item 2 specifies it) and the
block-shape contract (the block is produced by
harness/scripts/assemble_dispatch.py orchestration_block(); the arming
regexes must keep parsing its EXACT output).

Cases and the failures they prevent:

1. exact-block arming -- the real orchestration_block() output must arm a
   marker with exactly the keys session_id / plan_name / session_number /
   handback_path (a shape drift between assembler and arming hook would
   silently disarm every dispatched session);
2. file-referenced dispatch -- the real dispatch form is
   "/grill_and_implement @docs/prompts/<date>/<plan>_session_<NN>_prompt.md",
   where the submitted text carries NO block and the block lives in the
   @-referenced file; the hook must resolve the reference (against
   CLAUDE_PROJECT_DIR, else the payload's cwd) and arm from the file's
   contents, and a reference to a missing file must stay a silent no-op
   (a regression to literal-only scanning would pass the exact-block case
   yet disarm every orchestrated session -- the 2026-09-15 ai-mirror-demo
   session-01 miss);
3. Branch-less fallback -- plan/NN derive from the conventional handback
   path when the Branch field is absent or unparseable (a hand-edited
   dispatch must still arm);
4. silent no-ops -- no block, no Handback field, no session_id, a bare
   .md token naming a missing file, and malformed stdin all exit 0
   writing NOTHING (an arming hook that ever blocks or delays a prompt is
   worse than no hook);
5. end-to-end -- a marker written by the arming hook is honored by a copy
   of enforce_handback.py (blocks a missing handback for the same
   session_id), proving the writer and the reader agree on the schema.

6. grill-lane routing -- a requirements-GRILLING dispatch (the
   "/orchestrated_grill" line under the first H1, OR a "- **Requirements
   doc:**" field in the block) must arm ONLY the grill marker, even when
   the invocation line is missing (else enforce_handback.py wrongly blocks
   every question stop); and a grilling dispatch TYPED into
   /grill_and_implement, file-referenced or pasted inline, must arm NO
   marker at all (grill_and_implement.md Step 0 refuses it in one line
   without a handback stub, and an armed grill marker would make
   enforce_grill_handback.py block that refusal). An implementation
   dispatch typed into /grill_and_implement still arms the implementation
   marker only.

Also pinned as ACTUAL implemented behavior: the hook overwrites an
existing marker unconditionally (there is no not-clobber rule), and the
block's scope ends at the next H2 heading.

Like test_handback_hook.py, the hooks run as COPIES inside a temp tree,
so each hook's own-location-derived marker path (and enforce_handback's
project root) points at the temp tree, never at the real repository.

Stdlib-only. Run with: python3 -m unittest discover .claude/harness/tests
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import HARNESS_ROOT, PLAN_NAME

# The arming hook parses the block that assemble_dispatch.py emits; build
# the fixture prompts from the REAL orchestration_block() so any shape
# change there is exercised here automatically.
sys.path.insert(0, str(HARNESS_ROOT / "harness" / "scripts"))
from assemble_dispatch import orchestration_block  # noqa: E402

ARM_HOOK = HARNESS_ROOT / "hooks" / "arm_handback_marker.py"
HANDBACK_HOOK = HARNESS_ROOT / "hooks" / "enforce_handback.py"

# enforce_handback.py imports the shared validators at load time from a path
# computed off its OWN location (CLAUDE_DIR/harness/scripts), so a hook copy
# running inside the temp tree resolves the module inside that same tree. The
# end-to-end fixture must therefore stage the real module alongside the hook
# copy, or the enforce_handback subprocess dies with ImportError.
HANDBACK_VALIDATION = (
    HARNESS_ROOT / "harness" / "scripts" / "handback_validation.py"
)

SESSION_NUMBER = "07"
BRANCH = "{0}-session-{1}".format(PLAN_NAME, SESSION_NUMBER)
HANDBACK_REL = "docs/orchestration/{0}/handbacks/{1}.md".format(
    PLAN_NAME, SESSION_NUMBER
)

# The exact key set the marker contract fixes across
# arm_handback_marker.py, enforce_handback.py and
# grill_and_implement.md Step 0a item 2.
MARKER_KEYS = {"session_id", "plan_name", "session_number", "handback_path"}

BODY_TEXT = (
    "/grill_and_implement {0} session {1} -- do the thing\n"
    "\n"
    "# Session {1}: the thing\n"
    "\n"
    "## Context\n"
    "\n"
    "Build the thing per the ratified design.\n"
    "\n"
    "TDD posture: OPTIONAL\n"
    "\n"
).format(PLAN_NAME, SESSION_NUMBER)

ROW_LINES = [
    "| E001 | The nightly export completes in 6-8 minutes. | `measured` "
    "| `fact` | - |",
]


def assembled_block(branch=BRANCH):
    """The verbatim ## Orchestration block for the fixture session."""
    return orchestration_block(
        "docs/orchestration/{0}_state.md".format(PLAN_NAME),
        PLAN_NAME,
        SESSION_NUMBER,
        branch,
        ROW_LINES,
    )


def dispatched_prompt(branch=BRANCH):
    """A dispatch prompt as assemble_dispatch.py lays it out: task body
    first, the ## Orchestration block appended last."""
    return BODY_TEXT + assembled_block(branch)


REQUIREMENTS_DOC_REL = "docs/prds/{0}_session_{1}_requirements.md".format(
    PLAN_NAME, SESSION_NUMBER
)

GRILL_KEYS = MARKER_KEYS | {"requirements_doc_path"}


def grilling_prompt(invocation_line=True):
    """A grilling dispatch as assemble_dispatch.py's orchestrated_grill lane
    lays it out: the bare "/orchestrated_grill" line directly under the
    first H1 (omitted when invocation_line is False), and a block carrying
    the Requirements doc field."""
    head = "# Session {0}: grill the thing\n\n".format(SESSION_NUMBER)
    if invocation_line:
        head += "/orchestrated_grill\n\n"
    body = head + "## Context\n\nGrill the requirements for the thing.\n\n"
    return body + orchestration_block(
        "docs/orchestration/{0}_state.md".format(PLAN_NAME),
        PLAN_NAME,
        SESSION_NUMBER,
        BRANCH,
        ROW_LINES,
        requirements_doc=REQUIREMENTS_DOC_REL,
    )


class ArmHookEnv(unittest.TestCase):
    """Fixture running a COPY of arm_handback_marker.py in a temp tree."""

    SESSION = "unittest-arm-hook-session"

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        tmp = Path(self._tmpdir.name)

        self.proj = tmp / "proj"
        hooks_dir = self.proj / ".claude" / "hooks"
        hooks_dir.mkdir(parents=True)
        self.hook_copy = hooks_dir / "arm_handback_marker.py"
        shutil.copyfile(str(ARM_HOOK), str(self.hook_copy))
        # Per-session marker files (the session_id is already filename-safe
        # here, so it appears unchanged).
        self.claude_dir = self.proj / ".claude"
        self.marker_path = self.claude_dir / "handback_{0}_session.json".format(
            self.SESSION
        )
        self.grill_marker_path = (
            self.claude_dir / "grill_handback_{0}_session.json".format(
                self.SESSION)
        )

    def armed_files(self):
        """Every handback / grill marker file present, by name."""
        return sorted(p.name for p in self.claude_dir.glob("*_session.json")
                      if not p.name.startswith("orchestrator_"))

    def isolated_env(self):
        """Subprocess env pinning CLAUDE_PROJECT_DIR to the temp project.

        The variable is inherited from a live Claude Code session and is
        the hook's FIRST choice for resolving relative prompt-file
        references; left alone it would make a fixture's relative
        reference resolve against the REAL project instead of the temp
        tree."""
        env = {
            k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"
        }
        env["CLAUDE_PROJECT_DIR"] = str(self.proj)
        return env

    def run_arm(self, stdin_text, env=None):
        """Feed raw stdin to the arming hook; assert the universal posture:
        exit 0, no stdout, no stderr (on UserPromptSubmit, stdout would be
        injected as context and a non-zero exit would block the prompt).
        env, when given, replaces the subprocess environment."""
        r = subprocess.run(
            [sys.executable, str(self.hook_copy)],
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
        )
        self.assertEqual(
            0, r.returncode,
            "arming hook exited non-zero: stdout={0!r} stderr={1!r}".format(
                r.stdout, r.stderr
            ),
        )
        self.assertEqual("", r.stdout, "arming hook must never emit stdout")
        self.assertEqual("", r.stderr, "arming hook must never emit stderr")
        return r

    def arm(self, prompt, session=None):
        payload = {"prompt": prompt}
        if session is not None:
            payload["session_id"] = session
        self.run_arm(json.dumps(payload))

    def read_marker(self):
        return json.loads(self.marker_path.read_text(encoding="utf-8"))


class TestExactBlockArms(ArmHookEnv):
    def test_assembled_block_arms_full_marker(self):
        # Prevents: a shape drift between assemble_dispatch.py's block and
        # the arming regexes silently disarming every dispatched session.
        self.arm(dispatched_prompt(), session=self.SESSION)
        self.assertTrue(self.marker_path.exists(), "marker was not armed")
        marker = self.read_marker()
        self.assertEqual(
            MARKER_KEYS, set(marker),
            "marker key set must match the three-file contract exactly",
        )
        self.assertEqual(self.SESSION, marker["session_id"])
        self.assertEqual(PLAN_NAME, marker["plan_name"])
        self.assertEqual(SESSION_NUMBER, marker["session_number"])
        self.assertEqual(HANDBACK_REL, marker["handback_path"])

    def test_block_scope_ends_at_next_h2(self):
        # Prevents: a Handback-looking line in a LATER section being read
        # as the block's field -- the block's scope is heading to next H2.
        prompt = (
            dispatched_prompt()
            + "\n## Appendix\n\n- **Handback:** docs/decoy/never.md\n"
        )
        self.arm(prompt, session=self.SESSION)
        self.assertEqual(HANDBACK_REL, self.read_marker()["handback_path"])

    def test_two_sessions_get_two_markers_neither_clobbered(self):
        # Prevents: the single-slot clobber -- a second dispatched session
        # (or an orchestrator pasting a block) overwriting a LIVE session's
        # marker, so the first session's Stop is never enforced.
        self.arm(dispatched_prompt(), session=self.SESSION)
        self.arm(dispatched_prompt(), session="second-session")
        self.assertEqual(
            sorted(["handback_{0}_session.json".format(self.SESSION),
                    "handback_second-session_session.json"]),
            self.armed_files(),
        )
        self.assertEqual(self.SESSION, self.read_marker()["session_id"])
        self.assertFalse((self.claude_dir / "handback_session.json").exists())

    def test_session_id_is_sanitized_in_filename(self):
        # Prevents: a session_id carrying "/" or ".." writing the marker
        # outside .claude/ or under a name the *_session.json gitignore glob
        # does not cover.
        self.arm(dispatched_prompt(), session="../x/y z")
        self.assertEqual(["handback____x_y_z_session.json"],
                         self.armed_files())

    def test_orchestrator_session_arms_nothing(self):
        # Prevents: an orchestrator session that pastes or @-references a
        # dispatch prompt acquiring a handback obligation its Stop hook then
        # enforces (aim 6a).
        (self.claude_dir / "orchestrator_some-plan_session.json").write_text(
            json.dumps({"session_id": self.SESSION, "plan_name": "some-plan",
                        "state_path": "docs/orchestration/x_state.md"}),
            encoding="utf-8",
        )
        self.arm(dispatched_prompt(), session=self.SESSION)
        self.arm(grilling_prompt(), session=self.SESSION)
        self.assertEqual([], self.armed_files())
        # Another session's orchestrator marker does not suppress arming.
        self.arm(dispatched_prompt(), session="worker-session")
        self.assertEqual(["handback_worker-session_session.json"],
                         self.armed_files())


class TestReferencedPromptFile(ArmHookEnv):
    """The real dispatch form: the submitted text is a one-line command
    @-referencing a prompt file; the ## Orchestration block lives ONLY in
    that file."""

    PROMPT_REL = "docs/prompts/150926/{0}_session_{1}_prompt.md".format(
        PLAN_NAME, SESSION_NUMBER
    )

    def _dispatch_payload(self, prompt_rel):
        return json.dumps(
            {
                "session_id": self.SESSION,
                "cwd": str(self.proj),
                "prompt": "/grill_and_implement @{0}".format(prompt_rel),
            }
        )

    def test_at_reference_arms_from_file(self):
        # Prevents: a regression to literal-only scanning -- the submitted
        # text has no block, so an unresolved @-reference means NO marker
        # for every orchestrated session (the 2026-09-15 ai-mirror-demo
        # session-01 miss) while the exact-block case still passes.
        prompt_file = self.proj / self.PROMPT_REL
        prompt_file.parent.mkdir(parents=True)
        prompt_file.write_text(dispatched_prompt(), encoding="utf-8")

        self.run_arm(
            self._dispatch_payload(self.PROMPT_REL), env=self.isolated_env()
        )

        self.assertTrue(
            self.marker_path.exists(),
            "@-referenced prompt file did not arm a marker",
        )
        marker = self.read_marker()
        self.assertEqual(
            MARKER_KEYS, set(marker),
            "marker key set must match the three-file contract exactly",
        )
        self.assertEqual(self.SESSION, marker["session_id"])
        self.assertEqual(PLAN_NAME, marker["plan_name"])
        self.assertEqual(SESSION_NUMBER, marker["session_number"])
        self.assertEqual(HANDBACK_REL, marker["handback_path"])

    def test_missing_reference_is_silent_no_op(self):
        # Prevents: a dangling @-reference (typo, unwritten prompt file)
        # blocking or polluting the prompt -- the fail-soft posture holds
        # for the file-resolution path too. run_arm asserts exit 0 with
        # no stdout/stderr.
        self.run_arm(
            self._dispatch_payload("docs/prompts/nope/missing.md"),
            env=self.isolated_env(),
        )
        self.assertFalse(
            self.marker_path.exists(),
            "a missing @-referenced file must not arm a marker",
        )


class TestGrillLaneRouting(ArmHookEnv):
    """Grilling dispatches: grill marker only, or no marker at all when
    typed into /grill_and_implement (its Step 0 refuses them)."""

    PROMPT_REL = "docs/prompts/150926/{0}_session_{1}_grill_prompt.md".format(
        PLAN_NAME, SESSION_NUMBER
    )

    def _write_prompt_file(self, text):
        prompt_file = self.proj / self.PROMPT_REL
        prompt_file.parent.mkdir(parents=True)
        prompt_file.write_text(text, encoding="utf-8")

    def _submit(self, prompt):
        self.run_arm(
            json.dumps(
                {
                    "session_id": self.SESSION,
                    "cwd": str(self.proj),
                    "prompt": prompt,
                }
            ),
            env=self.isolated_env(),
        )

    def _assert_no_markers(self):
        self.assertFalse(
            self.marker_path.exists(),
            "implementation marker must not be armed",
        )
        self.assertFalse(
            self.grill_marker_path.exists(),
            "grill marker must not be armed",
        )

    def _assert_grill_marker_only(self):
        self.assertFalse(
            self.marker_path.exists(),
            "a grilling dispatch must never arm the implementation marker",
        )
        self.assertTrue(
            self.grill_marker_path.exists(), "grill marker was not armed"
        )
        marker = json.loads(
            self.grill_marker_path.read_text(encoding="utf-8")
        )
        self.assertEqual(GRILL_KEYS, set(marker))
        self.assertEqual(self.SESSION, marker["session_id"])
        self.assertEqual(PLAN_NAME, marker["plan_name"])
        self.assertEqual(SESSION_NUMBER, marker["session_number"])
        self.assertEqual(HANDBACK_REL, marker["handback_path"])
        self.assertEqual(
            REQUIREMENTS_DOC_REL, marker["requirements_doc_path"]
        )

    def test_grill_and_implement_with_referenced_grilling_file_arms_nothing(
        self,
    ):
        # Prevents: /grill_and_implement's one-line Step 0 refusal being
        # blocked at Stop by enforce_grill_handback.py because the hook
        # armed the grill marker off the referenced file's invocation line.
        self._write_prompt_file(grilling_prompt())
        self._submit("/grill_and_implement @{0}".format(self.PROMPT_REL))
        self._assert_no_markers()

    def test_grill_and_implement_with_inline_grilling_prompt_arms_nothing(
        self,
    ):
        # Prevents: the same refusal block when the grilling prompt is
        # pasted inline after the typed /grill_and_implement.
        self._submit("/grill_and_implement\n\n" + grilling_prompt())
        self._assert_no_markers()

    def test_grill_and_implement_with_field_only_grilling_file_arms_nothing(
        self,
    ):
        # Prevents: the no-arm rule keying on the invocation line alone --
        # Step 0 refuses on the Requirements doc field too.
        self._write_prompt_file(grilling_prompt(invocation_line=False))
        self._submit("/grill_and_implement @{0}".format(self.PROMPT_REL))
        self._assert_no_markers()

    def test_orchestrated_grill_with_field_only_prompt_arms_grill_marker(self):
        # Prevents: a grilling prompt lacking its /orchestrated_grill line
        # (only the Requirements doc field) arming the implementation
        # marker, which enforce_handback.py then uses to block every
        # question stop.
        self._write_prompt_file(grilling_prompt(invocation_line=False))
        self._submit("/orchestrated_grill @{0}".format(self.PROMPT_REL))
        self._assert_grill_marker_only()

    def test_plain_field_only_prompt_arms_grill_marker(self):
        # Prevents: grill detection depending on ANY invocation line -- the
        # Requirements doc field alone routes to the grill lane even when
        # the prompt is pasted with no command at all.
        self._submit(grilling_prompt(invocation_line=False))
        self._assert_grill_marker_only()

    def test_orchestrated_grill_with_full_grilling_file_arms_grill_marker(
        self,
    ):
        # Pins: the canonical grill dispatch still arms the grill marker
        # only.
        self._write_prompt_file(grilling_prompt())
        self._submit("/orchestrated_grill @{0}".format(self.PROMPT_REL))
        self._assert_grill_marker_only()

    def test_grill_and_implement_implementation_dispatch_unchanged(self):
        # Prevents: the no-arm rule leaking onto ordinary implementation
        # dispatches -- file-referenced and inline, they still arm the
        # implementation marker only.
        prompt_file = self.proj / "docs" / "prompts" / "impl.md"
        prompt_file.parent.mkdir(parents=True)
        prompt_file.write_text(dispatched_prompt(), encoding="utf-8")
        for label, prompt in [
            ("file-referenced", "/grill_and_implement @docs/prompts/impl.md"),
            ("inline", dispatched_prompt()),
        ]:
            with self.subTest(case=label):
                if self.marker_path.exists():
                    self.marker_path.unlink()
                self._submit(prompt)
                self.assertTrue(self.marker_path.exists())
                self.assertEqual(MARKER_KEYS, set(self.read_marker()))
                self.assertEqual(
                    HANDBACK_REL, self.read_marker()["handback_path"]
                )
                self.assertFalse(self.grill_marker_path.exists())


class TestBranchlessFallback(ArmHookEnv):
    def _strip_branch(self, prompt):
        lines = [
            ln for ln in prompt.splitlines()
            if not ln.startswith("- **Branch:**")
            and "(cut from" not in ln
        ]
        return "\n".join(lines) + "\n"

    def test_branchless_block_derives_from_handback_path(self):
        # Prevents: a hand-edited dispatch without a Branch field arming a
        # marker with null plan/NN when both are derivable from the
        # conventional handback path docs/orchestration/<plan>/handbacks/
        # <NN>.md.
        self.arm(
            self._strip_branch(dispatched_prompt()), session=self.SESSION
        )
        marker = self.read_marker()
        self.assertEqual(PLAN_NAME, marker["plan_name"])
        self.assertEqual(SESSION_NUMBER, marker["session_number"])
        self.assertEqual(HANDBACK_REL, marker["handback_path"])

    def test_unparseable_branch_falls_back_to_path(self):
        # Prevents: a branch value outside <plan>-session-<NN> poisoning
        # the marker instead of triggering the same path fallback.
        self.arm(
            dispatched_prompt(branch="weird/branch-name"),
            session=self.SESSION,
        )
        marker = self.read_marker()
        self.assertEqual(PLAN_NAME, marker["plan_name"])
        self.assertEqual(SESSION_NUMBER, marker["session_number"])


class TestSilentNoOps(ArmHookEnv):
    def test_no_ops_write_nothing_and_stay_silent(self):
        # Prevents: the fail-soft posture regressing -- an arming hook that
        # blocks, delays, or pollutes a normal prompt is worse than none.
        # Every no-op is asserted to exit 0 with no output (run_arm) AND to
        # leave no marker behind.
        no_block = json.dumps(
            {"session_id": self.SESSION,
             "prompt": "just a normal prompt, Handback: nothing"}
        )
        block_without_handback = json.dumps(
            {"session_id": self.SESSION,
             "prompt": BODY_TEXT + "## Orchestration\n\n"
             "- **Branch:** {0}\n".format(BRANCH)}
        )
        missing_session_id = json.dumps({"prompt": dispatched_prompt()})
        blank_session_id = json.dumps(
            {"session_id": "   ", "prompt": dispatched_prompt()}
        )
        # A bare .md token (no "@") is also treated as a prompt-file
        # reference; one naming a missing file must be skipped silently.
        bare_md_missing_file = json.dumps(
            {"session_id": self.SESSION,
             "cwd": str(self.proj),
             "prompt": "docs/prompts/nope/missing.md"}
        )
        # Pin CLAUDE_PROJECT_DIR to the temp tree so no case can resolve a
        # relative reference against the real project.
        env = self.isolated_env()
        for label, stdin_text in [
            ("no-orchestration-block", no_block),
            ("block-without-handback-field", block_without_handback),
            ("missing-session-id", missing_session_id),
            ("blank-session-id", blank_session_id),
            ("bare-md-token-missing-file", bare_md_missing_file),
            ("malformed-stdin", "this is not json {"),
            ("non-dict-payload", json.dumps(["not", "a", "dict"])),
            ("empty-stdin", ""),
        ]:
            with self.subTest(case=label):
                self.run_arm(stdin_text, env=env)
                self.assertEqual(
                    [], self.armed_files(),
                    "{0} must not arm a marker".format(label),
                )


class TestArmedMarkerHonoredEndToEnd(ArmHookEnv):
    def setUp(self):
        super(TestArmedMarkerHonoredEndToEnd, self).setUp()
        self.stop_hook_copy = (
            self.proj / ".claude" / "hooks" / "enforce_handback.py"
        )
        shutil.copyfile(str(HANDBACK_HOOK), str(self.stop_hook_copy))

        # Stage the shared validator module where the hook copy's
        # own-location relative import (CLAUDE_DIR/harness/scripts) will find
        # it inside the isolated tree; without it the enforce_handback
        # subprocess dies at ImportError.
        scripts_dir = self.proj / ".claude" / "harness" / "scripts"
        scripts_dir.mkdir(parents=True)
        shutil.copyfile(
            str(HANDBACK_VALIDATION),
            str(scripts_dir / "handback_validation.py"),
        )

    def stop_decision(self, session):
        r = subprocess.run(
            [sys.executable, str(self.stop_hook_copy)],
            input=json.dumps({"session_id": session}),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(
            0, r.returncode,
            "stop hook exited non-zero: stdout={0!r} stderr={1!r}".format(
                r.stdout, r.stderr
            ),
        )
        if not r.stdout.strip():
            return "allow", ""
        out = json.loads(r.stdout)
        return out.get("decision", "allow"), out.get("reason", "")

    def test_armed_marker_blocks_missing_handback(self):
        # Prevents: the writer and the reader disagreeing on the marker
        # schema -- the whole point of deterministic arming is that a
        # session which then writes NO handback gets blocked at Stop.
        self.arm(dispatched_prompt(), session=self.SESSION)
        verdict, reason = self.stop_decision(self.SESSION)
        self.assertEqual(
            "block", verdict,
            "an armed session with no handback must be blocked at Stop",
        )
        self.assertIn(
            HANDBACK_REL, reason,
            "block reason must name the armed handback path",
        )
        self.assertTrue(self.marker_path.exists())

    def test_armed_marker_ignores_foreign_session(self):
        # Prevents: an armed marker leaking enforcement onto a DIFFERENT
        # session's Stop -- the session_id captured at arming time is the
        # one the Stop hook keys on.
        self.arm(dispatched_prompt(), session=self.SESSION)
        verdict, _ = self.stop_decision("some-other-session")
        self.assertEqual("allow", verdict)
        self.assertTrue(self.marker_path.exists())


class TestOrchestratorSessionFieldArms(ArmHookEnv):
    def test_block_with_orchestrator_session_field_arms_full_marker(self):
        # Prevents: the optional Orchestrator session field (scope item 4)
        # breaking the block parse, so a dispatch that names its orchestrator
        # silently loses its handback marker.
        prompt = BODY_TEXT + orchestration_block(
            "docs/orchestration/{0}_state.md".format(PLAN_NAME),
            PLAN_NAME,
            SESSION_NUMBER,
            BRANCH,
            ROW_LINES,
            orchestrator_session="example_orch_1",
        )
        self.assertIn("- **Orchestrator session:** example_orch_1\n", prompt)
        self.arm(prompt, session=self.SESSION)
        marker = self.read_marker()
        self.assertEqual(MARKER_KEYS, set(marker))
        self.assertEqual(HANDBACK_REL, marker["handback_path"])
        self.assertEqual(SESSION_NUMBER, marker["session_number"])
