# Playbook: triage (read-only research before any plan)

Input: a request in plain words (bug report, feature, customer feedback, change request, question).
Output: a decision-ready finding in the chat (and, for anything non-trivial, it becomes the opening sections of the
plan). Read-only: no edits, branches, installs, migrations or data changes.

## 1. Classify
| Type | Signal | Next |
| --- | --- | --- |
| Bug | behaviour differs from spec, docs or previous behaviour | plan type `fix` |
| Feature | new capability inside the agreed scope | plan type `feature` |
| Change request | outside the signed scope, or changes agreed behaviour | report → human decides → plan type `change` |
| Already done / not a bug | the code or data already does it; config or data issue | report only, no plan |
| Chore | refactor, upgrade, tooling with no behaviour change | plan type `chore` (stack changes need `wf approve --stack`) |
| Question | how / why / status | answer from code, git history, docs |
Ambiguous → ask the human one question with the 2–3 readings.

## 2. Research (stop as soon as the picture is clear)
1. **Knowledge**: `project-map.md`, `rules.md`, docs, open plans (`wf plan list --all`) — known item? past fix? decision?
2. **History**: `git log --oneline -S '<symbol>'`, `git log --since=30.days -- <path>` — regressions usually have a recent commit.
3. **Code path**: entry (route, screen, command, job) → the layer that decides the behaviour. List every caller of
   what would change (`grep -rn`).
4. **Evidence & reach**: bug → one reproduction and the count of affected records/users/pages; feature → who uses
   the screens/endpoints. Only reproducible with invented data → **NEEDS_EVIDENCE**: ask for real evidence, do not plan a fix.
5. **Scope**: is it in the signed scope / estimation? If not, it is a change request.

## 3. Assess
- Severity (bug) / priority (feature): P0 data loss, security, money, production down · P1 core flow broken, no
  workaround · P2 partial, workaround exists · P3 cosmetic.
- Impact map: repos, layers, endpoints/screens, stored data (repair needed?), public contracts, other consumers, deploy order.
- Difficulty S/M/L/XL with one line why. Confidence high/medium/low and what would raise it.

## 4. Report and route
Short summary: type, severity, evidence, impact, difficulty, suggested approach (1–3 bullets), open questions.
Then: already done / not a bug → stop and say what to tell the requester · change request → ask the human
(proceed / park / drop) · bug, feature, chore → continue with `plan.md`, reusing these findings.
P0 → say so first and offer the minimal containment (revert, feature flag) as an option.
