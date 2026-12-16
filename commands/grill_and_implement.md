---
name: grill_and_implement
description: Lightweight grill-then-build for tasks too small for a full plan. Runs a mixed-style grilling capped at 8 questions, writes a short brief to docs/quick/<slug>_brief.md, gates go/no-go via AskUserQuestion, then implements in-session. Standalone it ends in a quick/<slug> PR the user merges; handed a prompt carrying an "## Orchestration" block it runs as an orchestrated session instead -- session branch, merge into the plan's accumulation branch, handback, no PR of its own (only an onward PR the prompt directs, which the user merges in-session).
argument-hint: <slug> <task> (slug = short kebab-case slug max 20 chars; then describe the task + @file references) -- or paste / @-reference an orchestrated session prompt, which names this command itself
---

**Harness folder.** Run `echo "${MM_HOME:-.claude}"` once before reading any harness file; wherever this file writes `${MM_HOME:-.claude}/`, read that printed folder (`.claude` in a clone, the plugin folder in a plugin install). Shell commands use the spelling as written.

Run a compressed grill-and-implement loop for the task described in $ARGUMENTS. This is
the lightweight sibling of `/grilling_session` for work that fits in one session and does
not warrant a PRD, a multi-phase plan, a ledger, or the phase-closing apparatus -- NONE of
those are produced here.

## Step 0 -- Detect the mode

This command has exactly TWO modes, and the mode is DETECTED, never declared. There is no
flag, no mode argument and no dispatch marker to consult.

**The signal is the PRESENCE of a heading spelled exactly `## Orchestration`** in the task
text -- either directly in $ARGUMENTS, or in a prompt file @-referenced from it and read
during argument parsing. Nothing else is the signal: not a plan-shaped slug, not a branch
that happens to exist, not the user saying the work belongs to a plan.

- **No `## Orchestration` block -> STANDALONE.** Behavior is byte-identical to v4.0 of
  this command: parse -> grill -> brief -> go/no-go gate -> `quick/<slug>` branch -> PR,
  plus the single observations line at close (Step 5). Every instruction below marked
  ORCHESTRATED ONLY is inert, and nothing in the standalone path depends on a plan, a
  state file, an orchestrator, or a handback. A user who has never seen an orchestrator
  can run this command end to end.
- **`## Orchestration` block present -> ORCHESTRATED.** The block is written by
  `/orchestrator` and carries five bolded fields, spelled exactly `State file:`,
  `Handback:`, `Branch:`, `Accumulation branch:` and `Rows this session must obey:`.
  `Accumulation branch:` is optional when READING: a prompt assembled before it existed
  omits it, and its absence means `integration/<plan_name>`. A sixth bolded field,
  `Orchestrator session:`, is optional: when present it names the orchestrator's
  session, which this session messages at close (Step 5, "Tell the orchestrator");
  absent, the close is today's manual hand-off. Those fields are the
  session's parameters; read them, do not re-derive them. A prompt assembled by
  `harness/scripts/assemble_dispatch.py` also carries its own `/grill_and_implement`
  line directly under its first H1 title (inserted by the assembler by default, ahead of
  the `TDD posture:` stamp) -- that line IS the invocation, not task text: do not
  re-invoke this command and do not read it as part of the task. The orchestrated
  additions are listed inline below, each marked ORCHESTRATED ONLY.

**Refuse a requirements-grilling dispatch.** A grilling dispatch carries the same
`## Orchestration` heading, so after detecting the block, check it: if the block carries a
`Requirements doc:` field, or the line directly under the first H1 is `/orchestrated_grill`,
this is not an implementation session. Reply in exactly one line -- "This is a
requirements-grilling dispatch -- paste it into /orchestrated_grill instead." -- and STOP,
before cutting any branch, arming or writing any marker, or writing any file. Both signals
are OWNED by `commands/orchestrator.md` Step 7 (written by
`harness/scripts/assemble_dispatch.py`'s `--command orchestrated_grill` lane).

The heading string `## Orchestration`, those five bolded field names, and the convention
that a field's value is BARE (the value on its own line, annotations on continuation
lines) are all OWNED by `commands/orchestrator.md` Step 7 item 3, which writes them. Any
change to the heading, to a field name, or to that value convention must land in both
files in lockstep -- and in the mentions in `commands/on_board.md` and
`harness/USER_MANUAL.md` -- because a one-sided rename silently drops a dispatched session
back into the standalone lane, where it would open a pull request.

