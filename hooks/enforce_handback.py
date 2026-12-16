"""Stop-event hook enforcing the orchestrated-session handback obligation.

This session's marker, .claude/handback_<session_id>_session.json (one file
per session; see MARKER_PREFIX below), is written deterministically by the companion
UserPromptSubmit hook hooks/arm_handback_marker.py the moment the dispatched
prompt carrying an "## Orchestration" block is SUBMITTED, before the model
has read a word of it; the session-side write in
commands/grill_and_implement.md Step 0a item 2 is retained as a fallback
(re-writing the same marker is idempotent). This hook then checks the handback
at the path the marker names -- and only that file: the check is scoped to the
single path the marker names, never to any other document that happens to
carry a "Status:" line.

That "## Orchestration" heading string is named here for documentation only.
This hook never parses a prompt; it keys off its own session's marker file
alone (the prompt parsing lives in arm_handback_marker.py). The heading
itself is owned by commands/orchestrator.md Step 7, so a rename there means
updating this docstring too.

No marker for this session (no own per-session file, and no legacy
single-slot .claude/handback_session.json whose session_id matches) is a
structural no-op; other sessions' files are never read, removed or enforced -- the hook allows unconditionally. Enforcement only ever
applies to the session that created the marker, so an abandoned session's
marker never blocks anyone else.

This hook and enforce_phase_closing.py are MUTUALLY EXCLUSIVE by
construction: they read different marker files and neither honors the
other's. An orchestrated session writes a handback marker INSTEAD OF a
phase-closing marker; for it the handback replaces the per-phase learnings
file and the ledger merge entirely.

EVERY STOP IS ALLOWED WHILE THE HANDBACK IS OPEN. A live session stops for
many reasons that are not a close -- waiting on a background job, pausing,
putting a question to the user -- and none of them is blocked. This is the
same rule as the grilling sibling hooks/enforce_grill_handback.py. The
accepted loss: a session that stops for good without finalizing is not
blocked; its OPEN stub surfaces it to the orchestrator, for whom an OPEN stub
means "died, or still working" (harness/templates/handback_schema.md).

Checks, in order:
  1. a file exists at the marker's handback_path -- BLOCK if not. The stub is
     the session's minute-one deliverable (written before any question or
     work), and one write clears the block, so it cannot loop;
  2. a "Status:" line is present and carries a value from the closed
     vocabulary OPEN / PARTIAL / ABANDONED / COMPLETE -- BLOCK if not, for
     the same reason. This is the SESSION-level Status vocabulary, owned by
     harness/templates/handback_schema.md. It is NOT the PLAN-level
     vocabulary of an orchestrated plan's state file
     (harness/templates/state_schema.md), which is separate and never
     enforced here even though both fields are spelled "Status";
  3. OPEN -> ALLOW, keeping the marker so the checks still run once the
     status turns terminal;
  4. ABANDONED -> ALLOW and remove the marker. The abandon path must cost
     about THREE LINES: a status field and one sentence. An ADDENDUM
     (<NN>-add<k>.md) is the one exception that adds a line: its
     "Addendum to:" LINE is checked even when ABANDONED -- present and
     naming <NN>.md -- because the ingest checks it for every non-OPEN
     status, so its minimum is the Status line, the link line and one
     sentence, and a block for an addendum prints that three-line minimum
     with the real link filled in. Only the line: the first handback's
     existence or Status is never read on the abandon path, because a
     session cannot fix a moved or reopened <NN>.md and the abandon path
     must always be reachable (code review 02 finding 2; the ingest warns
     instead of refusing for the same case);
  5. PARTIAL or COMPLETE -- the statuses that claim real work landed -- run
     every remaining check and report ALL failures in ONE block, so a session
     never learns about its defects one round-trip at a time:
       a. READ-RECEIPT VERIFICATION (schema v2, D3): when a dispatch manifest
          exists at docs/orchestration/<plan>/dispatches/<NN>.json (written
          by harness/scripts/assemble_dispatch.py; plan and NN come from the
          marker), the receipt's "- Rows:" E-ID list must SET-match the
          manifest's row_ids and its "- Prompt-SHA256:" must equal the
          manifest's prompt_sha256 (case-insensitive). Receipt semantics are
          owned by harness/templates/handback_schema.md. A MISSING or
          unreadable manifest is a structural no-op -- the manifest is the
          ORCHESTRATOR's artifact and a session cannot legitimately create
          it, so blocking on its absence would put the session outside its
          own power to unblock;
       b. the four required sections are present ("## Scope changes",
          "## Delta", "## For the next session", "## Structural
          observations");
       c. the "## Scope changes" line shape, the "## Delta" marker-block
          grammar and the "## Structural observations" line shape parse,
          with the SAME shared parsers the ingest runs.
       d. ADDENDUM LINK: when the marker's handback_path is an addendum,
          <NN>-add<k>.md (extra work after the session already reported;
          the session re-points its marker there), its header must carry
          "Addendum to:" naming <NN>.md, which must exist beside it with a
          terminal Status (shared checks: addendum_link_line_failures and
          addendum_first_failures in harness/scripts/handback_validation.py)
          and, when PARTIAL or COMPLETE, pass every check above itself (code
          review 04 finding 1). Its receipt is the first handback's,
          verified against the same <NN>.json manifest. An ABANDONED
          addendum with no "## Delta" content always passes: a missing,
          unreadable or unfinished first handback only draws a warning
          (systemMessage), as at ingest (code review 04 finding 4).
     A pass removes the marker.
Every block message prints the abandon path's minimal content in full -- the
Status line exactly, a blank line, then ONE sentence of the session's own
saying why it stopped, introduced as an example so the sample sentence is never
read as literal text to copy -- because a blocked session has by definition
already failed to guess the required shape, and pointing it at a schema is
telling it to guess again.

THE MANUAL MODE. `python3 hooks/enforce_handback.py --check-receipt
<handback_path> [--manifest <manifest_path>]` runs check 5a's verification
logic standalone -- same code, no Stop event, no marker. Absent --manifest
the path is derived from the standard layout
(.../<plan>/handbacks/<NN>.md, or an addendum <NN>-add<k>.md, ->
.../<plan>/dispatches/<NN>.json). Unlike
the hook path, a missing manifest FAILS here (exit 1): the manual caller is
the orchestrator, the manifest's owner, for whom its absence is a real
defect. Prints "OK: ..." exit 0, or "FAIL <check>: ..." lines exit 1.

Deliberately ignores the "stop_hook_active" re-entry flag and the
"background_tasks" field: every block condition is within the model's
control (write the missing or malformed file), and no OPEN stop is ever
blocked, so re-blocking on each retry until the file is correct is the
intended behavior, not a runaway loop.
"""

