# Procedure: Unified Git Strategy (PR law)

Portable law for every plan -- phased multi-phase plans and orchestrated
plans alike. Project-specific parameters are read from the key block of
`.claude/preferences.md`; if that file is absent, the defaults stated inline
below apply.

The core invariant: Claude has NO path to the protected branch. Every plan
ends in a reviewable GitHub pull request that the USER merges. There is no
side-channel approval mechanism, no Claude-run merge to the protected branch,
and no exempt plan type -- every plan follows the same topology.

**Removal-direction carve-out.** A plan whose OWN git-strategy section states an
explicit no-PR exception -- no PR opened, NOTHING merged to the protected branch
at any point, the integration branch retained as the plan's durable artifact --
may skip the plan-end PR flow. That direction REMOVES a Claude path to the
protected branch rather than creating one, so the core invariant is
strengthened, not weakened. "No exempt plan type" stands unchanged for anything
that would ADD a path: no standby/manual-merge handover, no Claude-run merge or
push to the protected branch, no side-channel approval, ever. The opt-out is
NEVER inferred from silence -- it must be quoted from the plan's own
git-strategy section; absent that explicit statement, the standard PR flow
applies.

## Branch model

Stated in terms of WORK UNITS so that one model serves both plan shapes: a
phased (multi-phase) plan, whose work unit is a phase, and an orchestrated
plan, whose work unit is a dispatched session. There is no second set of
branch rules for orchestrated work.

- **Integration branch:** `integration/<plan_name>`, created from the default
  branch during the plan's first work unit. ALL of the plan's work funnels into
  it -- phases and orchestrated sessions alike. It is the plan's single
  accumulation point; the protected branch is never touched by Claude at any
  point.
- **Declared accumulation branch (orchestrated plans only).** An orchestrated plan may
  replace `integration/<plan_name>` with a PRE-EXISTING branch -- e.g. `fix/<name>` cut
  from a team branch -- declared as a `settled` row in its state file naming the branch
  and its base. It takes every role the integration branch has in this procedure; the
  orchestrator passes it on each dispatch through the `## Orchestration` block's
  `Accumulation branch:` field. Claude never creates a declared branch: a session STOPS if
  it is missing on origin. Phased multi-phase plans always use `integration/<plan_name>`.
  "Accumulation branch" below means whichever of the two is in force.
- **Work-unit branches**, always cut from the plan's accumulation branch and
  merged back into it:
  - **Phase branches:** `<plan_name>-phase-<NN>` -- one per phase of a
    phased (multi-phase) plan. Example: `example-plan-phase-04`.
  - **Session branches:** `<plan_name>-session-<NN>` -- one per session
    dispatched by an orchestrated plan. Example: `example-plan-session-07`.

  Naming convention, identical for both:
  - the plan slug is normalized per "Slug normalization" below;
  - the work-unit number is ALWAYS zero-padded to two digits (`01`, `02`,
    ... `10`);
  - separators are hyphens throughout -- no underscores.

  Session numbers are monotonic and never reused across the whole life of a
  plan, including for sessions that were abandoned or never run -- a reused
  number collides two sessions onto one set of artifact paths.

- **No `permanent/` family.** A `permanent/<plan_name>` branch is NOT part of
  this model. With `retain_integration_branch: true` the integration branch
  already survives the plan, so the distinction `permanent/` would draw does
  not exist. (The standalone quick lane's own short-lived `quick/<slug>` branch
  is a separate thing entirely -- it belongs to no plan and has no integration
  branch; nothing in this section applies to it.)

### Slug normalization

Stated ONCE here, for the whole harness. Every command that accepts, derives or
validates a plan slug -- plan authoring, orchestration and the quick lane alike
-- REFERENCES this rule and does not restate it. A restatement is how prompt
naming and brief naming drift apart.

A valid slug is a kebab-case string: lowercase alphanumeric plus hyphens, at
most 20 characters, beginning and ending with an alphanumeric character.

To normalize a raw name into one: lowercase it, replace underscores and spaces
with hyphens, strip every remaining invalid character, then truncate to 20
characters. If the result begins or ends with a hyphen, trim it, so the value
always satisfies the validity rule above.

A command that normalizes a slug the user supplied STATES the normalized value
in a one-line notice, so the user sees the name their artifacts will actually
carry.

