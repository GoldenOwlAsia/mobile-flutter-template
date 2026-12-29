"""Token usage from the agents' own local transcripts, attributed to task cards by time window.

Sources (read-only, nothing leaves the machine):
- Claude Code: <config>/projects/<encoded-cwd>/**/*.jsonl — assistant lines carry message.usage, cwd, sessionId.
  Streaming writes the same message several times; lines are de-duplicated by message.id + requestId.
- Codex CLI: ~/.codex/sessions/**/rollout-*.jsonl — session_meta.payload.cwd, event_msg/token_count with
  info.last_token_usage. Compressed archives (.jsonl.zst) are skipped (no zstd in the stdlib).
- Cursor and Gemini keep no local token counts we can read: reported as not available.
Cost is computed only from prices the team writes in config usage.prices_per_mtok (no built-in price list).
"""
import glob
import json
import os

from . import core, plans


def encode_claude(path):
    return "".join(c if c.isalnum() else "-" for c in os.path.realpath(path))


def claude_dirs(cfg):
    dirs = list(cfg["usage"].get("claude_dirs") or [])
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    if env:
        dirs.append(os.path.join(env, "projects"))
    return [os.path.expanduser(d) for d in dirs]


def claude_records(root, cfg, since=None):
    prefix = encode_claude(root)
    seen, out = set(), []
    for base in claude_dirs(cfg):
        if not os.path.isdir(base):
            continue
        for d in os.listdir(base):
            if not (d == prefix or d.startswith(prefix + "-")):
                continue
            for f in glob.glob(os.path.join(base, d, "**", "*.jsonl"), recursive=True):
                if since and os.path.getmtime(f) < since.timestamp():
                    continue
                out += parse_claude(f, root, seen)
    return out


def parse_claude(path, root, seen):
    out = []
    real_root = os.path.realpath(root)
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"usage"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            msg = o.get("message") or {}
            u = msg.get("usage")
            if o.get("type") != "assistant" or not u:
                continue
            cwd = o.get("cwd") or ""
            if cwd and not os.path.realpath(cwd).startswith(real_root):
                continue
            key = (msg.get("id"), o.get("requestId"))
            if key in seen and key != (None, None):
                continue
            seen.add(key)
            out.append({"agent": "claude", "ts": core.parse_ts(o.get("timestamp")), "session": o.get("sessionId"),
                        "cwd": cwd, "model": msg.get("model") or "", "sidechain": bool(o.get("isSidechain")),
                        "input": int(u.get("input_tokens") or 0), "output": int(u.get("output_tokens") or 0),
                        "cache_read": int(u.get("cache_read_input_tokens") or 0),
                        "cache_write": int(u.get("cache_creation_input_tokens") or 0), "reasoning": 0})
    return out


def codex_records(root, cfg, since=None):
    out = []
    real_root = os.path.realpath(root)
    for base in cfg["usage"].get("codex_dirs") or []:
        base = os.path.expanduser(base)
        for f in glob.glob(os.path.join(base, "**", "rollout-*.jsonl"), recursive=True):
            if since and os.path.getmtime(f) < since.timestamp():
                continue
            out += parse_codex(f, real_root)
    return out


def parse_codex(path, real_root):
    out, cwd, session, model = [], None, None, ""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            p = o.get("payload") or {}
            t = o.get("type")
            if t == "session_meta":
                cwd, session = p.get("cwd"), p.get("id")
                if not cwd or not os.path.realpath(cwd).startswith(real_root):
                    return []
            elif t == "turn_context":
                model = p.get("model") or model
            elif t == "event_msg" and p.get("type") == "token_count":
                u = (p.get("info") or {}).get("last_token_usage") or {}
                if not u:
                    continue
                cached = int(u.get("cached_input_tokens") or 0)
                out.append({"agent": "codex", "ts": core.parse_ts(o.get("timestamp")), "session": session, "cwd": cwd,
                            "model": model, "sidechain": False,
                            "input": max(0, int(u.get("input_tokens") or 0) - cached),
                            "output": int(u.get("output_tokens") or 0), "cache_read": cached, "cache_write": 0,
                            "reasoning": int(u.get("reasoning_output_tokens") or 0)})
    return out


