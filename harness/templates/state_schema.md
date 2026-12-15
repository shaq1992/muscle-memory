# Template: Orchestration State Schema

Single source of truth for the structure of an orchestrated plan's state file.
Written and maintained by the orchestrator command; read by every session the
orchestrator dispatches. No command restates this schema inline.

An orchestrated plan is a long-running plan whose later steps are not knowable
in advance, that pivots mid-flight, and that runs across many sessions. It has
exactly ONE document: this state file. There is no PRD, no multi-phase plan, no
learnings ledger and no per-phase learnings file.

The reason the file exists at all: conversation context is a cache, and a cache
can be silently dropped or corrupted by compaction. The file is the memory of
record. Every decision is written through to it BEFORE the orchestrator replies,
so a fresh session with zero conversation history can resume correctly from the
file alone.

## File location

`docs/orchestration/<plan_name>_state.md`

`<plan_name>` is the plan slug, normalized exactly once per the branch-model
section of `harness/procedures/git_strategy.md`.

The file is gitignored, exactly like every other `docs/` artifact. No preference
key ships to make it tracked and no tracking option is offered. State the
consequence plainly rather than hiding it: the single source of truth for a
plan that may run for months is untracked and unbacked. That is an accepted
trade, not an oversight.

## The one-writer rule

Exactly ONE writer: the orchestrator.

- Sub-agents NEVER write the state file.
- Implementation sessions NEVER write the state file. They write handbacks
  (`harness/templates/handback_schema.md`), which the orchestrator ingests.

One writer is what makes it structurally hard for two live documents to
disagree. A second writer reintroduces exactly the drift this design removes.

A harness script invoked on the state file -- the v2 migration
(`harness/scripts/migrate_state_v2.py`), the handback ingest
(`harness/scripts/ingest_handback.py`), and any later script the schema
names -- acts as its INVOKER's pen, not as a second writer. The invoker
remains accountable for the write; the script only makes it mechanical.

## What the state file subsumes

For an orchestrated plan, the state file REPLACES, in full:

- the PRD,
- the multi-phase plan,
- the learnings ledger,
- the per-phase learnings files.

The phased-plan apparatus is untouched and continues to serve phased
multi-phase plans: the ledger, its Stop-hook enforcement and the closing
sequence all behave exactly as before, and the prompt-writer command still
reads the ledger and only the ledger for accumulated learnings. Nothing in this
schema changes how a phased plan closes.

## Structure

The file has exactly SEVEN sections, in this fixed order. No section is
optional and none may be reordered -- a resuming session reads positionally.

```
# Orchestration State: <plan_name>

Status: ACTIVE | COMPLETE | ABANDONED

## Objective
## Established
## Open
## Next
## Maybe
## Dispatched
## Orchestrator log
```

(`## Orchestrator log` was added in schema v2 and deliberately sits LAST, so
the six v1 sections keep their positions. A state file created before v2 is
brought to this structure by `harness/scripts/migrate_state_v2.py` -- the only
sanctioned pen for that migration; it stamps the ID column below and appends
the log section, changing nothing else.)

The header `Status:` line is the PLAN-level status of the state file, distinct
from the SESSION-level `Status:` line defined in
`harness/templates/handback_schema.md`; the two vocabularies are separate and
must never be conflated even though both fields are named `Status`.

These structural facts -- the seven-section set and order, the strictly-
decreasing E-ID convention in `## Established`, the `- Next row ID: E<NNN>`
counter line format in `## Orchestrator log`, and the pipe-free five-column
shape of the `## Established` and `## Open` tables -- are mechanically enforced
by `check_state_structure` in `harness/scripts/handback_validation.py` (runnable
on demand via `harness/scripts/validate_state.py`). That check and this template
are a lockstep contract: any change to those facts must update BOTH in the same
edit, or the validator and the schema silently diverge.

### `## Objective`

The objective, plus its ACCEPTANCE CRITERIA, written before looking at any
result. Stating criteria up front is the whole point of the section: a
criterion authored after a result is available can be fitted to that result,
and then the plan can never fail. Once written, a criterion is changed only by
an explicit, recorded decision -- never quietly reworded to match what was
found.

