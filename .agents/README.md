# AI agent setup

This template ships one set of agent instructions and skills that works in Claude Code, Codex, Gemini (Antigravity and Gemini CLI), Cline and Cursor. Everything is kept in one place. Every tool reads it directly, except Claude Code, which reaches the skills through one symlink.

## Where things live

| Path | What it is |
|---|---|
| [`AGENTS.md`](../AGENTS.md) | Project instructions, always loaded. **Edit this one.** |
| [`rules/`](../rules/) | Long-form architecture and security docs that `AGENTS.md` points to |
| [`.agents/skills/<name>/SKILL.md`](skills/) | Shared skills ([Agent Skills](https://agentskills.io) format) |
| `CLAUDE.md` | One line, `@AGENTS.md`: Claude Code reads `CLAUDE.md`, not `AGENTS.md` |
| `.claude/skills` | Symlink to `.agents/skills` (Claude Code only loads skills from `.claude/skills`) |
| `.gemini/settings.json` | Tells Gemini CLI to load `AGENTS.md` |

## How each tool picks it up

| Tool | Instructions | Skills | Invoke a skill |
|---|---|---|---|
| Claude Code | `CLAUDE.md` → `AGENTS.md` | `.claude/skills` (symlink) | `/implement` |
| Codex | `AGENTS.md` | `.agents/skills` | `$implement` or `/skills` |
| Antigravity | `AGENTS.md` | `.agents/skills` | by name in chat, or picked automatically |
| Gemini CLI | `AGENTS.md` (via `.gemini/settings.json`) | `.agents/skills` | `/skills` |
| Cline | `AGENTS.md` | `.agents/skills` | by name in chat, or picked automatically |
| Cursor | `AGENTS.md` | `.agents/skills` | `/implement` |

In every tool the agent can also pick a skill automatically when the task matches its `description`.

Cursor and Cline also scan `.claude/skills` for compatibility, so they may list each skill twice (same file through the symlink). This is harmless; pick either entry.

## Adding or changing a skill

1. Create `.agents/skills/<name>/SKILL.md`. The folder name must equal the `name:` in the frontmatter (lowercase, hyphens).
2. Frontmatter needs `name` and `description`. Write the description as *what it does* + *when to use it*: agents choose skills from this line alone.
3. Add a row to the skills table in `AGENTS.md`.
4. Leave out tool-specific paths and features (e.g. `.cursor/...`, a single tool's slash syntax) so the skill works in every tool.

Edit only `.agents/` and `AGENTS.md`. Leave `.claude/skills` as a symlink; files written "inside" it land in `.agents/skills` anyway. Keep skills and rules out of per-tool folders (`.cursor/`, `.codex/`, `.clinerules/`, etc.).

## Windows

`.claude/skills` is a git symlink. To check it out as a real link on Windows:

1. Turn on **Developer Mode** (Settings → System → For developers).
2. Run `git config --global core.symlinks true` **before** cloning (or re-clone / `git checkout -- .claude` afterwards).

Without this, `.claude/skills` becomes a small text file and Claude Code will not see the skills. All other tools read `.agents/skills` directly and are unaffected.
