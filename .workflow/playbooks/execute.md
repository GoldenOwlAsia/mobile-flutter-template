# Playbook: execute (manager — run an approved plan with one or many agents)

You coordinate; workers write code. A worker can be a subagent of your own tool, another agent CLI (Codex, Cursor,
Gemini, Claude) or an Orca worker — the brief is the same file for all of them.

## 0. Pick up
```
.workflow/wf status            # open plans and ready cards
.workflow/wf status <id>       # one plan: waves, card states, attempts
.workflow/wf log <id>          # what happened so far (resume after a break or another person's session)
```
The activity log is the truth, not your memory. State `CHANGED` or `DRAFT` → stop: a human must approve.

## 1. Each wave
1. `.workflow/wf next <id>` → ready cards (dependencies accepted).
2. Same-wave cards that share a file → give each its own worktree: `.workflow/wf worktree create <id>-T2`
   (snapshot of the current tree, links and setup from config). Schema, generated-code and shared-DB cards run alone
   in the main tree.
3. Brief: `.workflow/wf brief <id> <card> --agent <agent> --workspace <dir>` writes `briefs/<card>.md` —
   self-contained: the card verbatim, plan context, project rules, gates, protocol, report format.
4. Start: `.workflow/wf task start <id> <card> --agent <agent> --workspace <dir>`, then dispatch:
   - your own subagent: give it the brief file path as its whole task;
   - another CLI: `.workflow/wf run <id> <card> --agent codex|claude|cursor|gemini [--worktree] --exec`
     (without `--exec` it prints the command);
   - Orca: `.workflow/wf run <id> <card> --agent orca --orca-agent codex` prints the `orca orchestration
     worker-start` command (Orca shows the worker live in its UI).
   Dispatch every ready card of the wave at once; never wait idle — review finished cards while others run.
5. Difficulty → worker strength: S/M a fast model, L a strong model, XL the strongest model and a red-check.
   `.workflow/wf brief <id> <card> --json` prints the routed agent, model and effort with the brief path.

### In Claude Code
Dispatch with the Agent (Task) tool: `subagent_type: "wf-worker"`, `model:` and `effort:` from
`wf brief <id> <card> --json` (difficulty → routing in `.workflow/config.json`, editable in `wf dash` → Settings), prompt = the brief path and one line "Follow it; report in its format." — nothing else: the brief carries
everything, so the worker starts small and your own context stays small. Several ready cards → several Agent calls in
one message. Keep reviews in your own session; resume the same worker for rework when it still has the context.

## Token budget (measured: managers spent 2/3 of all tokens, at ~300k context per turn)
Every turn re-reads your whole context, so its size times your number of turns is the bill. Keep both small:
- **Rotate at each wave boundary**, or once your context passes ~150k: record what the next session needs with
  `wf note <id> "<handoff: decisions, open questions>"`, then end the session (`/clear` or a new one). The activity
  log and the SessionStart hook restore the state; nothing is lost, because the log — not your memory — is the truth.
- **Wait in one call, never poll.** `orca orchestration check --wait --timeout-ms 1800000`, or run a long command in the
  background and get notified. A polling loop costs a full-context turn per check.
- **Review the diff, not the files.** `git diff --stat`, then `git diff -U3 -- <file>`; open a file only around the hunk
  (`grep -n`, then `sed -n 'a,bp'`, at most ~80 lines). Never `cat` a whole source file into your context.
- **Test output: the summary line and the failures only** (`npm test 2>&1 | tail -30`); the worker already ran it in full.
- Messages to workers and lanes: the decision in one or two lines; the brief and the log carry the rest.

## 2. Intake
- `RED_READY` → run the failing tests yourself: they fail for the expected reason (not a typo, import or connection
  error)? Then tell the worker `RED confirmed — go green`. A fix card whose test already passes → the hypothesis is
  wrong: stop.
- `DONE` → review (§3). `BLOCKED` / `NEEDS_DECISION` → decide only inside Scope with no contract/file-list/test
  change and record it with `wf note`; anything else → ask the human, keep other cards going.

## 3. Review (you, never the worker) — verify, don't trust the report
1. Scope: changed files ⊆ card Files (`git status`, or `wf worktree diff <wid>`); nothing beyond *Do*.
2. Tests are real: they exist, assert the *Done when* behaviour, failed before the change.
3. Re-run the card's *Verify* yourself; compare with `.workflow/context/baseline.md`.
4. Project rules (`rules.md`) and the review playbook checklist on this diff.
5. Argue against it: simpler? duplicate helper? missed edge case or sibling?
Verdict:
- accept → merge the worktree first (`wf worktree merge <wid>`, then re-run Verify of cards touching those files,
  `wf worktree remove <wid>`), then `.workflow/wf task accept <id> <card> --msg "<counts>"`.
- rework → `.workflow/wf task rework <id> <card> --msg "<numbered findings: file:line — problem → required fix>"`
  and send the findings to the same worker. Attempt 3 → a fresh, stronger worker with what was tried.
  The CLI blocks the card after 3 reworks: stop and ask the human (only they run `wf task reset`).
- nit ≤ 5 lines → fix it yourself, re-run Verify, then accept.

## 4. Finish
All cards accepted (`wf status` shows DONE) → remove leftover worktrees → whole-diff review (`git diff <base>...`)
for duplicated helpers, naming drift, conflict markers, leaked local files → `.workflow/wf drift` (exit 3 = dependency
drift: report to the human) → full gates from config → report per card: rounds, reworks, escalations, merge
conflicts, test counts vs baseline, anything UNVERIFIED. Offer a commit subject; commit/push only when the human asks.
`wf usage <id>` shows the tokens per card and agent for the report.