State the detected mode in a one-line notice before doing anything else, so the user can
see which lane they are in.

## Parse arguments

1. **slug** -- the FIRST token of $ARGUMENTS. Normalize it per the "Slug normalization"
   rule in the branch-model section of `harness/procedures/git_strategy.md`, which is the
   single source for slug shape and for the one-line notice stating the normalized value;
   it is not restated here. If no slug is given, derive one from the task and state it.
2. **task** -- everything remaining. Read any @file references in full before your first
   question.

**ORCHESTRATED ONLY.** The plan slug and the session number come from the
`## Orchestration` block, not from the first token: the block's `Branch:` field carries
them as `<plan_name>-session-<NN>`. The branch name is EXACTLY the text on that field's
own line and nothing else -- any indented continuation beneath it (such as the
`(cut from <accumulation branch>)` parenthetical) is annotation, never part of the
name. If the invocation also supplies a slug token, it names only the brief; absent one,
derive the brief slug from the plan name and session number and normalize it the same
way. The accumulation branch is EXACTLY the text on the `Accumulation branch:` field's own
line (same bare-value convention); absent that field, it is `integration/<plan_name>`.
The orchestrator's address is EXACTLY the text on the `Orchestrator session:` field's
own line, when the field is present.

## Step 0a -- Open the handback (ORCHESTRATED ONLY)

Do this the moment the prompt has been read, BEFORE any question and before any work. A
handback written only at the end is absent when a session dies, and an absent file is
indistinguishable from a session that was never dispatched.

1. **Write the stub** at the path in the block's `Handback:` field -- the schema, the
   `Status:` vocabulary and the read receipt are defined in
   `harness/templates/handback_schema.md`; follow it and do not restate it. The stub
   carries `Status: OPEN` and the two-line read receipt: `- Rows:` with the E-IDs from
   the FIRST CELL of each row the block listed under "Rows this session must obey"
   (comma-separated), and `- Prompt-SHA256:` with the output of `sha256sum` run on the
   PROMPT FILE this session was invoked with -- compute it, never guess it; the closing
   hook verifies both against the dispatch manifest. The stub also carries a
   `## Scope changes` section holding `none`, the place Step 0b writes to.
2. **Write the handback marker** at `.claude/handback_<session_id>_session.json` -- one
   file per session, so concurrent sessions never clobber each other's; `<session_id>` is
   this session's id with every character outside `[A-Za-z0-9_-]` replaced by `_` (a
   Claude Code session id is a UUID, so it is used as is) -- with exactly these
   keys:

   ```json
   {
     "session_id": "<value of $CLAUDE_CODE_SESSION_ID>",
     "plan_name": "<plan name from the block>",
     "session_number": "<NN from the block>",
     "handback_path": "<path from the block's Handback: field>"
   }
   ```

   Get the session id by running `echo $CLAUDE_CODE_SESSION_ID` (Bash tool) -- never guess
   or invent one. Write the marker unconditionally, even if unsure whether the enforcing
   hook is registered; the marker is inert without it. `${MM_HOME:-.claude}/hooks/enforce_handback.py`
   is the hook that reads it, and it removes the marker itself once the handback passes.

   Normally `hooks/arm_handback_marker.py` (a UserPromptSubmit hook, registered by
   `commands/bootstrap_to_custom_commands.md` Step 6) has ALREADY written this same marker
   deterministically the moment the dispatched prompt was submitted, so finding it present
   is expected. This session-side write is retained as an idempotent FALLBACK for
   settings.json files predating that registration, and it stays unconditional --
   rewriting the same marker is harmless. The marker's key set is a shared contract
   between this step, `arm_handback_marker.py` and `enforce_handback.py`: any change to
   its schema must update all three in lockstep.

