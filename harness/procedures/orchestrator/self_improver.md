<!-- Moved word for word from commands/orchestrator.md "Step 11 -- Spawning the self-improver (the live improvement path)". Read on demand; the core keeps a one-line pointer here. -->

The PRIMARY way live harness improvements happen: the USER asks this
orchestrator session to spawn a self-improver -- targeting this command itself,
any other command, agent, or hook, or any harness procedure, template or
script. The retired `/orchestrator improve` subcommand's fresh-session
ceremony and `improve_session.json` concurrency marker are gone; the user's
ask is the whole gate.

1. **Runs ONLY on the user's ask.** The orchestrator never spawns a
   self-improver unbidden -- the same law as dispatch (Step 6). The ask IS the
   approval: when the user's request is specific enough to act on, spawn
   directly; when the orchestrator had to fill judgment gaps composing the
   brief, surface the brief and gate on the user's okay first.
2. **The brief and spawn follow
   ${MM_HOME:-.claude}/harness/procedures/self_improvement.md unchanged** -- one targeted
   change per invocation, surface the returned diff and drift warnings, and
   the one-level drift cascade. This step is a new CALLER of that procedure,
   exactly as the retired subcommand was; it does not modify it, extend it,
   or substitute its own version of any step.
3. **Targets: the self-improver's jurisdiction** -- `commands/`, `agents/`,
   `hooks/`, `harness/` -- including this orchestrator command itself.
   `.claude/preferences.md` stays out of jurisdiction, always.
4. **Observations-driven passes start from `docs/observations.md`.** When the
   user asks for a pass over accumulated observations, read the file, count
   the tags mechanically, and compose the brief from what is actually there.
   Handled items are dispositioned by APPENDED closing lines, never edits --
   the file is append-only. Once a pass lands (or the user rules an item
   wontfix, duplicate or not-structural), close each item it handled with
   ONE call per verdict:

   ```
   python3 ${MM_HOME:-.claude}/harness/scripts/close_observations.py \
     --observations docs/observations.md --plan <plan_name> \
     --session <NN or -> --refs <line>,<line> --verdict fixed \
     --note "<what landed, e.g. the commit hash>"
   ```

   With SIM on, a `fixed` close also names the attempt the improver appended:
   `--attempt P-NNNN/A<n>`. Whether the fix HELD is the notebook's verdict,
   never the closing line's.

   The refs are the observation lines' 1-based line numbers; surface the
   script's OK / FAIL output verbatim. The closing-line shape is defined in
   `harness/templates/handback_schema.md` ("Closing lines").
5. **No marker, no fresh session, no checkout.** There is no
   `improve_session.json` and no fresh-session requirement. The standing
   restriction is unchanged: never `git checkout` or `git switch` in the
   harness repo -- the observed collision was a checkout removing files
   underneath a concurrently running session. The self-improver commits on
   whatever branch is already checked out and pushes main commits
   immediately, per its own Rule 4.
6. **With SIM on, the spawn takes the review hop** of
   ${MM_HOME:-.claude}/harness/procedures/self_improvement.md step 3 (a-e), which owns it:
   keep the improver's agent ID from its DRAFT, spawn `sim-reviewer` (`mm:sim-reviewer` in a plugin install), resume
   the same improver for FINISH, and relay the verdict to the user in one
   AskUserQuestion. Then push nothing yourself: the improver pushes the
   notebook. When an improver's report ends with `Structural observation for
   the caller: - <tag> | <description>` (its "configured but missing" line),
   carry it into the observations file like a handback observation:

   ```
   python3 ${MM_HOME:-.claude}/harness/scripts/close_observations.py \
     --observations docs/observations.md --add --plan <plan_name> \
     --session - --tag <tag> --description "<description>"
   ```

   It prints the new line's `L<n>`; with SIM on, link it as in Step 9 (a).
7. **No hot-reload promise.** An amendment to command, schema or procedure
   TEXT reaches the NEXT session that reads it, never a running one (see
   "What this command does NOT do"). Hooks happen to be re-executed per tool
   call, but do not promise hot-reload anywhere.