### `## Established`

ONE table. These columns, in this order:

| ID | Statement | Provenance | Disposition | Revisit trigger |

**The ID column (schema v2).** Every row carries a short immutable ID:
`E` plus three zero-padded digits (`E001`..`E999`), consumed in ascending
order from the `Next row ID` counter in `## Orchestrator log`. The table
itself is kept in strictly DECREASING E-ID order top-down -- newest rows at
the top (user decision 2026-08-31) -- and `harness/scripts/ingest_handback.py`
maintains that order mechanically by inserting ADD rows immediately below the
header's separator line. IDs are MONOTONIC and
NEVER REUSED -- not after a row is retired, not after a trim, not ever; the
counter lives in the log section precisely so that it survives any trim of the
table itself. An ID names the row for every downstream mechanism (dispatch
manifests, read receipts, handback deltas, garbage collection), so changing or
recycling one silently re-points every reference to it. New rows are stamped
with the counter's value and the counter is advanced in the same write.
Retiring a row is a HARD DELETE performed at ingest: the row line is removed,
no tombstone stays in the table, and the retiring handback is the durable
trail of what the row said.

**Row discipline (schema v2 law).** A row states the FACT in roughly 2-3
sentences. Mechanical inventories -- file lists, function names, test counts
-- live in the retained brief or handback, and the row CITES that path
instead of inlining them. The ingest script WARNS on rows over ~600 bytes; it
never hard-blocks, because some dense rows earn their length (a billing-rule
row carrying measured constants is the canonical example). The warn threshold
is a prompt for judgement, not a limit.

**No literal pipes in cell text.** Cell text must NEVER carry a literal pipe
character: every consumer of these tables parses rows by splitting on pipes,
so a pipe inside a cell breaks the row shape. Escaping is not the convention;
substitute a slash or the word "or" instead. This binds ALL writers of state
rows -- handback-ingested rows, orchestrator-manual rows, and the garbage
collector's condensed rows alike -- and applies equally to the `## Open`
table below.

This single table replaces six lists that would otherwise be maintained
separately -- pinned invariants, the do-not-re-validate green list, traps
carried forward, limitations to carry rather than fix, established facts, and
settled decisions. They differ only in what the reader should DO with the
entry, which is precisely what the `Disposition` column records. Six lists in
one file are six chances for two of them to disagree; one table makes a
contradiction visible at a glance.

**Provenance -- closed vocabulary.** One of:

| Value | Meaning |
|---|---|
| `measured` | Observed directly, with a number or an artifact behind it. |
| `inferred` | Derived from something measured, not itself observed. |
| `reported` | Stated by a person or a document; not independently checked. |
| `assumed` | Taken as true to make progress; nothing behind it yet. |

**Disposition -- closed vocabulary.** One of:

| Value | Meaning | What the reader does |
|---|---|---|
| `fact` | Something known to be true. | Use it. |
| `invariant` | Something that must remain true. | Do not break it; do not re-derive it. |
| `settled` | A decision already taken. | Do not re-open it. |
| `avoid` | A trap already walked into. | Do not repeat it. |
| `carry` | A limitation accepted rather than fixed. | Work around it; do not "fix" it. |
| `gate` | A mandatory stop. | STOP and obtain approval before proceeding. |

The mapping from the six collapsed lists: `avoid` is what a trap becomes;
`carry` is what a limitation-to-carry-not-fix becomes; `settled` together with
`invariant` is what the do-not-re-validate green list becomes; `fact` is an
established fact; `gate` is a mandatory stop.

Neither vocabulary is open. A statement that fits none of these values is a
signal that the statement is not yet clear enough to pin, not a signal to
invent a seventh value.

**When provenance is required, and when it is `-`.**

- REQUIRED for `fact`, `invariant`, `settled` and `avoid` -- the dispositions
  where truth is at stake.
- Written as `-` for `gate` and `carry` -- the two policy dispositions.

The rationale, recorded here so it is not re-litigated: the provenance
vocabulary grades HOW WRONG a statement could be. A policy cannot be wrong; it
can only be revoked. Grading a policy on a truth scale would be a category
error, and the thing a reader actually needs to know about a policy -- what
would end it -- is already carried by the `Revisit trigger` column.

