"""Ingest an orchestrated session's handback into the plan's state file (D4).

Usage: python3 .claude/harness/scripts/ingest_handback.py
           --state <state_file> <handback_file>
           [--observations <path>] [--check] [--date YYYY-MM-DD]

The script is the ORCHESTRATOR's pen for the mechanical ingest actions of
commands/orchestrator.md Step 9 -- it acts as its invoker's pen under the
one-writer rule, never as a second writer, and is invoked only by the
orchestrator. It:

  1. parses the handback's Status line and its ## Scope changes, ## Delta
     and ## Structural observations sections, slicing by the fixed headings (it never reads
     the read-receipt block, and never reads ## For the next session --
     that section is the orchestrator's judgement, not the script's);
  2. applies the ## Delta marker blocks to ## Established by row ID:
     ADD rows (`| - |` ID cell) are stamped from the `- Next row ID:`
     counter in ## Orchestrator log (bumped in the same write) and
     inserted at the TOP of the table, immediately below the header's
     separator line -- ## Established is strictly decreasing E-ID order,
     newest rows first (user decision 2026-08-31);
     CHANGE rows replace the identified row in place, keeping its
     ID; RETIRE (IDs named on the marker line before the colon) HARD-DELETES
     the row lines -- the ID is never reused and the summary names the
     retired IDs. Scope is ESTABLISHED-ONLY: an `OPEN (orchestrator-manual):`
     block is counted in the summary and never applied; ## Open is never
     touched;
  3. appends ## Structural observations lines to the observations file in
     the fixed dated shape (append-only; `none` appends nothing), and the
     summary names each appended line's L<n> (what a SIM link cites);
  4. updates ## Dispatched: clears the session's row on COMPLETE, rewrites
     its Status cell for PARTIAL/ABANDONED, leaves it standing for OPEN;
  5. runs the structural no-contradiction check: an incoming statement that
     exactly duplicates an existing row (whitespace-normalized) is FLAGGED
     in the summary, never resolved -- semantic contradiction stays the
     orchestrator's judgement per state_schema.md's no-contradiction law;
  6. prints ## Scope changes FIRST in its summary, ahead of the OK line, and
     NEVER applies them: each is a user-stated re-scope for the orchestrator
     to decide. A handback with no such section (written before it existed)
     still ingests, with a one-line note;
  7. WARNS (never blocks) on incoming rows over ~600 bytes (the D7 row
     discipline) and reports ## Established row count and byte size against
     the GC threshold (80 rows OR 45 KB -- either bound trips).

ADDENDUM HANDBACKS. A handback named <NN>-add<k>.md (extra work the user
asked for after the session already reported; shape owned by
harness/templates/handback_schema.md "Addendum handbacks") is ingested on
its own, exactly like <NN>.md, except that: its header must carry
"Addendum to: <path>" naming <NN>.md in the same directory, and that first
handback must exist with a terminal Status -- only its Status line is
read, never its sections, so a second ingest never re-reads or re-applies
the first (FAIL addendum: ... otherwise; for an ABANDONED addendum a
missing or unfinalized first handback is a WARN addendum line instead,
because the Stop hook lets an abandoned addendum end on its link line
alone); ## Dispatched is never touched
(the first handback already settled the row); an OPEN addendum ingests
nothing. Any other filename fails ("FAIL args"). An addendum is ingested
ONCE: every non-OPEN addendum ingest records '<NN>-add<k>' on the state
file's optional "- Addenda ingested:" line in ## Orchestrator log, in the
same atomic write as its rows, and a second ingest of a listed addendum
fails closed ("FAIL addendum: ... already ingested"), --check included.

Fail-closed: on a malformed handback, or a Delta row it cannot apply
unambiguously, it prints "FAIL <check>: <detail>" lines and exits 1 WITHOUT
writing anything -- the state write is atomic (tempfile + os.replace) and
happens only after every check passes. Success prints a summary of roughly
ten lines, exit 0.

Portable: stdlib-only, ASCII, no host-project paths; every path arrives as
an argument (--observations defaults to <state_dir>/../observations.md,
matching the docs/orchestration/ layout).
"""

