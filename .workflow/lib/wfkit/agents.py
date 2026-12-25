"""Who is working right now: one row per agent session, from the agents' own local transcripts (+ Orca when present).

Read-only and token-free. Claude Code sessions give a title, working folder, last action and subagents (workers);
Codex rollouts give tokens and activity. Orca's agent list adds sessions it runs (any agent) and the live turn state.
Parsed files are cached by (mtime, size), so a refresh every few seconds only reads what changed.
"""
import datetime as _dt
import glob
import json
import os
import re

from . import core, usage

WINDOW_H = 24
BUCKETS, BUCKET_MIN = 18, 10
LIMIT = re.compile(r"(?i)hit your .{0,40}limit|usage limit reached|rate limit")
_cache = {}


def _short(text, n=110):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def _action(c):
    name, inp = c.get("name") or "tool", c.get("input") or {}
    arg = inp.get("description") or inp.get("command") or inp.get("file_path") or inp.get("pattern") or \
        inp.get("prompt") or inp.get("url") or ""
    if name in ("Read", "Edit", "Write", "MultiEdit") and inp.get("file_path"):
        arg = os.path.basename(inp["file_path"])
    return _short("%s: %s" % (name, arg) if arg else name)


def parse_claude(path, real_root):
    """Summary of one transcript, or None when it belongs to another project."""
    s = {"title": None, "cwd": None, "first": None, "last": None, "model": "", "events": [], "doing": "",
         "ended": False, "limit": False, "prompt": None, "sidechain": "/subagents/" in path}
    seen = set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            t = o.get("type")
            if t == "custom-title":
                s["title"] = o.get("customTitle") or s["title"]
                s["custom"] = True
            elif t == "ai-title" and not s.get("custom"):
                s["title"] = o.get("aiTitle") or s["title"]
            if o.get("cwd"):
                if not os.path.realpath(o["cwd"]).startswith(real_root):
                    return None
                s["cwd"] = o["cwd"]
            ts = o.get("timestamp")
            if ts and t in ("user", "assistant"):
                s["first"] = s["first"] or ts
                s["last"] = ts
            if t == "user":
                c = (o.get("message") or {}).get("content")
                if s["prompt"] is None and isinstance(c, str):
                    s["prompt"] = c
                elif s["prompt"] is None and isinstance(c, list):
                    s["prompt"] = next((x.get("text") for x in c if isinstance(x, dict) and x.get("type") == "text"), None)
                text = _user_text(c)
                if text:
                    s["mail"] = bool(MAIL.match(text))
                s["ended"] = False
            elif t == "assistant":
                msg = o.get("message") or {}
                s["model"] = msg.get("model") or s["model"]
                content = msg.get("content") or []
                tools = [c for c in content if isinstance(c, dict) and c.get("type") == "tool_use"]
                texts = [c.get("text") for c in content if isinstance(c, dict) and c.get("type") == "text" and c.get("text")]
                if tools:
                    s["doing"], s["ended"] = _action(tools[-1]), False
                elif texts:
                    s["doing"], s["ended"] = _short(texts[-1]), True
                    s["limit"] = bool(LIMIT.search(texts[-1]))
                u = msg.get("usage")
                key = (msg.get("id"), o.get("requestId"))
                if u and key not in seen:
                    seen.add(key)
                    n = sum(int(u.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                          "cache_creation_input_tokens"))
                    s["events"].append((ts, n))
    if not s["last"]:
        return None
    return s


def _cached(path, real_root):
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (path, real_root)
    hit = _cache.get(key)
    if hit and hit[0] == (st.st_mtime_ns, st.st_size):
        return hit[1]
    val = parse_claude(path, real_root)
    _cache[key] = ((st.st_mtime_ns, st.st_size), val)
    return val


def _where(root, cwd):
    if not cwd:
        return "main"
    r = core.rel_to(root, os.path.realpath(cwd))
    if r is None:
        return os.path.basename(cwd)
    m = re.search(r"(?:^|/)worktrees/([^/]+)", r)
    return m.group(1) if m else "main"


MAIL = re.compile(r"^\s*(You have \d+ orchestration message|<task-notification|<system-reminder|\[SYSTEM NOTIFICATION|"
                  r"Another Claude session sent|<agent-message|<cross-session-message)", re.I)


def _user_text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return next((x.get("text") for x in c if isinstance(x, dict) and x.get("type") == "text" and x.get("text")), None)
    return None


def _state(s, now, worker):
    last = core.parse_ts(s["last"])
    quiet = (now - last).total_seconds() if last else 1e9
    if s["limit"]:
        return "limit"
    if s["ended"]:
        if worker:
            return "done"
        if s.get("mail"):
            return "idle" if quiet < 12 * 3600 else "stopped"
        return "waiting" if quiet < 12 * 3600 else "stopped"
    if quiet < 120:
        return "working"
    if quiet < 3600:
        return "stuck" if quiet > 600 else "working"
    return "stopped"


def _recent(events, now):
    since = now - _dt.timedelta(hours=WINDOW_H)
    return sum(n for ts, n in events if (core.parse_ts(ts) or since) >= since)


