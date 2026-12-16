"""UserPromptSubmit hook: deterministic ARMING of the handback marker.

Companion to enforce_handback.py, which enforces the orchestrated-session
handback obligation at Stop time but is a structural no-op unless
this session's marker file exists (PER-SESSION MARKER FILES below). Before this
hook, that marker was written only by the dispatched session itself
(commands/grill_and_implement.md Step 0a item 2) -- model obedience, not
mechanism. A session that skipped Step 0a was never armed, and the Stop hook
silently allowed a free-form handback to close (observed: plan
peer-route-advantage session 40, 2026-09-03). This hook makes the arming
deterministic: the marker is written the moment the dispatched prompt is
SUBMITTED, before the model has read a word of it.

Trigger: the submitted prompt carries a "## Orchestration" block with a
"- **Handback:**" field. That is the SAME presence signal
commands/grill_and_implement.md keys its orchestrated mode on. The block's
shape is owned by commands/orchestrator.md Step 7 and produced by
harness/scripts/assemble_dispatch.py (orchestration_block()); this hook is a
third consumer of it, so a change to the heading or the bolded field names
there must update the regexes here in lockstep.

The text scanned is the literal submitted prompt PLUS the contents of every
prompt file it references. Dispatched prompts are routinely handed over as a
FILE REFERENCE -- the submitted text is just
"/grill_and_implement @docs/prompts/<date>/<plan>_session_<NN>_prompt.md" --
and while Claude Code expands that @-mention into the model's context, the
UserPromptSubmit payload's "prompt" is the literal text, so a hook that
scanned only the literal text saw a path, found no block, and exited 0
silently, leaving the session un-armed (observed: plan ai-mirror-demo
session 01, 2026-09-15; the Step 0a fallback wrote the marker that time,
which is exactly the model obedience this hook exists to replace). A
reference is (a) an "@"-prefixed path token, plain (@docs/prompts/x.md) or
quoted (@"path with spaces.md"), or (b) any bare token ending in ".md" that
resolves to an existing file. Relative paths resolve against
CLAUDE_PROJECT_DIR when set, else the payload's "cwd" when present, else the
parent of this .claude/ directory. Each file is read as UTF-8 (undecodable
bytes replaced) and capped at REF_FILE_MAX_BYTES; missing, unreadable,
non-file or oversized-beyond-cap references are skipped silently. Segments
are scanned in order -- the literal prompt first, then each referenced file
in order of first mention -- and the FIRST segment yielding a usable block
(heading plus Handback field) wins; any later block is ignored.

PER-SESSION MARKER FILES. Each session arms its OWN file,
.claude/<prefix>_<session_id>_session.json -- prefix "handback" for the
implementation marker, "grill_handback" for the grill marker; the session_id
with every character outside [A-Za-z0-9_-] replaced by "_"; the
"_session.json" suffix keeps the harness .gitignore's /*_session.json line
covering it. A single slot let a second session (or an orchestrator pasting
a block) clobber a live session's marker. The Stop hooks read and remove
only their own session's file, and honour a legacy single-slot
handback_session.json / grill_handback_session.json only when its session_id
matches. session_marker_path() below is a LOCKSTEP COPY of
hooks/enforce_handback.py's.

NO ARMING INSIDE AN ORCHESTRATOR SESSION. When an
orchestrator_*_session.json marker (hooks/enforce_orchestrator_isolation.py's
MARKER_GLOB) names the submitting session_id, the hook writes nothing: an
orchestrator that pastes or @-references a dispatch prompt is not the
dispatched session, and an armed marker would block its own stops.

On trigger, the hook writes .claude/handback_<session_id>_session.json with EXACTLY the
key names and value shapes that grill_and_implement.md Step 0a item 2
specifies and enforce_handback.py reads:

    {
      "session_id":     <the UserPromptSubmit event's session_id>,
      "plan_name":      <plan name>,
      "session_number": <NN, as the string from the block>,
      "handback_path":  <verbatim value of the block's Handback: field>
    }

plan_name and session_number are parsed from the "- **Branch:**" field's
value, "<plan_name>-session-<NN>" (the value is the text on the field's own
line only -- the "(cut from ...)" continuation line is annotation, never part
of it); if the Branch field is absent or unparseable, they are derived from
the conventional handback path docs/orchestration/<plan>/handbacks/<NN>.md,
and failing that are written as null, which enforce_handback.py already
treats as manifest-underivable (its receipt check degrades to a structural
no-op while the handback obligation itself still fires).

The session-side write in grill_and_implement.md Step 0a item 2 remains in
place as a FALLBACK for projects whose settings.json predates this hook's
registration; re-writing the same marker is idempotent and harmless.

GRILL LANE. When the dispatch is a requirements-GRILLING one, the hook arms
the grill marker INSTEAD of the one above. A dispatch is grilling when EITHER
signal is present (both are owned by commands/orchestrator.md Step 7 and
written by harness/scripts/assemble_dispatch.py's orchestrated_grill lane):
(1) the INVOCATION signal -- a line that STARTS with "/orchestrated_grill"
(followed by whitespace or end of line) in the literal submitted prompt, or
in the segment -- the literal prompt or the referenced prompt file -- that
yielded the winning block (the assembler inserts the bare
"/orchestrated_grill" line directly under the prompt file's first H1);
mentions elsewhere, or in other referenced files, do not count; or (2) the
FIELD signal -- the winning block carries a bare-value
"- **Requirements doc:**" field (only the grill lane emits it), so a grilling
prompt whose invocation line was lost or hand-deleted still lands in the
grill lane rather than arming enforce_handback.py.

EXCEPTION -- a grilling dispatch TYPED into /grill_and_implement arms NO
marker at all. When the literal submitted prompt carries a line that STARTS
with "/grill_and_implement" (followed by whitespace or end of line) and the
dispatch is grilling by either signal above, the hook writes nothing and
exits 0: commands/grill_and_implement.md Step 0 refuses a grilling dispatch
in one line and stops without writing any file or marker, and an armed grill
marker would make hooks/enforce_grill_handback.py block that refusal's stop
for want of a handback stub. That Step 0 refusal check is this rule's
LOCKSTEP PARTNER: a change to either the refusal's trigger signals or this
no-arm rule must update the other. A non-grilling dispatch typed into
/grill_and_implement arms the implementation marker exactly as before.

Otherwise the grilling dispatch's block is found and parsed exactly
as above (same heading, same Handback field, same plan_name/session_number
derivation: Branch field first, then the conventional handback path -- which
agrees with commands/orchestrated_grill.md Step 0a item 2's derivation from
the handback path whenever both are conventional), and the hook writes
.claude/grill_handback_<session_id>_session.json:

    {
      "session_id":            <the UserPromptSubmit event's session_id>,
      "plan_name":             <plan name, or null>,
      "session_number":        <NN as a string, or null>,
      "handback_path":         <verbatim value of the Handback: field>,
      "requirements_doc_path": <verbatim value of the block's bare-value
                                "- **Requirements doc:**" field, or null
                                when absent>
    }

and does NOT write the implementation marker -- that marker arms
enforce_handback.py, whose terminal checks demand the implementation
handback's "## Delta" shape, which a lean grill handback never carries.
SHARED MARKER CONTRACT: the
grill marker's path and key set are OWNED by commands/orchestrated_grill.md
Step 0a item 2 and read by hooks/enforce_grill_handback.py; any change to
the path, a key name, or a value shape must update those two files and this
one in lockstep. The session-side write in orchestrated_grill.md Step 0a
item 2 is the same kind of idempotent fallback as above. Every non-grilling
dispatch (neither signal present) is handled exactly as before.

No "## Orchestration" block, no Handback field, or no usable session_id ->
exit 0 silently, writing nothing. FAIL SOFT everywhere: this hook must never
block or delay a prompt, so every parse oddity and every write failure exits
0 with no output. (On UserPromptSubmit, exit 2 blocks the prompt and stdout
is injected as context; this hook deliberately does neither.) The marker is
written atomically (temp file + os.replace) so a half-written file can never
trip enforce_orchestrator_isolation.py-style corruption handling downstream.

Stdlib-only, ASCII-only, like every hook in this corpus.
"""