An orchestrated session writes a handback marker INSTEAD OF a phase-closing marker. The
two are mutually exclusive by construction, so never write both.

Then obey the rows the block handed you. They are the plan's pinned invariants, gates and
do-not-re-validate entries, already filtered to what this session touches; a
do-not-re-validate entry is not an invitation to check it again.

## Step 0b -- Record every scope change the moment it happens (ORCHESTRATED ONLY)

Whenever the USER changes this session's scope -- at any point: during grilling, at the
go/no-go gate, mid-implementation, at close -- record it in the handback's
`## Scope changes` section IMMEDIATELY, BEFORE acting on the change. Do not wait to be
asked and do not save it for close: the user should never have to say "tell the
orchestrator about this in the handback". A scope change is anything the user says that
adds, drops, narrows, widens or moves work, or lifts or tightens a constraint the prompt
or a handed row set.

One line per change, shape owned by `harness/templates/handback_schema.md`:

```
- "<the user's words, quoted verbatim>" | overrides: <E-ID, or the prompt item> | <what changes>
```

Replace the `none` placeholder with the first line; append later ones. Quote the user's
words exactly, never paraphrase. Your own judgement calls are not scope changes -- only
what the user said is. The closing hook checks the line shape, and the orchestrator's
ingest prints these lines first in its summary, so writing one is all it takes to make
the orchestrator see the change. A durable fact that follows from it still goes in
`## Delta` at close.

## Step 1 -- Grill (capped at 8 questions)

Mixed-style grilling (what/why AND how), HARD-CAPPED at 8 questions total.

**Ask the questions through the AskUserQuestion tool by default, in BOTH modes.** The tool
renders the options as a natively selectable list, records WHICH option the user chose
structurally instead of leaving you to map free text like "b, b, b" back onto your own
prose, and always offers "Other" itself. So do NOT hand-roll a markdown question block
here, do NOT add an "Other (describe)" option of your own -- it is redundant -- and do not
fall back to prose questions the user has to answer in free text.

This is the one place `/grill_and_implement` DEPARTS from `/grilling_session`: that
command's markdown OUTPUT FORMAT does not apply in this lane, and nothing below inherits
it. Its grilling CONDUCT still does -- questions getting progressively more specific as
context builds, contradictions surfaced before requirements questions, a novel idea
offered as an option rather than as a separate prompt, and `linger` plus general asides
handled the same way (a `linger` sub-loop is freeform by definition, so it suspends the
tool here exactly as it suspends multiple-choice there).

Using the tool concretely:

- **The recommendation moves INTO the options, it is not dropped.** The tool's own
  guidance is that the recommended option comes FIRST and its label carries
  "(Recommended)"; the reasoning that used to sit under the options goes in that option's
  description. Every question still carries a recommendation.
- **One call carries 1-4 questions, and the batching rule caps a turn at 3** genuinely
  independent questions -- no question's best answer could change based on another's. The
  tighter of the two governs, so 3 per call is the working maximum; send a batch as ONE
  call rather than one call per question, and never invent a fourth question to fill the
  tool's slot.
- **Reach for multiSelect** when the answers are genuinely additive (which files are in
  scope, which checks to run) rather than mutually exclusive, and use the per-option
  description to preview what picking it commits the session to.
- **Escape hatch -- narrow and honest.** Ask in prose ONLY when the tool genuinely cannot
  carry the question: its options cannot be enumerated in advance, or answering it needs a
  long worked example or code block that will not fit an option description. State in one
  line why the tool was bypassed. "Typing it out was faster" is not one of those cases.

Scaled-down rules for this lane:

- Before any question that proposes file locations or git behavior, read `.gitignore` and
  `.claude/preferences.md` and answer from them instead of asking.
- Stop grilling as soon as the task is unambiguous -- the cap is a ceiling, not a quota.
  The user can also end grilling early with "stop asking questions".
- If 8 questions are not enough to pin the task down, say so plainly and recommend a full
  `/grilling_session` instead of guessing.

