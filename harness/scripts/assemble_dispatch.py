"""Assemble an orchestrated dispatch prompt and its dispatch manifest (D2).

Usage: python3 .claude/harness/scripts/assemble_dispatch.py
           --state <state_file> --body <body_file> --plan <plan_name>
           --session <NN> --branch <branch> --rows E001,E002,... --out <prompt_path>
           [--accumulation-branch <branch>] [--command <name>|none]
           [--requirements-doc <path>] [--repo-root <dir>]
           [--new-path <path> ...] [--orchestrator-session <name>]

Run from the PROJECT ROOT with project-relative paths: the --state value is
echoed VERBATIM into the prompt's "State file:" field, and the reading
session resolves it against its own working directory.

The orchestrator authors only the task body; this script writes the WHOLE
prompt file. It ensures the body carries the receiving command's invocation
line (below), extracts the requested rows VERBATIM by E-ID from the state
file's ## Established table, appends the fixed ## Orchestration block --
heading, field names and value convention owned by commands/orchestrator.md
Step 7; the receiving command detects the block's PRESENCE, so its shape is
load-bearing -- and writes the per-session dispatch manifest to
<state_dir>/<plan_name>/dispatches/<NN>.json in the same run:

    {"plan_name", "session_number", "row_ids", "accumulation_branch",
     "prompt_path", "prompt_sha256"}

(plus "command" and "requirements_doc_path" in the orchestrated_grill
lane only, below; the six keys above are unchanged in every lane, so the
receipt verification in hooks/enforce_handback.py and
hooks/enforce_grill_handback.py is unaffected).

--accumulation-branch names the branch the plan's sessions are cut from and
merge back into; it defaults to integration/<plan_name>, and a plan that
declares a different one (e.g. fix/<name>) as a settled state-file row
passes it on every dispatch. It is ALWAYS emitted, both as the Branch
field's "(cut from <accumulation branch>)" continuation line and as the
"- **Accumulation branch:** <branch>" field on its own line immediately
after it. The field is read by commands/grill_and_implement.md (absent ->
integration/<plan_name>, for older prompts); hooks/arm_handback_marker.py
parses only the Branch field and ignores it. A change to its spelling must
update orchestrator.md Step 7 and grill_and_implement.md in lockstep.

prompt_sha256 is the SHA-256 (lowercase hex) over the EXACT BYTES of the
prompt file as written, so the manifest matches the prompt by construction.
The dispatched session echoes that hash (plus the row-ID list) in its
handback read receipt, and hooks/enforce_handback.py verifies the receipt
against this manifest.

Fail-closed: on any problem (malformed or missing E-ID, missing
## Established table, pre-existing prompt or manifest file -- session
numbers are never reused, a task body without exactly ONE TDD-posture
line (outside the orchestrated_grill lane), a TDD-posture line in an
orchestrated_grill body, a body invoking a command other than --command,
an invalid --accumulation-branch, --command or --requirements-doc value,
--requirements-doc without --command orchestrated_grill, or a failed body
check below) it prints "FAIL <check>: <detail>" lines and exits 1 WITHOUT
writing anything. Success prints an "OK: ..." line, exit 0, after any
"WARN <check>: <detail>" lines.

BODY CHECKS (A-E). The authored body is checked against the state file and
the session args, so a prompt cannot point the session at something it
cannot find:

  A. Every E-ID the body mentions must be a ## Established row. One at or
     below the highest ID ever issued ("- Next row ID:" in the state's log
     minus one; the highest row present when there is no counter) is a
     retired row or a typo -> FAIL. One above it is a forward reference
     (a row the session may propose) -> WARN only.
  B. Every E-ID the body mentions that IS a ## Established row must also be
     in --rows -> FAIL "add it to --rows": the session is handed only the
     rows in its block.
  C. --rows must not name an ID twice -> FAIL.
  D. Every path the body cites must exist. A cited path is an "@" reference
     (validate_prompt.py's AT_REF_RE shape) or a backticked token holding a
     "/" whose last part has a file extension or that ends in "/"; a
     trailing ":N" / ":N-M" line citation is stripped first. Tokens holding
     whitespace, "<", ">", "*", "$" or "://", and anything inside ``` fences,
     are not paths. A relative path must exist under --repo-root (default:
     the working directory) or under the working directory; an absolute or
     "~" path must exist as given. Exempt: a "(new)" directly after the
     token, or the path passed via --new-path (repeatable) -> otherwise FAIL.
     The text of every handed row (--rows, copied verbatim into the
     ## Orchestration block) is scanned with the same rule, roots and
     exemptions, but a missing path there is a WARN only, never a FAIL:
     "WARN paths: handed row <E-ID> cites <path> ..." -- older rows may
     cite moved or removed files, and dispatch is not blocked by them (the
     prompt and manifest are still written). A worktree plan (code in a harness worktree, docs in the project)
     passes --repo-root <worktree> on every dispatch.
  E. --branch must equal <plan>-session-<NN> (NN as normalized above) ->
     FAIL: hooks/arm_handback_marker.py parses exactly that shape.

ORCHESTRATED GRILL LANE (--command orchestrated_grill). The bare
"/orchestrated_grill" line is inserted directly after the body's first H1
exactly like any other command (below), and a body invoking a different
command still fails closed. The TDD-posture one-stamp rule is SKIPPED: a
grilling session implements nothing, so no stamp is required, and a body
that DOES carry one fails closed (the stamp would be meaningless). The
## Orchestration block gains one bare-value field, placed after the
"- **Accumulation branch:**" line and before "- **Rows this session must
obey:**":

    - **Requirements doc:** <path>

<path> is --requirements-doc when given, else
docs/orchestration/<plan_name>/requirements/<NN>.md; it must be non-empty
with no whitespace (the field is a single bare value). The Branch and
Accumulation branch fields are emitted unchanged (the grill command ignores
them). --requirements-doc without --command orchestrated_grill fails
closed. SHARED CONTRACT: the field name "Requirements doc:" and its
bare-value shape are OWNED by commands/orchestrator.md Step 7, read by
commands/orchestrated_grill.md, and parsed by hooks/arm_handback_marker.py
(REQUIREMENTS_DOC_FIELD_RE, which also detects the line-start
"/orchestrated_grill" this script inserts); a change to the field's
spelling or shape must update all four files in lockstep. The default lane
and --command none are byte-identical to their behaviour before this lane
existed (prompt and manifest).

ORCHESTRATOR SESSION (--orchestrator-session <name>, optional). The name
other sessions on this machine use to message the orchestrator (its
/rename name, as the "This session is <name>" line of ListAgents shows
it). When given, the block gains one bare-value field, placed after the
"- **Accumulation branch:**" line (and after "- **Requirements doc:**" in
the grill lane) and before "- **Rows this session must obey:**":

    - **Orchestrator session:** <name>

commands/grill_and_implement.md reads it to send the one "handback ready"
message at close (scope item 4). The value must be non-empty, carry no
leading or trailing whitespace and no line break, and be at most 300
characters (SendMessage's address limit). The manifest is unchanged. When
the flag is absent, prompt and manifest are byte-identical to their shape
before the field existed. SHARED CONTRACT: the field name and its
bare-value shape are OWNED by commands/orchestrator.md Step 7 and read by
commands/grill_and_implement.md; change all three in lockstep.

The --accumulation-branch value must be non-empty, contain no whitespace
and no "..", and must not start with "-" or end with "/" or ".lock".

The TDD-posture check enforces commands/orchestrator.md Step 7: the
authored task body must carry exactly one line reading
"TDD posture: WARRANTED" or "TDD posture: OPTIONAL" (surrounding
whitespace allowed); the receiving command obeys that stamp, so a
dispatch without it forces the session to self-derive the posture.

The invocation line (--command, default grill_and_implement) tells the
session that opens the prompt via "@docs/prompts/..." WHICH command to run
-- the ## Orchestration block alone says only that it is orchestrated. The
written body carries exactly one line invoking "/<command>": an existing
line that invokes it (bare, or followed by arguments such as
"/grill_and_implement <plan> session <NN> -- <title>") is kept as is;
otherwise the bare line "/<command>" is inserted on its own line directly
after the body's first H1 title line, blank-line separated, ahead of the
TDD-posture stamp (or as the first line when the body has no H1):

    # Session 06 -- <title>

    /grill_and_implement

    TDD posture: WARRANTED

A body that invokes a DIFFERENT command ("^/[a-z_]+" at line start), or
invokes the requested one more than once, fails closed like the posture
rule. "--command none" is the explicit opt-out for a dispatch that is not a
grill_and_implement one: nothing is inserted and no invocation line is
required or checked. The inserted line lands before the manifest hash is
taken, so it is covered by prompt_sha256 by construction.

Portable: stdlib-only, ASCII, no host-project paths; every path arrives as
an argument.
"""

