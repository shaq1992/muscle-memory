#!/usr/bin/env python3
"""Harness status line for Claude Code (statusLine command).

Claude Code runs this after every assistant message (debounced 300 ms; an
in-flight run is cancelled when a new one starts) and pipes a JSON document
to it on stdin. Whatever it prints becomes the status line, one row per
printed line; a non-zero exit or empty output blanks the line. Input source:
code.claude.com/docs/en/statusline, confirmed by a live capture on Claude Code
2.1.347. Keys read (all optional; any may be absent or null):

    model.display_name / model.id     effort.level
    context_window.total_input_tokens (tokens now in context: input + cache
                                       creation + cache read of the latest
                                       call; 0 before the first reply)
    context_window.context_window_size (the model's full window, e.g.
                                       200000 or 1000000; never guessed)
    context_window.used_percentage    (bar COLOUR only: share of the way to
                                       auto-compact; null before the first
                                       reply and after /compact)
    context_window.current_usage.{input_tokens, cache_read_input_tokens,
                                  cache_creation_input_tokens}
    prompt_cache.hit_ratio            (fallback for the cache share)
    cost.total_cost_usd               session_id
    workspace.project_dir / workspace.current_dir / cwd

Output:

    line 1  <model> (<effort>) | <context bar> <used>/<total> | cache NN% | $N.NN | <branch>[*]
            used/total in the /context style: 850, 38K, 1M, 1.2M (whole K;
            M to one decimal). The bar fills by the same ratio -- used
            against the FULL window, not the auto-compact point. The bar's
            COLOUR warns of auto-compact instead: green / yellow / red by
            context_window.used_percentage (YELLOW_AT, RED_AT), falling back
            to the full-window share when that is null. Either token key
            missing, null or not a number, or a window of 0 or less: the
            part is left out.
    line 2  only when a plan shows -- see plan_line() for which plan:
            plan <name> . sNN <status> [. handback waiting]
            or: N plans active [. handback waiting: <plan>, ...]

Rules: standard library only, no network; the single git call is capped at
GIT_TIMEOUT seconds; it NEVER raises -- any failure degrades to a minimal
line and exit 0, never a traceback. NO_COLOR (any value) drops the colours.

Plan detection reads the harness's own files under the project dir:
  1. .claude/handback_<sid>_session.json or grill_handback_<sid>_session.json
     (this window is a dispatched session; key contract owned by
     hooks/arm_handback_marker.py) -> that plan and session number;
  2. .claude/orchestrator_*_session.json whose session_id is this session
     (this window is an orchestrator; contract owned by
     commands/orchestrator.md) -> that plan;
  3. otherwise every docs/orchestration/*_state.md whose header says
     "Status: ACTIVE" (harness/templates/state_schema.md): one shows in full,
     several show a count plus the plans with a handback waiting.
A plan whose state file is not ACTIVE never shows. "Handback waiting" = a
## Dispatched row whose handback file already carries a terminal Status
(PARTIAL, ABANDONED, COMPLETE): finished, not yet ingested. A row whose
status starts with "Returned" is already INGESTED (ingest_handback.py keeps
a PARTIAL or ABANDONED row and rewrites its status to "Returned <STATUS>
<date>."): it never raises the flag and is never picked as the current
session; with only Returned rows left, no session label shows.
"""

import json
import os
import re
import subprocess
import sys

GIT_TIMEOUT = 1.0
BAR_CELLS = 10
YELLOW_AT = 60
RED_AT = 85
TERMINAL = ("PARTIAL", "ABANDONED", "COMPLETE")
SESSION_ID_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]")
STATUS_RE = re.compile(r"^Status:\s*([A-Za-z]+)")
MAX_READ = 200000

USE_COLOR = "NO_COLOR" not in os.environ

# Palette (16-colour ANSI SGR codes, so every terminal that shows colour
# shows these): one colour per part, so the eye finds each at a glance.
C_MODEL = "1;96"  # bold bright cyan
C_EFFORT = "95"  # bright magenta
C_EMPTY = "90"  # grey: the unfilled bar cells and the separators
C_CACHE = "94"  # bright blue
C_COST = "93"  # bright yellow
C_BRANCH = "92"  # bright green
C_DIRTY = "1;91"  # bold bright red: the uncommitted mark
C_PLAN = "1;97"  # bold bright white: plan name
C_SESSION = "96"  # bright cyan: sNN
C_WAITING = "1;33"  # bold yellow: handback waiting
BAND_GREEN, BAND_YELLOW, BAND_RED = "32", "33", "31"
STATUS_COLOURS = {
    "COMPLETE": "92",
    "PARTIAL": "93",
    "ABANDONED": "91",
    "OPEN": "37",
}


def paint(text, code):
    if not USE_COLOR:
        return text
    return "\033[{0}m{1}\033[0m".format(code, text)


