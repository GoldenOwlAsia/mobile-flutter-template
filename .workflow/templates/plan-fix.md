# Fix: {{TITLE}}

- ID: {{ID}}
- Type: {{TYPE}}
- Scope: {{SCOPE}}
- Repo: {{REPO}}
- Branch: {{BRANCH}}
- Base: {{BASE}}
- Owner: {{OWNER}}
- Created: {{CREATED}}
- Ticket: «ticket / feedback id, or 'none'»

<!-- How to fill: replace every «…». Write 'none — <reason>' when a section does not apply. Keep it short and
     checkable. After a human approves (wf approve), any edit to this file needs a new approval. -->

## Symptom
«what is wrong, where, since when; ticket text quoted»

## Reproduction
«one measurement that shows the bug: command / request / test → actual output vs expected»

## Root cause
«the one cause, with file:line evidence. A cause only reproduced with invented data is 'NEEDS_EVIDENCE'»

## Goal
«1–3 lines: the user-visible outcome and who asked for it»

## Scope
- In: «what this plan changes»
- Out: «what it explicitly does NOT change (prevents drift)»

## Acceptance criteria
- [ ] «observable behaviour 1 — the requester can check it»
- [ ] «observable behaviour 2»

## Context
| File / doc | Why it was read |
| --- | --- |
| «path» | «what it decides» |

## Risks
- «what could break, who else uses the code you touch, data to repair, deploy order — or 'none — <reason>'»

## Task cards
<!-- One card = one reviewable diff (≲300 lines) any agent can do alone. Files is exhaustive (tests included);
     the guard blocks edits outside it. Depends: card ids (code dependency) or 'T1 (contract)' to run in
     parallel against an agreed contract. Agent: any | claude | codex | cursor | gemini | human. -->

### T1 — Regression test reproduces the bug, then fix it
- Files: «path/to/file.ext, path/to/file.test.ext»
- Depends: none
- Difficulty: «S | M | L | XL»
- Gate: red-check
- Agent: any
- Tests first: «test file › "test name" — behaviour it proves»
- Do: «numbered steps, concrete»
- Done when: «behaviour, proved by "test name"»
- Verify: «exact command(s)»

## Verification
- Gates: «full gates to run at the end (names from .workflow/config.json)»
- Compare with `.workflow/context/baseline.md`; any new failure is explained.
- `wf drift` shows no dependency change (or a human approved it).
