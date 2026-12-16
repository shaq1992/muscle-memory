<!-- Moved word for word from commands/orchestrator.md "Step 3 -- INIT (no state file exists)". Read on demand; the core keeps a one-line pointer here. -->

Ask a short grilling, HARD-CAPPED at FIVE questions, targeting exactly four
things:

1. the objective;
2. its acceptance criteria;
3. any pinned invariants and gates already known;
4. the first committed session.

Those four are the targets because they are the only fields with no other
source. Acceptance criteria in particular cannot be recovered later: once a
result is visible, a criterion can no longer be stated without being fitted to
it, and a plan whose criteria are fitted to its results can never fail.

**The cap is a ceiling, not a quota.** Stop asking the moment those four are
pinned. One question is a fine init. Asking a fifth question because four have
been asked is the failure this sentence exists to prevent.

Then write the state file per ${MM_HOME:-.claude}/harness/templates/state_schema.md, before
replying:

- `## Objective` carries the objective and the acceptance criteria as stated.
- `## Established` starts NEARLY EMPTY -- only the invariants and gates the user
  actually named. Do not seed it with plausible-sounding rows.
- `## Open` is seeded ONLY from uncertainties the five questions surfaced. It is
  not a phase list under another name.
- `## Next` carries the one committed session, fully specified.
- `## Maybe` may be empty, and usually should be at init.
- `## Dispatched` is empty until the first dispatch.
- `## Orchestrator log` seeds its two required lines: `- Incarnations: 1` and
  `- Next row ID: E001`, plus the code-review line
  `- Last code review: none; sessions since: 0` (Step 9 "Code review cadence").