import fnmatch
import json
import os
import re
import sys
import tempfile

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HOOK_DIR)
import hook_layout  # noqa: E402  (plugin or clone layout)
# Marker folder from hook_layout: in a clone this hook's own .claude/, as
# always; in the plugin <CLAUDE_PROJECT_DIR>/.claude (plugin build B2).
CLAUDE_DIR = hook_layout.claude_dir(__file__, os.path.dirname(HOOK_DIR))
# Marker file prefixes (see the docstring's PER-SESSION MARKER FILES
# paragraph): "handback" arms enforce_handback.py, "grill_handback" arms
# enforce_grill_handback.py (path and key set owned by
# commands/orchestrated_grill.md Step 0a item 2).
MARKER_PREFIX = "handback"
GRILL_MARKER_PREFIX = "grill_handback"
SESSION_ID_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]")
# The orchestrator's per-plan markers; same glob as
# hooks/enforce_orchestrator_isolation.py MARKER_GLOB.
ORCHESTRATOR_MARKER_GLOB = "orchestrator_*_session.json"

# A line-start /orchestrated_grill invocation (the assembler's bare line, or a
# typed "/orchestrated_grill @docs/prompts/...").
GRILL_INVOCATION_RE = re.compile(r"^/orchestrated_grill(?=\s|$)", re.MULTILINE)
# A line-start /grill_and_implement invocation in the TYPED prompt; with a
# grilling dispatch it means "arm nothing" (grill_and_implement.md Step 0
# refuses such a dispatch without writing any marker -- lockstep partner).
IMPLEMENT_INVOCATION_RE = re.compile(
    r"^/grill_and_implement(?=\s|$)", re.MULTILINE
)