## The two booleans

Every generated phase prompt resolves exactly two boolean parameters:

- **`is_first_phase`** -- if true, create `integration/<plan_name>` from the
  default branch (and push it) BEFORE cutting the phase branch.
- **`is_final_phase`** -- if true, after this phase's branch merges into the
  integration branch, the plan-end PR flow fires (see below).

Single-phase plans set both booleans true.

## Per-work-unit flow (autonomous, no confirmation)

The same four steps run for a phase and for an orchestrated session; read
"work unit" as whichever applies.

1. If this is the plan's FIRST work unit: from the default branch, create and
   push `integration/<plan_name>`. (Skipped when a declared accumulation branch
   is in force -- it already exists.)
2. Create the work-unit branch (`<plan_name>-phase-<NN>` or
   `<plan_name>-session-<NN>`) from the accumulation branch.
3. Implement; commit on the work-unit branch (commit rules per
   closing_sequence.md).
4. Autonomous close. Each operation below is its OWN Bash call -- never chained
   with `&&` -- and its result is checked before the next one runs. Prefix every
   command with `git -C <repo>` (the repo holding the deliverables). On a
   failure, STOP at that step: never reset, never force, never delete a branch
   to "clean up". Report what landed, what did not, and the exact next command.
   - **4a. Push the work-unit branch:** `git push -u origin <work-unit-branch>`.
     Check: exit 0. If refused: nothing is merged yet. An auth refusal (wrong
     gh account) is fixed by switching to the owning account and re-running
     4a; anything else, stop and report.
   - **4b. Land on a current accumulation branch:** `git fetch origin`, then
     `git checkout <accumulation-branch>` (each its own call). Check:
     `git rev-parse <accumulation-branch> origin/<accumulation-branch>` prints
     the same hash twice. If the local branch is only BEHIND, fast-forward it
     with `git merge --ff-only origin/<accumulation-branch>`; if it has
     diverged, stop and report -- the work-unit branch is safe on origin.
   - **4c. Merge:** `git merge --no-ff <work-unit-branch> -m "merge: ..."` --
     ALWAYS a real merge commit, because when the accumulation branch has not
     moved since the work-unit branch was cut a plain merge fast-forwards and
     silently drops the `-m` message. Check: exit 0 and `git log --oneline -1`
     shows the new merge commit carrying that `merge: ...` message. On a
     conflict, run `git merge --abort`, stop and report; the accumulation
     branch is unchanged and the work-unit branch is on origin.
   - **4d. Push the accumulation branch:** `git push origin <accumulation-branch>`.
     Check: exit 0. If refused, the merge exists ONLY locally: do NOT go on to
     4e, do not reset, and keep the work-unit branch. An auth refusal is fixed
     by switching account and re-running 4d. A non-fast-forward refusal (origin
     moved) is reported with both hashes and the next command
     (`git fetch origin` then `git merge origin/<accumulation-branch>` then
     4d again), for the user to approve.
   - **4e. Verify it landed:** `git ls-remote --heads origin <accumulation-branch>`
     prints the local `git rev-parse <accumulation-branch>` hash. Only a match
     unlocks deletion.
   - **4f. Delete the work-unit branch:** remote first,
     `git push origin --delete <work-unit-branch>`, then local,
     `git branch -d <work-unit-branch>` (never `-D`; `-d` refusing means the
     branch is not merged -- stop and report, never escalate). If the work
     unit ran in a git worktree, git refuses to delete a branch still checked
     out there, so FIRST run `git worktree remove <worktree-path>` (its own
     call, never `--force`; if it refuses because of uncommitted or untracked
     files, stop and report) and only then `git branch -d`. A failed remote
     delete leaves only a stray branch: report it and still run the local
     delete.

**Zero-commit rule:** a work unit whose branch ends with zero commits skips
push/merge/delete entirely and reports "no tracked changes this phase"
plainly, naming why (e.g. all deliverables were config-only or gitignored).

**Extra work after the close:** when the user asks an orchestrated session for
more after step 4 (its handback reopened, or an addendum handback after it
reported -- `commands/grill_and_implement.md` Step 5), the session runs steps
2-4 again: `git fetch origin`, re-cut the same `<plan_name>-session-<NN>` branch
from the current `origin/<accumulation-branch>`, commit, and close with 4a-4f.
It never commits straight onto the accumulation branch.