import argparse
import hashlib
import json
import os
import re
import sys

ESTABLISHED_HEADING = "## Established"
ID_RE = re.compile(r"^E\d{3}$")
POSTURE_RE = re.compile(r"^\s*TDD posture: (?:WARRANTED|OPTIONAL)\s*$")
POSTURE_LEGAL = "'TDD posture: WARRANTED' or 'TDD posture: OPTIONAL'"
DEFAULT_COMMAND = "grill_and_implement"
COMMAND_NONE = "none"
GRILL_COMMAND = "orchestrated_grill"
COMMAND_NAME_RE = re.compile(r"^[a-z_]+$")
ORCHESTRATOR_SESSION_MAX = 300  # SendMessage's address length limit.
# A slash-command invocation line: "/<name>" alone, or followed by
# whitespace-separated arguments. Group 1 is the command name.
INVOCATION_RE = re.compile(r"^/([a-z_]+)(?:\s+\S.*)?\s*$")
H1_RE = re.compile(r"^#\s+\S")
# Body checks A-E (see the docstring's BODY CHECKS paragraph).
BODY_ID_RE = re.compile(r"\bE\d{3}\b")
NEXT_ID_RE = re.compile(r"^-\s*Next row ID:\s*E(\d{3})\s*$", re.MULTILINE)
# Same shape as validate_prompt.py's AT_REF_RE.
AT_REF_RE = re.compile(r"(?<![\w`])@([A-Za-z0-9_./-]+)")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
FENCE_RE = re.compile(r"^\s*```")
LINE_CITATION_RE = re.compile(r":\d+(?:-\d+)?$")
EXTENSION_RE = re.compile(r"\.[A-Za-z0-9]+$")
NEW_MARK_RE = re.compile(r"^\s*\(new\)")
NOT_PATH_CHARS = ("<", ">", "*", "$", "://")