# The block heading, exactly as commands/orchestrator.md Step 7 fixes it and
# commands/grill_and_implement.md detects it.
BLOCK_HEADING_RE = re.compile(r"^## Orchestration[ \t]*$", re.MULTILINE)
# The next H2 heading ends the block's scope (by construction the block is
# appended last, so this is usually end-of-prompt).
NEXT_HEADING_RE = re.compile(r"^## ", re.MULTILINE)

# The bolded field lines per assemble_dispatch.py orchestration_block().
HANDBACK_FIELD_RE = re.compile(
    r"^-[ \t]*\*\*Handback:\*\*[ \t]*(\S+)[ \t]*$", re.MULTILINE
)
BRANCH_FIELD_RE = re.compile(
    r"^-[ \t]*\*\*Branch:\*\*[ \t]*(\S+)[ \t]*$", re.MULTILINE
)
# Grill lane only: the bare-value Requirements doc field (field name owned by
# commands/orchestrator.md Step 7, read by commands/orchestrated_grill.md).
REQUIREMENTS_DOC_FIELD_RE = re.compile(
    r"^-[ \t]*\*\*Requirements doc:\*\*[ \t]*(\S+)[ \t]*$", re.MULTILINE
)

# <plan_name>-session-<NN>, per orchestrator.md Step 7.
BRANCH_VALUE_RE = re.compile(r"^(.+)-session-(\d+)$")
# Conventional handback path fallback: .../docs/orchestration/<plan>/
# handbacks/<NN>.md.
HANDBACK_PATH_RE = re.compile(
    r"(?:^|/)docs/orchestration/([^/]+)/handbacks/([^/]+)\.md$"
)

# Prompt-file references embedded in the submitted text (see the docstring's
# Trigger paragraph). Quoted forms first so a path with spaces is captured
# whole; the plain form takes the run of non-whitespace after the "@".
AT_REF_QUOTED_RE = re.compile(r"@\"([^\"]+)\"|@'([^']+)'")
AT_REF_PLAIN_RE = re.compile(r"(?<![\w@])@([^\s\"'@]+)")
# Trailing punctuation a path token may carry in prose ("see @x.md," etc.).
REF_STRIP_CHARS = "\"'`<>()[]{},;:!?"
# Per-file read cap for referenced prompt files (~1 MB).
REF_FILE_MAX_BYTES = 1000000


