<!-- Moved word for word from commands/orchestrator.md "Step 10a -- GARBAGE COLLECTION (user-gated; never auto-runs)". Read on demand; the core keeps a one-line pointer here. -->

On that word:

1. **Derive the archive path fresh** with Bash -- never a date from memory:
   `docs/orchestration/<plan_name>_state_archive_$(date +%d%m%y).md`.
2. **Invoke the garbage_collector sub-agent** (`agents/garbage_collector.md`; `garbage_collector`, or `mm:garbage_collector` in a plugin install),
   handing it the plan name, the state file path, the archive path just
   derived, and the dated archives and retained handbacks to read. The agent
   is PROPOSE-ONLY: it returns RETIRE / CONDENSE / PROMOTE batches keyed on
   E-IDs, pre-formatted in the state table shape with their
   "replaces <IDs>; archive: <path>" markers, and writes nothing outside its
   scratchpad. Its judgement rules live in its own file, per the doctrine
   that each rule lives with the actor who can violate it.
3. **Snapshot BEFORE applying.** Copy the state file VERBATIM to the archive
   path. The archive is the recoverable copy of every row a batch touches; no
   batch is applied before the snapshot exists.
4. **Gate EACH batch with the user** -- batch by batch, never one bulk okay.
   A PROMOTE batch is doubly explicit: promotion of a row to CLAUDE.md is a
   user-gated, surgical move, never bulk, and on apply the promoted row is
   RETIRED from `## Established` in the same batch so CLAUDE.md becomes the
   fact's single home. (Accepted cost, decided at session 04: the dispatch
   assembler can no longer hand that row by E-ID; dispatched sessions see it
   through CLAUDE.md instead.)
5. **Apply approved batches as row-level edits** -- the orchestrator's own pen,
   never `ingest_handback.py`, whose input is a handback. A condensed row's ID
   is stamped from the `Next row ID` counter and the counter advanced in the
   same write; replaced and retired rows are HARD-DELETED -- IDs never reused,
   the archive is the durable trail. Before transcribing any batch row into
   the state file, verify its cell text carries no literal pipe character --
   substitute a slash or the word "or" -- per the no-pipe law in
   ${MM_HOME:-.claude}/harness/templates/state_schema.md's Established section: this
   path bypasses `ingest_handback.py`'s fail-closed check, so the
   transcription step is the last guard. A batch the user declines is dropped
   without residue.
6. **Record the trim** in `## Orchestrator log`: date, batches applied, archive
   path (write-through trigger (d)).
