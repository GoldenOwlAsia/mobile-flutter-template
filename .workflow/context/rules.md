# Project rules — mobile-flutter-template

These rules win over every playbook. Every worker brief pastes this file verbatim, so keep it short (≤ 60 lines),
concrete and checkable. Fill it during onboarding (playbook `onboard.md`) and keep it current.

## Existing rules (source of truth — every brief pastes these sections verbatim; do not copy them here)
- `AGENTS.md` › Conventions (always apply)
- `AGENTS.md` › Security tooling (Snyk)
- `rules/architecture.md` › Feature module pattern
- `rules/security-requirements.md` › Secrets and configuration
- `rules/security-requirements.md` › Logging and error reporting

## Stack (locked — changes need a human: `wf approve --stack`)
- Flutter 3.50.4 via FVM (`fvm flutter …`, `fvm dart …`), Dart ^3.14.0. Versions are in `pubspec.yaml`.
- flutter_bloc / hydrated_bloc, go_router, get_it + injectable, dio, freezed + json_serializable, Firebase, Sentry.

## Never
- `customizer.sh` (deletes `.git`, `resources/`, overwrites `README.md`).
- `make clean` (deletes `pubspec.lock`), `make pubUpgrade`, `make uploadSymbols`, fastlane lanes.
- Push `sit-android/*`, `sit-ios/*`, `release-android/*`, `release-ios/*` branches: CI deploys them (`DEPLOY.md`).
- Edit generated files (`lib/generated/`, `*.g.dart`, `*.freezed.dart`): regenerate instead.

## Always
- After changing annotations, DTOs or DI: `fvm dart run build_runner build --delete-conflicting-outputs`.
- UI strings go in `lib/src/config/localization/*.arb`, then `fvm flutter gen-l10n`.

## Shared resources no agent touches
- Firebase projects, Sentry, store consoles; `.env`, `.env.staging`, `.env.production` (names: see `.env.example`).

## Definition of done (on top of the card's Done when)
- `fvm flutter analyze` and `fvm flutter test` show no new failure; new behaviour has a test under `test/`.
