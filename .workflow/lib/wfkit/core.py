"""Shared primitives: project root, config, git, time, activity events."""
import datetime as _dt
import fnmatch
import json
import os
import re
import subprocess

WF_DIR = ".workflow"
LOCAL_DIR = "local"
KIT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_CONFIG = {
    "version": 1,
    "project": "",
    "language": "vi",
    "mode": "new",
    "tracking": "shared",
    "trunk": "main",
    "flow": "standard",
    "agents": ["claude", "codex", "cursor", "gemini"],
    "enforce": {"secrets": True, "stack_lock": True, "plan_gate": False, "card_scope": True},
    "gates": [],
    "forbid": [],
    "protected_paths": [],
    "secret_paths": [".env", ".env.*", "**/.env", "**/.env.*", "*.pem", "**/*.pem", "*.key", "**/*.key",
                     "**/id_rsa*", "**/credentials*.json", "**/*secret*.json"],
    "secret_allow": ["**/.env.example", ".env.example", "**/.env.sample", ".env.sample", "**/.env.dist", ".env.dist"],
    "manifests": ["package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "composer.json",
                  "composer.lock", "pubspec.yaml", "pubspec.lock", "go.mod", "go.sum", "requirements*.txt",
                  "pyproject.toml", "poetry.lock", "Pipfile", "Pipfile.lock", "uv.lock", "Gemfile", "Gemfile.lock",
                  "Cargo.toml", "Cargo.lock", "build.gradle", "build.gradle.kts", "pom.xml", "Podfile",
                  "Podfile.lock", "*.csproj", "packages.config", "mix.exs", "mix.lock"],
    "worktree": {"links": [], "setup": ""},
    "runners": {
        "claude": "claude -p --output-format stream-json --verbose {model_opt} {prompt_arg}",
        "codex": "codex exec --json -C {workspace} {model_opt} {prompt_arg}",
        "cursor": "cursor-agent -p --output-format stream-json --workspace {workspace} {model_opt} {prompt_arg}",
        "gemini": "gemini {model_opt} -p {prompt_arg}",
        "orca": "orca orchestration worker-start --worktree {orca_worktree} {orca_name} --agent {orca_agent} {model_opt} "
                "{effort_opt} --task-title {title} --display-name {title} --spec-file {brief_file} --json",
    },
    "effort_flags": {"claude": "--effort {effort}", "codex": "-c model_reasoning_effort={effort}", "orca": "--effort {effort}"},
    "via": "direct",
    "lane_agents": {},
    "model_flags": {"claude": "--model {model}", "codex": "-m {model}", "cursor": "--model {model}",
                    "gemini": "-m {model}", "orca": "--model {model}"},
    "usage": {"claude_dirs": ["~/.claude/projects"], "codex_dirs": ["~/.codex/sessions", "~/.codex/archived_sessions"],
              "prices_per_mtok": {}},
    "skills": ["onboard", "triage", "plan", "execute", "card", "review", "ask"],
    "profile": "full",
    "routing": {
        "S": {"agent": "any", "model": "", "effort": "low"},
        "M": {"agent": "any", "model": "", "effort": "medium"},
        "L": {"agent": "any", "model": "", "effort": "high"},
        "XL": {"agent": "any", "model": "", "effort": "high"},
    },
    "budget": {"brief_chars": 24000, "card_tokens": {"S": 150000, "M": 400000, "L": 1000000, "XL": 2500000}},
    "lanes": [],
    "max_attempts": 3,
    "dash_port": 7788,
}


SKILL_NAMES = ("onboard", "triage", "plan", "execute", "card", "review", "ask")


PROFILES = ("full", "guard", "observe")