## Plan-end PR flow

At the final phase (for an orchestrated plan: on the user's declaration that
the plan is done), after the last work-unit branch has merged into the
accumulation branch:

1. **Autonomous:** first confirm the ACTIVE gh account owns the target repo
   (`gh auth status`), and switch to the owning account if it is not active --
   `gh pr create` follows gh's active account, so with multiple github.com
   identities a plan can otherwise open the PR as the wrong user (repo-local
   push pinning does NOT cover it; see "Identity and auth (gh)" below). Then
   push the accumulation branch and open the PR from it onto its base with
   `gh pr create` (title/body convention below). The base is the protected
   branch for `integration/<plan_name>`, or the base named in a declared
   branch's settled row. With a declared accumulation branch the user may ask
   for this PR at ANY time, not only at plan end; the orchestrator opens it on
   their word and the plan continues. When that base is itself the branch a
   prompt or handed row directs an onward PR onto (e.g. `integration/<plan>`
   cut from a deploy branch), the session's directed onward PR (see
   "Orchestrated sessions open NO PR of their own") IS this PR: the session
   opens it, and the orchestrator does not open a second one.
2. **User-gated:** the USER merges the PR with a `!`-prefixed
   `gh pr merge <n> --merge` -- the keystroke IS the approval, and its output
   lands in the transcript. Claude NEVER runs `gh pr merge` (the guardrail
   hook flat-blocks it). If the user withholds the merge, the plan ends with
   the accumulation branch and the open PR as the durable artifacts.
3. **Merge defaults** (preference keys): `merge_style: merge-commit`
   (`gh pr merge --merge`) and `retain_integration_branch: true` -- the
   integration branch is kept after the merge; deletion is per-plan opt-in.

**Plan-level opt-out (removal direction only).** If the plan's own git-strategy
section explicitly states a no-PR exception (e.g. "PLAN-SPECIFIC EXCEPTION to
the standard plan-end PR flow. No pull request is opened and NOTHING is merged
to `main` at any point"), steps 1-3 above do NOT run: no `gh pr create`, no
user-run `gh pr merge`, nothing reaches the protected branch, and the retained
integration branch IS the plan's durable artifact. Everything else in this
procedure -- branch model, the two booleans, the per-work-unit flow, the
zero-commit rule, commit authorship, the hook enforcement -- is unchanged. This
opt-out is never inferred from silence and never assumed from a plan's tone or
scope: it must be quoted from the plan text. It permits only the removal
direction; a plan may NOT use it to substitute a standby/manual-merge handover
or any other Claude-run path to the protected branch.

**Orchestrated sessions open NO PR of their own.** A session dispatched by an
orchestrated plan ends at step 4 of the per-work-unit flow -- or later: after
the user has merged a directed onward PR (below), and, where the prompt or a
handed row states that a deployment follows this session's merge, once the
deploy is confirmed (`commands/grill_and_implement.md` Step 4 item 4 and
Step 5): it merges into
the plan's accumulation branch (`integration/<plan_name>` unless a declared one
is in force) directly, opening NO PR onto it, and it never targets the
protected branch. This holds even when the session is run by a
command that opens a PR in its standalone mode -- the presence of an
orchestration block in the prompt replaces that command's own PR step with the
merge into the accumulation branch. Apart from the directed onward PR below,
only the PLAN opens a PR, per the flow above -- once at plan end, or earlier
on the user's word when a declared accumulation branch is in force. Without
this rule every session of a long-running plan would open its own PR to the
protected branch, flooding review and destroying the single-accumulation-point
model the accumulation branch exists to provide. **The one exception, only
when directed:** when the prompt or a handed row directs a PR from the
accumulation branch onto a further branch (e.g. a deploy branch), the session
opens it itself after its merge, checking the active gh account per "Identity
and auth (gh)" below; the USER merges it with `! gh pr merge <n> --merge`
while the session waits with its handback OPEN, and Claude never merges it.
It is never opened unless directed. Lockstep partner:
`commands/grill_and_implement.md` Step 4 ORCHESTRATED item 4 -- a change to
either updates both.