def first_cell(line):
    """Content of the first cell of a table row line ('| a | b |' -> 'a')."""
    return line[1:].split("|", 1)[0].strip()


def section_bounds(lines, heading):
    """(start, end) indexes of a section's body, or None if absent."""
    start = None
    for i, line in enumerate(lines):
        if line.strip() == heading:
            start = i + 1
            break
    if start is None:
        return None
    end = len(lines)
    for j in range(start, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    return start, end


def extract_rows(state_text, row_ids, failures):
    """Verbatim ## Established row lines for row_ids, in the given order."""
    lines = state_text.splitlines()
    bounds = section_bounds(lines, ESTABLISHED_HEADING)
    if bounds is None:
        failures.append(
            "FAIL state: no '{0}' section in the state file".format(
                ESTABLISHED_HEADING
            )
        )
        return []
    start, end = bounds
    by_id = {}
    for line in lines[start:end]:
        stripped = line.rstrip()
        if not stripped.startswith("|"):
            continue
        cell = first_cell(stripped)
        if not ID_RE.match(cell):
            continue
        if cell in by_id:
            failures.append(
                "FAIL state: duplicate row ID {0} in the state file".format(
                    cell
                )
            )
            continue
        by_id[cell] = stripped
    rows = []
    for rid in row_ids:
        if rid not in by_id:
            failures.append(
                "FAIL rows: row ID {0} not found in {1}".format(
                    rid, ESTABLISHED_HEADING
                )
            )
            continue
        rows.append(by_id[rid])
    return rows


def established_ids(state_text):
    """Set of E-IDs heading a row of the ## Established table, or None when
    the section is absent (extract_rows reports that)."""
    lines = state_text.splitlines()
    bounds = section_bounds(lines, ESTABLISHED_HEADING)
    if bounds is None:
        return None
    ids = set()
    for line in lines[bounds[0]:bounds[1]]:
        stripped = line.strip()
        if stripped.startswith("|") and ID_RE.match(first_cell(stripped)):
            ids.add(first_cell(stripped))
    return ids


def highest_issued(state_text, ids):
    """Highest E-ID number ever issued: the log's counter minus one, else
    the highest row present (0 when there is neither)."""
    match = NEXT_ID_RE.search(state_text)
    if match is not None:
        return int(match.group(1)) - 1
    return max([int(rid[1:]) for rid in ids] or [0])


def check_body_ids(body_text, state_text, row_ids, failures, warnings):
    """Checks A and B over the E-IDs the body mentions."""
    ids = established_ids(state_text)
    if ids is None:
        return
    top = highest_issued(state_text, ids)
    handed = set(row_ids)
    seen = []
    for rid in BODY_ID_RE.findall(body_text):
        if rid not in seen:
            seen.append(rid)
    for rid in seen:
        if rid not in ids:
            if int(rid[1:]) <= top:
                failures.append(
                    "FAIL body: task body cites {0}, which is not a row of "
                    "{1} (retired, or a typo: IDs up to E{2:03d} have been "
                    "issued)".format(rid, ESTABLISHED_HEADING, top)
                )
            else:
                warnings.append(
                    "WARN body: task body cites {0}, above the highest "
                    "issued ID E{1:03d} (a forward reference?)".format(
                        rid, top)
                )
        elif rid not in handed:
            failures.append(
                "FAIL body: task body cites {0}, a {1} row not in --rows; "
                "add it to --rows (or drop the mention)".format(
                    rid, ESTABLISHED_HEADING)
            )


def cited_paths(body_text):
    """(path, marked_new) for each path the body cites (check D), in order.
    Fenced code is skipped; see the docstring for what counts as a path."""
    out = []
    in_fence = False
    for line in body_text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for m in INLINE_CODE_RE.finditer(line):
            token = LINE_CITATION_RE.sub("", m.group(1).strip())
            if any(ch.isspace() for ch in token):
                continue
            if any(bad in token for bad in NOT_PATH_CHARS):
                continue
            if "/" not in token:
                continue
            last = token.rstrip("/").rsplit("/", 1)[-1]
            if not token.endswith("/") and not EXTENSION_RE.search(last):
                continue
            marked = NEW_MARK_RE.match(line[m.end():]) is not None
            out.append((token, marked))
        unquoted = INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), line)
        for m in AT_REF_RE.finditer(unquoted):
            token = LINE_CITATION_RE.sub("", m.group(1).rstrip("."))
            marked = NEW_MARK_RE.match(unquoted[m.end():]) is not None
            out.append((token, marked))
    return out


