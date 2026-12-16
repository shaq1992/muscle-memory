# Workflow Harness User Manual

The `.claude/` directory is a portable-by-design, multi-session development workflow
system for Claude Code: an orchestrator that drives plans from one durable state
file (the primary flow), three grilling modes, a reference-based phase compiler, a
PR-based integration-branch git strategy with a deterministic guardrail hook (every
plan ends in a pull request merged by the USER), a rolling per-plan learnings ledger,
a slim per-turn CLAUDE.md, and a two-surface glossary. Commands plan, implement, and track
work across sessions -- most non-trivial tasks cannot finish inside one context
window.

This is the deep-reference tier of the documentation: `README.md` (harness repo root)
is the landing page, `harness/INSTALL.md` is the recipient install guide, and this
manual explains the whole system.

> Location note: this manual lives at `.claude/harness/USER_MANUAL.md` (out of
> `.claude/commands/` so it never pollutes the per-turn skills listing).

## The two layers: law vs opinion

The harness splits cleanly into two layers, and almost every question about "can I
edit this?" or "will an upgrade overwrite that?" is answered by knowing which layer a
file belongs to.

**Portable LAW** -- the machinery itself. Tracked in the harness git repo, shipped
verbatim to every recipient, identical in every project, and evolved only through the
self-improver flow (or upstream releases):

```
.claude/
  commands/       -- invocable commands ONLY (everything here shows in the skills listing)
  agents/         -- workflow agents (self-improver, sim-reviewer, investigator,
                     experimenter, garbage_collector, jira_agent)
  hooks/          -- deterministic hooks: git_guardrails.py, enforce_phase_closing.py,
                     enforce_handback.py, enforce_grill_handback.py,
                     arm_handback_marker.py, enforce_orchestrator_isolation.py,
                     protect_secrets.py; plus statusline.py, the status line
                     command (not a hook, but run by Claude Code the same way)
  harness/        -- read-only-in-daily-use machinery
    USER_MANUAL.md         -- this file
    INSTALL.md             -- recipient install guide (clone or zip, then /on_board)
    harness_glossary.md    -- vocabulary owned by the command system
    procedures/            -- git_strategy, closing_sequence, monitoring,
                              verification_cases, self_improvement, precedence,
                              comms, sim_loop (portable law)
      orchestrator/        -- parts of /orchestrator read only when their step
                              happens (init, grill_dispatch, worktree_opt_out,
                              grill_ingest, sim_steps, garbage_collection,
                              self_improver, new_incarnation, plan_end)
    templates/             -- prd_schema, plan_schema, claude_md_skeleton,
                              state_schema, handback_schema,
                              grill_handback_schema, sim_record_schema,
                              preferences_template.md
    scripts/               -- validate_prompt.py, assemble_dispatch.py,
                              ingest_handback.py, handback_validation.py,
                              close_observations.py, sim.py,
                              validate_state.py, migrate_state_v2.py,
                              make_portable_zip.sh
    tests/                 -- stdlib-unittest suite for the hooks and scripts
                              (python3 -m unittest discover .claude/harness/tests)
  README.md       -- harness repo landing page
  VERSION         -- one-line harness version (see Versioning)
```

**Per-project OPINION** -- your choices about your project. Gitignored INSIDE the
harness repo (so pulls and upgrades can never clobber them), generated fresh from the
portable templates at install time, edited only by you, and permanently out of
self-improver jurisdiction:

```
.claude/
  preferences.md  -- the single opinion surface: a machine-parseable key block
                     (branches, merge style, interpreter, test command, encoding,
                     user_name, harness_push_remote) + short Verification and
                     Monitoring prose sections; consumers state a fallback when it
                     is absent (this is what makes the system portable by design)
  settings.json   -- permissions (env read-deny rules + an allow rule for
                     git push origin --delete, so autonomous work-unit branch
                     cleanup completes without a permission prompt --
                     git_guardrails.py still blocks deleting the protected
                     branch) + hook registration + the status line, written
                     with the interpreter detected on YOUR machine (a status
                     line you already had is kept, never replaced)
CLAUDE.md         -- per-turn protective skeleton (project root; generated from the
                     skeleton template, then filled by the user)
docs/             -- prds/, multi_phase_plans/, prompts/, learnings/, quick/,
                     comms/, jira_and_standup/, orchestration/ outputs, plus the
                     append-only observations.md
context/          -- durable local-only project knowledge: architecture.md,
                     decisions.md, glossary.md
```

In short: the law layer is opinionated about TOPOLOGY (how plans, branches, PRs, and
closing sequences work) and travels verbatim; the opinion layer is configurable about
SURFACE DETAILS (branch names, interpreters, test commands, your name) and never
travels. In the PROJECT repo, everything AI-facing (`.claude/`, CLAUDE.md, docs/,
context/) is gitignored -- only project code is committed there. The harness's own
version control is the nested repo at `.claude/` (clone tier) or nothing (zip tier).

## Install tiers, upgrades, versioning

Install = get the portable tree to `.claude/` (clone or zip), then run `/on_board` --
the single onboarding funnel. The install METHOD is the version-control choice:

- **Clone tier:** `.claude/.git` exists. The clone IS the versioning -- full upstream
  history plus your local commits (self-improver commits accumulate here). Upgrade =
  `git pull` in `.claude/`, then re-run `/bootstrap_to_custom_commands`. Local-only:
  no fork, no push story (a recipient's harness cannot push -- see the push-remote
  allowlist below).
