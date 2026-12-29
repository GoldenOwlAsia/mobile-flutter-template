"""Plans: create, parse, lint, approve, and the card state machine folded from activity events."""
import hashlib
import os
import re

from . import core
from .core import WfError

TYPES = ("feature", "fix", "change", "chore")
COMMON_SECTIONS = ["Goal", "Scope", "Acceptance criteria", "Context", "Risks", "Task cards", "Verification"]
TYPE_SECTIONS = {
    "feature": ["Contract changes"],
    "fix": ["Symptom", "Reproduction", "Root cause"],
    "change": ["Change request", "Impact", "Contract changes"],
    "chore": [],
}
CARD_REQUIRED = ["files", "do", "done when", "verify", "difficulty"]
DIFFICULTY = ("S", "M", "L", "XL")
CARD_AGENTS = ("any", "claude", "codex", "cursor", "gemini", "human")
PLACEHOLDER = re.compile(r"«[^»]*»")
CARD_HEAD = re.compile(r"^###\s+(T\d+)\s*[—–:-]+\s*(.+?)\s*$")
META_LINE = re.compile(r"^-\s+([A-Za-z][A-Za-z ]*?):\s*(.*)$")
TERMINAL = ("ACCEPTED",)
STATUSES = ("TODO", "RUNNING", "RED", "REVIEW", "REWORK", "BLOCKED", "DEFERRED", "ACCEPTED")


# ---------- locations ----------

def plans_dirs(root):
    return {"shared": core.wf_path(root, "plans"), "local": core.local_path(root, "plans")}


def all_plan_dirs(root):
    out = []
    for scope, d in plans_dirs(root).items():
        if os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                p = os.path.join(d, name)
                if os.path.isfile(os.path.join(p, "plan.md")):
                    out.append((scope, p))
    return out