**The cap is EIGHT in BOTH modes, and a ceiling in both.** Three or four questions is
normal and healthy; asking a fifth because four have been asked is the failure this note
exists to prevent, and so is asking none because the prompt looked complete.

**A lower orchestrated cap is explicitly REJECTED.** It is tempting -- an orchestrated
session arrives with a written prompt, so surely it should need to ask less. But a cap
that tightens under orchestration signals that ASKING IS EVIDENCE THE PROMPT FAILED, and
a session that believes that guesses instead of asking. The failure mode being defended
against is an UNDER-SPECIFIED PROMPT, not question volume. Do not re-derive a lower
ceiling from the fact that a prompt exists.

**ORCHESTRATED ONLY.** If the questions were needed because the dispatched prompt did not
carry enough to do the work, that is a `prompt-underspecified` structural observation --
report it in the handback (Step 5) rather than absorbing it silently.

**Derive the behavioral tests during grilling.** For work that expects a behavior change,
the IMPLEMENTER derives the test cases itself as the grilling pins the task down, and
records them in the brief's `## Behavioral tests` section (Step 2). The TDD posture
governing them -- WARRANTED (red-first) or OPTIONAL -- comes from the
tests-as-deliverables task-type rule in `.claude/preferences.md`, self-applied here.
There is NO user-ratification ceremony for the tests: the go/no-go gate (Step 3) already
surfaces the brief, which gives them visibility for free.

**ORCHESTRATED ONLY.** The posture is not self-derived: the dispatched task body carries
a one-line stamp -- `TDD posture: WARRANTED` or `TDD posture: OPTIONAL` -- written by the
orchestrator (`commands/orchestrator.md` Step 7) from that same preferences.md rule.
Obey the stamp. The stamp's exact wording is enforced fail-closed at dispatch time by
`harness/scripts/assemble_dispatch.py`'s `POSTURE_RE` and is shared with
`commands/orchestrator.md` Step 7, so any change to it must update all three files in
lockstep.

## Step 2 -- Write the brief

Write `docs/quick/<slug>_brief.md` (create `docs/quick/` if absent), SHORT by design:

```
# Quick Brief: <slug>

## Scope
[2-4 sentences: what is being built/changed and what is explicitly out]

## Decisions
[One bullet per grilling decision, with the user's elaborations captured verbatim
where they went beyond picking an option]

## Behavioral tests
[Concrete, named test cases derived during grilling -- see the law below. Omit
this heading entirely for work with no behavior change.]

## Implementation outline
[Numbered steps: files to touch, changes per file, how it will be verified]
```

The `## Behavioral tests` section follows the behavioral-tests law of
`harness/templates/plan_schema.md`, ported verbatim:
**Every case states the FAILURE it prevents, not only its assertion.** Write what
breaks in the absence of the behavior -- the bad input that gets through, the wrong
path that gets taken, the silent success that should have been a block -- and only
then what the test asserts. No tests beyond this
contract may be added without flagging them explicitly. Presence mirrors the source law:
the section is mandatory whenever the work expects a behavior change -- always when the
posture is WARRANTED -- and the heading is omitted entirely for doc-only /
no-behavior-change work. Under a WARRANTED posture the cases are written FIRST, run RED,
then implemented to green (Step 4). The tests are never separately ratified -- the
go/no-go gate is their visibility mechanism.

The brief is the ONLY document this command produces, and it doubles as the PR body
(Step 4) -- write it to stand alone for a PR reviewer.

**ORCHESTRATED ONLY.** The brief is still written, but it no longer doubles as a PR body
because the session opens no PR of its own (a directed onward PR, Step 4 item 4, is not
built from it). It is a working document for this session; the session's durable
output is the handback, and the plan's memory of record is the state file -- which this
session NEVER writes. Anything that must survive the session goes in the handback's
`## Delta`, pre-formatted in the state file's table shape, for the orchestrator to ingest.

## Step 3 -- Go/no-go gate