def total(rec):
    return rec["input"] + rec["output"] + rec["cache_read"] + rec["cache_write"]


def cost(rec, prices):
    p = prices.get(rec["model"]) or prices.get(rec["agent"])
    if not p:
        return None
    return (rec["input"] * p.get("input", 0) + rec["output"] * p.get("output", 0) + rec["reasoning"] * p.get("output", 0)
            + rec["cache_read"] * p.get("cache_read", 0) + rec["cache_write"] * p.get("cache_write", 0)) / 1e6


def attribute(root, cfg, records, states):
    """Assign each record to (plan, card) when it falls inside exactly one matching card window."""
    windows = []
    for st in states:
        for cid in st["order"]:
            for w in st["cards"][cid]["windows"]:
                windows.append((st["id"], cid, w, core.parse_ts(w["start"]), core.parse_ts(w["end"]) if w["end"] else None))
    for r in records:
        r["plan"], r["card"], r["why"] = None, None, "outside any card window"
        if not r["ts"]:
            continue
        hits = []
        for pid, cid, w, s, e in windows:
            if s and r["ts"] >= s and (e is None or r["ts"] <= e):
                if w.get("session") and r.get("session") and w["session"] != r["session"]:
                    continue
                if w.get("agent") and w["agent"] not in ("any", None) and w["agent"] != r["agent"]:
                    continue
                if w.get("workspace") and r.get("cwd") and not os.path.realpath(r["cwd"]).startswith(os.path.realpath(w["workspace"])):
                    continue
                hits.append((pid, cid, w))
        exact = [h for h in hits if h[2].get("session")]
        pick = exact if len(exact) == 1 else hits
        if len(pick) == 1:
            r["plan"], r["card"], r["why"] = pick[0][0], pick[0][1], "window"
        elif len(pick) > 1:
            r["why"] = "overlapping cards: " + ", ".join("%s/%s" % (h[0], h[1]) for h in pick)
    return records


def report(root, cfg, plan_ref=None, days=30):
    since = core.now() - __import__("datetime").timedelta(days=days)
    dirs = plans.all_plan_dirs(root)
    if plan_ref:
        dirs = [(s, plans.resolve(root, plan_ref))]
    states = [plans.state(root, cfg, d) for _, d in dirs]
    recs = [r for r in claude_records(root, cfg, since) + codex_records(root, cfg, since) if r["ts"] and r["ts"] >= since]
    attribute(root, cfg, recs, states)
    prices = cfg["usage"].get("prices_per_mtok") or {}
    by_card, by_agent, by_plan = {}, {}, {}
    for r in recs:
        t = total(r)
        c = cost(r, prices)
        for bucket, key in ((by_agent, "%s %s" % (r["agent"], r["model"])), (by_plan, r["plan"] or "(no plan)"),
                            (by_card, "%s/%s" % (r["plan"], r["card"]) if r["card"] else None)):
            if key is None:
                continue
            b = bucket.setdefault(key, {"tokens": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0,
                                        "calls": 0, "cost": 0.0, "priced": True})
            b["tokens"] += t
            b["calls"] += 1
            for k in ("input", "output", "cache_read", "cache_write"):
                b[k] += r[k]
            if c is None:
                b["priced"] = False
            else:
                b["cost"] += c
    if plan_ref:
        by_plan = {k: v for k, v in by_plan.items() if k != "(no plan)"}
    budgets = (cfg.get("budget") or {}).get("card_tokens") or {}
    over = []
    for st in states:
        for cid, c in st["cards"].items():
            b = by_card.get("%s/%s" % (st["id"], cid))
            limit = budgets.get(c["difficulty"])
            if b and limit:
                b["budget"] = limit
                if b["tokens"] > limit:
                    over.append({"card": "%s/%s" % (st["id"], cid), "tokens": b["tokens"], "budget": limit,
                                 "difficulty": c["difficulty"]})
    return {"since": core.iso(since), "records": len(recs), "by_agent": by_agent, "by_plan": by_plan,
            "by_card": by_card, "over_budget": over, "not_available": ["cursor (usage is kept server-side)", "gemini (no local token log)"]}