def missing_paths(text, repo_root, new_paths):
    """Check D's rule: the cited paths in text that exist under neither
    root, in order, each once; (new)-marked and --new-path ones exempt."""
    cwd = os.getcwd()
    exempt = set(p.rstrip("/") for p in new_paths)
    missing = []
    for path, marked in cited_paths(text):
        if marked or path.rstrip("/") in exempt or path in missing:
            continue
        expanded = os.path.expanduser(path)
        if os.path.isabs(expanded):
            found = os.path.exists(expanded)
        else:
            found = (os.path.exists(os.path.join(repo_root, expanded))
                     or os.path.exists(os.path.join(cwd, expanded)))
        if not found:
            missing.append(path)
    return missing


def check_body_paths(body_text, repo_root, new_paths, failures):
    """Check D (body): every cited path exists unless marked (new) /
    --new-path -> otherwise FAIL."""
    cwd = os.getcwd()
    for path in missing_paths(body_text, repo_root, new_paths):
        failures.append(
            "FAIL paths: task body cites {0}, which exists under neither "
            "{1} (--repo-root) nor {2} (cwd); fix the path, or mark a "
            "file the session creates with '(new)' after it or "
            "--new-path {0}".format(path, repo_root, cwd)
        )


def check_row_paths(row_lines, repo_root, new_paths, warnings):
    """Check D (handed rows): the same rule over each handed row's text,
    but WARN only -- an older row may cite a moved or removed file, and
    dispatch must not be blocked by it."""
    cwd = os.getcwd()
    for row in row_lines:
        rid = first_cell(row)
        for path in missing_paths(row, repo_root, new_paths):
            warnings.append(
                "WARN paths: handed row {0} cites {1}, which exists under "
                "neither {2} (--repo-root) nor {3} (cwd); the row may cite a "
                "moved or removed file -- check its premise before the "
                "session relies on it".format(rid, path, repo_root, cwd)
            )