def get(data, *path):
    """Nested dict lookup that never raises; None when any step is missing."""
    cur = data
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def text(value):
    return value if isinstance(value, str) and value.strip() else None


# -- line 1 -----------------------------------------------------------------


def model_part(data):
    name = text(get(data, "model", "display_name")) or text(get(data, "model", "id"))
    name = name or "claude"
    effort = text(get(data, "effort", "level"))
    if effort:
        return "{0} {1}".format(paint(name, C_MODEL), paint("(" + effort + ")", C_EFFORT))
    return paint(name, C_MODEL)


def tokens(count):
    """Compact /context-style token count: 850, 38K, 1M, 1.2M."""
    count = int(round(count))
    if count < 1000:
        return str(count)
    kilo = int(count / 1000.0 + 0.5)
    if kilo < 1000:
        return "{0}K".format(kilo)
    mega = "{0:.1f}".format(count / 1000000.0)
    return (mega[:-2] if mega.endswith(".0") else mega) + "M"


def context_part(data):
    used = number(get(data, "context_window", "total_input_tokens"))
    size = number(get(data, "context_window", "context_window_size"))
    if used is None or size is None or size <= 0 or used < 0:
        return None
    pct = max(0.0, min(100.0, used * 100.0 / size))
    filled = int(round(pct * BAR_CELLS / 100.0))
    compact = number(get(data, "context_window", "used_percentage"))
    warn = pct if compact is None else compact
    code = BAND_RED if warn >= RED_AT else BAND_YELLOW if warn >= YELLOW_AT else BAND_GREEN
    bar = paint("█" * filled, code) if filled else ""
    if filled < BAR_CELLS:
        bar += paint("░" * (BAR_CELLS - filled), C_EMPTY)
    return "{0} {1}".format(bar, paint("{0}/{1}".format(tokens(used), tokens(size)), code))


def cache_part(data):
    usage = get(data, "context_window", "current_usage")
    share = None
    if isinstance(usage, dict):
        read = number(usage.get("cache_read_input_tokens")) or 0
        made = number(usage.get("cache_creation_input_tokens")) or 0
        fresh = number(usage.get("input_tokens")) or 0
        total = read + made + fresh
        if total > 0:
            share = read / float(total)
    if share is None:
        share = number(get(data, "prompt_cache", "hit_ratio"))
    if share is None:
        return None
    return paint("cache {0}%".format(int(round(max(0.0, min(1.0, share)) * 100))), C_CACHE)


def cost_part(data):
    cost = number(get(data, "cost", "total_cost_usd"))
    if cost is None:
        return None
    return paint("${0:.2f}".format(cost), C_COST)


