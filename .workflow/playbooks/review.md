# Playbook: review (a card's diff, or a whole plan before it is reported)

Review only the changed hunks, against the plan, the project rules and this checklist. Report findings most
important first as `file:line — problem → required fix`. Do not restyle code that was not changed.

## Against the plan
- [ ] Every changed file belongs to an accepted card's Files; nothing outside Scope *In*; nothing from Scope *Out*.
- [ ] Each acceptance criterion and *Done when* line has a test (or executable check) that failed before and passes now.
- [ ] Contract changes listed in the plan are implemented on both sides; nothing else in a public contract changed
      (routes, response shapes, error codes, DB schema, events, i18n keys, config names).
- [ ] Migrations: reversible or explicitly irreversible with a reason; never an edit of an applied migration;
      data backfill only if the plan says so.

## Correctness
- [ ] Edge cases: null/empty/zero, duplicates, concurrency, permissions (another user's id), other locale/timezone,
      large input, the bulk path, retries.
- [ ] Siblings: the same rule in the sibling endpoint/screen/job was checked; result stated.
- [ ] Errors: failures surface to the caller or the log, not swallowed; no secret or personal data in logs.

## Code quality
- [ ] In the right layer, following the surrounding conventions; no duplicate of an existing helper.
- [ ] Intent-revealing names; no comments that restate code; no commented-out code, debug output or TODO without a ticket.
- [ ] Smallest change: no unrelated formatting, renames or refactors (they hide regressions in legacy code).

## Safety
- [ ] `.workflow/wf drift` → no dependency change, or a human approved it (`wf approve --stack`).
- [ ] No secret values in code, tests, fixtures, docs or logs; new env variables appear in `.env.example` by name.
- [ ] Generated/vendored files changed only through their generator.
- [ ] Full gates run; failures compared with `baseline.md`; every new failure explained.

## Docs (when the change triggers them)
README / setup, API docs, DB schema notes, deployment notes, `.env.example`, changelog for user-visible changes.