def resolve(root, ref):
    """Plan dir from an id, unique id prefix, plan dir or plan.md path."""
    if not ref:
        raise WfError("plan id required")
    cand = os.path.abspath(ref)
    if os.path.isfile(cand) and cand.endswith(".md"):
        cand = os.path.dirname(cand)
    if os.path.isfile(os.path.join(cand, "plan.md")):
        return cand
    hits = [p for _, p in all_plan_dirs(root) if os.path.basename(p) == ref]
    if not hits:
        hits = [p for _, p in all_plan_dirs(root) if os.path.basename(p).startswith(ref) or ref in os.path.basename(p)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise WfError("no plan matches %r (wf plan list)" % ref)
    raise WfError("%r matches several plans: %s" % (ref, ", ".join(os.path.basename(h) for h in hits)))


def scope_of(root, plan_dir):
    return "local" if os.path.realpath(plan_dir).startswith(os.path.realpath(core.local_path(root)) + os.sep) else "shared"


def activity_file(plan_dir):
    return os.path.join(plan_dir, "activity.jsonl")


# ---------- create ----------

def new_plan(root, cfg, ptype, title, scope=None, branch=None, repo=".", author=None, today=None):
    if ptype not in TYPES:
        raise WfError("type must be one of %s" % ", ".join(TYPES))
    if not title.strip():
        raise WfError("title required")
    if scope is None:
        scope = "local" if cfg.get("tracking") == "private" else "shared"
    if scope == "shared" and cfg.get("tracking") == "private":
        raise WfError("tracking is 'private' (the workflow is not committed here), so a shared plan would never reach "
                      "the team. Use --local, or switch tracking to 'shared' with: wf init --tracking shared --apply", 2)
    today = today or core.now().strftime("%Y%m%d")
    base_id = "%s-%s" % (today, core.slugify(title))
    target = plans_dirs(root)[scope]
    existing = {os.path.basename(p) for _, p in all_plan_dirs(root)}
    pid, n = base_id, 2
    while pid in existing or os.path.exists(os.path.join(target, pid)):
        pid, n = "%s-%d" % (base_id, n), n + 1
    if not branch:
        cur = core.current_branch(root)
        prefix = {"fix": "fix", "chore": "chore"}.get(ptype, "feat")
        branch = cur if cur and cur != cfg.get("trunk") else "%s/%s" % (prefix, core.slugify(title, 30))
    tpl_path = core.wf_path(root, "templates", "plan-%s.md" % ptype)
    if not os.path.isfile(tpl_path):
        tpl_path = os.path.join(core.KIT_DIR, "templates", "plan-%s.md" % ptype)
    with open(tpl_path, encoding="utf-8") as f:
        text = f.read()
    values = {
        "TITLE": title.strip(), "ID": pid, "TYPE": ptype, "SCOPE": scope, "REPO": repo or ".", "BRANCH": branch,
        "BASE": cfg.get("trunk") or "main", "OWNER": author or core.git_user(root),
        "CREATED": core.now().strftime("%Y-%m-%d"),
    }
    for k, v in values.items():
        text = text.replace("{{%s}}" % k, v)
    d = os.path.join(target, pid)
    os.makedirs(d)
    with open(os.path.join(d, "plan.md"), "w", encoding="utf-8") as f:
        f.write(text)
    core.append_jsonl(activity_file(d), event(pid, "plan.created", by=values["OWNER"], msg=title.strip(),
                                              data={"scope": scope, "type": ptype}))
    return d


def event(plan_id, name, card=None, agent=None, by=None, msg="", data=None):
    return {"v": 1, "ts": core.iso(), "plan": plan_id, "card": card, "event": name, "agent": agent,
            "by": by, "msg": msg or "", "data": data or {}}


# ---------- parse ----------

def read_text(plan_dir):
    with open(os.path.join(plan_dir, "plan.md"), encoding="utf-8") as f:
        return f.read()


def normalize(text):
    lines = [l.rstrip() for l in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).strip() + "\n"


def digest(text):
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def parse(text):
    lines = text.replace("\r\n", "\n").split("\n")
    plan = {"title": "", "type": "", "meta": {}, "sections": {}, "order": [], "cards": [], "errors": []}
    i = 0
    while i < len(lines) and not lines[i].startswith("# "):
        i += 1
    if i < len(lines):
        m = re.match(r"^#\s+(\w+):\s*(.+)$", lines[i])
        if m:
            plan["type"], plan["title"] = m.group(1).lower(), m.group(2).strip()
        else:
            plan["title"] = lines[i][2:].strip()
        i += 1
    while i < len(lines) and not lines[i].startswith("## "):
        m = META_LINE.match(lines[i].strip())
        if m:
            plan["meta"][m.group(1).strip().lower()] = m.group(2).strip().strip("`")
        i += 1
    current, buf = None, []
    for line in lines[i:]:
        if line.startswith("## "):
            if current:
                plan["sections"][current] = "\n".join(buf).strip()
            current, buf = line[3:].strip(), []
            plan["order"].append(current)
        else:
            buf.append(line)
    if current:
        plan["sections"][current] = "\n".join(buf).strip()
    plan["cards"] = parse_cards(plan["sections"].get("Task cards", ""))
    return plan


def parse_cards(body):
    cards, card, key = [], None, None
    for line in body.split("\n"):
        m = CARD_HEAD.match(line.strip())
        if m:
            card = {"id": m.group(1), "title": m.group(2), "fields": {}, "raw": [line]}
            cards.append(card)
            key = None
            continue
        if card is None:
            continue
        card["raw"].append(line)
        fm = re.match(r"^-\s+([A-Za-z][A-Za-z ]*?):\s*(.*)$", line)
        if fm and not line.startswith((" ", "\t")):
            key = fm.group(1).strip().lower()
            card["fields"][key] = fm.group(2).strip()
        elif key and line.strip():
            card["fields"][key] = (card["fields"][key] + "\n" + line.strip()).strip()
    for c in cards:
        c["raw"] = "\n".join(c["raw"]).strip()
        f = c["fields"]
        c["files"] = split_list(f.get("files", ""))
        c["deps"], c["contract_deps"] = parse_deps(f.get("depends", "none"))
        c["difficulty"] = f.get("difficulty", "").strip().upper()
        c["agent"] = (f.get("agent") or "any").strip().lower()
        c["red_check"] = "red-check" in f.get("gate", "").lower()
        c["allow_protected"] = bool(f.get("allow protected"))
        c["lane"] = (f.get("lane") or "").strip().lower()
    return cards


def split_list(value):
    items = []
    for part in re.split(r"[,\n]", value):
        part = part.strip().lstrip("-").strip().strip("`").strip()
        if part and part.lower() not in ("none", "n/a"):
            items.append(part)
    return items


def parse_deps(value):
    hard, contract = [], []
    for part in split_list(value):
        m = re.match(r"^(T\d+)\s*(\(contract\))?", part)
        if m:
            (contract if m.group(2) else hard).append(m.group(1))
    return hard, contract


def load(plan_dir):
    text = read_text(plan_dir)
    p = parse(text)
    p["dir"] = plan_dir
    p["id"] = p["meta"].get("id") or os.path.basename(plan_dir)
    p["text"] = text
    p["sha256"] = digest(text)
    return p


# ---------- lint ----------

def lint(plan, cfg):
    """Returns (errors, warnings). Errors block approval."""
    errs, warns = [], []
    ptype = plan["type"]
    if ptype not in TYPES:
        errs.append("title must be '# <Feature|Fix|Change|Chore>: <title>'")
    for key in ("id", "type", "scope", "repo", "branch", "base", "owner"):
        if not plan["meta"].get(key):
            errs.append("header is missing '- %s: …'" % key.capitalize())
    if plan["meta"].get("id") and plan["meta"]["id"] != os.path.basename(plan.get("dir", plan["meta"]["id"])):
        errs.append("header ID %s differs from the plan folder name" % plan["meta"]["id"])
    for s in COMMON_SECTIONS + TYPE_SECTIONS.get(ptype, []):
        if s not in plan["sections"]:
            errs.append("missing section '## %s'" % s)
        elif not plan["sections"][s].strip():
            errs.append("section '## %s' is empty (write 'none' with a reason if it does not apply)" % s)
    for n, line in enumerate(plan["text"].split("\n"), 1):
        if PLACEHOLDER.search(line):
            errs.append("line %d still has a template placeholder: %s" % (n, PLACEHOLDER.search(line).group(0)))
    scope = plan["sections"].get("Scope", "")
    if scope and not re.search(r"(?im)^\s*-?\s*\**out\b", scope):
        errs.append("Scope must list what is Out (explicitly not doing)")
    cards = plan["cards"]
    if not cards:
        errs.append("no task cards ('### T1 — <title>' under '## Task cards')")
    ids = [c["id"] for c in cards]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errs.append("duplicate card id %s" % dup)
    protected = cfg.get("protected_paths") or []
    manifests = cfg.get("manifests") or []
    for c in cards:
        cid = c["id"]
        for k in CARD_REQUIRED:
            if not c["fields"].get(k):
                errs.append("%s: missing '- %s: …'" % (cid, k.capitalize()))
        if "tests first" not in c["fields"] and "tests" not in c["fields"]:
            errs.append("%s: needs '- Tests first: …' (or '- Tests: none — <reason>')" % cid)
        elif "tests first" not in c["fields"] and not re.match(r"(?is)^none\b\W+\w.{4,}", c["fields"]["tests"]):
            errs.append("%s: 'Tests:' without tests must give a reason ('none — <reason>')" % cid)
        if c["difficulty"] and c["difficulty"] not in DIFFICULTY:
            errs.append("%s: Difficulty must be S, M, L or XL" % cid)
        lanes = cfg.get("lanes") or []
        if c["lane"] and lanes and c["lane"] not in lanes:
            errs.append("%s: Lane %r is not in config lanes (%s)" % (cid, c["lane"], ", ".join(lanes)))
        if c["agent"] not in CARD_AGENTS:
            errs.append("%s: Agent must be one of %s" % (cid, ", ".join(CARD_AGENTS)))
        for d in c["deps"] + c["contract_deps"]:
            if d not in ids:
                errs.append("%s: depends on unknown card %s" % (cid, d))
            if d == cid:
                errs.append("%s: depends on itself" % cid)
        for f in c["files"]:
            if f.startswith("/") or ".." in f.split("/"):
                errs.append("%s: file %r must be relative to the repo, inside it" % (cid, f))
            if core.glob_match(f, protected) and not c["allow_protected"]:
                errs.append("%s: %s is a protected path (generated/vendored); add '- Allow protected: <reason>' "
                            "only if a human agreed" % (cid, f))
            if core.glob_match(f, manifests):
                warns.append("%s: edits dependency manifest %s — needs 'wf approve --stack' by a human before "
                             "the agent can write it" % (cid, f))
        if c["difficulty"] == "XL" and len(c["files"]) > 8:
            warns.append("%s: XL card with %d files — split it" % (cid, len(c["files"])))
    cyc = find_cycle(cards)
    if cyc:
        errs.append("dependency cycle: %s" % " → ".join(cyc))
    else:
        for w, group in enumerate(waves(cards), 1):
            seen = {}
            for c in group:
                for f in c["files"]:
                    if f in seen:
                        warns.append("wave %d: %s and %s both edit %s — run them in separate worktrees or add a "
                                     "dependency" % (w, seen[f], c["id"], f))
                    seen.setdefault(f, c["id"])
    return errs, warns


def find_cycle(cards):
    graph = {c["id"]: c["deps"] for c in cards}
    state, stack = {}, []

    def visit(n):
        state[n] = 1
        stack.append(n)
        for d in graph.get(n, []):
            if d not in graph:
                continue
            if state.get(d) == 1:
                return stack[stack.index(d):] + [d]
            if not state.get(d):
                r = visit(d)
                if r:
                    return r
        stack.pop()
        state[n] = 2
        return None

    for n in graph:
        if not state.get(n):
            r = visit(n)
            if r:
                return r
    return None


def waves(cards):
    byid = {c["id"]: c for c in cards}
    level = {}

    def lvl(cid, seen=()):
        if cid in level:
            return level[cid]
        if cid in seen:
            return 0
        deps = [d for d in byid[cid]["deps"] if d in byid]
        level[cid] = 0 if not deps else 1 + max(lvl(d, seen + (cid,)) for d in deps)
        return level[cid]

    for c in cards:
        lvl(c["id"])
    out = [[] for _ in range(max(level.values()) + 1)] if level else []
    for c in cards:
        out[level[c["id"]]].append(c)
    return out


# ---------- approval ----------

def approval_file(plan_dir):
    return os.path.join(plan_dir, "approval.json")


def approval(plan_dir):
    return core.read_json(approval_file(plan_dir))


def approve(root, cfg, plan_dir, approver, note=""):
    plan = load(plan_dir)
    errs, warns = lint(plan, cfg)
    if errs:
        raise WfError("plan has %d lint error(s); fix them first:\n  - %s" % (len(errs), "\n  - ".join(errs)), 3)
    rec = {"plan": plan["id"], "sha256": plan["sha256"], "approved_by": approver, "approved_at": core.iso(),
           "cards": [c["id"] for c in plan["cards"]], "branch": plan["meta"].get("branch"), "note": note}
    core.save_json(approval_file(plan_dir), rec)
    core.append_jsonl(activity_file(plan_dir), event(plan["id"], "plan.approved", by=approver, msg=note,
                                                     data={"sha256": plan["sha256"][:12]}))
    return rec, warns


def revoke(plan_dir, by):
    plan = load(plan_dir)
    if os.path.exists(approval_file(plan_dir)):
        os.remove(approval_file(plan_dir))
    core.append_jsonl(activity_file(plan_dir), event(plan["id"], "plan.revoked", by=by))


# ---------- state ----------

def fold(plan, events, max_attempts=3):
    cards = {c["id"]: {"id": c["id"], "title": c["title"], "status": "TODO", "agent": None, "attempts": 0,
                       "started": None, "ended": None, "msg": "", "workspace": None, "session": None,
                       "difficulty": c["difficulty"], "deps": c["deps"], "files": c["files"],
                       "planned_agent": c["agent"], "lane": c["lane"], "windows": [], "released": False} for c in plan["cards"]}
    closed = False
    for e in events:
        name, cid = e.get("event", ""), e.get("card")
        if name == "plan.closed":
            closed = True
        if name == "plan.reopened":
            closed = False
        if not name.startswith("card.") or cid not in cards:
            continue
        c = cards[cid]
        c["msg"] = e.get("msg") or c["msg"]
        if name == "card.started":
            c.update(status="RUNNING", agent=e.get("agent"), started=e.get("ts"), ended=None, released=False,
                     workspace=(e.get("data") or {}).get("workspace"), session=(e.get("data") or {}).get("session"))
            c["windows"].append({"agent": e.get("agent"), "start": e.get("ts"), "end": None,
                                 "workspace": c["workspace"], "session": c["session"]})
        elif name == "card.red":
            c["status"] = "RED"
        elif name == "card.done":
            c["status"] = "REVIEW"
            close_window(c, e.get("ts"))
        elif name == "card.rework":
            c["attempts"] += 1
            c["status"] = "BLOCKED" if c["attempts"] >= max_attempts else "REWORK"
        elif name == "card.accepted":
            c["status"] = "ACCEPTED"
            c["ended"] = e.get("ts")
            close_window(c, e.get("ts"))
        elif name == "card.blocked":
            c["status"] = "BLOCKED"
            close_window(c, e.get("ts"))
        elif name == "card.deferred":
            c["status"] = "DEFERRED"
            c["released"] = bool((e.get("data") or {}).get("release"))
        elif name == "card.reset":
            c.update(status="TODO", attempts=0)
            close_window(c, e.get("ts"))
    return cards, closed


def close_window(c, ts):
    if c["windows"] and not c["windows"][-1]["end"]:
        c["windows"][-1]["end"] = ts


def state(root, cfg, plan_dir):
    plan = load(plan_dir)
    events = core.read_jsonl(activity_file(plan_dir))
    cards, closed = fold(plan, events, cfg.get("max_attempts", 3))
    appr = approval(plan_dir)
    if closed:
        pstate = "CLOSED"
    elif not appr:
        pstate = "DRAFT"
    elif appr.get("sha256") != plan["sha256"]:
        pstate = "CHANGED"
    else:
        sts = [c["status"] for c in cards.values()]
        if sts and "ACCEPTED" in sts and all(s in ("ACCEPTED", "DEFERRED") for s in sts):
            pstate = "DONE"
        elif any(s == "BLOCKED" for s in sts) and not any(s in ("RUNNING", "RED") for s in sts):
            pstate = "BLOCKED"
        elif all(s in ("TODO", "DEFERRED") for s in sts):
            pstate = "APPROVED"
        else:
            pstate = "ACTIVE"
    done = sum(1 for c in cards.values() if c["status"] == "ACCEPTED")
    return {"id": plan["id"], "title": plan["title"], "type": plan["type"], "scope": scope_of(root, plan_dir),
            "dir": plan_dir, "state": pstate, "branch": plan["meta"].get("branch"), "repo": plan["meta"].get("repo"),
            "owner": plan["meta"].get("owner"), "approval": appr, "cards": cards, "order": [c["id"] for c in plan["cards"]],
            "progress": "%d/%d" % (done, len(cards)), "events": events, "plan": plan}


def dep_met(st, dep):
    """A dependency is met when accepted, or deferred with --release-dependents (the deferral is the plan's decision)."""
    c = st["cards"].get(dep) or {}
    return c.get("status") == "ACCEPTED" or (c.get("status") == "DEFERRED" and c.get("released"))


def ready_cards(st, lane=None):
    out = []
    for cid in st["order"]:
        c = st["cards"][cid]
        if lane and c["lane"] != lane.lower():
            continue
        if c["status"] not in ("TODO", "REWORK"):
            continue
        if all(dep_met(st, d) for d in c["deps"]):
            out.append(c)
    return out