import json
import os
import re
import sys

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
# The harness tree this hook ships in (a clone's .claude/, or the plugin root):
# its harness/scripts are imported from here. The project, its markers and its
# preferences come from hook_layout: in a clone the same folders as always, in
# the plugin CLAUDE_PROJECT_DIR (plugin build B2).
HARNESS_DIR = os.path.dirname(HOOK_DIR)
sys.path.insert(0, HOOK_DIR)
import hook_layout  # noqa: E402  (plugin or clone layout)
PROJECT_DIR = hook_layout.project_dir(__file__, os.path.dirname(HARNESS_DIR))
CLAUDE_DIR = hook_layout.claude_dir(__file__, HARNESS_DIR)
# One marker FILE PER SESSION: .claude/<prefix>_<session_id>_session.json,
# prefix "handback" here and "grill_handback" in enforce_grill_handback.py.
# The session_id is sanitized (every character outside [A-Za-z0-9_-] becomes
# "_"); the "_session.json" suffix keeps the harness .gitignore's
# /*_session.json line covering it. hooks/arm_handback_marker.py computes the
# same path with its own copy of session_marker_path() -- edit both in
# lockstep (harness/tests/test_arm_handback_marker.py pins the agreement).
# The single-slot file below predates the per-session files: it is honoured
# only when its session_id matches the Stop event's, and removed like an own
# file once that session passes.
MARKER_PREFIX = "handback"
LEGACY_MARKER_PATH = os.path.join(CLAUDE_DIR, "handback_session.json")
SESSION_ID_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]")