**Gates name their approver in the statement text.** When the approver is
someone other than the user, the statement says so in prose (for example,
"... requires Legal's sign-off before ..."). There is no approver column: an
approver is only ever needed for one disposition, and a column that is empty on
five rows out of six is noise on every one of them.

**Revisit trigger.** The condition under which the row should be re-examined.
Write a condition, not a date: "if the vendor changes the rate limit", not
"in two weeks". A row with no plausible trigger takes `-`.

**Live runtime state is a snapshot, not a fact.** Whether a process is up or
down, a stack is running, something is deployed right now, or a job is in
progress can change outside the plan at any moment (the user restarts it from
their own terminal), so prefer not pinning such snapshots at all; record one
only when a later step depends on it. When recorded, the statement carries its
as-of date AND time, and the revisit trigger says it must be checked live
before anyone acts on it. A session handed such a row checks the live state
first (for example a process or container listing) and, if the two differ,
treats the row as stale and acts on what it observed.

**Worked examples.** One row per disposition, showing the intended shape
(and the decreasing-ID order, newest at the top):

| ID | Statement | Provenance | Disposition | Revisit trigger |
|---|---|---|---|---|
| E006 | Any schema change to the shared events table requires the platform team's sign-off before it is written. | - | `gate` | If ownership of that table moves. |
| E005 | The upstream feed has no delete events, so removals are invisible; reconcile on the weekly full snapshot instead of fixing this. | `reported` | `carry` | - |
| E004 | Do not call the search endpoint inside the per-item loop -- it silently truncates at 100 and the earlier attempt lost rows without erroring. | `measured` | `avoid` | If the vendor publishes pagination on that endpoint. |
| E003 | Batch size fixed at 500; larger batches were rejected for tail-latency reasons. | `measured` | `settled` | If the tail-latency budget is renegotiated. |
| E002 | Every write path stays idempotent; a replayed message must never double-apply. | `inferred` | `invariant` | - |
| E001 | The nightly export completes in 6-8 minutes on the current dataset. | `measured` | `fact` | If the dataset grows past ~2x its current size. |

**No-contradiction law.** `## Established` may NEVER hold two rows that
contradict each other on the same subject. This law is carried over unchanged
from the phased-plan learnings ledger, and it is the reason a single table was
chosen over six lists.

When two rows clash:

1. The weaker provenance loses, without a conversation. The precedence order is
   `measured` > `inferred` > `reported` > `assumed`. Delete the losing row and
   keep the winner; do not keep both and do not annotate the loser as
   superseded. The deleted row's ID retires with it and is never reissued.
2. Where the clash is AMBIGUOUS -- the rows conflict and it is not certain the
   new row FULLY replaces the old one -- STOP and ask the user. Never silently
   resolve it. The table may not keep both rows, and it may not silently lose a
   load-bearing one, so an ambiguous clash is a decision the user makes.

### `## Open`

The uncertainty register. A table with these columns:

| Question | Blocks | Cost to resolve | Who can resolve | Status |

- **Question** -- the open uncertainty, stated as something answerable.
- **Blocks** -- what cannot proceed until it is answered.
- **Cost to resolve** -- a rough sense of the effort or spend involved.
- **Who can resolve** -- the user, a named person or team, a session, or a
  sub-agent investigation.
- **Status** -- where the question currently stands.

This register replaces the phase list. Sessions are DERIVED from open
questions at the moment of dispatch, rather than pre-listed at plan time --
which is the whole reason an orchestrated plan can pivot without amending a
document.

`Cost to resolve` is INFORMATION THE USER READS when choosing what happens
next. NOTHING fires on it. No threshold, no automatic ordering, no gate, no
rule anywhere in the harness reads that column. It is stated here explicitly so
that no future reader mistakes it for a control input.

### `## Next`

Exactly ONE fully-specified next session: the committed horizon.

"Fully specified" means a session could be dispatched from it without further
conversation -- what it does, what it must not touch, and what it hands back.
One entry, not a queue: a queue of "next" items is a phase list wearing a
different hat, and the plan then cannot pivot without amending it.

