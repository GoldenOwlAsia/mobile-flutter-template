# Agent instructions (Flutter mobile template)

Flutter mobile app template (`myapp` in `pubspec.yaml`). This file is the single source of project instructions for every coding agent (Claude Code via `CLAUDE.md`, Codex, Antigravity/Gemini, Cline, Cursor). Edit here, not in tool-specific files.

## Canonical docs

- **Architecture & folders**: [`rules/architecture.md`](rules/architecture.md). Read before adding features or moving code.
- **Security**: [`rules/security-requirements.md`](rules/security-requirements.md). Read before touching auth, tokens, networking, logging, config or dependencies.

## Conventions (always apply)

- **Layout**: feature-first under `lib/src/features/<feature>/` with `view/`, `logic/`, `widget/`, `model/` as needed; shared UI in `lib/widgets/`. Tests mirror this under `test/` (`bloc_test`, `mocktail`).
- **State**: `flutter_bloc` / `hydrated_bloc`. Views stay declarative; blocs/cubits own state transitions and business logic.
- **Navigation**: `go_router`, routes registered under `lib/src/router/`. Pass small data via path/query params or extras.
- **DI**: `get_it` + `injectable`; annotate new classes (`@injectable`, `@lazySingleton`).
- **Networking**: `XHttp` + repositories; DTOs use `freezed` + `json_serializable` under `lib/src/network/model/`.
- **Generated code**: `lib/generated/` (injectable, l10n, flutter_gen) is output only. After changing annotations, DTOs or DI, regenerate with `dart run build_runner build --delete-conflicting-outputs`.

## Skills

Shared skills live in [`.agents/skills/`](.agents/skills/) (Agent Skills `SKILL.md` format). `.claude/skills` is a symlink to it for Claude Code; the other tools read `.agents/skills` directly. Invoke by name (`/implement` in Claude/Cursor, `$implement` in Codex) or let the agent pick one by description.

| Skill                                       | Use for                                               |
| ------------------------------------------- | ----------------------------------------------------- |
| `implement`                                 | Feature or fix end-to-end                             |
| `create-feature`                            | Scaffold a new feature module (bloc, view, route, DI) |
| `clarify`                                   | Scope an ambiguous request before coding              |
| `review`                                    | Review a diff against project rules                   |
| `security-audit`                            | Security pass over a scope                            |
| `codegen`                                   | Run `build_runner`                                    |
| `analyze`                                   | Analyzer + tests on changed areas                     |
| `flutter-dart-code-review`                  | Deep, library-agnostic Flutter/Dart review checklist  |
| `flutter-apply-architecture-best-practices` | Layered architecture guidance                         |
| `flutter-build-responsive-layout`           | Adaptive layouts for phone/tablet                     |
| `flutter-expert`                            | General advanced Flutter/Dart guidance                |

How the setup works per tool, and how to add a skill: [`.agents/README.md`](.agents/README.md).

## Security tooling (Snyk)

For new or modified first-party code in Snyk-supported languages, run a **Snyk code scan** when a Snyk tool (MCP, IDE extension or `snyk code test`) is available; fix findings and rescan until the changed surface is clean. If no Snyk tool is available, say so in your summary.
