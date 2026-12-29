# Playbook: plan (write the plan and the task cards, then stop)

A plan is the contract between the human and every agent that will work on it. Any agent must be able to execute
any card from the card text alone, so cards are explicit, small and checkable.

## 1. Create
```
.workflow/wf plan new <feature|fix|change|chore> "<title>"            # shared: team work (committed)
.workflow/wf plan new <feature|fix|change|chore> "<title>" --local    # local: personal / exploratory, never committed
```
Default scope is shared when `tracking` is `shared`. The command prints the path of `plan.md`; fill it.

## 2. Fill (replace every «…»; `none — <reason>` when a section does not apply)
- **Goal, Scope In/Out, Acceptance criteria** — observable behaviour the requester can check. *Out* is mandatory:
  it is what keeps agents from drifting.
- **Context** — only the files you actually read and why. Triage findings go here.
- **Fix plans**: Symptom, Reproduction (one measurement), Root cause (file:line evidence). A cause shown only with
  invented data → stop: NEEDS_EVIDENCE.
- **Contract changes** — API shapes, DB schema/migrations, events, i18n keys, config. Both sides of a contract change
  are planned together.
- **Risks** — what could break, other consumers, data repair, deploy order, failure modes (external call fails,
  duplicate, empty, other language/user) and how each is checked.
- **Task cards** — see below.
- **Verification** — full gates, baseline comparison, `wf drift`.

## 3. Task cards
```
### T1 — Add OTP column and model field
- Files: db/migrations/2026_12_09_add_otp.sql, src/user/model.ts, src/user/model.test.ts
- Depends: none                      # or: T1 (code dependency), T2 (contract) = parallel against the agreed contract
- Difficulty: M                      # S mechanical · M ≤3 files with a pattern · L new logic / contract · XL money, auth, concurrency, data migration
- Agent: any                         # any | claude | codex | cursor | gemini | human
- Gate: red-check                    # optional: the reviewer confirms the test fails for the right reason before code
- Tests first: src/user/model.test.ts › "stores a hashed OTP with expiry" — new column round-trips
- Do: 1) migration adds otp_hash, otp_expires_at (nullable) 2) model maps both fields
- Done when: OTP fields persist and load (proved by "stores a hashed OTP with expiry")
- Verify: npm test -- src/user/model.test.ts
```
Rules:
- **One card = one reviewable diff** (≲ 300 lines). Split instead of labelling something XL because it is big.
- **Files is exhaustive, tests included.** The guard blocks every write outside the running card's Files.
- Every *Done when* line maps to a named test (or an executable check). `Tests: none — <reason>` only for pure
  config/docs cards.
- Schema/migration, generated-code and vendored-library cards come first and alone in their wave.
- Server and client halves of a contract are separate cards; the consumer depends on the producer with `(contract)`
  so both run in parallel against the plan's contract.
- A card that needs a human (real account, device, production data, customer decision) has `Agent: human`.
- Dependency changes appear as a proposal under Risks; the card that edits a manifest needs `wf approve --stack` first.

## 4. Check and stop
```
.workflow/wf plan lint <id>      # must print 0 errors; warnings explain parallelism and stack approvals
.workflow/wf plan show <id>      # waves = what can run in parallel
```
Give the human a short summary (goal, cards per wave, tests, risks, path) and **stop**. Approval is theirs:
they run `.workflow/wf approve <id>` in their own terminal (it needs a person at the keyboard). Answering a question
is not approval. No code, branches, migrations or installs before it.
After approval, any edit of `plan.md` makes the plan `CHANGED`; cards cannot start until it is re-approved.