### `## Maybe`

At most FIVE one-line candidates. Each carries its triggering condition -- the
thing that would have to become true for the candidate to matter.

- Every entry is explicitly marked as a GUESS.
- Every entry is deletable without ceremony: no supersession note, no dated
  trail, no approval.
- The cap of five is a schema rule, not a suggestion.

**Standing instruction: delete rather than curate.** When a sixth candidate
arrives, delete the weakest of the five rather than reorganizing, grouping or
promoting anything. The reason the cap exists, recorded so nobody relaxes it
later: uncapped, this provisional horizon silently becomes the phase list that
was just removed -- unnumbered, unratified, and carrying all the same drift
without any of the review the phase list at least received.

### `## Dispatched`

The outstanding handback expectations. One row per dispatched session:

| Session | Prompt path | Handback path | Status |

The orchestrator writes the expectation AT the moment of dispatch, before the
session runs. That ordering is the point: a session that is never run at all is
still visible on a cold resume, as a dispatched row with no handback behind it.
An expectation written only on return would leave a silently-dropped session
invisible forever.

Session numbers are monotonic and never reused, across the whole life of the
plan -- including for sessions that were abandoned or never run. Reusing a
number collides two sessions onto one handback path.

### `## Orchestrator log`

The orchestrator's own housekeeping record -- the content that would otherwise
leak into `## Dispatched` prose or hand-written resume prompts, both of which
are retired as practices. Rebirth is STATE-FILE-ONLY: resuming a plan on a
fresh context window is literally `/orchestrator <plan_name>` and nothing
else; there is no successor-prompt artifact.

A bulleted list. Two lines are REQUIRED and machine-read, in these exact
forms:

- `- Incarnations: <N>` -- how many orchestrator sessions have driven this
  plan. Seeded at 1; bumped by the orchestrator at each resume.
- `- Next row ID: E<NNN>` -- the `## Established` ID counter. This is the
  counter's ONE home; it lives here, not in the table, so that no trim of the
  table can lose it and cause an ID to be reissued.

Two more lines are OPTIONAL and machine-read, in these exact forms:

- `- Last code review: <none or commit sha>; sessions since: <N>` -- the
  code-review cadence record (`commands/orchestrator.md` Step 9 "Code review
  cadence" and Step 12): the accumulation-branch commit the last built-in
  `/code-review` covered up to (`none` before the first), and how many
  code-merging sessions were ingested since. Seeded at init as `none;
  sessions since: 0`; updated in place. A state file without it is valid
  (older plans: the orchestrator adds it at its next ingest); when present
  it must parse and appear once (`validate_state.py` check 6). The sha is
  7 to 64 hex characters (64 in a repo using SHA-256 object IDs).
- `- Addenda ingested: <NN>-add<k>[, <NN>-add<k>...]` -- every addendum
  handback `ingest_handback.py` has applied, written by that script in the
  same atomic write as the addendum's rows, never by hand. A second ingest of
  a listed addendum is refused, so its rows are never stamped twice
  (`handback_schema.md` "Addendum handbacks"). Absent until the first
  addendum ingest; when present it must parse and appear once
  (`validate_state.py` check 7).

The remaining lines are free-form dated notes, one per event, newest last:

- trims performed, each naming the archive path the trimmed rows went to
  ("replaces" markers live on the condensed rows themselves);
- housekeeping worth a cold resume knowing (marker resets, migrations,
  counter corrections).

The section is append-and-update only: notes are appended, the two required
lines (and the optional code-review line) are updated in place, and nothing here is ever trimmed -- it is the
record trims themselves are recorded in.

## Terminal status

The header `Status:` line takes `ACTIVE` for the life of the plan. When the
plan ends it takes a terminal value -- `COMPLETE` when the objective's
acceptance criteria are met, `ABANDONED` when the plan is stopped without
meeting them -- and the reason is recorded in `## Objective`.

An orchestrator resumed against a terminal state file reports the terminal
status and STOPS. It does not derive a next session and it does not dispatch.
Without this, a resumed orchestrator re-dispatches against finished work.
