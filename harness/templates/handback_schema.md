# Template: Handback Schema

Single source of truth for the report an orchestrated session writes back to
the orchestrator. Written by the dispatched session; read and ingested by the
orchestrator; its shape is checked deterministically by the closing hook. No
command restates this schema inline.

A handback is the ONLY channel by which a dispatched session returns anything
durable. The session never writes the plan's state file -- there is exactly one
writer for that file, and it is the orchestrator
(`harness/templates/state_schema.md`).

## File location

`docs/orchestration/<plan_name>/handbacks/<NN>.md`

`<NN>` is the dispatched session number, zero-padded to two digits, taken from
the orchestrator's dispatch record. Session numbers are monotonic and never
reused, so a handback path is never reused either.

An ADDENDUM for extra work after the session reported lives beside it as
`<NN>-add<k>.md` (`k` = 1, 2, ...); see "Addendum handbacks" below. No other
name is a handback: the ingest script refuses it.

`<plan_name>` is the plan slug, normalized exactly once per the branch-model
section of `harness/procedures/git_strategy.md`.

## Written at session START, not at session end

The handback file is CREATED AS A STUB the moment the session reads its prompt,
before any work begins. The stub carries `Status: OPEN` and the read receipt
(below). The session then advances it in place as the work progresses and
finalizes it at close.

This ordering is deliberate and is not negotiable: a file written only at the
end is absent when a session dies, and an absent file is indistinguishable from
a session that was never dispatched. See "The legible end states".

## The read receipt

The stub carries, under the header `**Handed to this session (read
receipt):**`, exactly TWO lines derived from the dispatched prompt:

```
- Rows: E006, E007, E043
- Prompt-SHA256: <64 lowercase hex digits>
```

- `- Rows:` is the comma-separated list of E-IDs from the FIRST CELL of each
  row in the prompt's "Rows this session must obey" block.
- `- Prompt-SHA256:` is the SHA-256 digest over the EXACT BYTES of the
  dispatched prompt file -- the file the session was invoked with -- as one
  `sha256sum <prompt file>` call produces it. That same digest was recorded
  at dispatch time in the dispatch manifest
  (`docs/orchestration/<plan_name>/dispatches/<NN>.json`, written by
  `harness/scripts/assemble_dispatch.py` in the same run that wrote the
  prompt, so manifest and prompt match by construction).

This is a READ RECEIPT. It proves the session registered the rows it was
handed, against the exact prompt it was handed. `hooks/enforce_handback.py`
VERIFIES the receipt against the dispatch manifest -- row-ID set equality
plus case-insensitive hash equality -- when the handback carries `PARTIAL`
or `COMPLETE`; it is never checked while the handback is `OPEN` (every such
stop is allowed, so a bad receipt can never turn waits into a block loop)
and never at an `ABANDONED` close. The hook also offers the same
verification manually as `--check-receipt <handback> [--manifest <path>]`. When NO manifest exists at
the conventional path, the hook skips verification (the manifest is the
orchestrator's artifact; a session cannot legitimately create it), while the
manual mode fails loudly -- its caller is the orchestrator, the manifest's
owner.

Because the receipt carries no content of its own -- it is derivable
entirely from the dispatched prompt -- the orchestrator's ingest (Step 9 of
`commands/orchestrator.md`, the "Never read back the read receipt" law)
deliberately does NOT read it back; verification is the hook's job, never
the ingest's. Any change that repurposes the receipt to carry content must
update both files in lockstep.

The retired v5 shape -- a verbatim echo of every handed row, ~11 KB per
handback -- proved only that the session could copy text and was never
actually verified. The ID-plus-hash receipt is both cheaper and the first
shape a hook can CHECK.

## Structure

Exactly FIVE parts, in this order.