def default_accumulation_branch(plan):
    """The plan's accumulation branch when none is declared."""
    return "integration/{0}".format(plan)


def accumulation_branch_problems(value):
    """Reasons the --accumulation-branch value is unusable ([] if valid)."""
    if not value:
        return ["is empty"]
    problems = []
    if any(ch.isspace() for ch in value):
        problems.append("contains whitespace")
    if ".." in value:
        problems.append("contains '..'")
    if value.startswith("-"):
        problems.append("starts with '-'")
    if value.endswith("/"):
        problems.append("ends with '/'")
    if value.endswith(".lock"):
        problems.append("ends with '.lock'")
    return problems


def with_invocation_line(body_text, command, failures):
    """body_text carrying exactly one line invoking /<command>.

    command None (the --command none opt-out) -> body_text unchanged, no
    check. A body already invoking <command> (bare or with arguments) is
    returned as is. A body invoking a DIFFERENT command, or the requested
    one more than once, appends a FAIL line and returns body_text unchanged
    -- the caller writes nothing on failures. Otherwise the bare line
    "/<command>" is inserted after the first H1 line (blank-line separated
    on both sides), or as the first line when there is no H1."""
    if command is None:
        return body_text
    lines = body_text.splitlines()
    invoked = [m.group(1) for m in map(INVOCATION_RE.match, lines) if m]
    others = sorted(set(name for name in invoked if name != command))
    if others:
        failures.append(
            "FAIL body: task body invokes {0}, not /{1}; pass --command "
            "<name> for the intended command, or --command none for a "
            "dispatch that is not a /{1} one".format(
                ", ".join("/" + name for name in others), command
            )
        )
        return body_text
    if len(invoked) > 1:
        failures.append(
            "FAIL body: {0} lines invoke /{1} in the task body; it must "
            "carry exactly one".format(len(invoked), command)
        )
        return body_text
    if invoked:
        return body_text
    invocation = "/{0}".format(command)
    insert_at = 0
    for i, line in enumerate(lines):
        if H1_RE.match(line):
            insert_at = i + 1
            break
    block = [invocation]
    if insert_at > 0:
        block.insert(0, "")
    if insert_at < len(lines) and lines[insert_at].strip():
        block.append("")
    new_lines = lines[:insert_at] + block + lines[insert_at:]
    text = "\n".join(new_lines)
    if body_text.endswith("\n"):
        text += "\n"
    return text


def orchestrator_session_problems(value):
    """Reasons the --orchestrator-session value is unusable ([] if valid)."""
    if not value.strip():
        return ["is empty"]
    problems = []
    if value != value.strip():
        problems.append("has leading or trailing whitespace")
    if "\n" in value or "\r" in value:
        problems.append("contains a line break")
    if len(value) > ORCHESTRATOR_SESSION_MAX:
        problems.append("is longer than {0} characters".format(
            ORCHESTRATOR_SESSION_MAX))
    return problems


def default_requirements_doc(plan, session):
    """The grill lane's requirements-doc path when none is given."""
    return "docs/orchestration/{0}/requirements/{1}.md".format(plan, session)