import argparse
import datetime
import os
import re
import sys

# The shared Delta-grammar / row-shape validators live in a pure module
# ALONGSIDE this script. When the script is invoked by bare path (the test
# harness runs it as a subprocess), ensure its own directory is importable.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from handback_validation import (  # noqa: E402
    Delta,
    addendum_first_failures,
    addendum_link_line_failures,
    addenda_ingested,
    cells,
    delta_has_content,
    first_cell,
    is_header_row,
    is_separator_row,
    parse_delta,
    parse_handback_name,
    parse_observations,
    parse_scope_changes,
    ID_FIND_RE,
    ADDENDA_PREFIX,
    ID_RE,
    OBSERVATION_RE,
    OBSERVATION_TAGS,
    OPEN_MANUAL_MARKER,
    SCOPE_HEADING,
)

ESTABLISHED_HEADING = "## Established"
DISPATCHED_HEADING = "## Dispatched"
LOG_HEADING = "## Orchestrator log"

DELTA_HEADING = "## Delta"
ADVISORY_HEADING = "## For the next session"
OBSERVATIONS_HEADING = "## Structural observations"

STATUS_VALUES = ("OPEN", "PARTIAL", "ABANDONED", "COMPLETE")

ROW_WARN_BYTES = 600          # D7 row discipline: warn, never block.
THRESHOLD_ROWS = 80           # D6 GC trigger: either bound trips.
THRESHOLD_BYTES = 45 * 1024   # 45 KB.

NEXT_ID_RE = re.compile(r"^- Next row ID: E(\d{3})\s*$")
STATUS_RE = re.compile(r"^Status:\s*(\S+)\s*$")
ID_MAX = 999


def fmt_id(n):
    return "E{0:03d}".format(n)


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


def normalized(statement):
    return " ".join(statement.split())