```
Status: OPEN | PARTIAL | ABANDONED | COMPLETE

**Handed to this session (read receipt):**
- Rows: <comma-separated row E-IDs from the prompt's orchestration block>
- Prompt-SHA256: <sha256 of the dispatched prompt file, lowercase hex>

## Scope changes
[user-stated re-scopes, written the moment they happen, or "none"]

## Delta
[rows to add / change / retire, written in the state file's exact table format]

## For the next session
[the departing session's judgement: posture, gate, deltas -- ADVISORY]

## Structural observations
[closed vocabulary, or "none"]
```

Part one is the header: the `Status` line plus the read receipt. Parts two
through five are the four `##` sections. There is no sixth part and no
optional section -- except on the abandon path, which needs none of them.

The STUB carries `## Scope changes` with `none` already in it, so the place to
record a re-scope exists from minute one (see the `## Scope changes` subsection below).

### `Status` -- closed vocabulary

| Value | Meaning |
|---|---|
| `OPEN` | The stub, never advanced. |
| `PARTIAL` | Real work landed; the dispatched scope was not finished. |
| `ABANDONED` | The session stopped deliberately without completing the work. |
| `COMPLETE` | The dispatched scope was finished. |

When the prompt or a handed row states that the session's merge is followed by a
deployment, `COMPLETE` also requires that deployment confirmed live and healthy by the
check stated there; until then the handback stays `OPEN`, or `PARTIAL` if the session
ends, with the PR and deploy state under `## For the next session` (the rule is owned by
Step 5 of `commands/grill_and_implement.md`; edit the two in lockstep).

All four are the FILE-level vocabulary, but only `PARTIAL`, `ABANDONED` and
`COMPLETE` are TERMINAL states: `OPEN` is the stub written at session start.
A live session stops for many reasons that are not a close -- waiting on a
background job, pausing, asking the user a question -- so the enforcing Stop
hook ALLOWS every stop while the handback is `OPEN`, and runs its checks only
once the status is terminal. The accepted cost: a session that stops for good
without finalizing is not blocked. Its `OPEN` stub surfaces it instead, and
an `OPEN` stub found at ingest means "died, or still working" (see "The
legible end states").

### `## Scope changes`

Re-scopes the USER states during the session: an item added, dropped,
narrowed, widened or moved to another session, or a dispatched constraint the
user lifts. They exist so a scope change reaches the orchestrator WITHOUT the
user having to say "put this in the handback" and hope it happens.

**Written the moment the change happens, not at close.** The session appends
the line BEFORE acting on the change -- a session that dies after a re-scope
still carried it, and nothing depends on the session remembering it at the
end. The session's own judgement calls are not scope changes; only what the
user said is.

One line per change, in this exact machine shape:

```
- "<the user's words, quoted verbatim>" | overrides: <E-ID, or the prompt item> | <what changes>
```

- the user's words go in double quotes, copied, never paraphrased (a pipe
  inside them is replaced with a slash, as in table cells);
- `overrides:` names what the change displaces -- a handed row's E-ID
  (`E017`), or the prompt item (`prompt item 3`, `Must not: no README edits`);
- the last field says in a few words what is now in or out of scope.

Write `none` when the user changed nothing. The closing hook checks the
line shape at `PARTIAL` / `COMPLETE` with the same parser the ingest runs
(`parse_scope_changes` in `harness/scripts/handback_validation.py`), and
`harness/scripts/ingest_handback.py` prints every line at the TOP of its
summary and NEVER applies one: each re-scope is the orchestrator's decision
(Step 9 of `commands/orchestrator.md`). A durable fact that follows from the
change (for example, a settled row now reading differently) still goes in
`## Delta` as a CHANGE row; the scope line is what makes the orchestrator
look.

An `ABANDONED` close does not need this section; the abandon path stays at
three lines.

### `## Delta`

The rows the orchestrator should add to, change in, or retire from the state
file's `## Established` and `## Open` tables.

They are written PRE-FORMATTED, in the state file's own table shape, with the
same columns and the same closed vocabularies. Mark each row's intent
explicitly -- add, change, or retire -- with the marker-block grammar below;
a change or retire names the existing row by its E-ID (quote enough of its
text as well where that helps a human reader).

