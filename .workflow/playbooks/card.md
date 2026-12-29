# Playbook: card (worker — implement exactly one task card)

You were given a brief (`.workflow/plans/<id>/briefs/<card>.md` or `.workflow/local/plans/…`). It is your whole task.
Follow it; this playbook only repeats the protocol.

1. Workspace and branch are the ones in the brief. Start each shell command with `cd <workspace> &&`.
   Unexpected changes in your card's files (`git status --porcelain`) → `BLOCKED` (someone else may share the tree).
2. `.workflow/wf task start <id> <card> --agent <you> --workspace <dir>` unless `wf status <id>` already shows it RUNNING.
3. **Tests first.** Write the card's tests, run them, capture the failing line. A test that passes before the change
   is wrong — fix the test. `Gate: red-check` → `.workflow/wf task red <id> <card> --msg "<failing line>"`, report
   `STATUS: RED_READY`, stop until told `RED confirmed — go green`.
4. Implement the minimum. Only the card's Files (the guard blocks the rest). Use the edit tool, not `sed -i` or
   redirects. Follow `rules.md` and the conventions of the surrounding code; no comments that restate code, no debug
   output, no drive-by refactors.
5. Run the card's *Verify* and the file-scoped gates. Failures listed in `baseline.md` are not yours → DEVIATIONS.
6. Self-check: every changed file is a card file; every *Done when* line is proved by a test; public names, routes,
   response shapes, error codes and i18n keys unchanged unless the card names them.
7. `.workflow/wf task done <id> <card> --msg "<N passed>"` and reply with the report format from the brief.

Stop and report instead of pushing through:
- needs another file, a dependency, a migration not in the card, or a decision → `wf task block … --msg "<why>"`,
  `STATUS: NEEDS_DECISION` with options;
- the same check failed 3 times → `STATUS: BLOCKED` with ATTEMPTS (each try and its result) and your hypothesis;
- the card is bigger than its Difficulty suggests → `NEEDS_DECISION` ("card underestimated: …").
Never: commit, switch branches, stash, reset, install, edit plans/approvals/activity, read secrets, weaken a test.

Token budget: read only what the card needs — `grep -n` to find, then `sed -n 'a,bp'` (≤ ~80 lines) instead of whole
files; show only the summary and failures of test runs (`… 2>&1 | tail -30`). Your context is re-read on every turn.
