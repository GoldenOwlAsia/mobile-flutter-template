"""Import an existing plan written as markdown tables (one row per card) into a wf plan.

Recognised table columns (case-insensitive, any order): ID, Card/Task/Title, Files, Reads, Needs/Depends, Who/Agent,
Flags, Done when. A line `Lane X · …` (or `Lane X`) before a table sets the lane of its rows. Original ids are kept in
the card titles; dependencies between imported rows become `Depends:`, others become prerequisites in `Do`.
"""
import os
import re

from . import core, plans
from .core import WfError

CRITICAL = ("auth", "send", "contract", "data", "money", "payment", "security", "migration")
HUMAN = ("person", "user", "human", "owner")


def section_lines(text, section):
    lines = text.split("\n")
    start, level = None, 0
    for i, l in enumerate(lines):
        m = re.match(r"^(#+)\s+(.*)$", l)
        if m and section.lower() in m.group(2).lower():
            start, level = i, len(m.group(1))
            break
    if start is None:
        raise WfError("no heading containing %r in the source plan" % section)
    end = len(lines)
    for j in range(start + 1, len(lines)):
        m = re.match(r"^(#+)\s", lines[j])
        if m and len(m.group(1)) <= level:
            end = j
            break
    return lines[start], lines[start + 1:end]


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_rows(lines):
    rows, lane, header, wave = [], "", None, ""
    for l in lines:
        h = re.match(r"^#+\s+(.*)$", l)
        if h:
            wave = h.group(1).strip()
            continue
        m = re.match(r"^\s*Lane\s+([A-Za-z0-9]+)\b", l)
        if m:
            lane = m.group(1).lower()
            header = None
            continue
        if not l.strip().startswith("|"):
            header = None if not l.strip() else header
            continue
        cs = cells(l)
        low = [c.lower() for c in cs]
        if "id" in low and any(x in low for x in ("card", "task", "title")):
            header = low
            continue
        if header is None or set("".join(cs)) <= set("-: "):
            continue
        row = dict(zip(header, cs))
        row["_lane"], row["_wave"] = lane, wave
        rows.append(row)
    return rows


def col(row, *names):
    for n in names:
        if row.get(n):
            return row[n]
    return ""


def files_of(text):
    ticks = re.findall(r"`([^`]+)`", text)
    out = []
    for t in ticks or [text]:
        t = t.strip()
        if not t or " " in t and not ticks:
            continue
        out.append(t + "**" if t.endswith("/") else t)
    return out


