<!-- Moved word for word from commands/orchestrator.md "Step 7 -- DISPATCH". Read on demand; the core keeps a one-line pointer here. -->

   **The requirements-grilling lane (`--command orchestrated_grill`).** Passed
   ONLY when the user asks for a grilling session -- a session whose product is
   a requirements doc, not code; never on the orchestrator's own judgement. In
   this lane the assembler inserts the bare `/orchestrated_grill` line (same
   placement and same fail-closed rule for a body invoking a different
   command), and the task body carries NO TDD-posture stamp -- the assembler
   REJECTS one, because a grilling session implements nothing. The block gains
   one bare-value field, `Requirements doc:`, defaulting to
   `docs/orchestration/<plan_name>/requirements/<NN>.md`; pass
   `--requirements-doc <path>` only to override that default (it fails closed
   in any other lane). The one-stamp rule and the `/grill_and_implement`
   insertion described in this step apply to the DEFAULT lane only. The lean
   handback and requirements doc the session writes are defined in
   ${MM_HOME:-.claude}/harness/templates/grill_handback_schema.md, not restated here.
