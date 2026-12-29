# Playbook: onboard (first entry into a project — mandatory for legacy code)

Goal: before anyone changes code, the workflow knows **what this project is, what must never be touched, and how
to prove a change works**. On a 10-year-old codebase this is the step that prevents the expensive mistakes.
Everything here is read-only except files under `.workflow/context/` and `.workflow/config.json`.

## 1. Read the project as it describes itself
- Start from `.workflow/context/project-map.md` › "Existing docs and rules": the scan already listed the README,
  docs, decisions (ADR), API specs, `.env.example` and every file that holds agent/project rules. Read those, not
  the whole repo. These are rules; they win over this playbook.
- `.workflow/wf scan` → read `.workflow/context/project-map.md`: stacks and versions, tests, generated/vendored
  paths, migrations, big files, tracked secrets, risk level.

## 2. Find the dangers (ask the human when you cannot tell)
For each, write a line in `rules.md` → *Never* or *Shared resources*:
- Commands that destroy or share data: a test suite that truncates a shared DB, seeders, `docker compose down -v`,
  scripts that call production APIs, deploy-on-push branches.
- Files nobody edits by hand: generated code, vendored libraries, compiled assets, applied migrations →
  `protected_paths` in `config.json`.
- Runtime facts: which port/service serves this checkout, required versions (Node/PHP/Java pins), env variables
  needed (names only, from `.env.example`).
- Commands an agent must never run → `forbid` (regexes) in `config.json`.

## 3. Gates — how a change is proven
From the scan's *Suggested gates*, the project's scripts and its docs, write `gates` in `config.json`:
`{"name", "cmd", "scope": "file" | "full", "safe": true|false}`. `{files}` in a command is replaced by the card's
files. A gate is `safe: true` **only after the human confirms** it cannot touch shared data. Then:
- the human (or you, if they agree) runs `wf baseline` → `.workflow/context/baseline.md` records today's failures.
  On legacy code a red baseline is normal; what matters is that new failures can be told apart.
- No tests at all → the first plan is a **characterization plan**: tests that pin down the current behaviour of the
  area about to change (golden outputs, HTTP snapshots), written before any behaviour change.

## 4. Rules file
`rules.md` › "Existing rules" already points to rule sections the project has (`- \`path\` › Heading`); every
brief pastes those sections verbatim, so never copy them into `rules.md` (two copies drift). Check each pointer:
delete one that is not a rule for agents, add one the scan missed. Then fill every `«…»` left in
`.workflow/context/rules.md` with only what the existing rules do not already say (≤ 60 lines; it is pasted into every
brief). Write "see Existing rules" for a section they fully cover. Include the stack with
versions (locked), conventions that really are used (cite `file:line`), the *Never* list, shared resources and the
project's definition of done.

## 5. Choose the strictness (config.json)
| Situation | flow | enforce.plan_gate | Why |
| --- | --- | --- | --- |
| Legacy, few tests, production users | strict | true | every source write needs a running card; edits outside the card's Files are blocked |
| Active product with decent tests | standard | true or false | plan for non-trivial work; trivial fixes shown as a diff |
| New project / prototype | light | false | plan when contracts, data or security are touched |
`tracking`: `shared` (workflow and shared plans committed — the company default) or `private` (only on this machine,
for trying the workflow on a project before the team adopts it).

## 6. Finish
`wf doctor` must show no FAIL. Report to the human: risk level, dangers found, gates and baseline, what you could not
verify, and the proposed `flow`. Ask them to review `rules.md` and `config.json` and commit them (shared tracking).