def _burn(events, now):
    b = [0] * BUCKETS
    for ts, n in events:
        t = core.parse_ts(ts)
        if not t:
            continue
        i = int((now - t).total_seconds() // (BUCKET_MIN * 60))
        if 0 <= i < BUCKETS:
            b[BUCKETS - 1 - i] += n
    return b


LANE = re.compile(r"(?i)\b(?:làn|lane)[\s_-]*([a-z0-9])\b")


def lane_of(title, where):
    m = LANE.search(title or "") or LANE.search(where or "")
    return m.group(1).lower() if m else ""


def _row(root, s, sid, now, worker=False):
    return {"id": sid, "title": s["title"] or _short((s["prompt"] or "").split("\n")[0], 70) or sid[:8], "agent": "claude",
            "model": s["model"], "where": _where(root, s["cwd"]), "state": _state(s, now, worker), "doing": s["doing"],
            "last": s["last"], "started": s["first"], "tokens": _recent(s["events"], now),
            "burn": _burn(s["events"], now), "orca": None, "workers": []}


def claude_sessions(root, cfg, now):
    real = os.path.realpath(root)
    prefix = usage.encode_claude(root)
    since = now.timestamp() - WINDOW_H * 3600
    mains, workers, files = {}, [], set()
    for base in usage.claude_dirs(cfg):
        if not os.path.isdir(base):
            continue
        for d in os.listdir(base):
            if not (d == prefix or d.startswith(prefix + "-")):
                continue
            for f in glob.glob(os.path.join(base, d, "**", "*.jsonl"), recursive=True):
                if os.path.getmtime(f) < since or os.path.realpath(f) in files:
                    continue
                files.add(os.path.realpath(f))
                s = _cached(f, real)
                if not s:
                    continue
                if s["sidechain"]:
                    parent = os.path.basename(os.path.dirname(os.path.dirname(f)))
                    workers.append((parent, _row(root, s, os.path.basename(f)[:-6], now, worker=True)))
                else:
                    sid = os.path.basename(f)[:-6]
                    mains[sid] = _row(root, s, sid, now)
    for parent, w in workers:
        if parent in mains:
            mains[parent]["workers"].append(w)
        else:
            mains[w["id"]] = w
    for m in mains.values():
        m["workers"].sort(key=lambda w: w["last"] or "", reverse=True)
        m["tokens"] += sum(w["tokens"] for w in m["workers"])
    return list(mains.values())


def codex_sessions(root, cfg, now):
    since = now - _dt.timedelta(hours=WINDOW_H)
    by = {}
    for r in usage.codex_records(root, cfg, since):
        if not r["ts"] or r["ts"] < since:
            continue
        b = by.setdefault(r["session"], {"events": [], "model": "", "cwd": r["cwd"]})
        b["events"].append((r["ts"].isoformat(), usage.total(r)))
        b["model"] = r["model"] or b["model"]
    out = []
    for sid, b in by.items():
        last = max(ts for ts, _ in b["events"])
        quiet = (now - core.parse_ts(last)).total_seconds()
        out.append({"id": sid, "title": "codex " + str(sid)[:8], "agent": "codex", "model": b["model"],
                    "where": _where(root, b["cwd"]), "state": "working" if quiet < 180 else "waiting" if quiet < 12 * 3600 else "stopped",
                    "doing": "", "last": last, "started": min(ts for ts, _ in b["events"]),
                    "tokens": sum(n for _, n in b["events"]), "burn": _burn(b["events"], now), "orca": None, "workers": []})
    return out


def orca_agents(timeout=6):
    import shutil
    import subprocess
    if not shutil.which("orca"):
        return []
    try:
        r = subprocess.run(["orca", "agent", "list", "--json"], capture_output=True, text=True, timeout=timeout)
        return (json.loads(r.stdout).get("result") or {}).get("agents") or []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


ORCA_STATE = {"working": "working", "waiting": "waiting", "blocked": "waiting", "done": "idle", "idle": "idle"}
ORDER = {"working": 0, "stuck": 1, "limit": 2, "waiting": 3, "idle": 4, "done": 5, "stopped": 6}


def clean_title(title, where, sid):
    """Sessions started by an agent message get that message as their title: show where they run instead."""
    t = (title or "").strip()
    if not t or MAIL.match(t):
        return "%s · %s" % (where or "session", (sid or "")[:6])
    return t


def collect(root, cfg, orca=None, now=None):
    now = now or _dt.datetime.now(_dt.timezone.utc)
    rows = claude_sessions(root, cfg, now) + codex_sessions(root, cfg, now)
    real = os.path.realpath(root)
    orca = orca_agents() if orca is None else orca
    for a in orca:
        path = str(a.get("worktreeId") or "").split("::", 1)[-1]
        if not path or not os.path.realpath(path).startswith(real):
            continue
        title = (a.get("title") or "").strip()
        said = _short(a.get("lastAssistantMessage") or "")
        hit = [r for r in rows if r["agent"] == (a.get("agent") or r["agent"]) and not r["orca"]
               and ((r["title"] or "").strip() == title or (said and r["doing"] == said))]
        hit.sort(key=lambda r: r["last"] or "", reverse=True)
        st = a.get("state") or ""
        if hit:
            r = hit[0]
            r["orca"] = st
            if st == "working" and r["state"] in ("waiting", "stuck", "stopped"):
                r["state"] = "working"
        else:
            upd = a.get("updatedAt")
            last = _dt.datetime.fromtimestamp(upd / 1000, _dt.timezone.utc).isoformat() if isinstance(upd, (int, float)) else None
            rows.append({"id": a.get("orcaSessionId") or title, "title": clean_title(title, _where(root, path), a.get("orcaSessionId") or ""), "agent": a.get("agent") or "?",
                         "model": "", "where": _where(root, path), "state": ORCA_STATE.get(st, "waiting"),
                         "doing": _short(a.get("lastAssistantMessage") or ""), "last": last, "started": None,
                         "tokens": None, "burn": None, "orca": st, "workers": []})
    for r in rows:
        r["title"] = clean_title(r["title"], r.get("where"), r.get("id"))
        r["lane"] = lane_of(r["title"], r["where"])
        for w in r["workers"]:
            w["lane"] = r["lane"]
    rows.sort(key=lambda r: (ORDER.get(r["state"], 9), -(core.parse_ts(r["last"]).timestamp() if r["last"] else 0)))
    return rows