class WfError(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


def now():
    return _dt.datetime.now().astimezone().replace(microsecond=0)


def iso(t=None):
    return (t or now()).isoformat()


def parse_ts(s):
    if not s:
        return None
    try:
        s = s.strip().replace("Z", "+00:00")
        s = re.sub(r"(\.\d{6})\d+", r"\1", s)
        t = _dt.datetime.fromisoformat(s)
        return t if t.tzinfo else t.astimezone()
    except ValueError:
        return None


def git(cwd, *args, check=False):
    try:
        r = subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if check and r.returncode != 0:
        raise WfError("git %s failed: %s" % (" ".join(args), r.stderr.strip()))
    return r.stdout.strip() if r.returncode == 0 else ""


def git_toplevel(path):
    return git(path, "rev-parse", "--show-toplevel")


def git_main_root(path):
    """Main checkout of the repo `path` is in (a linked worktree resolves to its main checkout)."""
    common = git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if common and os.path.basename(common) == ".git":
        return os.path.dirname(common)
    return git_toplevel(path)


def git_user(path):
    return git(path, "config", "user.name") or os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"


def current_branch(path):
    return git(path, "branch", "--show-current")


def find_root(start=None):
    """Project root = nearest ancestor holding .workflow/config.json; worktrees resolve to the main checkout."""
    env = os.environ.get("WF_ROOT")
    if env:
        return os.path.abspath(env)
    start = os.path.abspath(start or os.getcwd())
    main = git_main_root(start)
    if main and os.path.isfile(os.path.join(main, WF_DIR, "config.json")):
        return main
    d = start
    while True:
        if os.path.isfile(os.path.join(d, WF_DIR, "config.json")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    raise WfError("No workflow installed here (no .workflow/config.json above %s). Run the installer: "
                  "<template>/install.sh <project-dir>" % start, 2)


def wf_path(root, *parts):
    return os.path.join(root, WF_DIR, *parts)


def local_path(root, *parts):
    return wf_path(root, LOCAL_DIR, *parts)


def merge_defaults(cfg, defaults=None):
    defaults = DEFAULT_CONFIG if defaults is None else defaults
    out = dict(defaults)
    for k, v in (cfg or {}).items():
        if isinstance(v, dict) and isinstance(defaults.get(k), dict):
            out[k] = merge_defaults(v, defaults[k])
        else:
            out[k] = v
    return out


def load_config(root):
    p = wf_path(root, "config.json")
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        raise WfError("Missing %s" % p, 2)
    except ValueError as e:
        raise WfError("%s is not valid JSON: %s" % (p, e), 2)
    return merge_defaults(raw)


def config_problems(cfg):
    probs = []
    if cfg.get("flow") not in ("strict", "standard", "light", "project"):
        probs.append("flow must be strict | standard | light | project")
    if cfg.get("tracking") not in ("shared", "private"):
        probs.append("tracking must be shared | private")
    if cfg.get("mode") not in ("new", "legacy"):
        probs.append("mode must be new | legacy")
    for i, g in enumerate(cfg.get("gates") or []):
        if not isinstance(g, dict) or not g.get("name") or not g.get("cmd"):
            probs.append("gates[%d] needs name and cmd" % i)
        elif g.get("scope", "full") not in ("file", "full"):
            probs.append("gates[%d].scope must be file | full" % i)
    for pat in cfg.get("forbid") or []:
        try:
            re.compile(pat)
        except re.error as e:
            probs.append("forbid regex %r: %s" % (pat, e))
    if cfg.get("profile", "full") not in PROFILES:
        probs.append("profile must be one of %s" % ", ".join(PROFILES))
    bad = set(cfg.get("skills") or []) - set(SKILL_NAMES)
    if bad:
        probs.append("unknown skills: %s (known: %s)" % (", ".join(sorted(bad)), ", ".join(SKILL_NAMES)))
    for d, r in (cfg.get("routing") or {}).items():
        if d not in ("S", "M", "L", "XL") or not isinstance(r, dict):
            probs.append("routing keys are S, M, L, XL with {agent, model, effort}")
    unknown = set(cfg.get("agents") or []) - {"claude", "codex", "cursor", "gemini"}
    if unknown:
        probs.append("unknown agents: %s" % ", ".join(sorted(unknown)))
    return probs


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def glob_match(rel, patterns):
    rel = rel.replace(os.sep, "/")
    while rel.startswith("./"):
        rel = rel[2:]
    base = rel.rsplit("/", 1)[-1]
    for p in patterns or []:
        p = p.strip()
        if not p:
            continue
        if fnmatch.fnmatchcase(rel, p) or ("/" not in p and fnmatch.fnmatchcase(base, p)):
            return True
        if p.startswith("**/") and fnmatch.fnmatchcase(rel, p[3:]):
            return True
        if p.endswith("/**") and (rel == p[:-3] or rel.startswith(p[:-2])):
            return True
    return False


def rel_to(root, path):
    p = os.path.realpath(os.path.join(root, os.path.expanduser(path)))
    r = os.path.realpath(root)
    if p == r:
        return "."
    if not p.startswith(r + os.sep):
        return None
    return os.path.relpath(p, r).replace(os.sep, "/")


def append_jsonl(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = (json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def read_jsonl(path):
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith(("<<<<<<<", "=======", ">>>>>>>")):
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except FileNotFoundError:
        pass
    return out


def slugify(text, maxlen=40):
    import unicodedata
    t = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return (t[:maxlen].rstrip("-")) or "plan"


# ---------- existing project rules (pointed to from rules.md, pasted into briefs) ----------

WF_BLOCK = re.compile(r"<!-- wf:begin.*?<!-- wf:end -->", re.S)
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
POINTER = re.compile(r"^-\s+`([^`]+)`(?:\s+›\s+(.+?))?\s*$")
RULES_SECTION = "## Existing rules"


def strip_wf_block(text):
    return WF_BLOCK.sub("", text)


def headings(text):
    out, fence = [], False
    for i, line in enumerate(text.split("\n")):
        if line.lstrip().startswith("```"):
            fence = not fence
        m = None if fence else HEADING.match(line)
        if m:
            out.append((i, len(m.group(1)), m.group(2).strip()))
    return out


def read_section(root, rel, section=None):
    """A file's text (wf's own block removed), or one heading's section with its sub-headings; None if missing."""
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
            text = strip_wf_block(f.read())
    except OSError:
        return None
    if not section:
        return text.strip()
    lines = text.split("\n")
    hs = headings(text)
    for k, (i, lvl, title) in enumerate(hs):
        if title == section:
            end = next((j for j, l2, _ in hs[k + 1:] if l2 <= lvl), len(lines))
            return "\n".join(lines[i + 1:end]).strip()
    return None


def rule_pointers(rules_text):
    """(path, section|None) pairs listed under '## Existing rules' in rules.md."""
    out, inside = [], False
    for line in rules_text.split("\n"):
        if line.startswith("## "):
            inside = line.strip().startswith(RULES_SECTION)
            continue
        m = POINTER.match(line.strip()) if inside else None
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def go_active(root, plan_id=None):
    """A person's time-boxed "go" for a draft plan (wf approve --go), or None. plan_id None: any plan."""
    rec = read_json(local_path(root, "go.json")) or {}
    until = parse_ts(rec.get("until"))
    if not until or until <= now():
        return None
    if plan_id and rec.get("plan") not in (plan_id, "*"):
        return None
    return rec