Gate through AskUserQuestion: proceed with the implementation as briefed / revise the
brief (free-text what to change) / abandon. Do not start implementing before the gate
clears. On revise, update the brief and re-gate.

On abandon, close honestly rather than quietly: standalone, say so and stop; ORCHESTRATED
ONLY, finalize the handback as `ABANDONED`, which costs a status field and one sentence
and nothing else.

## Step 4 -- Implement in-session

Git parameters come from `.claude/preferences.md`'s key block; the no-Claude-path-to-the-
protected-branch invariant of `harness/procedures/git_strategy.md` holds identically here.

**Standalone:**

1. Cut ONE short-lived branch `quick/<slug>` from the default branch.
2. Implement the brief in-session; commit on that branch (conventional messages; no AI
   attribution, per the "Commit authorship" law in `harness/procedures/git_strategy.md`). Verify per the brief's outline and report results plainly.
3. Confirm the ACTIVE gh account owns the target repo (`gh auth status`) and switch to
   the owning account if it is not active -- `gh pr create` follows gh's active account,
   and repo-local push pinning does NOT cover it, so with two github.com identities the
   PR otherwise opens as the wrong user. Then push the branch and open the PR with
   `gh pr create`, using the brief as the PR body source (title from the brief's scope
   line; attribution per that same law).
4. The USER merges with a `!`-prefixed `gh pr merge <n> --merge` -- the keystroke is the
   approval. Claude never runs `gh pr merge`. If the merge is withheld, the branch and
   open PR are the durable artifacts.

**ORCHESTRATED ONLY** -- steps 1 and 3-4 above are REPLACED by the per-work-unit flow in
`harness/procedures/git_strategy.md`, whose work unit here is the dispatched session:

1. Resolve the accumulation branch (see "Parse arguments"). If it is the default
   `integration/<plan_name>` and does not yet exist on origin, create it from the default
   branch and push it (the first-work-unit rule, unchanged). If it is ANY OTHER branch and
   `git ls-remote --heads origin <branch>` is empty, STOP: report that the declared
   accumulation branch is missing and must be created by the user -- never create it and
   never guess its base. Then `git fetch origin` and cut the branch named in the block's
   `Branch:` field, `<plan_name>-session-<NN>`, from `origin/<accumulation branch>` --
   never from the default branch. Take the name from that field's own line only, per
   "Parse arguments" above.
2. Implement and commit on it exactly as above (same commit rules, same no-attribution
   law).
3. Close by merging into the accumulation branch and stop there, following step 4
   (4a-4f) of the per-work-unit flow in `harness/procedures/git_strategy.md`: push the
   session branch, land on a current accumulation branch, merge with
   `git merge --no-ff <session-branch> -m "merge: ..."` (always a real merge commit, so
   the message is kept), push the accumulation branch, verify it landed, then delete the
   session branch remote and local -- if the session ran in a git worktree, first
   `git worktree remove <path>` (never `--force`; stop and report if it refuses) -- with
   `git branch -d` (never `-D`).
   Each is its own Bash call, checked before the next; if one fails, stop there as that
   step says -- never reset, never delete to clean up -- and report it in the handback.
4. **Open NO pull request onto the accumulation branch.** The session merges into it
   directly (item 3), and it never targets the protected branch. Otherwise only the PLAN
   opens a PR -- from the accumulation branch, by the orchestrator, on the user's word. If
   every session opened its own PR the review queue would flood and the accumulation
   branch would stop being the plan's single accumulation point. The zero-commit rule
   applies unchanged: a session branch with no commits skips push/merge/delete and says
   so plainly.

   **One exception, only when directed: an onward PR.** When the prompt or a handed row
   directs a PR from the accumulation branch onto a further branch (e.g. a deploy branch
   whose pipeline deploys), the session opens it itself, after item 3: confirm the active
   gh account owns the repo, per "Identity and auth (gh)" in
   `harness/procedures/git_strategy.md`, then `gh pr create` with the base the prompt or
   row names (never the protected branch; no AI attribution in title or body). Print the
   user's one-line merge command (`! gh pr merge <n> --merge`) and WAIT IN THIS SESSION,
   handback still `OPEN`, for the user to say it is merged -- Claude never merges it.
   Then go on to the deploy check in Step 5. If `gh pr create` is refused, stop and give
   the user the exact command to run. Never open such a PR unless directed; never infer
   one from a branch that happens to deploy.