def orchestration_block(state_path, plan, session, branch, row_lines,
                        accumulation_branch=None, requirements_doc=None,
                        orchestrator_session=None):
    """The fixed ## Orchestration block per orchestrator.md Step 7.

    accumulation_branch None -> integration/<plan> (the default).
    requirements_doc None -> no Requirements doc field (every lane but
    orchestrated_grill); otherwise its bare-value line is emitted after the
    Accumulation branch field and before Rows.
    orchestrator_session None -> no Orchestrator session field (the shape
    before the field existed); otherwise its bare-value line is emitted
    just before Rows."""
    if accumulation_branch is None:
        accumulation_branch = default_accumulation_branch(plan)
    lines = [
        "## Orchestration",
        "",
        "- **State file:** {0}".format(state_path),
        "- **Handback:** docs/orchestration/{0}/handbacks/{1}.md".format(
            plan, session
        ),
        "- **Branch:** {0}".format(branch),
        "  (cut from {0})".format(accumulation_branch),
        "- **Accumulation branch:** {0}".format(accumulation_branch),
    ]
    if requirements_doc is not None:
        lines.append("- **Requirements doc:** {0}".format(requirements_doc))
    if orchestrator_session is not None:
        lines.append(
            "- **Orchestrator session:** {0}".format(orchestrator_session))
    lines += [
        "- **Rows this session must obey:**",
    ]
    for row in row_lines:
        lines.append("  {0}".format(row))
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Assemble a dispatch prompt and its manifest."
    )
    parser.add_argument("--state", required=True,
                        help="state file path, echoed verbatim into the prompt")
    parser.add_argument("--body", required=True,
                        help="orchestrator-authored task-body file")
    parser.add_argument("--plan", required=True, help="plan name (slug)")
    parser.add_argument("--session", required=True,
                        help="session number, e.g. 07")
    parser.add_argument("--branch", required=True,
                        help="session branch name, used verbatim")
    parser.add_argument("--rows", required=True,
                        help="comma-separated row E-IDs, e.g. E001,E003")
    parser.add_argument("--out", required=True,
                        help="prompt file path to write")
    parser.add_argument("--accumulation-branch", default=None,
                        help="branch sessions are cut from and merge into "
                             "(default: integration/<plan>)")
    parser.add_argument("--command", default=DEFAULT_COMMAND,
                        help="receiving command whose invocation line "
                             "'/<name>' the body must carry; inserted after "
                             "the body's H1 title when absent (default: "
                             "{0}); 'none' = insert and require nothing, "
                             "for a dispatch that is not a /{0} one".format(
                                 DEFAULT_COMMAND))
    parser.add_argument("--requirements-doc", default=None,
                        help="requirements-doc path emitted as the block's "
                             "'Requirements doc:' field; only with --command "
                             "{0} (default: docs/orchestration/<plan>/"
                             "requirements/<NN>.md)".format(GRILL_COMMAND))
    parser.add_argument("--repo-root", default=None,
                        help="directory relative cited paths are checked "
                             "under, besides the working directory "
                             "(default: the working directory)")
    parser.add_argument("--new-path", action="append", default=[],
                        help="a cited path the session creates, exempt from "
                             "the exists check (repeatable)")
    parser.add_argument("--orchestrator-session", default=None,
                        help="the orchestrator's session name, emitted as "
                             "the block's 'Orchestrator session:' field so "
                             "the session can message it when done "
                             "(default: no field)")
    args = parser.parse_args(argv)

    failures = []
    warnings = []

    if args.command == COMMAND_NONE:
        command = None
    elif COMMAND_NAME_RE.match(args.command):
        command = args.command
    else:
        failures.append(
            "FAIL args: --command {0!r} is not a command name ([a-z_]+) "
            "or 'none'".format(args.command)
        )
        command = None

    if args.accumulation_branch is None:
        accumulation_branch = default_accumulation_branch(args.plan)
    else:
        accumulation_branch = args.accumulation_branch
    for problem in accumulation_branch_problems(accumulation_branch):
        failures.append(
            "FAIL args: --accumulation-branch {0!r} {1}".format(
                accumulation_branch, problem
            )
        )

    if args.orchestrator_session is not None:
        for problem in orchestrator_session_problems(
                args.orchestrator_session):
            failures.append(
                "FAIL args: --orchestrator-session {0!r} {1}".format(
                    args.orchestrator_session, problem))

    try:
        session = "{0:02d}".format(int(args.session))
    except ValueError:
        failures.append(
            "FAIL args: --session must be a number, got {0!r}".format(
                args.session
            )
        )
        session = args.session

    expected_branch = "{0}-session-{1}".format(args.plan, session)
    if args.branch != expected_branch:
        failures.append(
            "FAIL args: --branch {0!r} must be {1!r} (<plan>-session-<NN>; "
            "hooks/arm_handback_marker.py parses that shape)".format(
                args.branch, expected_branch
            )
        )

    grill = command == GRILL_COMMAND
    requirements_doc = None
    if grill:
        if args.requirements_doc is None:
            requirements_doc = default_requirements_doc(args.plan, session)
        else:
            requirements_doc = args.requirements_doc
        if not requirements_doc:
            failures.append("FAIL args: --requirements-doc is empty")
        elif any(ch.isspace() for ch in requirements_doc):
            failures.append(
                "FAIL args: --requirements-doc {0!r} contains whitespace "
                "(the Requirements doc field is a single bare value)".format(
                    requirements_doc
                )
            )
    elif args.requirements_doc is not None:
        failures.append(
            "FAIL args: --requirements-doc is only valid with --command "
            "{0}".format(GRILL_COMMAND)
        )

    row_ids = [tok.strip() for tok in args.rows.split(",") if tok.strip()]
    if not row_ids:
        failures.append("FAIL args: --rows is empty")
    for rid in row_ids:
        if not ID_RE.match(rid):
            failures.append(
                "FAIL args: malformed row ID {0!r} (expected ENNN)".format(
                    rid
                )
            )
    duplicates = sorted(set(r for r in row_ids if row_ids.count(r) > 1))
    if duplicates:
        failures.append(
            "FAIL args: duplicate row ID(s) in --rows: {0}".format(
                ", ".join(duplicates))
        )

    try:
        with open(args.state, "r", encoding="utf-8") as f:
            state_text = f.read()
    except OSError as exc:
        failures.append("FAIL state: cannot read {0}: {1}".format(
            args.state, exc))
        state_text = ""

    try:
        with open(args.body, "r", encoding="utf-8") as f:
            body_text = f.read()
    except OSError as exc:
        failures.append("FAIL body: cannot read {0}: {1}".format(
            args.body, exc))
        body_text = ""
    else:
        body_text = with_invocation_line(body_text, command, failures)
        posture_count = sum(
            1 for line in body_text.splitlines() if POSTURE_RE.match(line)
        )
        if grill:
            if posture_count:
                failures.append(
                    "FAIL body: {0} TDD-posture line(s) in an /{1} task "
                    "body; a grilling session implements nothing, so the "
                    "stamp would be meaningless -- remove it".format(
                        posture_count, GRILL_COMMAND
                    )
                )
        elif posture_count == 0:
            failures.append(
                "FAIL body: no TDD-posture line in the task body; it must "
                "carry exactly one ({0})".format(POSTURE_LEGAL)
            )
        elif posture_count > 1:
            failures.append(
                "FAIL body: {0} TDD-posture lines in the task body; it must "
                "carry exactly one ({1})".format(posture_count, POSTURE_LEGAL)
            )

    if body_text:
        check_body_ids(body_text, state_text, row_ids, failures, warnings)
        check_body_paths(body_text, args.repo_root or os.getcwd(),
                         args.new_path, failures)

    if os.path.exists(args.out):
        failures.append(
            "FAIL out: prompt file already exists: {0} (session numbers "
            "are never reused)".format(args.out)
        )

    manifest_path = os.path.join(
        os.path.dirname(os.path.abspath(args.state)),
        args.plan,
        "dispatches",
        "{0}.json".format(session),
    )
    if os.path.exists(manifest_path):
        failures.append(
            "FAIL manifest: manifest already exists: {0} (session numbers "
            "are never reused)".format(manifest_path)
        )

    if not failures:
        row_lines = extract_rows(state_text, row_ids, failures)
        if not failures:
            check_row_paths(row_lines, args.repo_root or os.getcwd(),
                            args.new_path, warnings)

    for line in warnings:
        print(line)
    if failures:
        for line in failures:
            print(line)
        return 1

    prompt_text = (
        body_text.rstrip("\n")
        + "\n\n"
        + orchestration_block(args.state, args.plan, session, args.branch,
                              row_lines, accumulation_branch,
                              requirements_doc, args.orchestrator_session)
    )
    prompt_bytes = prompt_text.encode("utf-8")

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "wb") as f:
        f.write(prompt_bytes)

    digest = hashlib.sha256(prompt_bytes).hexdigest()
    manifest = {
        "plan_name": args.plan,
        "session_number": session,
        "row_ids": row_ids,
        "accumulation_branch": accumulation_branch,
        "prompt_path": args.out,
        "prompt_sha256": digest,
    }
    if grill:
        manifest["command"] = command
        manifest["requirements_doc_path"] = requirements_doc
    os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")

    print(
        "OK: wrote {0} and {1} (rows: {2}; sha256: {3})".format(
            args.out, manifest_path, ",".join(row_ids), digest
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
