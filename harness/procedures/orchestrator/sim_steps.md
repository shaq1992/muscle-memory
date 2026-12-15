<!-- Moved word for word from commands/orchestrator.md "Step 9 -- INGEST a handback". Read on demand; the core keeps a one-line pointer here. -->

**Linking mode first.** Run `sim.py agreement --notice` and print its line, if
any, verbatim. "linking is automatic" means the user has flipped `auto_link`
on: (a) runs in its automatic form. A line saying the bar is met is the notice
that linking CAN go automatic; only the user's word runs
`sim.py set auto_link on`. No line: (a) runs as written.

a. **Links, in ONE AskUserQuestion batch**, one question per observation this
   ingest appended (the script's summary names each `L<n>`; on the grill lane,
   the lines copied by hand). From the notebook's `NOTEBOOK.md`, propose one
   existing P-ID or a new problem (a one-line root-cause hypothesis plus its
   tags) first and recommended, then the next-best problem and "leave
   unlinked". A session may only suggest a P-ID; the user decides. Over four
   observations, the batch runs as consecutive calls. Write each confirmed link
   with `sim.py append link --record '<json>'`: `observation` (`project` = the
   project directory's name, `ref` = `docs/observations.md:L<n>`, `date` = the
   line's date), `problem`, `proposed` (the proposed P-ID, or `new`),
   `proposed_by: "orchestrator"`, `verdict` (`accepted` when the user took the
   proposal, else `changed`), `date` (today). A confirmed new problem is
   `"problem": "new"` plus `new_problem` (`hypothesis`, `opened` today,
   `opened_by: "user"`, `project`, `tags`): one write opens it with its link.
   "Leave unlinked" writes nothing. A link on a held problem reopens it.
   **Automatic form** (flag on): an observation whose best proposal is an
   EXISTING P-ID is linked without asking, with `verdict: "auto"` and
   `proposed_by: "orchestrator"`, and listed in the reply as one line
   (`SIM auto-linked L<n> -> P-NNNN; say so to undo`). A new problem or
   "leave unlinked" still goes in the batch. When the user says an auto link
   is wrong, `sim.py append unlink --record '<json>'` (`observation`
   `project` and `ref`, `reason`, `date` today, `by: "user"`) undoes it and
   withdraws any recurrence it caused; then ask the batch question for that
   observation, with the wrong P-ID as the proposal.
b. **Count the session, after its links** (the session's own observations come
   before its "no recurrence" count): `sim.py verdict --project <project
   directory name> --plan <plan_name> --session <NN> --kind implement|grill
   --started <the date in its ## Dispatched row>`. A repeat is a no-op; a
   dispatched session an earlier ingest missed is counted the same way.
c. **Report verdict changes in ONE line**, from what sim.py printed
   (`P-0012 attempt 3: recurred`, `held`, `reopened`), or `SIM: no verdict
   changes`.
d. **Push once, after the last write.** sim.py pulls fast-forward-only before
   each call, commits after each write and never pushes: run
   `git -C <notebook> push origin <its branch>` as its own Bash call. A rejected
   push (the improver pushed first) is reported verbatim and NOT retried; the
   records stay committed locally. Give the user the next command,
   `git -C <notebook> fetch origin && git -C <notebook> log --oneline HEAD...@{u}`.
   Every record carries a global seq, so the local records must be re-appended
   on top of origin, and that is the user's call.