- **Zip tier:** no git at all. Upgrade = re-extract the new zip, then re-run
  `/bootstrap_to_custom_commands`.
- **Plugin tier:** the harness is the Claude Code plugin `mm` (marketplace
  `muscle-memory`, in this repo as `.claude-plugin/`), installed once per laptop with
  `claude plugin marketplace add shaq1992/muscle-memory` and
  `claude plugin install mm@muscle-memory`. There is no `.claude/harness/` in the
  project: the plugin's hooks come from its own `hooks/hooks.json` (silent in a
  project without `.claude/preferences.md`), a SessionStart hook exports `$MM_HOME` =
  the plugin's folder to the Bash tool, and every command reads harness files as
  `${MM_HOME:-.claude}/...`. Commands keep their bare names (`/orchestrator`):
  type those; agents are listed as `mm:<agent>`, and each spawn site
  names both forms. Upgrade = `claude plugin marketplace update muscle-memory`, then
  `claude plugin update mm@muscle-memory`, then a new session; auto-update is off by
  default for this marketplace (turn it on under `/plugin` -> Marketplaces). Plugin
  users get a release only when `.claude-plugin/plugin.json`'s version changes, so it
  is bumped together with `VERSION`.

The clone keeps working next to the plugin: while a project's settings still wire the
clone's hooks, the plugin's hooks stand down (no hook runs twice) and its SessionStart
hook shows a one-line notice suggesting `/mm:migrate`. The clone is also the fallback
where managed settings block outside marketplaces or plugin loading.