def apply_established(lines, delta, failures, flags, warnings):
    """Apply the delta to ## Established in-memory; return (lines, applied)
    where applied = {'added': [(id, line)], 'changed': [...], 'retired': []}."""
    applied = {"added": [], "changed": [], "retired": []}
    bounds = section_bounds(lines, ESTABLISHED_HEADING)
    if bounds is None:
        failures.append("FAIL state: no '{0}' section".format(
            ESTABLISHED_HEADING))
        return lines, applied
    start, end = bounds

    row_idx_by_id = {}
    for i in range(start, end):
        stripped = lines[i].rstrip()
        if not stripped.startswith("|"):
            continue
        cell = first_cell(stripped)
        if not ID_RE.match(cell):
            continue
        if cell in row_idx_by_id:
            failures.append(
                "FAIL state: duplicate row ID {0} in ## Established".format(
                    cell)
            )
        row_idx_by_id[cell] = i

    for rid in list(delta.changes) + delta.retires:
        if rid not in row_idx_by_id:
            failures.append(
                "FAIL delta: row ID {0} not found in ## Established".format(
                    rid)
            )

    log_bounds = section_bounds(lines, LOG_HEADING)
    counter = None
    counter_idx = None
    if log_bounds is not None:
        for i in range(log_bounds[0], log_bounds[1]):
            m = NEXT_ID_RE.match(lines[i].strip())
            if m:
                counter = int(m.group(1))
                counter_idx = i
                break
    if delta.adds and counter is None:
        failures.append(
            "FAIL state: no '- Next row ID:' line in {0} -- cannot stamp "
            "ADD rows".format(LOG_HEADING)
        )
    if counter is not None and row_idx_by_id:
        top = max(int(ID_RE.match(r).group(1)) for r in row_idx_by_id)
        if counter <= top:
            failures.append(
                "FAIL state: counter {0} is not past the highest stamped ID "
                "{1}".format(fmt_id(counter), fmt_id(top))
            )
    if counter is not None and counter + len(delta.adds) - 1 > ID_MAX:
        failures.append(
            "FAIL delta: stamping {0} rows from {1} would exceed {2}".format(
                len(delta.adds), fmt_id(counter), fmt_id(ID_MAX))
        )

    if failures:
        return lines, applied

    # Structural no-contradiction check: exact-duplicate statements are
    # FLAGGED, never resolved (resolution is the orchestrator's judgement).
    existing_statements = {}
    for rid, i in row_idx_by_id.items():
        row_cells = cells(lines[i])
        existing_statements[rid] = normalized(
            row_cells[1] if len(row_cells) > 1 else "")
    incoming = [("-", line) for line in delta.adds]
    incoming += [(rid, delta.changes[rid]) for rid in delta.change_order]
    for rid, line in incoming:
        stmt = normalized(cells(line)[1])
        for other_id, other_stmt in existing_statements.items():
            if other_id != rid and stmt == other_stmt:
                flags.append(
                    "FLAG duplicate: incoming {0} row repeats {1}'s "
                    "statement verbatim -- your judgement".format(
                        "ADD" if rid == "-" else rid, other_id)
                )
        row_bytes = len(line.encode("utf-8"))
        if row_bytes > ROW_WARN_BYTES:
            warnings.append(
                "WARN row-discipline: incoming row ({0} B) exceeds ~{1} B "
                "(D7: state the fact, cite inventories by path)".format(
                    row_bytes, ROW_WARN_BYTES)
            )

    new_lines = list(lines)
    for rid in delta.change_order:
        new_lines[row_idx_by_id[rid]] = delta.changes[rid]
        applied["changed"].append(rid)
    for i in sorted((row_idx_by_id[r] for r in delta.retires), reverse=True):
        del new_lines[i]
    applied["retired"] = list(delta.retires)

    if delta.adds:
        # ## Established is strictly DECREASING E-ID order: newest rows at
        # the TOP (user decision 2026-08-31). Insert immediately below the
        # header's `|---|` separator line -- computed from the separator,
        # never from a data row, because a retire CAN delete the first data
        # row while the separator precedes every data row and never shifts.
        # The insertion index stays FIXED across the loop: stamping consumes
        # the counter in ascending order, and each newly stamped row pushes
        # the previously inserted one down, so the highest ID ends topmost
        # and the table stays strictly decreasing top-down.
        insert_at = None
        for i in range(start, min(end, len(new_lines))):
            stripped = new_lines[i].strip()
            if stripped.startswith("|") and is_separator_row(stripped):
                insert_at = i + 1
                break
        if insert_at is None:
            # No header separator in the section: fall back to the section
            # end, adjusted for any rows the retire pass already deleted.
            insert_at = end - len(delta.retires)
        for line in delta.adds:
            rid = fmt_id(counter)
            rest = line[1:].split("|", 1)[1]
            stamped = "| {0} |{1}".format(rid, rest)
            new_lines.insert(insert_at, stamped)
            applied["added"].append(rid)
            counter += 1
        for i, line in enumerate(new_lines):
            if NEXT_ID_RE.match(line.strip()):
                new_lines[i] = "- Next row ID: {0}".format(fmt_id(counter))
                break
    return new_lines, applied


def update_dispatched(lines, session, status, date, warnings):
    """Apply the Step 9 ## Dispatched transition; return new lines."""
    bounds = section_bounds(lines, DISPATCHED_HEADING)
    row_idx = None
    if bounds is not None:
        for i in range(bounds[0], bounds[1]):
            stripped = lines[i].rstrip()
            if stripped.startswith("|") and first_cell(stripped) == session:
                row_idx = i
                break
    if row_idx is None:
        warnings.append(
            "WARN dispatched: no ## Dispatched row for session {0} -- "
            "transition skipped".format(session)
        )
        return lines, "no row"
    new_lines = list(lines)
    if status == "COMPLETE":
        del new_lines[row_idx]
        return new_lines, "row cleared"
    if status in ("PARTIAL", "ABANDONED"):
        row_cells = cells(new_lines[row_idx])
        row_cells[-1] = "Returned {0} {1}.".format(status, date)
        new_lines[row_idx] = "| " + " | ".join(row_cells) + " |"
        return new_lines, "status set to Returned {0}".format(status)
    return lines, "left standing (OPEN)"