def import_plan(root, cfg, source, section, title=None, scope=None, branch=None, replace=None):
    with open(source, encoding="utf-8") as f:
        text = f.read()
    heading, body = section_lines(text, section)
    rows = [r for r in parse_rows(body) if col(r, "id")]
    if not rows:
        raise WfError("no card table rows under %r" % heading.strip("# "))
    ids = {col(r, "id"): "T%d" % (i + 1) for i, r in enumerate(rows)}
    for oid, t in list(ids.items()):
        short = oid.split("-", 1)[1] if "-" in oid else None
        if short and short not in ids:
            ids[short] = t
    bullets = [re.sub(r"^\s*-\s*", "", l) for l in body if re.match(r"^\s*-\s+", l) and not l.strip().startswith("|")]
    goal = next((b.split(":", 1)[1].strip() for b in bullets if b.lower().startswith("goal:")), heading.strip("# "))
    exit_ = next((b.split(":", 1)[1].strip() for b in bullets if b.lower().startswith("exit:")), goal)
    notes = [b for b in bullets if not b.lower().startswith(("goal:", "exit:"))]
    if replace:
        d = replace
        old = plans.load(d)
        title = title or old["title"]
    else:
        title = title or heading.strip("# ").strip()
        d = plans.new_plan(root, cfg, "feature", title, scope=scope, branch=branch)
    meta = plans.parse(plans.read_text(d))["meta"]
    lanes = sorted({r["_lane"] for r in rows if r["_lane"]})
    contracts = [col(r, "id") + " — " + col(r, "card", "task", "title")[:120] for r in rows if "contract" in col(r, "flags").lower()]
    L = ["# Feature: %s" % title, ""]
    for k in ("id", "type", "scope", "repo", "branch", "base", "owner", "created"):
        L.append("- %s: %s" % (k.capitalize(), meta.get(k, "")))
    L += ["- Ticket: none", "- Source: %s › %s" % (os.path.relpath(source, root) if source.startswith(root) else os.path.basename(source),
                                                    heading.strip("# ").strip()), ""]
    L += ["## Goal", goal, "", "## Scope", "- In: the %d cards imported from the source section%s" % (
        len(rows), (" (lanes %s)" % ", ".join(lanes)) if lanes else ""),
          "- Out: everything else in the source plan; rows added later need a plan edit and a new approval", "",
          "## Acceptance criteria", "- [ ] %s" % exit_, "", "## Context",
          "| File / doc | Why it was read |", "| --- | --- |", "| %s | source plan, section '%s' |" % (
              os.path.basename(source), heading.strip("# ").strip()), ""]
    L += ["## Contract changes"] + (["- " + c for c in contracts] or ["none — no contract cards in this section"]) + [""]
    L += ["## Risks"] + (["- " + n for n in notes] or ["- none recorded in the source section"]) + [""]
    L += ["## Task cards", ""]
    for r in rows:
        oid = col(r, "id")
        t = ids[oid]
        name = col(r, "card", "task", "title")
        flags = col(r, "flags").replace("`", "").strip()
        crit = any(c in flags.lower() for c in CRITICAL)
        who = col(r, "who", "agent").lower()
        needs = [n.strip() for n in re.split(r"[,;]", col(r, "needs", "depends")) if n.strip() and n.strip() not in ("—", "-")]
        deps, external = [], []
        for n in needs:
            if n in ids:
                deps.append(ids[n])
                continue
            m = re.match(r"(?i)^waves?\s+([A-Z0-9])\s*(?:[–-]|to)\s*([A-Z0-9])$", n) or re.match(r"(?i)^waves?\s+([A-Z0-9])$", n)
            if m:
                lo, hi = m.group(1).upper(), (m.group(2) if m.lastindex > 1 else m.group(1)).upper()
                hit = [ids[col(x, "id")] for x in rows if x is not r and re.search(r"(?i)wave\s+([A-Z0-9])\b", x["_wave"])
                       and lo <= re.search(r"(?i)wave\s+([A-Z0-9])\b", x["_wave"]).group(1).upper() <= hi]
                if hit:
                    deps += hit
                    continue
            external.append(n)
        deps = sorted(set(deps), key=lambda t: int(t[1:]))
        files = files_of(col(r, "files")) or ["«files for %s: the source row gives none (%s)»" % (oid, col(r, "files") or "empty")]
        L += ["### %s — [%s] %s" % (t, oid, name.split(" — ")[0][:90]),
              "- Files: %s" % ", ".join(files),
              "- Depends: %s" % (", ".join(deps) or "none"),
              "- Difficulty: %s" % ("L" if crit else "M"),
              "- Agent: %s" % ("human" if any(h in who or h in flags.lower() for h in HUMAN) else "any")]
        if r["_lane"]:
            L.append("- Lane: %s" % r["_lane"])
        if flags and flags not in ("—", "-"):
            L.append("- Flags: %s" % flags)
        if crit:
            L.append("- Gate: red-check")
        reads = col(r, "reads")
        if reads:
            L.append("- Read first: %s" % reads)
        L += ["- Tests first: one named test per 'Done when' clause, written and failing before the code",
              "- Do: %s%s" % (name, ("; prerequisites outside this plan: " + ", ".join(external)) if external else ""),
              "- Done when: %s" % (col(r, "done when") or "«done when»"),
              "- Verify: the card's tests plus the file-scoped gates in .workflow/config.json", ""]
    L += ["## Verification", "- Gates: the full gates in .workflow/config.json; compare with baseline.md; `wf drift` clean", ""]
    with open(os.path.join(d, "plan.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    if replace:
        core.append_jsonl(plans.activity_file(d), plans.event(
            meta.get("id"), "plan.reimported", by=core.git_user(root), msg=heading.strip("# ").strip(),
            data={"from": old["sha256"][:12], "to": plans.load(d)["sha256"][:12], "cards": len(rows)}))
    todo = sum(1 for l in L if "«" in l)
    return d, lanes, len(rows), todo
