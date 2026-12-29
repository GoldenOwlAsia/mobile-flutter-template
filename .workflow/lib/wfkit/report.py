"""Effect of the workflow, measured: compare time windows (before / after wf) from transcripts, plans, guard and git.

Every number comes from files already on the machine; nothing is estimated. Definitions:
- human wait: an agent's turn ended (final text) and the next prompt came later — time the agent sat waiting for a person.
- dead gap: no agent activity in the project for more than 30 minutes while no agent was waiting for a person
  (stalled turns, quota limits, crashed sessions).
- first-pass rate: accepted cards that needed no rework.
"""
import glob
import json
import os
import statistics

from . import core, plans, usage

DEAD_MIN = 30


def _window(text):
    a, _, b = text.partition("..")
    start, end = core.parse_ts(a), core.parse_ts(b) if b else core.now()
    if not start or not end:
        raise core.WfError("window must look like 2026-12-09T10:00..2026-12-09T18:00 (end optional): %r" % text)
    return start, end


def _claude_lines(root, cfg, start):
    real = os.path.realpath(root)
    prefix = usage.encode_claude(root)
    for base in usage.claude_dirs(cfg):
        if not os.path.isdir(base):
            continue
        for d in os.listdir(base):
            if not (d == prefix or d.startswith(prefix + "-")):
                continue
            for f in glob.glob(os.path.join(base, d, "**", "*.jsonl"), recursive=True):
                if os.path.getmtime(f) < start.timestamp():
                    continue
                rows = []
                with open(f, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        try:
                            o = json.loads(line)
                        except ValueError:
                            continue
                        if o.get("cwd") and not os.path.realpath(o["cwd"]).startswith(real):
                            rows = None
                            break
                        if o.get("type") in ("user", "assistant") and o.get("timestamp"):
                            rows.append(o)
                if rows:
                    yield f, "/subagents/" in f, rows


def _kind(o):
    """'prompt' (a person typed), 'result' (tool output), 'final' (turn ended), 'limit', 'work'."""
    msg = o.get("message") or {}
    c = msg.get("content")
    if o["type"] == "user":
        if isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
            return "result"
        return "prompt"
    parts = c if isinstance(c, list) else []
    if any(isinstance(x, dict) and x.get("type") == "tool_use" for x in parts):
        return "work"
    text = " ".join(x.get("text") or "" for x in parts if isinstance(x, dict))
    return "limit" if usage_limit(text) else "final"


def usage_limit(text):
    from .agents import LIMIT
    return bool(LIMIT.search(text or ""))


def window_metrics(root, cfg, start, end):
    inside = lambda t: t is not None and start <= t < end
    m = {"start": start.isoformat(), "end": end.isoformat(), "sessions": 0, "workers": 0, "requests": 0,
         "tokens": {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}, "human_wait_min": 0.0, "limit_hits": 0,
         "dead_gaps": 0, "dead_min": 0.0}
    timeline = []
    seen = set()
    for f, worker, rows in _claude_lines(root, cfg, start):
        rows = [(core.parse_ts(o["timestamp"]), o) for o in rows]
        rows = [(t, o) for t, o in rows if t]
        rows.sort(key=lambda x: x[0])
        active = False
        last_final = None
        for t, o in rows:
            k = _kind(o)
            if inside(t):
                active = True
                timeline.append((t, k))
                if o["type"] == "assistant":
                    msg = o.get("message") or {}
                    key = (msg.get("id"), o.get("requestId"))
                    u = msg.get("usage")
                    if u and key not in seen:
                        seen.add(key)
                        m["requests"] += 1
                        m["tokens"]["input"] += int(u.get("input_tokens") or 0)
                        m["tokens"]["output"] += int(u.get("output_tokens") or 0)
                        m["tokens"]["cache_read"] += int(u.get("cache_read_input_tokens") or 0)
                        m["tokens"]["cache_write"] += int(u.get("cache_creation_input_tokens") or 0)
                if k == "limit":
                    m["limit_hits"] += 1
                if k == "prompt" and last_final and inside(last_final) and not worker:
                    m["human_wait_min"] += (t - last_final).total_seconds() / 60
            last_final = t if k == "final" else (None if k != "limit" else None)
        if active:
            m["workers" if worker else "sessions"] += 1
    for r in usage.codex_records(root, cfg, start):
        if inside(r["ts"]):
            m["requests"] += 1
            for k in ("input", "output", "cache_read", "cache_write"):
                m["tokens"][k] += r[k]
            timeline.append((r["ts"], "work"))
    timeline.sort(key=lambda x: x[0])
    for (t1, k1), (t2, _) in zip(timeline, timeline[1:]):
        gap = (t2 - t1).total_seconds() / 60
        if gap > DEAD_MIN and k1 != "final":
            m["dead_gaps"] += 1
            m["dead_min"] += gap
    m["tokens"]["total"] = sum(m["tokens"].values())
    t = m["tokens"]
    m["context_per_request"] = round((t["input"] + t["cache_read"] + t["cache_write"]) / m["requests"]) if m["requests"] else None
    m["cache_share"] = round(t["cache_read"] / t["total"], 2) if t["total"] else None
    m.update(plan_metrics(root, cfg, inside))
    blocks = [e for e in core.read_jsonl(core.local_path(root, "guard.jsonl")) if inside(core.parse_ts(e.get("ts")))]
    m["guard_blocks"] = len(blocks)
    m["commits"] = 0
    if core.git_toplevel(root):
        out = core.git(root, "rev-list", "--all", "--count", "--since=" + start.isoformat(), "--until=" + end.isoformat())
        m["commits"] = int(out) if out.isdigit() else 0
    hours = max((end - start).total_seconds() / 3600, 1e-9)
    m["hours"] = round(hours, 2)
    m["tokens_per_hour"] = round(m["tokens"]["total"] / hours)
    m["output_per_hour"] = round(m["tokens"]["output"] / hours)
    m["commits_per_hour"] = round(m["commits"] / hours, 2)
    acc = m["cards_accepted"]
    m["tokens_per_card"] = round(m["tokens"]["total"] / acc) if acc else None
    m["human_wait_min"] = round(m["human_wait_min"], 1)
    m["dead_min"] = round(m["dead_min"], 1)
    return m


def plan_metrics(root, cfg, inside):
    accepted, rework, blocked, deferred, first_pass, cycle = 0, 0, 0, 0, 0, []
    for _, d in plans.all_plan_dirs(root):
        started, reworked = {}, {}
        for e in core.read_jsonl(plans.activity_file(d)):
            t, card, ev = core.parse_ts(e.get("ts")), e.get("card"), e.get("event")
            if ev == "card.started":
                started.setdefault(card, t)
            if ev == "card.rework":
                reworked[card] = reworked.get(card, 0) + 1
            if not inside(t):
                continue
            if ev == "card.accepted":
                accepted += 1
                first_pass += 0 if reworked.get(card) else 1
                if started.get(card):
                    cycle.append((t - started[card]).total_seconds() / 60)
            elif ev == "card.rework":
                rework += 1
            elif ev == "card.blocked":
                blocked += 1
            elif ev == "card.deferred":
                deferred += 1
    return {"cards_accepted": accepted, "reworks": rework, "cards_blocked": blocked, "cards_deferred": deferred,
            "first_pass_rate": round(first_pass / accepted, 2) if accepted else None,
            "card_minutes_median": round(statistics.median(cycle), 1) if cycle else None}


ROWS = [("Window length (hours)", "hours"), ("Agent sessions (managers)", "sessions"), ("Worker subagents", "workers"), ("Model requests", "requests"),
        ("Output tokens", ("tokens", "output")), ("Input tokens (fresh)", ("tokens", "input")),
        ("Cache read tokens", ("tokens", "cache_read")), ("Cache write tokens", ("tokens", "cache_write")),
        ("All tokens", ("tokens", "total")), ("Tokens per hour", "tokens_per_hour"),
        ("Output tokens per hour", "output_per_hour"), ("Commits", "commits"), ("Commits per hour", "commits_per_hour"), ("Cards accepted", "cards_accepted"),
        ("Tokens per accepted card", "tokens_per_card"), ("Context per request (tokens)", "context_per_request"),
        ("Share of tokens that are cache reads", "cache_share"), ("First-pass acceptance", "first_pass_rate"),
        ("Reworks", "reworks"), ("Cards blocked", "cards_blocked"), ("Median minutes per card", "card_minutes_median"),
        ("Agent waiting for a person (min)", "human_wait_min"), ("Dead gaps > 30 min", "dead_gaps"),
        ("Dead time (min)", "dead_min"), ("Quota limit hits", "limit_hits"), ("Guard blocks", "guard_blocks")]


def _get(m, key):
    return m[key[0]][key[1]] if isinstance(key, tuple) else m.get(key)


def _fmt(v):
    if v is None:
        return "–"
    if isinstance(v, float) and v < 1.5 and v != int(v):
        return "%d%%" % round(v * 100) if v <= 1 else "%.1f" % v
    return "{:,}".format(int(v)) if float(v) == int(v) else "%.1f" % v


def markdown(windows, project):
    head = "| Metric | " + " | ".join("%s → %s" % (w["start"][:16], w["end"][:16]) for w in windows)
    head += " | Change |" if len(windows) == 2 else " |"
    L = ["# Workflow report — %s" % project, "", head, "|" + " --- |" * (len(windows) + 1 + (len(windows) == 2))]
    for label, key in ROWS:
        vals = [_get(w, key) for w in windows]
        row = "| %s | %s |" % (label, " | ".join(_fmt(v) for v in vals))
        if len(windows) == 2:
            a, b = vals
            ch = "–" if a in (None, 0) or b is None else "%+d%%" % round(100 * (b - a) / a)
            row += " %s |" % ch
        L.append(row)
    L += ["", "Hours differ between windows: compare rates (per card, per hour) rather than totals when they do.",
          "Definitions: human wait = agent turn ended until a person replied; dead gap = no agent activity for over "
          "%d min while nobody was waiting for a person." % DEAD_MIN]
    return "\n".join(L) + "\n"


def markdown_with_tips(windows, project, cfg):
    md = markdown(windows, project)
    t = tips(windows[-1], cfg)
    if t:
        md += "\n## Where to save (from the last window)\n\n" + "\n".join("- " + x for x in t) + "\n"
    return md


def tips(w, cfg):
    """Concrete savings, each tied to a number measured in this window."""
    out = []
    if (w.get("context_per_request") or 0) > 120000:
        out.append("Context per request is %s tokens: every model call re-reads that much. Start a fresh session per card "
                   "(`wf brief` gives the worker everything in ~6k tokens) and keep managers short-lived; this is where "
                   "most tokens go (%s of all tokens are cache reads)." % (_fmt(w["context_per_request"]), _fmt(w["cache_share"])))
    if w.get("limit_hits"):
        r = cfg.get("routing") or {}
        out.append("%d quota-limit hit(s): route S/M cards to another provider so work continues when one account is "
                   "out (config routing S/M agent now: %s / %s; e.g. \"codex\" or \"cursor\")." % (
                       w["limit_hits"], (r.get("S") or {}).get("agent", "any"), (r.get("M") or {}).get("agent", "any")))
    if w.get("human_wait_min", 0) > 60:
        out.append("Agents waited %s min for a person. Batch questions into one decision list per lane, and let the "
                   "plan pre-answer them (scope, signed decisions) so managers do not stop." % _fmt(w["human_wait_min"]))
    if w.get("dead_min", 0) > 30:
        out.append("%s min with no agent activity while nobody was asked anything: a stall or a crash. `wf dash` marks "
                   "such agents \"maybe stuck\" after 10 min." % _fmt(w["dead_min"]))
    if w.get("workers") and w.get("sessions") and w["workers"] / w["sessions"] > 3:
        out.append("%d workers for %d managers: good — workers start small. Check that managers do not re-read worker "
                   "transcripts; ask workers for the fixed short report only." % (w["workers"], w["sessions"]))
    return out


def run(root, cfg, specs):
    wins = [_window(s) for s in specs]
    return [window_metrics(root, cfg, a, b) for a, b in wins]