def established_level(lines):
    """(row_count, section_bytes) of ## Established, heading included."""
    bounds = section_bounds(lines, ESTABLISHED_HEADING)
    if bounds is None:
        return 0, 0
    start, end = bounds
    rows = 0
    for i in range(start, end):
        stripped = lines[i].rstrip()
        if stripped.startswith("|") and ID_RE.match(first_cell(stripped)):
            rows += 1
    section_text = "\n".join(lines[start - 1:end]) + "\n"
    return rows, len(section_text.encode("utf-8"))


def mark_addendum_ingested(lines, name):
    """Record `name` ('<NN>-add<k>') on the '- Addenda ingested:' line of
    ## Orchestrator log, appending to the line when present, else inserting
    it after the machine-read lines at the top of the log. The caller has
    already refused a name that is listed or a line that does not parse."""
    lines = list(lines)
    done, index = addenda_ingested(lines)
    if index is not None:
        lines[index] = "{0} {1}".format(ADDENDA_PREFIX, ", ".join(done + [name]))
        return lines
    bounds = section_bounds(lines, LOG_HEADING)
    at = bounds[1] if bounds is not None else len(lines)
    if bounds is not None:
        for i in range(bounds[0], bounds[1]):
            stripped = lines[i].strip()
            if stripped.startswith(("- Incarnations:", "- Next row ID:",
                                    "- Last code review:")):
                at = i + 1
    lines.insert(at, "{0} {1}".format(ADDENDA_PREFIX, name))
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Ingest a session handback into the plan's state file."
    )
    parser.add_argument("handback", help="handback file path (<NN>.md)")
    parser.add_argument("--state", required=True, help="state file path")
    parser.add_argument("--observations", default=None,
                        help="observations file (default: "
                             "<state_dir>/../observations.md)")
    parser.add_argument("--check", action="store_true",
                        help="validate and print the summary; write nothing")
    parser.add_argument("--date", default=None,
                        help="date stamp YYYY-MM-DD (default: today)")
    args = parser.parse_args(argv)

    failures = []
    flags = []
    warnings = []

    date = args.date or datetime.date.today().isoformat()
    state_dir = os.path.dirname(os.path.abspath(args.state))
    obs_path = args.observations or os.path.join(
        os.path.dirname(state_dir), "observations.md")

    plan = os.path.basename(args.state)
    if plan.endswith("_state.md"):
        plan = plan[:-len("_state.md")]
    else:
        failures.append(
            "FAIL args: state filename is not <plan>_state.md: {0}".format(
                os.path.basename(args.state))
        )
    parsed_name = parse_handback_name(os.path.basename(args.handback))
    session, addendum = (parsed_name if parsed_name is not None
                         else (None, None))
    if parsed_name is None:
        failures.append(
            "FAIL args: handback filename is not <NN>.md or "
            "<NN>-add<k>.md: {0}".format(os.path.basename(args.handback))
        )

    try:
        with open(args.handback, "r", encoding="utf-8") as f:
            hb_text = f.read()
    except (OSError, ValueError) as exc:  # ValueError: not UTF-8
        print("FAIL read: handback unreadable: {0}".format(exc))
        return 1
    try:
        with open(args.state, "r", encoding="utf-8") as f:
            state_text = f.read()
    except (OSError, ValueError) as exc:  # ValueError: not UTF-8
        print("FAIL read: state file unreadable: {0}".format(exc))
        return 1

    hb_lines = hb_text.splitlines()
    status = None
    for line in hb_lines:
        m = STATUS_RE.match(line.strip())
        if m:
            status = m.group(1)
            break
    if status is None:
        failures.append("FAIL handback: no 'Status:' line")
    elif status not in STATUS_VALUES:
        failures.append(
            "FAIL handback: Status {0!r} is not one of {1}".format(
                status, "/".join(STATUS_VALUES))
        )

    if failures:
        for line in failures:
            print(line)
        return 1

    if status == "OPEN" and addendum is not None:
        print("OK: addendum {0} is still OPEN -- extra work not finished; "
              "nothing ingested.".format(args.handback))
        return 0
    if status == "OPEN":
        print("OK: handback {0} is still OPEN -- a stub never advanced; "
              "nothing ingested. An OPEN stub on a returned session is "
              "positive evidence the session died.".format(args.handback))
        return 0

    if addendum is not None:
        # The link check reads ONLY the first handback's Status line; its
        # sections were ingested once and are never read again (E030).
        first_path = os.path.join(
            os.path.dirname(os.path.abspath(args.handback)),
            "{0}.md".format(session))
        # Bytes that are not UTF-8 count as unreadable, never a traceback
        # (code review 04 finding 3), and are named as such.
        first_unreadable = False
        try:
            with open(first_path, "r", encoding="utf-8") as f:
                first_text = f.read()
        except OSError:
            first_text = None
        except ValueError:
            first_text = None
            first_unreadable = True
        for problem in addendum_link_line_failures(hb_text, args.handback):
            failures.append("FAIL addendum: {0}".format(problem))
        # The first handback must exist and be finalized -- except for an
        # ABANDONED addendum with no Delta content (the three-line abandon,
        # code review 02 finding 2): there it is a warning. One WITH Delta
        # content fails as for PARTIAL, or its rows could land twice or for
        # a session never ingested (code review 03 finding 1). The Stop hook
        # blocks the same cases, so it never allows what this refuses.
        relaxed = status == "ABANDONED" and not delta_has_content(hb_text)
        first_problems = addendum_first_failures(args.handback, first_text)
        if first_unreadable:
            first_problems = [
                "the first handback {0}.md could not be read as UTF-8 "
                "text".format(session)]
        for problem in first_problems:
            if relaxed:
                warnings.append("WARN addendum: {0}".format(problem))
            else:
                failures.append("FAIL addendum: {0}".format(problem))
        # Ingested once (code review 01 finding 1): the state file's
        # '- Addenda ingested:' log line lists every addendum already
        # applied; a listed one is refused, state untouched.
        addendum_name = "{0}-add{1}".format(session, addendum)
        done, _ = addenda_ingested(state_text.splitlines())
        if done is None:
            failures.append(
                "FAIL addendum: the state file's '{0}' line does not parse, "
                "so a second ingest cannot be ruled out; fix that line "
                "first".format(ADDENDA_PREFIX))
        elif addendum_name in done:
            failures.append(
                "FAIL addendum: {0} is already ingested (listed on the state "
                "file's '{1}' line) -- ingesting it again would stamp its "
                "ADD rows twice".format(addendum_name, ADDENDA_PREFIX))

    delta_bounds = section_bounds(hb_lines, DELTA_HEADING)
    obs_bounds = section_bounds(hb_lines, OBSERVATIONS_HEADING)
    if status in ("COMPLETE", "PARTIAL"):
        for heading, b in ((DELTA_HEADING, delta_bounds),
                           (ADVISORY_HEADING,
                            section_bounds(hb_lines, ADVISORY_HEADING)),
                           (OBSERVATIONS_HEADING, obs_bounds)):
            if b is None:
                failures.append(
                    "FAIL handback: {0} close is missing the '{1}' "
                    "section".format(status, heading)
                )

    delta = Delta()
    if delta_bounds is not None:
        delta = parse_delta(hb_lines[delta_bounds[0]:delta_bounds[1]],
                            failures)
    observations = []
    if obs_bounds is not None:
        observations = parse_observations(
            hb_lines[obs_bounds[0]:obs_bounds[1]], failures)
    # ## Scope changes is surfaced, never applied: the orchestrator decides
    # each one. A handback written before the section existed (pre-v3) has
    # none to surface and still ingests.
    scope_bounds = section_bounds(hb_lines, SCOPE_HEADING)
    scope_changes = []
    if scope_bounds is not None:
        scope_changes = parse_scope_changes(
            hb_lines[scope_bounds[0]:scope_bounds[1]], failures)

    state_lines = state_text.splitlines()
    trailing_newline = state_text.endswith("\n")
    applied = {"added": [], "changed": [], "retired": []}
    if not failures:
        state_lines, applied = apply_established(
            state_lines, delta, failures, flags, warnings)
    dispatched_note = ""
    if addendum is not None:
        dispatched_note = ("untouched (addendum {0}; the first handback "
                           "already settled the row)".format(addendum))
        if not failures:
            state_lines = mark_addendum_ingested(
                state_lines, "{0}-add{1}".format(session, addendum))
    elif not failures:
        state_lines, dispatched_note = update_dispatched(
            state_lines, session, status, date, warnings)

    if failures:
        for line in failures:
            print(line)
        return 1

    obs_lines = [
        "{0} | {1} | {2} | {3} | {4}".format(date, plan, session, tag, desc)
        for tag, desc in observations
    ]

    # The 1-based line number each appended observation gets (a SIM link
    # cites docs/observations.md:L<n>); reported in --check mode too.
    obs_refs = ""
    if obs_lines:
        try:
            with open(obs_path, "r", encoding="utf-8") as f:
                existing = len(f.read().splitlines())
        except OSError:
            existing = 0
        obs_refs = " ({0})".format(", ".join(
            "L{0}".format(existing + i + 1) for i in range(len(obs_lines))))

    new_state = "\n".join(state_lines) + ("\n" if trailing_newline else "")
    changed = new_state != state_text

    if not args.check:
        if changed:
            tmp_path = args.state + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(new_state)
            os.replace(tmp_path, args.state)
        if obs_lines:
            with open(obs_path, "a", encoding="utf-8") as f:
                for line in obs_lines:
                    f.write(line + "\n")

    rows, size = established_level(state_lines)
    over = rows > THRESHOLD_ROWS or size > THRESHOLD_BYTES
    mode = " (check only, nothing written)" if args.check else ""
    if scope_bounds is None:
        print("Scope changes: no ## Scope changes section (pre-v3 handback) "
              "-- none surfaced")
    elif not scope_changes:
        print("Scope changes: none")
    else:
        print("Scope changes (user-stated; NOT applied -- decide each and "
              "write any row yourself): {0}".format(len(scope_changes)))
        for quote, overrides, effect in scope_changes:
            print('  - "{0}" | overrides: {1} | {2}'.format(
                quote, overrides, effect))
    print("OK{0}: ingested {1} (Status: {2}{3})".format(
        mode, args.handback, status,
        "" if addendum is None else "; addendum {0} to {1}.md".format(
            addendum, session)))
    print("Added: {0}".format(
        ", ".join(applied["added"]) or "none"))
    print("Changed: {0}".format(", ".join(applied["changed"]) or "none"))
    print("Retired (hard-deleted): {0}".format(
        ", ".join(applied["retired"]) or "none"))
    if applied["added"]:
        print("Next row ID: {0}".format(
            fmt_id(int(applied["added"][-1][1:]) + 1)))
    print("Observations appended: {0}{1}".format(len(obs_lines), obs_refs))
    print("Dispatched: session {0} -- {1}".format(session, dispatched_note))
    if delta.open_manual:
        print("Open-table rows left for your manual apply: {0}".format(
            delta.open_manual))
    for line in flags:
        print(line)
    for line in warnings:
        print(line)
    print("## Established: {0} rows, {1} B (threshold {2} rows / {3} B) "
          "-- {4}".format(rows, size, THRESHOLD_ROWS, THRESHOLD_BYTES,
                          "OVER" if over else "OK"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
