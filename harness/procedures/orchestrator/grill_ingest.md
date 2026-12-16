<!-- Moved word for word from commands/orchestrator.md "Step 9 -- INGEST a handback". Read on demand; the core keeps a one-line pointer here. -->

**Grill handbacks are ingested MANUALLY.** A handback from a requirements-
grilling session follows ${MM_HOME:-.claude}/harness/templates/grill_handback_schema.md,
not the sibling schema, and everything below about the script does NOT apply
to it: NEVER run `ingest_handback.py` on a grill handback. Instead, before
replying (write-through trigger (a)):

- **Read the lean handback whole** -- it is short by design -- EXCEPT the read
  receipt, which is still never read back; for its verdict run
  `python3 hooks/enforce_handback.py --check-receipt <handback_path>` (or the
  equivalent) and read only its OK/FAIL line.
- **Author any state rows yourself**, under the write-through triggers, from
  the requirements doc -- never by transcribing the handback's
  `## For the orchestrator` suggestions, which are advisory (state wins).
- **Copy each `## Structural observations` line** to `docs/observations.md`
  by hand, in the fixed dated shape of the sibling handback schema; append
  only.
- **Update the `## Dispatched` row per the handback's `Status`**, exactly as
  action 4 below describes, and refill or empty `## Next` per action 5.
- **An `OPEN` stub means "died, or still grilling"** -- the same rule as
  for an implementation session above -- so ASK THE USER which, never infer a
  death from the status alone.

**The requirements doc is read FREELY.** The orchestrator is ALLOWED and
ENCOURAGED to read a grilling session's requirements doc -- in full or in
pieces, as often as it needs. This is the DELIBERATE EXCEPTION to the
read-only-the-summary discipline below (a user decision): the doc IS the
content the orchestrator must turn into rows and dispatches, so economising
on it would make the lean index a second author of facts the doc states.
