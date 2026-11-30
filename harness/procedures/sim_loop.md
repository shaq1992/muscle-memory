# Procedure: The SIM Loop (the kit)

The project-agnostic shape of a self-improving loop with memory, after
Self-Improvement Memory (Yu et al., arXiv:2611.18856). Any loop that changes a
system in response to observed failures can adopt it: the harness's own
self-improvement is one instance, and a project's agent can be another. This
file is the shape only. The records live in
`harness/templates/sim_record_schema.md`, the only writer is
`harness/scripts/sim.py`, and the harness instance's steps live where they
run (pointers below). Nothing here is restated from those.

## The loop

1. **Notebook.** One notebook per domain: a directory (normally a private,
   data-only git repo) created by `sim.py init --domain <domain>`, holding
   append-only records and the rendered `NOTEBOOK.md`. It never holds
   personal data, and no model ever condenses it. Its thresholds are its own
   (`notebook.json`).
2. **Observe.** A failure is written down where it happens, as one
   observation with a stable reference (file and line). The observation
   names what went wrong, not why.
3. **Link to a problem.** Each observation is linked to a problem, which is
   one root-cause hypothesis with a stable `P-NNNN`, or it opens a new one.
   The proposer suggests and the user confirms, in one batch per intake. A
   merge is an alias record that needs the user's yes. Leaving an
   observation unlinked writes nothing. Once measured agreement meets the
   bar, the user may turn linking automatic: links to existing problems only,
   each one listed and undoable (an unlink record).
4. **Propose with a prediction.** A change cites the problem (its whole
   history is read first) and writes its prediction BEFORE the edit: the
   problem it should stop, a recurrence signature, the past observations it
   should have prevented, and what it might break. Predicted vs observed is
   evidence for the next proposer, never a score.
5. **Review.** A separate reviewer with its own context and no write tools
   judges the draft, its prediction and the problem's history: accept,
   revise (one round) or reject. A reject blocks the change unless the user
   overrides it in one word. Every attempt is recorded, rejected ones too.
6. **Land.** An attempt lands when its change reaches the system's main
   line. A change made on a side branch waits, with `landed` null, until a
   land record is written after the merge.
7. **Verdict by recurrence.** A landed attempt is under observation. It
   `recurred` at once when a confirmed link to its problem names a later
   observation. It `held` after `hold_after` counted units of exposure with
   no recurrence. Verdicts are derived by replaying the records, never set by
   hand, and a link after `held` reopens the problem.
8. **Fallback.** No notebook means today's loop, announced in one plain line
   at every touchpoint ("off", or "configured at <path> but missing"). It
   never blocks and never falls back silently.

## Adopting it in a domain

Decide, and write in the domain's own design, the following:

- **what an observation is** and where it is written (stable reference,
  closed tag vocabulary);
- **what a change is**, and which reviewer and regression check see it before
  it lands;
- **what "landed" means**: the event at which the change is live;
- **the unit of exposure** that counts toward `held`. The harness counts
  dispatched orchestrated sessions. `sim.py` counts sessions only (`sim.py
  verdict`), so a domain whose unit is something else (for example, cases it
  could affect) needs that counting added to `sim.py` before its build;
- **where the notebook lives**, which must suit the domain's data rules.

## The harness instance (pointers)

- Self-improver flow (notebook read, prediction, DRAFT and FINISH, the review
  hop): `harness/procedures/self_improvement.md`, `agents/self-improver.md`,
  `agents/sim-reviewer.md`.
- Ingest (links, the automatic-linking notice, session counting, verdict
  line, push): `commands/orchestrator.md` Step 9 "SIM steps"; observation
  closes and adds: Step 11; landing after the user's merge: Step 12.
- Discovery: the optional `sim_notebook` preferences key
  (`harness/templates/preferences_template.md`), checked by `sim.py locate`.