## Delegating to sub-agents (caller-side rule, both modes)

Never brief a sub-agent to write a report or findings file -- Claude Code refuses a
sub-agent's Write of one, so the sub-agent halts on that step. Scratchpad working files
stay allowed per the agent definitions; findings come back as TEXT. When a returned report
is worth keeping, THIS SESSION saves it itself (the one exception to "the brief is the
only document"): standalone, next to the brief as
`docs/quick/<slug>_<subject>.md`; ORCHESTRATED ONLY, under the plan's
`docs/orchestration/<plan_name>/reports/`, with the dated naming and provenance header
defined in `commands/orchestrator.md` "Delegating to sub-agents (caller-side rules)" --
follow it, do not restate it -- and cite the saved path in the handback.

## Step 5 -- Close

**Standalone:** append this run's structural observations -- defects in the WORKFLOW
MACHINERY this session ran under, never defects in the project's domain logic -- to
`docs/observations.md`, one line per observation in the fixed shape and closed tag
vocabulary defined in `harness/templates/handback_schema.md`, with `-` in the session-number
field. The file is APPEND-ONLY: never edit, reorder or delete an existing line. If there is
nothing to report, append nothing; do not fabricate an observation to fill the file.
Never write a closing (`disposition`) line here -- only
`harness/scripts/close_observations.py` writes those.

This is a ONE-LINE WRITE, not a self-improvement step. Do not compose a brief, spawn a
sub-agent, review a diff or propose an edit to the harness. The observation is evidence
for a later user-asked improvement pass that reads the whole file; a single session is a
sample of one, and acting on it is exactly the failure the append-only file exists to
avoid.

No phase-closing marker, no learnings file, no ledger entry, no document reconciliation
-- the brief, the PR and that one appended line are the whole paper trail.

**ORCHESTRATED ONLY:** finalize the handback INSTEAD. Advance the stub in place to its
terminal status -- `PARTIAL`, `ABANDONED` or `COMPLETE` -- and fill the four sections per
`harness/templates/handback_schema.md`: `## Scope changes` (already written live per Step
0b; `none` if the user changed nothing), `## Delta` (rows pre-formatted in the state file's
table shape under that schema's marker-block grammar, so the orchestrator's ingest script
applies them verbatim rather than anyone re-authoring), `## For the next
session` (advisory judgement only), and `## Structural observations` (same closed
vocabulary as above, or `none`).

**Known post-merge deployment: COMPLETE waits for it.** When the prompt or a handed row
says this session's merge is followed by a deployment (e.g. a PR the user merges onto a
branch whose pipeline deploys), the release is part of the dispatched scope. Keep the
handback `OPEN` after the merge or PR (the hook allows stops while `OPEN`), wait for the
user to say the merge is done, then confirm the deployment is live and healthy with the
check the prompt or rows name, and only then write `COMPLETE`. If the session must end
first, write `PARTIAL` and say under `## For the next session` whether the PR is open or
merged and that the deployment is not yet confirmed. Never infer a deploy step from
silence; with none stated, close as above.

Do NOT append to `docs/observations.md` yourself in this mode -- the orchestrator's
ingest copies those lines across when it ingests the handback, and appending here would
double every entry.

The handback REPLACES the phased-plan lane's end-of-phase apparatus entirely: NO phase-closing
marker, NO per-phase learnings file, NO ledger merge and no `Last merged` stamp. It is the
session's whole durable output.

**More work asked before the report (ORCHESTRATED ONLY).** When the user asks for more
after the handback went terminal but BEFORE the orchestrator was told (no message sent,
no manual hand-off yet), just keep working in the same handback: record the ask in
`## Scope changes` (Step 0b), set `Status:` back to `OPEN`, re-write the handback marker
exactly as Step 0a item 2 (the Stop hook removed it when the terminal handback passed),
do the work -- a new branch cut per "Extra work after the close" in
`harness/procedures/git_strategy.md` -- and finalize again. The orchestrator never sees
the early terminal handback as finished.