**The ID cell on an `add` row is written as `-`.** The `## Established` ID
counter lives in the state file's `## Orchestrator log` and belongs to the
orchestrator alone; a session inventing a concrete ID would be guessing
another plan-writer's counter. The orchestrator stamps the real ID at ingest.

Pre-formatting is what makes ingestion MECHANICAL rather than interpretive. The
orchestrator appends rows it does not have to author, so each fact is written
ONCE, in final form, by the session that actually knows it. A session that
hands back prose forces the orchestrator to author the row from a summary --
which is a second author, a second chance to get it wrong, and a second copy to
drift. It is also what keeps ingestion nearly free in the orchestrator's
context, which is what lets an orchestrated plan run for months.

Write `none` if the session established nothing.

**The marker-block grammar (schema v2 -- machine-ingested).** The section is
applied mechanically by `harness/scripts/ingest_handback.py` (the
orchestrator's pen; see Step 9 of `commands/orchestrator.md`), so intent is
marked in this exact shape:

- A line whose FIRST WORD is `ADD`, `CHANGE` or `RETIRE` (case-insensitive)
  opens a block; everything after the first word is free annotation. A block's
  rows are the table lines under it, up to the next marker line.
- ADD rows carry the literal `-` placeholder in the ID cell (`| - | ... |`).
  The orchestrator's counter stamps the real ID at ingest; a session never
  invents its own.
- CHANGE rows carry the existing row's E-ID and are FULL replacement rows --
  the whole row as it should now read, same five cells, same ID. A CHANGE row
  carrying only the new material ERASES the rest of the row at ingest -- an
  "(append to the existing row)" annotation is free text the script never
  reads. A session extending a row must reproduce the ENTIRE existing
  statement plus its addition in the replacement row.
- RETIRE names its E-IDs on the marker line BEFORE the colon --
  `RETIRE (E012, E015): <reason>` -- and takes no table rows. IDs mentioned
  after the colon (in the reason) are never read. Retirement is HARD-DELETE:
  the row line is removed from state, the ID is never reused, and this
  handback is the durable trail of what the retired row said.
- `## Open` proposals go under a marker line starting exactly
  `OPEN (orchestrator-manual):`, still pre-formatted in the Open table's
  shape. The script counts these rows in its summary and NEVER applies them
  -- `## Open` is orchestrator-manual, always.
- Table-cell text must NEVER carry a literal pipe character: the ingest
  script parses rows by splitting on pipes, so a pipe inside a cell breaks
  the five-cell shape and fails the ingest closed. Escaping is not the
  convention; substitute a slash or the word "or" instead.
- Anything else in the section -- an unmarked table row, a prose paragraph, a
  row the script cannot apply unambiguously -- FAILS the ingest closed, with
  the state file untouched.

Handbacks written before this grammar (pre-v2, quoting target rows by text
rather than E-ID) remain valid historical records: they were ingested by hand
and are never re-fed to the script.

### `## For the next session`

The departing session's judgement, handed forward: recommended posture, a gate
it thinks should fire, deltas it suspects but could not confirm.

This section is ADVISORY. Nothing in it binds the orchestrator or the next
session, and nothing in it is ingested into the state file without the
orchestrator's own decision. It is explicitly the place for the judgement that
does NOT meet the bar for an `## Established` row -- which is why the section
exists rather than pushing everything through `## Delta`.

### `## Structural observations`

Defects in the WORKFLOW MACHINERY that this session ran under -- never defects
in the project's domain logic, and never plan-specific notes. Project-domain
findings misfiled here (a data-sparsity figure, a note on a project script)
fail the line-shape parse and do not belong: they go in `## Delta` if they
meet that bar, `## For the next session` otherwise.

Closed vocabulary. Each observation is one line in the exact machine shape
`- <tag> | <description>` -- dash, tag, pipe, short free-text description.
`harness/scripts/ingest_handback.py` fails closed on any other line shape;
edit the two in lockstep.

| Tag | Means |
|---|---|
| `prompt-underspecified` | The dispatched prompt did not carry enough to do the work. |
| `session-split` | The dispatched scope should have been two sessions, and that was knowable at dispatch time (a split forced by a mid-session change is `scope-drift`). |
| `gate-leaked` | A gate was passed without the approval it required. |
| `greenlist-wrong` | A do-not-re-validate entry turned out not to hold. |
| `invariant-moved` | A pinned invariant is no longer true. |
| `isolation-breached` | The session wrote, or nearly wrote, outside its allowed paths. |
| `hook-friction` | An enforcement hook blocked or burdened legitimate live work (a background wait, an interactive turn, failures surfaced one at a time). |
| `scope-drift` | Scope or a gate changed mid-session with no path to record it or re-gate. |
| `sources-conflict` | Two governing sources prescribe incompatible actions, with no precedence rule. |
| `step-unexecutable` | A mandated step cannot run in the session's environment. |
| `step-misbehaves` | A prescribed step runs but silently does the wrong or an unsafe thing. |
| `mode-missing` | A command or procedure lacks a mode or step the situation needed. |
| `marker-misarmed` | A session marker was not armed, was armed for the wrong session or plan, or vanished. |
| `lockstep-missed` | A change shipped to one holder while a dependent listing, template or doc was not updated. |
| `other` | Anything else -- REQUIRES one free-text line saying what. |

The tag `handback-thin` is RETIRED (never used): an earlier handback that did
not carry what a session needed is `prompt-underspecified` for the session
that relied on it. The word `disposition` is RESERVED for the closing line
below and is not a tag -- a handback carrying it fails closed, so a closing
line can never arrive through a handback. Retirement is forward-only: lines
already in `docs/observations.md` keep the tag they were written with.

Write `none` when there is nothing to report. Do not fabricate an observation
to fill the section.

`other` is deliberately part of the vocabulary and is how the vocabulary grows:
a tag that recurs as `other` across the observations file is the evidence a
user-asked self-improver pass uses to propose a new named tag. The list is not
frozen at what was guessed when it was written.

## `docs/observations.md`

Structural observations accumulate in ONE project-level file,
`docs/observations.md`. It is APPEND-ONLY: entries are added at the end and
never edited, reordered or deleted (no line is ever retagged).
Dispositioning an entry is itself an append, not an edit: the closing line
below.

Three writers append to it:

1. orchestrated handback ingestion -- the orchestrator copies each observation
   line across when it ingests a handback;
2. a standalone quick-lane close -- a single appended line at the end of the
   run;
3. `harness/scripts/close_observations.py` -- the closing lines, and nothing
   else.

One line per observation, in this fixed shape, so the file stays greppable:

```
YYYY-MM-DD | <plan_name> | <NN or ->  | <tag> | <one-line description>
```

An improvement pass -- the user asking a live orchestrator to spawn a
self-improver over the accumulated observations -- reads this file and counts
occurrences of a tag MECHANICALLY, across the WHOLE file -- the same defect
appearing in two unrelated plans is stronger evidence of a pattern than the
same defect twice in one plan. The fixed line shape exists to make that count
mechanical rather than a judgement call, which is what keeps the loop cheap.

### Closing lines (dispositions)

An observation that has been handled -- fixed, judged not worth fixing, a
duplicate, or not structural after all -- is CLOSED by appending one line in
the SAME five-field shape, with the reserved word `disposition` in the tag
slot:

```
YYYY-MM-DD | <plan_name> | <NN or -> | disposition | L<n>[,L<n>...] <verdict>: <one-line note>
```

- `L<n>` is the 1-based line number of an earlier observation line in this
  file -- stable, because the file is append-only. One closing line may close
  several.
- `<verdict>` is one of `fixed`, `wontfix`, `duplicate`, `not-structural`.
- `<plan_name>` / `<NN or ->` name the plan (and session, if any) that did
  the work or made the call; the note says what, e.g. a commit hash.

Example:

```
2026-10-20 | harness-improv-v7 | 03 | disposition | L5,L7 fixed: every OPEN stop now allowed (229fe0b)
```

The orchestrator writes a closing line ONLY through
`harness/scripts/close_observations.py` (its isolation hook does not let it
Edit this file); the script refuses a ref that is out of range, names a
closing line, or names an already-closed observation, and appends nothing on
any refusal. The tag count above SKIPS closing lines and every observation a
closing line names: `close_observations.py --count` prints that count of
OPEN observations per tag.

## The legible end states

Distinguishable end states are the POINT of writing the stub early:

1. **`OPEN` on a stub that was never advanced** means the session either
   DIED or is STILL WORKING -- it was dispatched and read its prompt, but has
   not finalized. The file alone cannot tell the two apart (the hook allows
   every `OPEN` stop), so the orchestrator ASKS THE USER which, never
   inferring a death from the status alone.
2. **`PARTIAL` or `ABANDONED`** is an honest early exit, with whatever real
   work landed captured in `## Delta`.
3. **`COMPLETE`** is a real close. When a deployment is stated to follow the
   merge, the stub stays `OPEN` (still working) until the user's merge and a live,
   healthy deploy check (Status-table note above; owner: Step 5 of
   `commands/grill_and_implement.md`).
4. **No file at all** means the session was never run.

A design that writes the handback only at the end cannot achieve this: a dead
session and a never-dispatched session both leave no file, so the failure is
invisible. Writing early is what makes a stale stub distinguishable from a real
report.

## The abandon path -- BINDING CONSTRAINT

This is a constraint on the implementation, not a statement of intent.

**The abandon path must cost about THREE LINES: the `Status` field and one
sentence.** A session that decides to stop must be able to close honestly at
that price -- nothing else required, no `## Delta` rows, no advisory section, no
observation:

```
Status: ABANDONED

Blocked on the staging credentials; nothing was changed.
```

The sentence is an EXAMPLE: the session replaces it with its own one-line
reason for stopping. Only the `Status` line is literal.

**The enforcing hook's block message must state the minimal content that
unblocks it** -- the `Status` line exactly, a blank line, then the example
sentence above introduced AS an example of the session's own one sentence;
not a description of it and not a pointer to this file. A session that is blocked has by definition already
failed to guess the required shape; telling it to go read a schema is telling
it to guess again.

If the escape hatch cannot be kept this cheap, the enforcement has degraded
into ceremony and the design is wrong. An expensive escape hatch does not
produce better handbacks -- it produces sessions that abandon silently, which
is the exact failure the legible end states exist to eliminate.
Treat any change that raises this cost as a defect in the change, not as a
tightening of the standard.

## Reopening, the report, and the frozen handback

A terminal handback is not yet REPORTED. It is reported when the session
messages the orchestrator (`Orchestrator session:` field present; the
message and its preconditions are owned by Step 5 of
`commands/grill_and_implement.md`, "Tell the orchestrator") or when the user
tells the orchestrator it came back.

- **More work asked before the report:** the session sets `Status:` back to
  `OPEN`, records the ask under `## Scope changes`, re-arms its marker, works,
  and finalizes again. An early terminal handback is never left standing as
  the final word, so an ingest never takes an early, incomplete handback.
- **Unless the session sent "Handback ready" itself, it cannot know** whether
  the user already told the orchestrator by hand: no `Orchestrator session:`
  field, a `PARTIAL` or `ABANDONED` close (those never send), or a send that
  failed or was held. So before reopening it asks the user (AskUserQuestion):
  reopen only on an explicit "not told yet"; when told, or not sure, it
  writes an addendum instead -- an addendum is always safe, a reopened
  handback that was already ingested feeds its rows in twice. The one
  question-free reopen is the user's "More work" answer at the session's own
  pre-send question, before any send; after a successful send the handback
  is frozen (below). The question is owned by Step 5 of
  `commands/grill_and_implement.md`; edit the two in lockstep.
- **After the report, the handback is FROZEN:** never edited again, because
  the orchestrator may already have ingested it. More work goes in an
  addendum.

## Addendum handbacks

Extra work the user asks for after the session reported. It exists so a
session normally causes ONE ingest, and later work never makes the
orchestrator re-read or re-ingest the first handback.

- **Path:** `docs/orchestration/<plan_name>/handbacks/<NN>-add<k>.md`, beside
  the first handback `<NN>.md`; `k` is the next unused number from 1.
- **Header:** the `Status` line (same vocabulary, same stub-first rule),
  then the link line, then the read receipt COPIED VERBATIM from the first
  handback:

  ```
  Status: OPEN | PARTIAL | ABANDONED | COMPLETE
  Addendum to: docs/orchestration/<plan_name>/handbacks/<NN>.md

  **Handed to this session (read receipt):**
  - Rows: <same as the first handback>
  - Prompt-SHA256: <same as the first handback>
  ```

  The receipt is the same because the dispatch is the same: it is verified
  against the same manifest, `dispatches/<NN>.json`.
- **Sections:** the same four, in the same grammar. `## Scope changes` holds
  at least the user's ask that started the extra work; `## Delta` carries
  ONLY the new rows (a CHANGE to a row the first handback added names the
  ID the orchestrator stamped).
- **Checks:** the Stop hook (the session re-points its marker at the
  addendum; for every terminal Status, `ABANDONED` included) and
  `ingest_handback.py` both require the `Addendum to:` line to
  name `<NN>.md`. For `PARTIAL` and `COMPLETE` both also require that first
  handback to exist, be readable as UTF-8 and carry a terminal Status
  (shared checks: `addendum_link_line_failures` and
  `addendum_first_failures` in `harness/scripts/handback_validation.py`).
  The ingest reads only that Status line, never the sections it already
  ingested; the Stop hook, which runs while the session can still fix
  things, also runs every terminal check on a `PARTIAL` or `COMPLETE` first
  handback, so a reopened one whose Status line alone was flipped back
  cannot pass. For `ABANDONED` both relax only for an addendum with no
  `## Delta` content (no section, or `none`): a missing, unreadable or
  unfinished first handback is then a warning, never a refusal or a block
  (the hook allows the stop and shows the warning to the user). With Delta
  content both refuse as for `PARTIAL`, so its rows never land twice or for
  a session never ingested (shared check: `delta_has_content`).
- **Ingest:** on its own, with the same command and the addendum's path; the
  script never touches `## Dispatched` for an addendum (the first handback
  settled that row), and an `OPEN` addendum ingests nothing.
- **Ingested once:** each non-`OPEN` addendum ingest records `<NN>-add<k>` on
  the state file's optional `- Addenda ingested:` log line, in the same write
  as its rows; a second ingest of a listed addendum fails closed with the
  state untouched (`--check` included), so its ADD rows are never stamped
  twice.
- **Abandoning an addendum** costs one line more than a first handback: the
  `Status: ABANDONED` line, the `Addendum to:` line, and one sentence. The
  Stop hook checks that line even when `ABANDONED`, because the ingest does.
  Nothing about `<NN>.md` ever blocks those three lines (the binding
  constraint above): missing, unreadable or still `OPEN` after a reopen, it
  draws a warning only. An abandoned addendum that also carries `## Delta`
  rows is blocked while `<NN>.md` is not finalized, and the message offers
  two fixes that both keep the work: drop the addendum's `## Delta`, or
  restore the reopened `<NN>.md` to the terminal Status it had, every
  section kept. It never suggests overwriting `<NN>.md`: a reopened first
  handback holds work the orchestrator has not ingested.

## What the handback replaces

For an orchestrated session the handback REPLACES the phased-plan end-of-phase
apparatus ENTIRELY:

- NO phase-closing marker,
- NO per-phase learnings file,
- NO ledger merge and no `Last merged` stamp.

The handback is the session's whole durable output. The phased-plan closing
sequence and its ledger enforcement are untouched and continue to serve
phased multi-phase plans unchanged.