**Switching a clone project: `/mm:migrate`.** Run once per project, from the plugin's
copy (the clone's own `/migrate` only says to type `/mm:migrate`). It prints a plan and
asks; on yes, `harness/scripts/plugin_project.py migrate --apply` backs up every file it
changes to `.claude/mm-clone-backup-<date>/originals/`, removes the harness hook entries
from `.claude/settings.json` and `.claude/settings.local.json`, points `statusLine` at
the plugin's data copy, waits 20 s for Claude Code to reload its hook settings, then
moves the clone's trees, `.git` and other shipped files into
`.claude/mm-clone-backup-<date>/`, leaving a do-nothing placeholder under each moved
`.claude/hooks/*.py` name (old wiring still loaded exits 0 instead of blocking on a
missing file), and rewrites a harness pointer in `CLAUDE.md` and
`.claude/preferences.md` to `${MM_HOME:-.claude}/...` only when the plugin ships that
path and it is gone from `.claude/` after the move (pointers to the project's own
commands, agents and hooks stay). The plugin's SessionStart hook removes the
placeholders on the next fresh start or resume once no clone wiring is left, and so
does a re-run; nothing else is ever deleted, and after that a re-run is a no-op. Start a new session afterwards; delete the backup by hand when satisfied.

`/on_board` verifies prerequisites (git repo, gh auth, a python interpreter -- with a
permission-gated install offer and a one-time loud warning if declined, since the
deterministic guardrails need it), detects the tier (`.claude/.git` present = clone,
absent = zip), invokes `/bootstrap_to_custom_commands` to generate the per-project
scaffolding (preferences.md from the template, root CLAUDE.md from the skeleton,
docs/ + docs/quick/ + docs/comms/ + context/, .gitignore entries, settings.json with
the detected interpreter), elicits preferences values, offers an opt-in never-silent CLAUDE.md
assist, gives a short tour, and ends with a self-check that runs the unittest suite
and reports "harness vX.Y installed".

In the plugin tier `/on_board` runs `plugin_project.py setup` instead of bootstrap: the
same per-project files, plus `.claude/settings.json` with the secret-read blocks, the
branch-delete allowance and `statusLine` at the plugin's data copy
(`~/.claude/plugins/data/<id>/statusline.py`), and no hook lines; it refuses while a
clone is present. Its self-check runs the suite from the plugin's folder, and it ends
by asking for a new session, so `$MM_HOME` and the status line take effect.

`/bootstrap_to_custom_commands` on its own is the in-place scaffolding step: re-run
it after any upgrade -- idempotent, never overwrites an existing preferences.md or
CLAUDE.md. Full recipient instructions, the owner-port recipe (same-machine local
clone + manual preferences.md copy + /bootstrap), and prerequisites are in
`.claude/harness/INSTALL.md`.

**Versioning:** the one-line `VERSION` file at `.claude/VERSION` is bumped in the
same commit as a matching git tag on the harness repo; releases are tags. `/on_board`
reports the installed version; README states the current one.

## The workflow (typical arc)

Three lanes, picked at plan start. The orchestrated loop is the primary flow; the
phased-plan lane is the alternative for plans that can be fully specified up front;
standalone `/grill_and_implement` is the quick lane for small tasks.

### The primary flow: /orchestrator

```
/orchestrator <plan_name> [additional text]
```

The harness's primary flow for plans: work driven from one durable state file, one
session at a time -- including work whose later steps are NOT knowable in advance,
that pivots mid-flight, and that runs across many sessions. The loop: the same
invocation initialises or resumes the plan -> on your "dispatch" it writes a session
prompt -> you open a fresh session and paste it into `/grill_and_implement` (an
implementation session) or into `/orchestrated_grill` (a requirements-grilling
dispatch, whose `## Orchestration` block carries a `Requirements doc:` field) -> the
session does the work and writes a handback -> back in the orchestrator, you say the
session came back and it ingests the handback -> repeat. Implementation sessions merge
into the plan's accumulation branch (`integration/<plan_name>` by default) and open
no PR of their own onto it. Only when the prompt or a handed row directs it does a
session open an onward PR (from the accumulation branch onto a further branch, e.g. a
deploy branch), which you merge in that session with `! gh pr merge <n> --merge`
while its handback stays OPEN (owner: `harness/procedures/git_strategy.md`,
"Orchestrated sessions open NO PR of their own"). Grilling sessions write a
requirements doc and touch no branch. When you
declare the plan done, the orchestrator pushes the accumulation branch and opens ONE
pull request that YOU merge (if a session's directed onward PR already targets that
branch's base, that PR is the plan PR and no second one is opened; owner:
`harness/procedures/git_strategy.md`, Plan-end PR flow step 1). Full detail: "The
orchestrated lane" below.

### The phased-plan lane (alternative)

For a plan whose phases are all knowable up front and which needs a
stakeholder-readable spec -- a PRD plus a multi-phase plan is the only path that
produces one. `/grilling_session` writes the PRD + phased plan, `/write_prompt`
compiles each phase prompt, and each phase is implemented in a fresh session; the
plan also ends in a PR you merge.

#### 1. Plan with /grilling_session

```
/grilling_session <plan_name> [functional | technical]
```

Reads the glossaries at start so established shorthand is spoken natively, opens with
a 3-line controls legend (stop phrase, `linger`, asides), then interviews you with
structured multiple-choice questions -- up to 3 per turn when genuinely independent.
Three modes:

- **mixed** (bare, no mode token): grills both what/why and how, then writes the PRD +
  plan in one pass.
- **functional**: grills ONLY the what/why; writes `docs/prds/<plan>_prd.md` with the
  functional sections and a `## Technical Parking Lot` for any technical aside
  (non-binding); writes no plan.
- **technical**: reads the existing functional PRD, grills ONLY the how, APPENDS
  technical sections (append-only -- never rewrites functional sections; a conflict is
  surfaced, not silently edited), and writes the plan.

Mode preconditions are confirm-and-proceed (never halt, never silently adapt).
Outputs: `docs/prds/<plan>_prd.md` (schema: `harness/templates/prd_schema.md`) and,
for mixed/technical, `docs/multi_phase_plans/<plan>_plan.md` (schema:
`plan_schema.md`). Each phase is sized to fit one session.

**Stop-sequence choreography.** When you type "stop asking questions", mixed/technical
run, in this exact order: (1) slicing + behavioral-test ratification in one combined
turn (1-4 tracer-bullet questions plus which phases get a `### Behavioral Tests`
block and what each tests), (2) decision log + phase table, with glossary and
self-diagnosis one-liners appended, all under your single confirmation (the final
gate), (3) write documents. Functional mode skips step 1.

#### 2. Generate a session prompt with /write_prompt

```
/write_prompt <plan_name> <phase_number>
```

The phase compiler: writes a reference-based implementation prompt (~200 lines, not
~800) to `docs/prompts/DDMMYY/`. It inlines ONLY phase-specifics -- objective,
deliverables, DoD, `### Behavioral Tests` verbatim, learnings filtered from the plan
ledger, and a resolved-parameters block (concrete branch names, learnings path,
verification case) -- and @-references `harness/procedures/*` for all stable law.
Every generated prompt therefore executes CURRENT procedure law, never a stale copy.
Before reporting done it runs `harness/scripts/validate_prompt.py` (at-refs resolve,
no placeholder residue, required sections present, branch-name sanity) and fixes to
green.

#### 3. Implement in a fresh session

Open a new session in "accept edits" mode and paste the generated prompt. Claude
implements the deliverables (writing any contracted behavioral tests FIRST and
running them RED before implementing to green), then runs the closing sequence
(`harness/procedures/closing_sequence.md`): self-improvement brief, phase-closing
marker + learnings file to `docs/learnings/DDMMYY/`, ledger merge + stamp, user-gated
document reconciliation, commit, and the autonomous git close.

### The quick lane: /grill_and_implement

```
/grill_and_implement <slug> <task>
```

The lightweight sibling for tasks too small for a full plan: a mixed-style grilling
hard-capped at 8 questions (it recommends a full /grilling_session if that ceiling
is insufficient), a short brief written to `docs/quick/<slug>_brief.md` (carrying a
`## Behavioral tests` section when the work changes behavior), a go/no-go
gate, then in-session implementation on a `quick/<slug>` branch cut from the default
branch, push + `gh pr create` -- you merge the PR. The brief doubles as the PR body.
No PRD, no plan, no ledger, no phase apparatus; the no-Claude-path-to-protected-
branch invariant holds identically. It is also the command that RECEIVES an
orchestrated IMPLEMENTATION session prompt: handed a prompt carrying an
`## Orchestration` block it switches lanes automatically (see below). Requirements-
grilling dispatches -- whose block carries a `Requirements doc:` field -- go to
`/orchestrated_grill` instead ("The orchestrated lane", step 3). Absent that block it
behaves exactly as described here.

### Track with /jira_and_status_update

`/jira_and_status_update [DDMMYY]` -- Jira tickets + standup from the git log
(discovers branches via the learnings files' `**Branch:**` lines). Output in
`docs/jira_and_standup/DDMMYY/`.

## The orchestrated lane

`/orchestrator <plan_name>` drives a plan from ONE document:
`docs/orchestration/<plan_name>_state.md`. For a plan run this way that file REPLACES
the PRD, the multi-phase plan, the learnings ledger and the per-phase learnings files
entirely. It is the harness's primary flow; the phased-plan lane and its ledger
enforcement are untouched and keep serving phased plans exactly as before.

Why a file rather than the conversation: context is a cache, and a cache can be
silently dropped by compaction. Every decision is written THROUGH to state before the
orchestrator replies, so a fresh session with zero history resumes from the file alone.
Schemas: `harness/templates/state_schema.md` (state) and
`harness/templates/handback_schema.md` (handback).

**The loop, as you actually run it:**

1. **`/orchestrator <plan_name>`** -- the same invocation initialises or resumes; the
   file's existence on disk is the only signal, so you never have to remember which
   mode you are in. Init is a grilling capped at FIVE questions covering the objective,
   its acceptance criteria, known invariants and gates, and the first committed session.
2. **You say "dispatch"** -- the orchestrator never dispatches on its own initiative.
   It authors the task body (stamped with a one-line TDD posture, warranted or
   optional, per your preferences.md task-type rule), selects the state rows the
   session must obey, and the
   dispatch script (`harness/scripts/assemble_dispatch.py`) writes the session prompt
   to `docs/prompts/DDMMYY/<plan_name>_session_<NN>_prompt.md` -- carrying a fixed
   `## Orchestration` block with the rows copied verbatim -- plus a dispatch manifest
   at `docs/orchestration/<plan_name>/dispatches/<NN>.json` (row IDs + the prompt
   file's SHA-256). The orchestrator records the expectation in the state file's
   `## Dispatched` BEFORE the session runs, and reports only two paste-ready lines --
   the prompt path prefixed with `@` and a `/rename <plan_name>_s<NN>` command for the
   new session -- never the prompt body (this report shape is owned by
   `commands/orchestrator.md` Step 7 item 7). One tree-holding session at a time:
   while a session is outstanding, a second dispatch is refused by name rather than
   queued.
3. **You paste that prompt into a fresh session.** Paste the `@` line into the new
   session, then run the printed `/rename` line there. `/grill_and_implement` detects the
   `## Orchestration` block and runs as an orchestrated session: it writes a handback
   STUB at `docs/orchestration/<plan_name>/handbacks/<NN>.md` in minute one -- whose
   read receipt (row-ID list + prompt hash) is verified against the dispatch manifest
   by the closing hook -- works on
   `<plan_name>-session-<NN>` cut from the plan's accumulation branch
   (`integration/<plan_name>` by default, or a declared branch such as `fix/<name>`),
   merges back into it, and opens NO PR of its own onto it. Only when the prompt or a
   handed row directs it, the session then opens an onward PR from the accumulation
   branch onto a further branch (e.g. a deploy branch); you merge it in that session
   with `! gh pr merge <n> --merge` while the handback stays `OPEN` (owner:
   `harness/procedures/git_strategy.md`, "Orchestrated sessions open NO PR of their
   own"). A grilling dispatch
   (`--command orchestrated_grill`) is received by `/orchestrated_grill` instead of
   `/grill_and_implement`: it holds no tree, grills with no question cap until you say
   "stop asking questions", then writes the requirements doc at the block's
   `Requirements doc:` path and a lean handback, which the orchestrator ingests by hand.
4. **The orchestrator hears the session came back** -- from you, or from the session
   itself. When the dispatch named the orchestrator's session (its `Orchestrator
   session:` field), a finished session whose handback is `COMPLETE` and passes its
   checks asks you whether anything more is wanted, then sends the orchestrator one
   line (plan, session number, handback path, status). The orchestrator re-runs the
   checks itself, ingests on a pass, and tells you what is missing on a fail; the
   message is never your approval, so the next dispatch still waits for your word. If
   the orchestrator is closed or the send fails, the session says so and you tell the
   orchestrator yourself, as before. Extra work you ask for after that message goes in
   a small addendum handback (`<NN>-add1.md`), ingested on its own and only once (owner:
   `harness/templates/handback_schema.md`). A session asked for more after it finished,
   that did not send that message itself (no field, a `PARTIAL` or `ABANDONED` close,
   or a send that failed or was held), first asks you whether you already told the
   orchestrator, and writes an addendum unless you say you have not. Ingest is mechanical: the
   handback's `## Delta` rows arrive pre-formatted in the state file's own table shape,
   and the ingest script (`harness/scripts/ingest_handback.py`, the orchestrator's pen)
   applies them verbatim -- nobody re-authors a row, and the orchestrator reads only the
   script's short summary. That is what keeps an ingest nearly free in context, which is
   what lets a plan run for months. If you changed a session's scope while it ran, you do not
   have to ask it to report that: the session writes your words into the handback's
   `## Scope changes` section the moment you say them, the closing hook checks the
   shape, and the summary prints those lines first for the orchestrator to decide on. The summary's last line reports `## Established`
   against the GC threshold (80 rows OR 45 KB); when it trips, the orchestrator offers
   at most ONE line suggesting a garbage-collection pass. GC never auto-runs: on your
   word the propose-only `garbage_collector` sub-agent returns retire / condense /
   promote batches, the orchestrator snapshots state to a dated archive FIRST, and you
   gate every batch -- promotion of a row into CLAUDE.md most explicitly of all.
5. **You declare the plan done.** Only then does the plan-end PR flow fire -- push
   the accumulation branch, `gh pr create` onto its base, and you merge. (A declared
   accumulation branch's PR may also be asked for at any time.) If a session's directed
   onward PR already targets that base, it is the plan PR and no second one is opened
   (owner: `harness/procedures/git_strategy.md`, Plan-end PR flow step 1). Nothing
   else in this lane ever reaches the protected branch.

**Code review every five sessions.** After the fifth session since the last review that
merged code is ingested, the orchestrator starts a built-in `/code-review high` in the
background on just the range merged since that review, without asking and without
holding the next dispatch, and reports real bugs in a few lines. Each finding is fixed
in the next session or listed in the plan PR body; before the plan PR one leftover review
covers anything not yet reviewed. The last reviewed point and the count live in the state
file's `- Last code review:` log line, so they survive compaction and resume (owners:
`commands/orchestrator.md` Step 9 and Step 12, `harness/procedures/git_strategy.md`).

**The legible end states** come from writing the handback stub early: a stub still at
`Status: OPEN` means the session died or is still working (the orchestrator asks you
which), `PARTIAL` / `ABANDONED` is an
honest early exit, `COMPLETE` is a real close, and no file at all means the session was
never run. When the prompt or a handed row states a deployment follows the merge,
`COMPLETE` waits for your merge and a live, healthy deploy check (until then `OPEN`, or
`PARTIAL` naming PR and deploy state; owner: `commands/grill_and_implement.md` Step 5).
The abandon path deliberately costs about three lines -- a status field and
one sentence -- because an expensive escape hatch produces silent abandonment, not
better reports.

**Enforcement.** `.claude/hooks/enforce_handback.py` (Stop) checks a dispatched
session's handback at the path its marker names: it blocks only when the file is missing
or has no valid `Status:` line, ALLOWS every stop while the handback is `Status: OPEN`
(waits, pauses and questions are never blocked), and once the status is terminal runs
every shape, receipt and grammar check, reporting all failures in one block;
it and `enforce_phase_closing.py` are mutually exclusive by construction, reading
different marker files. That marker, `.claude/handback_<session_id>_session.json`
(one file per session, so concurrent sessions never clobber each other; the hook
reads and removes only its own session's file, and honours a legacy single-slot
`.claude/handback_session.json` only when its session_id matches), is written
deterministically by the companion UserPromptSubmit hook
`hooks/arm_handback_marker.py` the moment a dispatched prompt carrying an
`## Orchestration` block is submitted -- unless an `orchestrator_*_session.json`
marker names the submitting session, which arms nothing (an orchestrator pasting a
dispatch prompt is not the dispatched session); `enforce_handback.py` reads it. The
session-side marker write in `/grill_and_implement`'s Step 0a remains as a
fallback for settings.json files predating the UserPromptSubmit registration. Its
grilling sibling, `hooks/enforce_grill_handback.py` (Stop), enforces an orchestrated
grilling session's (`/orchestrated_grill`) lean handback
(`harness/templates/grill_handback_schema.md`): it reads its own marker,
`.claude/grill_handback_<session_id>_session.json` (armed by the same UserPromptSubmit
hook, never the implementation marker; same per-session and legacy rules), ALLOWS every stop while the handback is `Status: OPEN` --
a grilling session stops on every question -- and applies the shape and
requirements-doc checks only once the status is terminal; bootstrap Step 6 registers
it as the third Stop entry. `.claude/hooks/enforce_orchestrator_isolation.py` (PreToolUse on
Edit/Write/NotebookEdit) keeps an orchestrator session out of the implementation work --
an anti-drift guardrail, not a sandbox: a Bash heredoc bypasses it entirely, and it is
documented that way on purpose. Orchestrator markers are PER-PLAN
(`.claude/orchestrator_<plan_name>_session.json`), so orchestrators on different plans
run concurrently; a second orchestrator on the SAME plan is refused with the marker
path named -- deleting a dead orchestrator's marker is always your call, never a
heuristic's. The hook scans all per-plan markers, matches on session_id, and is
FAIL-CLOSED on a corrupt marker file: guarded writes are denied, for every session,
until you delete the named file.

**Structural observations.** Sessions report defects in the WORKFLOW MACHINERY (not in
your project's logic) under a closed tag vocabulary; they accumulate in one append-only
`docs/observations.md`, written by handback ingestion and by standalone
`/grill_and_implement` closes alike. When a tag reaches two occurrences anywhere in that
file, the orchestrator emits ONE line saying so. You then ask the live orchestrator to
spawn a self-improver pass over them (the `/orchestrator improve` subcommand is retired):
it composes the brief from the file and hands it to the existing self-improver flow
unchanged, and handled items are closed by appended closing lines
(`harness/scripts/close_observations.py`, shape in the handback schema), which the
two-occurrence count then skips. Sessions report, the
orchestrator counts, and improvement runs only on your ask.

**Delegation.** Long reads and corpus searches go to the `investigator` sub-agent, whose
isolation law (read-only outside the scratchpad, named do-not-touch paths, a hard output
budget, never the state file) lives in `agents/investigator.md` so it binds whether or
not the caller restated it. Research questions that reading alone cannot answer -- a
probe that must be written and RUN, or evidence fetched from the web -- go to its
sibling, the `experimenter`, which duplicates that discipline in
`agents/experimenter.md` and adds a write-and-run lane confined to the session
scratchpad (throwaway venv allowed inside it; no servers, no system-state changes).
Jira searches, creates, edits, comments and transitions go to the `jira_agent`
sub-agent (`agents/jira_agent.md`), which reads `jira_site`, `jira_project_key`,
`jira_epic_key` and `jira_default_issue_type` from the preferences key block and acts
on the caller's instruction without a preview gate, so the caller obtains any user
confirmation BEFORE dispatching it. It never writes to the repo or runs mutating git.
Caller-side routing lives in `commands/orchestrator.md`'s "Delegating to sub-agents".

## The SIM loop (self-improvement memory)

Optional, and off unless you set the `sim_notebook` key in `preferences.md` to a
local clone of a private notebook repo. With it on, the self-improvement loop
remembers: each recurring problem (`P-NNNN`, one root-cause hypothesis), each
attempt to fix it, what the attempt predicted, and whether the problem came back.
The loop's shape is `harness/procedures/sim_loop.md`. The records are defined in
`harness/templates/sim_record_schema.md`, and `harness/scripts/sim.py` is their
only writer.

- **The fallback line.** Every self-improver call and every ingest prints one line
  from `sim.py locate`: "off (no sim_notebook key)", "configured at <path> but
  missing" (warned, logged as an observation, never blocking), or "on". Off or
  missing means exactly the loop without memory.
- **An improvement** cites or opens a problem and writes its prediction before the
  edit. It then goes through a separate `sim-reviewer` (accept, revise or reject; a
  reject blocks unless you override in one word), and is appended as an attempt.
  Rejected attempts are kept too. See `harness/procedures/self_improvement.md`.
- **At every ingest** (orchestrator Step 9, "SIM steps"), the orchestrator:
  - proposes a problem for each new observation in one AskUserQuestion batch, and
    you confirm or change it. "Leave unlinked" writes no record;
  - counts the session;
  - reports verdict changes in one line (`P-0012 attempt 3: recurred`, `held`,
    `reopened`);
  - pushes the notebook once.

  An attempt is under observation once it lands. It is "recurred" when a confirmed
  link names a later observation, and "held" after 10 counted sessions without one.
- **Landing** is the merge to `main`. A self-improver commit on a plan branch is
  appended "accepted, not landed". After you merge, the orchestrator runs
  `sim.py land --repo <harness repo> --ref origin/<default branch>`, which appends
  one land record per attempt whose commits all reached that branch (Step 12).
- **Observations outside a handback.** `close_observations.py --add --tag <tag>
  --description "..."` is the orchestrator's only way to append one; it prints the
  new line's `L<n>`. A `fixed` close names its notebook attempt with
  `--attempt P-NNNN/A<n>`, and the notebook's verdict says whether it held.
- **Automatic linking.** It starts off and is turned on only by you. While it is
  off, an ingest where your agreement with the proposed links meets the bar in
  `notebook.json` (90% of the last 30 live links by default; backfill does not
  count) prints one notice line. To turn it on, run
  `sim.py set auto_link on --notebook <path> --domain <domain>`. From then on, links
  to existing problems are written without asking and listed in the reply, while
  new problems and merges still ask you. To undo a wrong automatic link, say so;
  the orchestrator writes an unlink record, which withdraws any "recurred" it
  caused.

## Git strategy (the PR law)

Full law: `harness/procedures/git_strategy.md`; parameters: `preferences.md`'s key
block.

- **Unified integration-branch strategy.** A plan cuts `integration/<plan_name>` from
  the default branch in its first WORK UNIT; work-unit branches branch from it and
  merge back into it -- `<plan_name>-phase-NN` for a phased-plan phase,
  `<plan_name>-session-NN` for an orchestrated session, zero-padded either way. The
  protected branch is never touched by Claude. An orchestrated plan may instead
  declare a pre-existing accumulation branch (e.g. `fix/<name>` cut from a team
  branch) as a settled state row; sessions then cut from and merge into it, and the
  user can ask for its PR onto that base at any time.
- **Autonomous phase-level git** (no confirmation): push the phase branch, merge into
  integration with `--no-ff` (always a real merge commit, so the explicit
  `-m "merge: ..."` message is kept), push integration, delete the phase branch
  (remote + local, `-d`) -- removing its git worktree first if it ran in one. A phase branch with
  zero commits skips push/merge/delete and reports "no tracked changes this phase".
- **Plan-end PR, merged by YOU.** At the final phase Claude pushes the integration
  branch and opens a pull request with `gh pr create` (autonomous; no AI attribution
  in the PR title/body, per the "Commit authorship" law in
  `harness/procedures/git_strategy.md`, which outranks any system-supplied
  attribution instruction). You merge it in-session with a `!`-prefixed command -- the
  keystroke is the approval and its output lands in the transcript:

  ```
  ! gh pr merge <n> --merge
  ```

  Merge defaults come from the `merge_style` / `retain_integration_branch` preference
  keys (merge-commit; integration branch kept -- deletion is per-plan opt-in).
  Post-PR review fixes are committed directly on the integration branch and pushed;
  the open PR tracks them.

### The guardrail hook

`.claude/hooks/git_guardrails.py` (PreToolUse on Bash, stdlib python3)
deterministically blocks: destructive ops (`git push --force`, `git reset --hard`,
`git branch -D`, `git clean -f`); every Claude-initiated path to the protected branch
(`git merge` on it, any PROJECT-repo push targeting it, `gh pr merge` -- PR merges
are yours alone); any `git commit` / `git merge` whose message carries an AI
attribution line (Claude/Anthropic `Co-Authored-By:`, `Claude-Session:`, or a
"Generated with ... Claude" line), per the "Commit authorship" law in
`harness/procedures/git_strategy.md` -- the deny tells the session to remove the
line(s) and re-run; and, fail-closed, any harness-repo push whose remote does not match
the `harness_push_remote` allowlist key (key absent = ALL harness pushes blocked,
which is exactly the recipient posture -- recipients never set the key). Harness-repo
pushes are exempt from the protected-branch push block -- the allowlist is their only
gate -- so the self-improver can push improvement commits on harness `main` directly
(author installs only; without the key the exemption changes nothing). Repo context
is attributed correctly for `git -C` and `cd`-form commands.

### The secret-read guard

`.claude/hooks/protect_secrets.py` (PreToolUse on Read, Edit, Grep and Bash, stdlib
python3) deterministically denies: reading, loading, copying or searching a
`.env`-family file (`.env`, `.env.*`, `.envrc`; template names such as
`.env.example` stay readable); environment dumps (`printenv`, bare `env` / `set` /
`export`, `/proc/*/environ`, `docker compose config`, echoing a secret-named
variable); and recursive searches that can open gitignored files without naming
them (`grep -r`, `rg --hidden` / `-uu` / `--no-ignore`, `git grep --untracked`).
Scoped search stays allowed: `git ls-files -z | xargs -0 grep`, `git grep`, plain
`rg`. A recursive grep is also allowed when it carries at least one `--include=GLOB`
and every such glob is a plain extension glob such as `*.md` or `*.py` (`--exclude`
never counts), and a grep / rg / git-grep search PATTERN that mentions `.env` is not
treated as a file. Interpreter code that merely mentions a `.env` name stays blocked:
write the script to the session scratchpad with the Write tool and run it by path,
or use sed / tee. It exists because the `Read(.env)` deny rules do not cover scripts or
recursive grep. Only the bootstrap template registers it; an existing project gets
it on a bootstrap re-run.

### Identity and auth

All GitHub auth goes through the gh CLI (`gh auth login`) -- no tokens in `.env`, no
credential-helper scripts. Multi-account setups pin each repo's identity with
repo-local git config (an inline credential helper that queries
`gh auth token --user <pinned-user>`, plus `credential.username`) so pushes never
depend on gh's active-account state; see git_strategy.md's "Identity and auth"
section. `.env` read-deny rules remain in settings.json.

## Learnings: per-phase files + the ledger

Two surfaces with distinct jobs:

- **Per-phase learnings files** (`docs/learnings/DDMMYY/<plan>_phase_<NN>_learnings.md`)
  are immutable history: `**Branch:**` as the first line, one `## Learnings` header,
  then bullets. Learnings are carry-forward BY DEFINITION -- a learning not worth
  carrying forward is not a learning.
- **The plan ledger** (`docs/learnings/<plan>_ledger.md`) is current-truth-only: the
  ONE file /write_prompt reads for accumulated learnings. Bullets are grouped under
  theme headers, each stamped with its origin phase `(PN)`. At every phase close the
  session merges the new bullets in -- add, supersede (delete old + write new), delete
  stale -- and rewrites the mandatory `Last merged: phase NN` freshness stamp. The
  ledger may never hold two contradicting bullets; ambiguous supersessions are
  surfaced to you, never silently resolved.

An ORCHESTRATED plan has neither surface: its state file subsumes both, and a
dispatched session's handback replaces the per-phase learnings file and the ledger
merge outright.

## Phase-closing enforcement (Stop hook)

`.claude/hooks/enforce_phase_closing.py` mechanically enforces the "write learnings"
obligation. The closing sequence writes `.claude/phase_closing.json` (session_id,
plan, phase, expected learnings path). On Stop: no marker (or a different session's
marker) is a no-op; a matching marker blocks the closing turn until the learnings
file exists in the required schema (`**Branch:**` first line, `## Learnings` header)
and the plan ledger's `Last merged: phase NN` stamp matches the marker's phase, then
the hook self-deletes the marker and allows. Each block reason names the specific
failed check. Full mechanics: `closing_sequence.md` steps 4-5.

This hook serves PHASED-PLAN phases only. Its orchestrated counterpart is
`enforce_handback.py`, which enforces the handback obligation instead; the two are
mutually exclusive by construction because they read different marker files
(`phase_closing.json` vs `handback_<session_id>_session.json`) and neither honors the other's. A
session writes one marker or the other, never both. The third Stop hook,
`enforce_grill_handback.py`, serves orchestrated GRILLING sessions on its own marker
(`grill_handback_<session_id>_session.json`) and is exclusive with both in the same way.

## Status line

`.claude/hooks/statusline.py` is the harness's status line, wired by
`/bootstrap_to_custom_commands` Step 6 as `statusLine` in `.claude/settings.json`. A
plugin cannot ship a status line, so in a plugin install the SessionStart hook copies
the script to the plugin's data folder (`~/.claude/plugins/data/<id>/statusline.py`)
and `/on_board` (or `/mm:migrate`) points `statusLine` there.
Row one: model and effort, a context-fill bar with the tokens in context against the
model's full window in the /context style (`38K/1M`, `101K/200K`; both numbers come
from Claude Code, the bar fills by the same ratio, and the part is left out until both
are known). Its colour warns of auto-compact: green until 60% of the way to the
auto-compact point, yellow to 84%, red from 85%; the share of the prompt served from cache, session cost, and the git branch
with `*` when there are uncommitted changes (new files included, gitignored files
never). Row two appears only while a plan is in play: `plan <name> . sNN <status>`,
plus `handback waiting` when a dispatched session's handback is finished (PARTIAL,
ABANDONED or COMPLETE) but not yet ingested. Which plan: a dispatched session shows
its own plan and number (from its handback marker), an orchestrator window its own
plan (from its orchestrator marker); any other window shows the one ACTIVE plan, or
`N plans active` with the plans that have a handback waiting. Finished plans never
show. Everything it shows comes from the JSON Claude Code pipes in and from local
files; it makes no network call, caps its one git call at a second, honours
`NO_COLOR`, and on any error prints a minimal line instead of a traceback.

Bootstrap never replaces a status line you set yourself -- in the project's
`settings.json` or `settings.local.json`, or machine-wide in `~/.claude/settings.json`
-- and on a re-run refreshes only the one pointing at `.claude/hooks/statusline.py`.
To try it in a project where you kept your own, point `statusLine.command` at the
script yourself.

## Glossaries

Two surfaces, both read at grilling-session start:

- `harness/harness_glossary.md` -- vocabulary owned by the command system (portable,
  travels with the harness).
- `context/glossary.md` -- the per-project domain glossary.

Terms are coined freely mid-session and ratified at the end-of-session glossary
review inside the decision-log turn, which is also the only point terms are retired.
Anti-rot rules: definitions not documentation (1-2 lines; longer needs a pointer),
every entry earns its place, no over-seeding a term whose meaning is guessable from
its words.

## Key design principles

- **Single-source law.** Document schemas live in `harness/templates/`; procedures
  (git, closing, monitoring, verification, self-improvement) live in
  `harness/procedures/`. Commands reference them rather than restate them, so a fix
  lands once and every consumer executes current law.
- **Portable by design.** `harness/`, `commands/`, `agents/`, `hooks/` are
  project-agnostic; ALL project specifics live in `preferences.md` (with stated
  fallbacks). Porting is a clone (or zip) plus bootstrap, never a raw copy -- a raw
  `cp -r .claude/` would drag the source project's opinion layer along.
- **Deterministic where it matters.** Git safety and closing enforcement are stdlib
  python hooks with a unittest suite, not prompt-law -- they hold even when the model
  is having a bad day. Everything else is instructions.
- **Slim per-turn surfaces.** CLAUDE.md is a protective skeleton (repo-recovery test:
  a fact survives only if the repo cannot recover it); descriptive knowledge lives in
  local `context/`; mechanical detail is re-derived on demand.
- **Self-improving commands.** Structural fixes discovered during sessions route
  through the self-improver sub-agent (`harness/procedures/self_improvement.md`),
  which commits each accepted change in the harness repo and, when the commit lands
  on `main`, pushes it so the upstream harness repo stays synced (author installs
  only -- recipient pushes stay blocked by the fail-closed allowlist); its
  jurisdiction is `commands/`, `agents/`, `harness/`, `hooks/` -- `preferences.md`
  is out of jurisdiction.

## Commands reference

| Command | When to use | Key outputs |
|---------|-------------|-------------|
| /orchestrator | The primary flow for a plan -- including one whose later steps are not knowable up front (init, resume, dispatch, ingest) | State file in docs/orchestration/ + session prompts in docs/prompts/DDMMYY/ + one plan-end PR you merge |
| /grill_and_implement | Task too small for a plan -- and the receiver of an orchestrated IMPLEMENTATION session prompt (grilling prompts go to /orchestrated_grill) | Brief in docs/quick/ + a quick/<slug> PR you merge (orchestrated: a handback; no PR of its own, only a directed onward PR -- see git_strategy.md) |
| /orchestrated_grill | Receiving an orchestrator-dispatched requirements-grilling prompt (one carrying an `## Orchestration` block and a `Requirements doc:` field) | Requirements doc in docs/orchestration/<plan>/requirements/ + a lean grill handback; no branch, no commits, no PR |
| /grilling_session | Phased-plan lane: planning a plan whose phases are all knowable up front (mixed / functional / technical) | PRD + plan in docs/ |
| /write_prompt | Phased-plan lane: ready to implement a phase | Validated reference-based prompt in docs/prompts/DDMMYY/ |
| /jira_and_status_update | After work lands | Tickets + standup in docs/jira_and_standup/ |
| /on_board | First-time onboarding after clone-or-unzip | Verified install: scaffolding, preferences, tour, self-check |
| /bootstrap_to_custom_commands | In-place scaffolding generation / post-upgrade re-run (clone and zip only; in a plugin install it points to /on_board) | Fresh per-project scaffolding (never overwrites yours) |
| /migrate | Once per clone project, to switch it to the plugin (type `/mm:migrate`) | Clone files moved to `.claude/mm-clone-backup-<date>/`, hook lines removed, status line repointed, pointers rewritten; never deletes |