**Ask before reopening unless this session sent "Handback ready" itself.** Reopening a
handback the orchestrator already ingested feeds its old rows in a second time, so the
session reopens without a question only when it KNOWS the orchestrator was not told: the
user just answered "More work" to the session's own pre-send question ("Tell the
orchestrator" item 3 below), before any send. If the session did successfully send
"Handback ready", the handback is frozen: write an addendum, no question. In every other
case the user may have told the orchestrator by hand -- no `Orchestrator session:` field
(manual hand-off), a `PARTIAL` or `ABANDONED` close (those never send), or a send that
failed or was held -- so before reopening, ask through AskUserQuestion whether the
orchestrator was already told: "Already told, or not sure: use an addendum" (recommended
-- always safe) or "Not told yet: reopen this handback". Reopen only on "Not told yet";
otherwise write an addendum ("Extra work after the report" below).

### Tell the orchestrator (ORCHESTRATED ONLY, when the block names `Orchestrator session:`)

Without that field, skip this: the user tells the orchestrator, as today. With it, the
session sends ONE short message, and only when all of these hold (lock (a)):

1. **The handback is `COMPLETE`** and the brief's done list is met: work merged into the
   accumulation branch, and nothing is waiting on the user -- no onward PR still to
   merge, no deployment still to confirm. `PARTIAL` and `ABANDONED` never send; they
   keep the manual hand-off.
2. **The validator passes**, run by the session itself, both printing `OK`:
   `python3 ${MM_HOME:-.claude}/hooks/enforce_handback.py --check-receipt <handback path>` and
   `python3 ${MM_HOME:-.claude}/harness/scripts/ingest_handback.py --check --state <state file> <handback path>`
   (`--check` writes nothing). On a FAIL, fix the handback and run both again.
3. **The user was asked first.** Ask through AskUserQuestion whether anything more is
   wanted before the orchestrator is told -- "Nothing more, tell the orchestrator"
   (recommended) or "More work". Send only after the answer. On more work, follow "More
   work asked before the report" above, then come back to item 1.

Then send with SendMessage, `to` = the field's value, and a one-line message:

```
Handback ready: plan <plan_name>, session <NN>, <handback path>, Status COMPLETE
```

Nothing else goes in it -- no summary, no request: the orchestrator reads the handback
itself, and a message from a session is never the user's approval of anything. If the
send fails (the tool says the name is not reachable -- the orchestrator session is closed
or was renamed) or a delivery notice says the message was held or refused, tell the user
so in one line and fall back to the manual hand-off: the user tells the orchestrator the
session came back. Never retry in a loop and never message any other session.

**After the send, the handback is frozen.** It is never edited again, whatever happens
next: the orchestrator may already have ingested it.

### Extra work after the report: the addendum handback (ORCHESTRATED ONLY)

When the user asks for more after the session reported (message sent, or the user says
the orchestrator was already told or is not sure), the new work goes in an ADDENDUM handback, never into
the first one. Shape and checks are owned by `harness/templates/handback_schema.md`
("Addendum handbacks"); in short:

1. Path: beside the first, `<NN>-add<k>.md`, `k` the next unused number from 1.
2. Write it as a stub at once: `Status: OPEN`, then `Addendum to: <first handback path>`,
   then the read receipt copied verbatim from the first handback, then `## Scope changes`
   holding the user's ask (Step 0b shape).
3. Re-write the handback marker as Step 0a item 2, with `handback_path` set to the
   addendum's path (same session id, plan and number), so the Stop hook checks it.
4. Do the work (branch per "Extra work after the close" in
   `harness/procedures/git_strategy.md`), then finalize the addendum like a handback,
   its `## Delta` carrying ONLY the new rows.
5. Tell the orchestrator exactly as above, with the addendum's path in the message. The
   orchestrator ingests the addendum on its own and never re-reads the first handback.