def git_part(directory):
    if not directory or not os.path.isdir(directory):
        return None
    try:
        proc = subprocess.run(
            [
                "git",
                "--no-optional-locks",
                "-C",
                directory,
                "status",
                "--porcelain=v2",
                "--branch",
                "--untracked-files=normal",
            ],
            capture_output=True,
            timeout=GIT_TIMEOUT,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    branch = None
    dirty = False
    for raw in proc.stdout.decode("utf-8", "replace").splitlines():
        if raw.startswith("# branch.head "):
            branch = raw[len("# branch.head "):].strip()
        elif raw and not raw.startswith("#"):
            dirty = True
    if not branch:
        return None
    if branch == "(detached)":
        branch = "detached"
    return paint(branch, C_BRANCH) + (paint("*", C_DIRTY) if dirty else "")


# -- line 2 -----------------------------------------------------------------


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(MAX_READ)
    except Exception:
        return None


def read_json(path):
    content = read_text(path)
    if content is None:
        return None
    try:
        value = json.loads(content)
    except Exception:
        return None
    return value if isinstance(value, dict) else None


def header_status(content):
    """First 'Status: X' line before the first '## ' heading."""
    for line in content.splitlines():
        if line.startswith("## "):
            return None
        match = STATUS_RE.match(line.strip())
        if match:
            return match.group(1).upper()
    return None


def dispatched_rows(content):
    """[(session_number, handback_path, row_status)] from ## Dispatched."""
    rows = []
    inside = False
    for line in content.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Dispatched"
            continue
        if not inside or not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or not re.match(r"^\d+$", cells[0]):
            continue
        rows.append((cells[0], cells[2], cells[3]))
    return rows


def resolve(project, path):
    if not path:
        return None
    return path if os.path.isabs(path) else os.path.join(project, path)


def handback_status(project, path):
    content = read_text(resolve(project, path)) if path else None
    if content is None:
        return None
    return header_status(content)


def load_plan(project, name):
    """{'name', 'rows': [(nn, hb_status_or_None, row_status)]} or None
    when the plan has no readable ACTIVE state file."""
    if not name or not re.match(r"^[A-Za-z0-9._-]+$", name):
        return None
    content = read_text(os.path.join(project, "docs", "orchestration", name + "_state.md"))
    if content is None or header_status(content) != "ACTIVE":
        return None
    rows = []
    for nn, hb_path, row_status in dispatched_rows(content):
        rows.append((nn, handback_status(project, hb_path), row_status))
    return {"name": name, "rows": rows}


def ingested(row_status):
    """True for a row ingest_handback.py kept after ingest ("Returned ...")."""
    words = row_status.split()
    return bool(words) and words[0].lower() == "returned"


def live_rows(plan):
    return [row for row in plan["rows"] if not ingested(row[2])]


def waiting(plan):
    return any(hb in TERMINAL for _, hb, _ in live_rows(plan))


def session_label(nn, hb_status, row_status):
    status = hb_status or (row_status.split()[0] if row_status.split() else "")
    label = paint("s{0}".format(nn), C_SESSION)
    if status:
        label += " " + paint(status, STATUS_COLOURS.get(status, "37"))
    return label


def describe(plan, session_number=None):
    parts = [paint("plan", C_EMPTY) + " " + paint(plan["name"], C_PLAN)]
    rows = plan["rows"]
    chosen = None
    if session_number is not None:
        for row in rows:
            if row[0] == session_number or row[0].lstrip("0") == session_number.lstrip("0"):
                chosen = row
    elif live_rows(plan):
        chosen = max(live_rows(plan), key=lambda r: int(r[0]))
    if chosen:
        parts.append(session_label(*chosen))
    elif session_number is not None:
        parts.append(paint("s{0}".format(session_number), C_SESSION))
    if waiting(plan):
        parts.append(paint("handback waiting", C_WAITING))
    return paint(" · ", C_EMPTY).join(parts)


def own_marker_plan(project, session_id):
    """(plan_name, session_number_or_None) from this session's own marker."""
    claude_dir = os.path.join(project, ".claude")
    safe = SESSION_ID_UNSAFE_RE.sub("_", session_id)
    for prefix in ("handback", "grill_handback"):
        marker = read_json(os.path.join(claude_dir, "{0}_{1}_session.json".format(prefix, safe)))
        if marker and marker.get("session_id") == session_id and text(marker.get("plan_name")):
            nn = marker.get("session_number")
            return marker["plan_name"], (str(nn) if nn is not None else None)
    try:
        names = sorted(os.listdir(claude_dir))
    except Exception:
        return None
    for name in names:
        if name.startswith("orchestrator_") and name.endswith("_session.json"):
            marker = read_json(os.path.join(claude_dir, name))
            if marker and marker.get("session_id") == session_id and text(marker.get("plan_name")):
                return marker["plan_name"], None
    return None


def plan_line(project, session_id):
    if not project or not os.path.isdir(project):
        return None
    if session_id:
        mine = own_marker_plan(project, session_id)
        if mine:
            plan = load_plan(project, mine[0])
            return describe(plan, mine[1]) if plan else None
    orch = os.path.join(project, "docs", "orchestration")
    try:
        names = sorted(os.listdir(orch))
    except Exception:
        return None
    plans = []
    for name in names:
        if name.endswith("_state.md"):
            plan = load_plan(project, name[: -len("_state.md")])
            if plan:
                plans.append(plan)
    if not plans:
        return None
    if len(plans) == 1:
        return describe(plans[0])
    line = paint("{0} plans active".format(len(plans)), C_PLAN)
    waiting_names = [p["name"] for p in plans if waiting(p)]
    if waiting_names:
        line += paint(" · ", C_EMPTY) + paint(
            "handback waiting: " + ", ".join(waiting_names), C_WAITING
        )
    return line


# -- main -------------------------------------------------------------------


def build(data):
    project = (
        text(get(data, "workspace", "project_dir"))
        or text(os.environ.get("CLAUDE_PROJECT_DIR"))
        or text(data.get("cwd"))
        or os.getcwd()
    )
    current = text(get(data, "workspace", "current_dir")) or text(data.get("cwd")) or project
    first = [model_part(data)]
    for part in (context_part(data), cache_part(data), cost_part(data), git_part(current)):
        if part:
            first.append(part)
    lines = [paint(" | ", C_EMPTY).join(first)]
    session_id = text(data.get("session_id"))
    second = plan_line(project, session_id)
    if second:
        lines.append(second)
    return lines


def emit(lines):
    out = "\n".join(lines) + "\n"
    try:
        sys.stdout.buffer.write(out.encode("utf-8"))
        sys.stdout.flush()
    except Exception:
        pass


def main():
    data = {}
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        parsed = json.loads(raw) if raw.strip() else {}
        if isinstance(parsed, dict):
            data = parsed
    except Exception:
        data = {}
    try:
        lines = build(data)
    except Exception:
        try:
            lines = [model_part(data)]
        except Exception:
            lines = ["claude"]
    emit(lines)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BaseException:
        sys.exit(0)