def session_marker_path(prefix, session_id):
    """.claude/<prefix>_<sanitized session_id>_session.json. LOCKSTEP COPY of
    hooks/enforce_handback.py session_marker_path(): the Stop hooks look for
    the marker exactly here (harness/tests/test_arm_handback_marker.py pins
    the agreement)."""
    return os.path.join(
        CLAUDE_DIR,
        "{0}_{1}_session.json".format(
            prefix, SESSION_ID_UNSAFE_RE.sub("_", session_id)
        ),
    )


def _in_orchestrator_session(session_id):
    """True when an orchestrator_*_session.json marker names session_id.
    Unreadable markers are skipped (fail soft)."""
    try:
        names = os.listdir(CLAUDE_DIR)
    except OSError:
        return False
    for name in names:
        if not fnmatch.fnmatch(name, ORCHESTRATOR_MARKER_GLOB):
            continue
        try:
            with open(os.path.join(CLAUDE_DIR, name), "r",
                      encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        if isinstance(data, dict) and data.get("session_id") == session_id:
            return True
    return False


def _project_dir(payload):
    """Base directory for relative references: CLAUDE_PROJECT_DIR when set,
    else the payload's cwd when present, else the parent of .claude/."""
    env_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    if isinstance(env_dir, str) and env_dir.strip():
        return env_dir
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        return cwd
    return os.path.dirname(CLAUDE_DIR)


def _referenced_paths(prompt):
    """Candidate prompt-file references in order of first mention, deduped:
    "@"-prefixed tokens (quoted or plain) and bare tokens ending in ".md".
    Existence is NOT checked here; _read_referenced_files skips misses."""
    if not isinstance(prompt, str):
        return []
    found = []
    seen = set()

    def add(candidate):
        candidate = candidate.strip().strip(REF_STRIP_CHARS)
        if candidate and candidate not in seen:
            seen.add(candidate)
            found.append(candidate)

    # Position-ordered so "first block found" is well defined across forms.
    hits = []
    for m in AT_REF_QUOTED_RE.finditer(prompt):
        hits.append((m.start(), m.group(1) or m.group(2)))
    # Blank out the quoted spans so the plain form cannot re-match the
    # leading word of a quoted path.
    unquoted = AT_REF_QUOTED_RE.sub(lambda m: " " * len(m.group(0)), prompt)
    for m in AT_REF_PLAIN_RE.finditer(unquoted):
        hits.append((m.start(), m.group(1)))
    for m in re.finditer(r"\S+", unquoted):
        token = m.group(0).strip(REF_STRIP_CHARS)
        if token.startswith("@"):
            continue
        if token.lower().endswith(".md"):
            hits.append((m.start(), token))
    for _, candidate in sorted(hits, key=lambda h: h[0]):
        add(candidate)
    return found


def _read_referenced_files(prompt, base_dir):
    """Contents of each referenced file that resolves to a readable regular
    file, in reference order. Every failure is skipped silently."""
    texts = []
    for ref in _referenced_paths(prompt):
        try:
            path = ref if os.path.isabs(ref) else os.path.join(base_dir, ref)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read(REF_FILE_MAX_BYTES)
            texts.append(data.decode("utf-8", errors="replace"))
        except Exception:
            continue
    return texts


def _orchestration_block(prompt):
    """Text of the prompt's "## Orchestration" block (heading excluded, scope
    ending at the next H2), or None when the prompt carries no block."""
    if not isinstance(prompt, str):
        return None
    heading = BLOCK_HEADING_RE.search(prompt)
    if heading is None:
        return None
    block = prompt[heading.end():]
    nxt = NEXT_HEADING_RE.search(block)
    if nxt is not None:
        block = block[:nxt.start()]
    return block


def _requirements_doc_path(prompt):
    """Verbatim value of the block's "- **Requirements doc:**" field, or
    None when the block or the field is absent (grill lane only)."""
    block = _orchestration_block(prompt)
    if block is None:
        return None
    match = REQUIREMENTS_DOC_FIELD_RE.search(block)
    return match.group(1) if match is not None else None


def _invokes_orchestrated_grill(text):
    """True when text carries a line-start /orchestrated_grill invocation."""
    return isinstance(text, str) and GRILL_INVOCATION_RE.search(text) is not None


def _invokes_grill_and_implement(text):
    """True when text carries a line-start /grill_and_implement invocation."""
    return (
        isinstance(text, str)
        and IMPLEMENT_INVOCATION_RE.search(text) is not None
    )


def _parse_orchestration(prompt):
    """(handback_path, plan_name, session_number) from the prompt's
    "## Orchestration" block, or None when the prompt carries no block or
    the block has no Handback field. plan_name/session_number are None when
    underivable -- the caller still arms on the handback path alone."""
    block = _orchestration_block(prompt)
    if block is None:
        return None

    handback_match = HANDBACK_FIELD_RE.search(block)
    if handback_match is None:
        return None
    handback_path = handback_match.group(1)

    plan_name = None
    session_number = None
    branch_match = BRANCH_FIELD_RE.search(block)
    if branch_match is not None:
        value_match = BRANCH_VALUE_RE.match(branch_match.group(1))
        if value_match is not None:
            plan_name = value_match.group(1)
            session_number = value_match.group(2)
    if plan_name is None:
        path_match = HANDBACK_PATH_RE.search(handback_path)
        if path_match is not None:
            plan_name = path_match.group(1)
            session_number = path_match.group(2)
    return handback_path, plan_name, session_number


def _write_marker_atomically(marker, marker_path):
    """Write marker_path via temp file + os.replace; exceptions propagate to
    main()'s fail-soft catch."""
    prefix = "." + os.path.splitext(os.path.basename(marker_path))[0] + "."
    fd, tmp_path = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=CLAUDE_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(marker, f, indent=2)
            f.write("\n")
        os.replace(tmp_path, marker_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def main():
    # A plugin copy stays silent while the clone copy of this hook is
    # wired, and in projects without .claude/preferences.md (hook_layout).
    if hook_layout.stand_down(__file__):
        sys.exit(0)
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    if not isinstance(payload, dict):
        sys.exit(0)

    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        # A marker without a real session_id can never legitimately match
        # a Stop event; arming with one would be noise, not enforcement.
        sys.exit(0)

    if _in_orchestrator_session(session_id):
        # An orchestrator session pasting or @-referencing a dispatch prompt
        # is not the dispatched session: arm nothing.
        sys.exit(0)

    prompt = payload.get("prompt")
    # Literal prompt first, then each referenced prompt file in order of
    # first mention; the first segment with a usable block wins.
    segment = prompt
    parsed = _parse_orchestration(prompt)
    if parsed is None:
        for text in _read_referenced_files(prompt, _project_dir(payload)):
            parsed = _parse_orchestration(text)
            if parsed is not None:
                segment = text
                break
    if parsed is None:
        sys.exit(0)

    handback_path, plan_name, session_number = parsed
    requirements_doc_path = _requirements_doc_path(segment)
    is_grilling = (
        _invokes_orchestrated_grill(prompt)
        or _invokes_orchestrated_grill(segment)
        or requirements_doc_path is not None
    )
    if is_grilling:
        if _invokes_grill_and_implement(prompt):
            # Typed into /grill_and_implement: its Step 0 refuses and stops
            # without a handback stub, so arming either marker would block
            # that refusal's stop. Arm nothing.
            sys.exit(0)
        # Grill lane: arm the grill marker only, never the implementation one.
        _write_marker_atomically(
            {
                "session_id": session_id,
                "plan_name": plan_name,
                "session_number": session_number,
                "handback_path": handback_path,
                "requirements_doc_path": requirements_doc_path,
            },
            session_marker_path(GRILL_MARKER_PREFIX, session_id),
        )
        sys.exit(0)

    _write_marker_atomically(
        {
            "session_id": session_id,
            "plan_name": plan_name,
            "session_number": session_number,
            "handback_path": handback_path,
        },
        session_marker_path(MARKER_PREFIX, session_id),
    )
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        # Fail SOFT: an arming hook must never block or delay a prompt.
        sys.exit(0)
