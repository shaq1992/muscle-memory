<!-- Moved word for word from commands/orchestrator.md "Step 12 -- PLAN END". Read on demand; the core keeps a one-line pointer here. -->

There is no `is_final_phase` analogue under progressive disclosure -- by
construction nothing knows in advance which session is the last. The ONLY signal
is the user's declaration that the plan is done.

**Accumulation-branch PR before plan end.** When the plan declares a non-default
accumulation branch, the user may ask for a PR at ANY time. On that ask: run
git_strategy.md's active-account check, push the accumulation branch, open a PR
from it onto the base named in its settled row (never the protected branch unless
that IS the base) using the same title/body convention, and record the PR link in
`## Orchestrator log`. If a session's directed onward PR already targets that base
(git_strategy.md Plan-end PR flow step 1), open no second PR; record that PR's link
(and whether it is merged) instead. The plan does NOT end and the header `Status:` is
unchanged. The user merges; the orchestrator never runs `gh pr merge`.

On the user's declaration that the plan is done:

Before item 1, **the leftover code review.** After `git fetch origin`, if
`origin/<accumulation branch>` has commits past the `- Last code review:`
commit (or the line reads `none`), run the review on that range exactly as
Step 9 "Code review cadence" items 2-3 say, then WAIT for its findings: the
PR body depends on them. Report them to the user, who decides per finding:
fix it in one more session, or list it. The PR body then lists every finding
in this plan's code-review reports that no log note marks fixed, per the PR
body rule in ${MM_HOME:-.claude}/harness/procedures/git_strategy.md.

1. Push the accumulation branch and open the pull request onto its base per the
   plan-end PR flow in ${MM_HOME:-.claude}/harness/procedures/git_strategy.md -- including its
   active-account check and its title/body convention. Nothing about that flow
   is special-cased here: per its step 1, if a session's directed onward PR already
   targets that base, open no second PR; item 2 records that PR's link (and whether it
   is merged) instead.
2. Record the PR link in the state file.
3. Set the header `Status:` -- the PLAN-level status, owned by
   ${MM_HOME:-.claude}/harness/templates/state_schema.md -- to its terminal value per that
   schema.
4. The USER merges. The orchestrator never runs `gh pr merge`.
5. **With SIM on, land the attempts once the user says the merge is done.** An
   improver commit on a plan branch was recorded `accepted, not landed`; its
   count toward held starts only at the merge. Fetch the harness repo, then run
   `sim.py land --repo <harness repo> --ref origin/<its default branch>` (it
   lands only attempts whose commits all reached that branch; a repeat is a
   no-op), print its lines, and push the notebook as in Step 9 (d).

If the user withholds the merge, the plan still ends: the accumulation branch and
the open PR are its durable artifacts, and the state file still carries its
terminal status so a later resume does not re-dispatch against finished work.
