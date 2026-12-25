# Project rules — {{PROJECT}}

These rules win over every playbook. Every worker brief pastes this file verbatim, so keep it short (≤ 60 lines),
concrete and checkable. Fill it during onboarding (playbook `onboard.md`) and keep it current.

## Stack (locked — changes need a human: `wf approve --stack`)
- «languages, frameworks and versions actually in use; services from the estimation»

## Never
- «commands that destroy shared data, e.g. "never run the full test suite: it truncates the shared test DB"»
- «files never edited by hand: generated code, vendored libraries, applied migrations»

## Always
- «project conventions an agent must follow: layers, naming, error handling, i18n, logging»

## Shared resources no agent touches
- «databases, accounts, devices, ports, services that other people or other worktrees use»

## Definition of done (on top of the card's Done when)
- «e.g. file-scoped lint clean, no new failure vs baseline, docs updated when the API changes»