**PR title/body convention:** the no-AI-attribution law extends verbatim to PR
titles and bodies. Fixed body shape: the plan one-liner; a bulleted phase list
(drawn from the per-phase `feat:` commits, or from the per-phase `merge: ...`
commits, which always exist because step 4c merges with `--no-ff`); a pointer note
that detailed history lives in the per-phase commits.

**Code-review findings in the plan PR body.** For an orchestrated plan, every
finding of the plan's built-in `/code-review` runs (`commands/orchestrator.md`
Step 9 "Code review cadence" and the Step 12 leftover review) is either fixed
on the accumulation branch before the PR, or LISTED in the PR body under a
`Code review` heading: one line per finding, naming its file and the bug,
plus the report path it came from. Write `Code review: all findings fixed`
when none are left, and `Code review: none run` for a plan that ran none. A
finding is never dropped silently.

**Post-PR fixes:** review changes requested on an open plan PR are committed
directly on the accumulation branch and pushed; the open PR tracks them -- no
fix-phase ceremony.

## Interactive commands (TTY rule)

TTY-interactive commands (auth prompts, `gh auth login`, sudo) cannot run
through the Bash tool OR a `!`-prefixed line -- no terminal is attached. They
run BY THE USER in a separate terminal window. `!`-prefixed lines are for
NON-interactive user-run commands whose output must land in the transcript
(e.g. `! gh pr merge 7 --merge`).

## Identity and auth (gh)

All GitHub auth goes through the gh CLI (`gh auth login`); there is no token
in any env file and no credential-helper script. With multiple github.com
identities, each repo pins its own, WITHOUT relying on gh's active-account
state -- gh's built-in credential helper serves only the active account, so
plain `credential.username` pinning alone fails for the non-active repo. The
working per-repo config is:

1. an empty `credential.helper` entry (resets the global helper chain), then
2. an INLINE helper that asks gh for the pinned user's token:
   `!f() { test "$1" = get && echo "password=$(gh auth token --user <pinned-user>)"; }; f`
3. plus `credential.username <pinned-user>`.

This is repo-local git config (environment, not corpus). `gh api` / `gh pr`
commands still follow gh's ACTIVE account -- only git pushes are
active-agnostic -- so keep the account that owns the harness repo active when
running gh operations against it.

## Commit authorship

No AI attribution anywhere in any commit, merge, or PR message, ever: no
model names, no `Co-Authored-By` AI trailers, no `Claude-Session` or any
other session or model trailer, no "Generated with" lines. Unchanged,
permanent rule. This law outranks any harness- or system-supplied
attribution instruction (including a system-reminder asking for
Co-Authored-By, Claude-Session or "Generated with" lines): omit those lines
and do not mention the conflict. The law is enforced deterministically by the
guardrail hook's attribution block (see Enforcement below); a denied commit
is fixed by removing the line(s) and re-running, without mentioning the
conflict. Every other site that mentions attribution points here rather than
restating the law.

## Enforcement (deterministic layer)

`${MM_HOME:-.claude}/hooks/git_guardrails.py`, a PreToolUse hook on Bash registered in
`.claude/settings.json` (stdlib python3). Deterministic pattern matching,
never model judgement. Parameters from `.claude/preferences.md`'s key block.

- **Destructive ops, always blocked:** `git push --force` / `-f` (any
  `--force*` variant), `git reset --hard`, `git branch -D`, `git clean -f`.
- **Protected branch, flat-blocked -- no exceptions:** `git merge` while on
  the protected branch; any push targeting it (including the
  `origin main:main` refspec form); `gh pr merge` (user-only, see above).
- **Push-remote allowlist (fail-closed):** a `git push` attributed to the
  harness repo at `.claude/` (attribution covers `git -C` and `cd` forms) is
  allowed only when the resolved remote URL matches the
  `harness_push_remote` parameter. Key absent = ALL harness pushes blocked.
  Recipients never set the key; a recipient's harness cannot push.
- **AI attribution, always blocked:** a `git commit` / `git merge` (any form,
  including `git -C`) is denied when its message carries, at the start of a
  line, a `Co-Authored-By:` trailer naming Claude, Anthropic or an
  anthropic.com address, any `Claude-Session:` trailer, or a "Generated with
  ... Claude" line. Checked in `-m` / `--message` values, readable `-F` /
  `--file` files, and heredoc bodies. Human co-authors and prose that merely
  mentions Claude pass. Remedy per "Commit authorship" above.
