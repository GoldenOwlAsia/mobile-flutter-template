# Playbook: ask (answer questions about the project and its work — read-only)

Questions like "what was done for X?", "why was Y decided?", "where does Z live?", "is ticket N finished?",
"who is working on what?", "how much did plan P cost in tokens?". Answer from the recorded facts, not from memory,
and cite where each fact comes from.

## Where to look, in this order (stop when the answer is clear)
1. Work in progress and history: `.workflow/wf status`, `.workflow/wf plan list --all`, `.workflow/wf log [plan] --limit 200`
   — plans, card states, who/which agent did what and when, block reasons, review notes.
2. The plan itself: `plan.md` (goal, scope, decisions, contract changes), `approval.json` (who approved, when).
3. Project facts: `.workflow/context/project-map.md` (stack, tests, risks), `rules.md`, `baseline.md`.
4. Git: `git log --oneline -S '<symbol>'`, `git log --grep '<ticket>'`, `git log -- <path>`.
5. Code: one targeted `grep` from the entry point the map names. Never read the whole repository.
6. Cost: `.workflow/wf usage [plan] --json`.

## Answer format
- The direct answer first, in one or two sentences, in the user's language.
- Then the evidence: `source → fact` lines (plan id / card / log line / commit / file:line).
- Say what you could not confirm and how to confirm it. Never guess a status, a date or a name.
- A question that is really a request for a change → say so and route it to `triage.md`.