# The shared Delta-grammar / observation-line validators live in a pure,
# no-side-effect module one directory over (the hook is in hooks/, the module
# in harness/scripts/). Make it importable by a path computed from THIS hook's
# own location, then import the grammar rather than re-deriving it here -- the
# SAME parsers the ingest runs (harness/scripts/ingest_handback.py), so a
# malformed handback is caught at the session's own close, not hand-repaired by
# the orchestrator at ingest. Importing the module has no side effects (it only
# compiles regexes and defines functions), so this stays safe to run on every
# Stop event.
sys.path.insert(0, os.path.join(HARNESS_DIR, "harness", "scripts"))
from handback_validation import (  # noqa: E402
    SCOPE_HEADING,
    addendum_first_failures,
    addendum_link_line_failures,
    delta_has_content,
    parse_handback_name,
    parse_delta,
    parse_observations,
    parse_scope_changes,
    section_bounds,
)

STATUS_RE = re.compile(r"^Status:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
RECEIPT_ROWS_RE = re.compile(r"^- Rows:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
RECEIPT_SHA_RE = re.compile(
    r"^- Prompt-SHA256:[ \t]*([0-9A-Fa-f]+)[ \t]*$", re.MULTILINE
)
STATUS_VOCABULARY = ("OPEN", "PARTIAL", "ABANDONED", "COMPLETE")
SECTIONED_STATUSES = ("PARTIAL", "COMPLETE")
REQUIRED_SECTIONS = (
    "## Scope changes",
    "## Delta",
    "## For the next session",
    "## Structural observations",
)

# The minimal content that unblocks this hook. Printed verbatim in every
# block reason -- not described, not pointed at.
ABANDON_MINIMUM = (
    "Status: ABANDONED\n"
    "\n"
    "Blocked on the staging credentials; nothing was changed.\n"
)

def session_marker_path(prefix, session_id, claude_dir=CLAUDE_DIR):
    """This session's own marker path for prefix ("handback" or
    "grill_handback")."""
    return os.path.join(
        claude_dir,
        "{0}_{1}_session.json".format(
            prefix, SESSION_ID_UNSAFE_RE.sub("_", session_id)
        ),
    )


def load_session_marker(prefix, legacy_path, session_id):
    """(path, marker) of THIS session's marker -- its own per-session file,
    else the legacy single-slot file when its session_id matches -- or
    (None, None). Unreadable or foreign files are skipped, never removed."""
    if not isinstance(session_id, str) or not session_id:
        return None, None
    for path in (session_marker_path(prefix, session_id), legacy_path):
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                marker = json.load(f)
        except (json.JSONDecodeError, ValueError, OSError):
            continue
        if isinstance(marker, dict) and marker.get("session_id") == session_id:
            return path, marker
    return None, None


def _allow():
    sys.exit(0)


def _addendum_first(handback_path):
    """The first handback's path an addendum must name (same directory as
    written in the marker), or None when handback_path is not an addendum."""
    name = parse_handback_name(os.path.basename(handback_path or ""))
    if name is None or name[1] is None:
        return None
    head = handback_path.replace("\\", "/").rsplit("/", 1)
    first = "{0}.md".format(name[0])
    return first if len(head) == 1 else "{0}/{1}".format(head[0], first)


def _block(reason, handback_path=None):
    first = _addendum_first(handback_path)
    if first is None:
        full = "{0}\n\nThe MINIMAL content that unblocks this: the Status line exactly, a blank line, then ONE sentence of your own saying why you stopped -- for example:\n\n{1}".format(
            reason, ABANDON_MINIMUM
        )
    else:
        # An addendum's abandon path keeps its link line, so the ingest
        # accepts what the hook allowed (code review 01 finding 2).
        minimum = ABANDON_MINIMUM.replace(
            "Status: ABANDONED\n",
            "Status: ABANDONED\nAddendum to: {0}\n".format(first), 1)
        full = "{0}\n\nThe MINIMAL content that unblocks this addendum: the Status line exactly, the 'Addendum to:' line exactly, a blank line, then ONE sentence of your own saying why you stopped -- for example:\n\n{1}".format(
            reason, minimum
        )
    print(json.dumps({"decision": "block", "reason": full}))
    sys.exit(0)


def _block_first_unfinished(reason, first, handback_path):
    """Block an ABANDONED addendum WITH Delta content whose first handback
    exists but is not finalized and sound. Both fixes offered keep every
    piece of work (code review 04 finding 2: the old message invited
    overwriting a reopened, never-ingested <NN>.md with an ABANDONED stub)."""
    minimum = ABANDON_MINIMUM.replace(
        "Status: ABANDONED\n",
        "Status: ABANDONED\nAddendum to: {0}\n".format(first), 1)
    full = (
        "{0}\n\nTwo fixes, both keep every piece of work:\n\n"
        "1. Drop the '## Delta' section from {1}: the three-line abandon "
        "then stops, and {2} is only warned about. Its MINIMAL form is the "
        "Status line exactly, the 'Addendum to:' line exactly, a blank line, "
        "then ONE sentence of your own -- for example:\n\n{3}\n"
        "2. Or finalize {2}: if it was reopened, restore the terminal Status "
        "it had before (for example 'Status: COMPLETE') and keep every "
        "section it holds; it must pass the full handback checks.\n\n"
        "Never overwrite {2} with a short ABANDONED text: a reopened first "
        "handback holds work the orchestrator has not ingested yet.".format(
            reason, handback_path, first, minimum))
    print(json.dumps({"decision": "block", "reason": full}))
    sys.exit(0)


def _allow_with_warning(marker_path, message):
    """Allow the stop, remove the marker, and show the user one warning."""
    os.remove(marker_path)
    print(json.dumps({"systemMessage": message}))
    sys.exit(0)


def _resolve_path(path):
    if os.path.isabs(path):
        return path
    return os.path.join(PROJECT_DIR, path)


def _manifest_path_for(plan_name, session_number):
    """Conventional dispatch-manifest path, or None if underivable."""
    if not plan_name or session_number is None:
        return None
    try:
        session = "{0:02d}".format(int(session_number))
    except (TypeError, ValueError):
        session = str(session_number)
    return os.path.join(
        PROJECT_DIR,
        "docs",
        "orchestration",
        str(plan_name),
        "dispatches",
        "{0}.json".format(session),
    )


def _load_manifest(path):
    """The manifest dict, or None if absent, unreadable or malformed."""
    if path is None or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except (json.JSONDecodeError, ValueError, OSError):
        return None
    if not isinstance(manifest, dict):
        return None
    if not isinstance(manifest.get("row_ids"), list):
        return None
    if not isinstance(manifest.get("prompt_sha256"), str):
        return None
    return manifest


def _verify_receipt(content, manifest):
    """List of human-readable failures; empty means the receipt verifies."""
    failures = []
    rows_match = RECEIPT_ROWS_RE.search(content)
    sha_match = RECEIPT_SHA_RE.search(content)
    if rows_match is None:
        failures.append("the receipt has no '- Rows:' line")
    if sha_match is None:
        failures.append("the receipt has no '- Prompt-SHA256:' line")
    if failures:
        return failures

    expected_ids = [str(rid) for rid in manifest["row_ids"]]
    got_ids = [tok.strip() for tok in rows_match.group(1).split(",")
               if tok.strip()]
    if set(got_ids) != set(expected_ids):
        missing = sorted(set(expected_ids) - set(got_ids))
        unexpected = sorted(set(got_ids) - set(expected_ids))
        detail = []
        if missing:
            detail.append("missing {0}".format(", ".join(missing)))
        if unexpected:
            detail.append("unexpected {0}".format(", ".join(unexpected)))
        failures.append(
            "row-ID mismatch ({0})".format("; ".join(detail))
        )

    expected_sha = manifest["prompt_sha256"]
    if sha_match.group(1).lower() != expected_sha.lower():
        failures.append(
            "Prompt-SHA256 mismatch: receipt has {0}, manifest has "
            "{1}".format(sha_match.group(1), expected_sha)
        )
    return failures


def _terminal_failures(content, plan_name, session_number,
                       handback_path=None):
    """Every PARTIAL / COMPLETE failure, in check order; empty means pass."""
    failures = []

    # An addendum (<NN>-add<k>.md, extra work after the session already
    # reported) must name its finalized first handback <NN>.md.
    failures.extend(_addendum_link_failures(content, handback_path,
                                            plan_name, session_number))

    manifest = _load_manifest(_manifest_path_for(plan_name, session_number))
    if manifest is not None:
        receipt_failures = _verify_receipt(content, manifest)
        if receipt_failures:
            failures.append(
                "Read receipt does not match the dispatch manifest: {0}. "
                "Rebuild it from the dispatched prompt file itself ({1}): "
                "'- Rows:' lists the E-IDs from the first cell of each row "
                "in the prompt's rows block, comma-separated, and "
                "'- Prompt-SHA256:' is the output of `sha256sum` on that "
                "prompt file.".format(
                    "; ".join(receipt_failures),
                    manifest.get("prompt_path", "<unknown>"),
                )
            )

    missing = [
        section for section in REQUIRED_SECTIONS
        if not re.search(
            r"^{0}[ \t]*$".format(re.escape(section)), content, re.MULTILINE
        )
    ]
    if missing:
        failures.append(
            "Missing section(s) {0}. A handback claiming work landed carries "
            "all four -- {1} -- after the header ('## Scope changes' holds "
            "the single word none when the user changed nothing).".format(
                ", ".join("'{0}'".format(s) for s in missing),
                ", ".join("'{0}'".format(s) for s in REQUIRED_SECTIONS),
            )
        )

    # The ## Scope changes line shape, the ## Delta marker-block grammar and
    # the ## Structural observations line shape, checked with the SAME shared
    # parsers the ingest runs, on whichever of the sections is present.
    hb_lines = content.splitlines()
    grammar_failures = []
    scope_bounds = section_bounds(hb_lines, SCOPE_HEADING)
    if scope_bounds is not None:
        parse_scope_changes(
            hb_lines[scope_bounds[0]:scope_bounds[1]], grammar_failures
        )
    delta_bounds = section_bounds(hb_lines, "## Delta")
    if delta_bounds is not None:
        parse_delta(hb_lines[delta_bounds[0]:delta_bounds[1]], grammar_failures)
    obs_bounds = section_bounds(hb_lines, "## Structural observations")
    if obs_bounds is not None:
        parse_observations(
            hb_lines[obs_bounds[0]:obs_bounds[1]], grammar_failures
        )
    if grammar_failures:
        failures.append(
            "'## Scope changes' / '## Delta' / '## Structural observations' "
            "do not parse with the "
            "grammar the orchestrator ingests. Apply these exact fixes "
            "verbatim:\n{0}".format(
                "\n".join("    {0}".format(g) for g in grammar_failures)
            )
        )

    return failures


def _first_handback_problems(handback_path, plan_name, session_number):
    """What is wrong with an addendum's first handback <NN>.md, as plain
    sentences; empty when it is finalized and sound, or when handback_path
    is not an addendum. Missing, unreadable (not UTF-8) and not terminal
    come first; a PARTIAL / COMPLETE first handback must also pass every
    terminal check itself (code review 04 finding 1: flipping only the
    Status line of an unfinished <NN>.md used to pass here and fail at
    ingest, after the session was gone)."""
    name = parse_handback_name(os.path.basename(handback_path or ""))
    if name is None or name[1] is None:
        return []
    first_name = "{0}.md".format(name[0])
    first_path = os.path.join(os.path.dirname(handback_path), first_name)
    if not os.path.isfile(first_path):
        return ["the first handback {0} is missing beside the addendum".format(
            first_name)]
    first_text = _read_text(first_path)
    if first_text is None:
        return ["the first handback {0} could not be read as UTF-8 "
                "text".format(first_name)]
    problems = addendum_first_failures(handback_path, first_text)
    if problems:
        return problems
    match = STATUS_RE.search(first_text)
    if match is not None and match.group(1) in SECTIONED_STATUSES:
        own = _terminal_failures(first_text, plan_name, session_number,
                                 first_path)
        if own:
            return ["the first handback {0} is 'Status: {1}' but fails its "
                    "own checks ({2})".format(
                        first_name, match.group(1), " / ".join(own))]
    return []


def _addendum_link_failures(content, handback_path, plan_name=None,
                            session_number=None):
    """The addendum checks of a PARTIAL / COMPLETE addendum as block-ready
    failures: its link line, then its first handback (see
    _first_handback_problems); empty for a first handback <NN>.md."""
    name = parse_handback_name(os.path.basename(handback_path or ""))
    if name is None or name[1] is None:
        return []
    failures = _addendum_link_line_failures(content, handback_path)
    problems = _first_handback_problems(handback_path, plan_name,
                                        session_number)
    if problems:
        failures.append(
            "Addendum first-handback check failed: {0}. An addendum's rows "
            "land only after its first handback is finalized and "
            "sound.".format("; ".join(problems)))
    return failures


def _addendum_link_line_failures(content, handback_path):
    """The abandon path's addendum check: the 'Addendum to:' line alone,
    as one block-ready failure (a list of zero or one string); empty for a
    first handback <NN>.md. Never reads the first handback."""
    name = parse_handback_name(os.path.basename(handback_path or ""))
    if name is None or name[1] is None:
        return []
    link_failures = addendum_link_line_failures(content, handback_path)
    if not link_failures:
        return []
    return [
        "Addendum link check failed: {0}. Put 'Addendum to: <path "
        "of the first handback>' on the line after 'Status:'.".format(
            "; ".join(link_failures))]


def _read_text(path):
    """The file's text, or None when it cannot be read as UTF-8 (missing,
    unreadable, or bytes that are not UTF-8 -- code review 04 finding 3: a
    UnicodeDecodeError used to crash the hook, letting the stop through
    unchecked and leaving the marker behind)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except (OSError, ValueError):
        return None


def main():
    # A plugin copy stays silent while the clone copy of this hook is
    # wired, and in projects without .claude/preferences.md (hook_layout).
    if hook_layout.stand_down(__file__):
        sys.exit(0)
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        _allow()
        return

    if not isinstance(payload, dict):
        _allow()
        return

    marker_path, marker = load_session_marker(
        MARKER_PREFIX, LEGACY_MARKER_PATH, payload.get("session_id")
    )
    if marker is None:
        _allow()
        return

    handback_path = marker.get("handback_path")
    plan_name = marker.get("plan_name")
    session_number = marker.get("session_number")

    if not handback_path:
        _allow()
        return

    resolved_path = _resolve_path(handback_path)

    if not os.path.isfile(resolved_path):
        _block(
            "Handback is missing: {0} (plan: {1}, session: {2}). An "
            "orchestrated session's handback is its whole durable output; "
            "write the file before stopping.".format(
                handback_path, plan_name, session_number
            ), handback_path)
        return

    content = _read_text(resolved_path)
    if content is None:
        _block(
            "Handback at {0} could not be read. Fix the file before "
            "stopping.".format(handback_path), handback_path)
        return

    match = STATUS_RE.search(content)
    if match is None:
        _block(
            "Handback schema check failed: {0} has no 'Status:' line. The "
            "first part of a handback is the header -- a 'Status:' line "
            "carrying one of {1}.".format(
                handback_path, " / ".join(STATUS_VOCABULARY)
            ), handback_path)
        return

    status = match.group(1)
    if status not in STATUS_VOCABULARY:
        _block(
            "Handback schema check failed: {0} carries 'Status: {1}', which "
            "is outside the closed vocabulary {2} (case-sensitive).".format(
                handback_path, status, " / ".join(STATUS_VOCABULARY)
            ), handback_path)
        return

    if status == "OPEN":
        # The stub: a live session waiting, pausing or asking. Allow, and keep
        # the marker so the terminal checks still run at the real close.
        _allow()
        return

    if status == "ABANDONED":
        # The abandon path skips every PARTIAL / COMPLETE check, but an
        # addendum still needs its link LINE: the ingest checks it for every
        # non-OPEN status (code review 01 finding 2).
        link_failures = _addendum_link_line_failures(content, resolved_path)
        if link_failures:
            _block(
                "Handback check failed: {0} is 'Status: ABANDONED', and an "
                "addendum, even abandoned, must name its first handback or "
                "the ingest refuses it:\n\n- {1}".format(
                    handback_path, link_failures[0]),
                handback_path,
            )
            return
        first = _addendum_first(handback_path)
        problems = _first_handback_problems(resolved_path, plan_name,
                                            session_number)
        if first is not None and problems:
            # The first handback <NN>.md is missing, unreadable, not
            # terminal, or fails its own checks. Without '## Delta' content
            # the three-line abandon always passes -- the binding constraint
            # in handback_schema.md -- and the user is only warned, as the
            # ingest warns (code review 04 finding 4). With Delta content
            # the ingest refuses the rows, so the hook blocks.
            if not delta_has_content(content):
                _allow_with_warning(
                    marker_path,
                    "Handback warning: {0} was abandoned, but {1}. The "
                    "orchestrator reads an OPEN first handback as a session "
                    "that died or is still working; finalize {2} if it "
                    "holds finished work.".format(
                        handback_path, problems[0], first))
                return
            if not os.path.isfile(os.path.join(
                    os.path.dirname(resolved_path), os.path.basename(first))):
                _block(
                    "Handback check failed: {0} is an ABANDONED addendum "
                    "with a '## Delta' section, and its first handback "
                    "{1} is missing; the ingest refuses Delta rows "
                    "without a finalized first handback. Remove the "
                    "'## Delta' section, or restore {1}.".format(
                        handback_path, first),
                    handback_path,
                )
                return
            _block_first_unfinished(
                "Handback check failed: {0} is an ABANDONED addendum with a "
                "'## Delta' section, but {1}; the ingest refuses Delta rows "
                "until the first handback is finalized and sound.".format(
                    handback_path, problems[0]),
                first, handback_path)
            return

    if status in SECTIONED_STATUSES:
        failures = _terminal_failures(content, plan_name, session_number,
                                      resolved_path)
        if failures:
            _block(
                "Handback check failed: {0} is 'Status: {1}', and a handback "
                "claiming work landed must pass every check below. All "
                "failures are listed at once; fix them all, then stop "
                "again:\n\n{2}".format(
                    handback_path,
                    status,
                    "\n".join("- {0}".format(f) for f in failures),
                ),
                handback_path,
            )
            return

    os.remove(marker_path)
    _allow()


def _derive_manifest_from_handback(handback_path):
    """.../<plan>/handbacks/<NN>.md (or an addendum <NN>-add<k>.md, which
    shares its session's dispatch) -> .../<plan>/dispatches/<NN>.json."""
    directory, filename = os.path.split(handback_path)
    parent, leaf = os.path.split(directory)
    name = parse_handback_name(filename)
    if leaf != "handbacks" or name is None:
        return None
    return os.path.join(parent, "dispatches", name[0] + ".json")


def check_receipt_cli(argv):
    """Manual entry point: verify a receipt without the Stop event."""
    args = [a for a in argv[1:] if a != "--check-receipt"]
    manifest_path = None
    if "--manifest" in args:
        i = args.index("--manifest")
        if i + 1 >= len(args):
            print("FAIL usage: --manifest needs a path")
            return 1
        manifest_path = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        print(
            "FAIL usage: --check-receipt <handback_path> "
            "[--manifest <manifest_path>]"
        )
        return 1
    handback_path = args[0]

    if manifest_path is None:
        manifest_path = _derive_manifest_from_handback(handback_path)
        if manifest_path is None:
            print(
                "FAIL usage: cannot derive a manifest path from {0} (not "
                "the standard .../<plan>/handbacks/<NN>.md layout); pass "
                "--manifest".format(handback_path)
            )
            return 1

    content = _read_text(handback_path)
    if content is None:
        print("FAIL handback: cannot read {0}".format(handback_path))
        return 1
    if not os.path.isfile(manifest_path):
        print(
            "FAIL manifest: no dispatch manifest at {0}".format(
                manifest_path
            )
        )
        return 1
    manifest = _load_manifest(manifest_path)
    if manifest is None:
        print(
            "FAIL manifest: unreadable or malformed manifest at {0}".format(
                manifest_path
            )
        )
        return 1

    failures = _verify_receipt(content, manifest)
    if failures:
        for failure in failures:
            print("FAIL receipt: {0}".format(failure))
        return 1
    print(
        "OK: receipt matches the dispatch manifest at {0} (rows: {1}; "
        "sha256: {2})".format(
            manifest_path,
            ",".join(str(rid) for rid in manifest["row_ids"]),
            manifest["prompt_sha256"],
        )
    )
    return 0


if __name__ == "__main__":
    if "--check-receipt" in sys.argv:
        sys.exit(check_receipt_cli(sys.argv))
    main()
