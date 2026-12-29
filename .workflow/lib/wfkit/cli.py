"""wf — agent-agnostic plan-driven workflow. Every agent (and human) uses the same commands."""
import argparse
import json
import os
import re
import sys

from . import VERSION, core, plans, tasks
from .core import WfError

HELP = """wf %s — plan-driven workflow for any AI agent (Claude Code, Codex, Cursor, Gemini, …)

Start here (most days you need only these)
  wf status              what is open, and what waits for you
  wf dash --open         the board in your browser
  wf approve <id>        sign a plan your agent wrote (you, in your own terminal)
  wf doctor              something feels wrong? this checks the install
  Ask your agent: "use wf-plan for <task>" — it writes the plan, you sign, it builds.

All commands
Setup      wf init <dir> [--apply] [--preset claude] [--tracking shared|private] [--profile full|guard|observe] [--agents claude,codex,cursor,gemini]
           wf sync [--apply] · wf doctor · wf uninstall [--apply] [--purge]
           wf skills list|enable|disable <onboard triage plan execute card review ask>
Discover   wf scan · wf baseline [gate…] · wf drift [base]
Plan       wf plan new <feature|fix|change|chore> "<title>" [--local|--shared] [--branch b]
           wf plan import <existing-plan.md> "<section heading>" ["<title>"] [--local] [--replace <draft>]   (tables → cards)
           wf plan list [--all] · wf plan show <id> · wf plan lint <id>
Approve    wf approve <id> · wf approve --revoke <id> · wf approve --stack "<reason>"   (humans only)
           wf approve --go <id|*> [--hours 12] [--note "…"]   (human: let agents work on a draft for a while, logged)
Execute    wf status [id] · wf next <id> · wf brief <id> <card> [--agent a] [--workspace dir]
           wf task start|red|done|accept|rework|block|defer <id> <card> [--agent a] [--msg "…"]
           wf task reset <id> <card> (humans only) · wf note <id> "<msg>" [--card T1] [--lane a --to lane-b]
           wf next <id> --lane b · wf status <id> --lane b       (lanes: one main manager + lane managers)
           wf run <id> <card> [--agent claude|codex|cursor|gemini] [--via orca] [--model m] [--exec] [--worktree]
           wf team <id> [--here] [--exec]   (one lane manager per lane via Orca; config lane_agents)
           wf worktree create|diff|merge|remove|list [id] · wf close <id> [--reopen]
           wf worktree setup   (run in a new worktree, e.g. as Orca's setup script: adds the guard hooks)
           wf brief <id> <card> --json   (route: agent, model, effort + brief path; Claude: Agent tool, wf-worker)
Observe    wf log [id] [--limit N] [--json] · wf usage [id] [--days N] [--json] · wf dash [--port N] [--open]
           wf report [--since T] [--until T] | --compare A..B C..D [--save] [--json]   (before/after effect)
Hooks      wf guard --agent claude|codex|cursor|gemini   (reads the hook JSON on stdin)

Plans: shared = .workflow/plans/<id> (committed, the team sees it) · local = .workflow/local/plans/<id> (yours only).
Docs: .workflow/playbooks/ (what agents follow) · README of the template repo (what people follow).
""" % VERSION


def out(obj, as_json):
    if as_json:
        print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))
        return True
    return False


def root_cfg():
    root = core.find_root()
    return root, core.load_config(root)


def interactive_confirm(prompt, expect):
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise WfError("this decision needs a human at an interactive terminal (no TTY here). Run it yourself in "
                      "your own terminal — agents are not allowed to approve.", 4)
    sys.stdout.write(prompt)
    sys.stdout.flush()
    answer = sys.stdin.readline().strip()
    if answer != expect:
        raise WfError("not confirmed (expected %r)" % expect, 4)


HELD = ("HELD: no card may start until a person signs it (wf approve %s) "
        "or opens a work window (wf approve --go %s --hours N) in their own terminal. "
        "Do this before leaving agents unattended.")


def print_plan_summary(st, cfg, lane=None):
    p = st["plan"]
    go = core.go_active(st["dir"].split("/.workflow/")[0], st["id"]) if st["state"] in ("DRAFT", "CHANGED") else None
    if go:
        print("GO until %s by %s%s — work is recorded as 'go'; sign the plan before merging" % (
            go["until"][11:16], go.get("by"), (": " + go["note"]) if go.get("note") else ""))
    elif st["state"] in ("DRAFT", "CHANGED"):
        print(HELD % (st["id"], st["id"]))
    print("%s  [%s · %s · %s]  branch %s  owner %s" % (st["id"], st["type"], st["scope"], st["state"], st["branch"], st["owner"]))
    print("  " + st["title"])
    for w, group in enumerate(plans.waves(p["cards"]), 1):
        print("  wave %d:" % w)
        for c in group:
            if lane and c["lane"] != lane.lower():
                continue
            s = st["cards"][c["id"]]
            print("    %-4s %-9s %-2s %-6s %-5s %s%s" % (c["id"], s["status"], c["difficulty"] or "?", c["agent"], c["lane"] or "-", c["title"],
                                                 ("  — " + s["msg"]) if s["msg"] else ""))


# ---------- commands ----------

def cmd_init(a):
    from . import installer
    agents = [x.strip() for x in a.agents.split(",")] if a.agents else None
    target = a.dir or "."
    if a.sync:
        target = core.find_root()
    from . import scan
    root = os.path.abspath(target)
    first = not os.path.isfile(core.wf_path(root, "context", "project-map.json"))
    before = scan.scan(root, write=False) if first and os.path.isdir(root) else None
    skills = [x.strip() for x in a.skills.split(",") if x.strip()] if a.skills is not None else None
    plan, cfg = installer.install(target, apply=a.apply, tracking=a.tracking, agents=agents, mode=a.mode,
                                  language=a.language, skills=skills, profile=a.profile, preset=a.preset)
    report_changes(plan, a.apply, "install", a.verbose)
    for n in plan.notes:
        print("\nNote: " + n)
    if before and not a.apply:
        print("\nProject scan (read-only): risk %s · %d files · %d test files · mode would be %s" % (
            before["risk_level"], before["files"], before["test_files"], cfg["mode"]))
        for x in before["risks"][:8]:
            print("  ! " + x)
    if a.apply:
        if before:
            r = before
            scan.write_map(root, r)
            print("\nScan: risk level %s, %d files, %d test files. Map: .workflow/context/project-map.md" % (
                r["risk_level"], r["files"], r["test_files"]))
            for x in r["risks"][:8]:
                print("  ! " + x)
        print("\nProfile %s · mode %s · flow %s · plan gate %s · tracking %s · agents %s" % (
            cfg["profile"], cfg["mode"], cfg["flow"], "on" if cfg["enforce"]["plan_gate"] else "off", cfg["tracking"],
            ",".join(cfg["agents"])))
        print({"full": "Next: open your agent in this folder and ask it to run the onboard playbook (skill wf-onboard), "
                       "then .workflow/wf doctor",
               "guard": "Next: .workflow/wf doctor. The team's own agent workflow is unchanged; wf now guards secrets and "
                        "the stack, and `wf dash` shows the agents. Plans are optional: wf plan new|import.",
               "observe": "Next: .workflow/wf dash --open (agents and tokens). Nothing in the agents' config was changed."}
              [cfg["profile"]])
        if cfg.get("language") == "vi":
            print({"full": "Tiếp theo: mở agent trong thư mục này, nhờ nó chạy skill wf-onboard (đọc dự án, điền luật), "
                           "rồi chạy .workflow/wf doctor. Hướng dẫn: docs/fresher.md của repo workflow-template.",
                   "guard": "Tiếp theo: .workflow/wf doctor. Workflow riêng của team giữ nguyên; wf chỉ chặn đọc bí mật "
                            "và đổi stack, `wf dash` để xem agent.",
                   "observe": "Tiếp theo: .workflow/wf dash --open. Không đổi gì trong cấu hình agent."}[cfg["profile"]])
    return 0


GROUPED = re.compile(r"^(\.workflow/|\.[a-z]+/(skills|commands)/)")


def report_changes(plan, applied, what, verbose=False):
    if not plan.changes:
        print("Nothing to change — already up to date.")
        return
    print(("Applied" if applied else "Dry run — would apply") + " %d change(s):" % len(plan.changes))
    groups = {}
    for action, path in plan.changes:
        m = None if verbose else GROUPED.match(path)
        if m:
            groups.setdefault((action, m.group(1)), []).append(path)
        else:
            print("  %-14s %s" % (action, path))
    for (action, prefix), paths in sorted(groups.items(), key=lambda x: x[0][1]):
        print("  %-14s %s… %d file(s) owned by wf" % (action, prefix, len(paths)))
    if groups:
        print("  (--verbose lists every file)")
    if not applied:
        print("\nNothing was written. Review the list, then re-run with --apply. Existing files are only touched "
              "inside the wf block / wf hook entries, and are backed up to .workflow/local/backup/ first.")
        print("Chưa ghi gì. Xem danh sách trên, rồi chạy lại với --apply. File có sẵn chỉ bị sửa trong khối wf, "
              "và được sao lưu vào .workflow/local/backup/ trước.")


def cmd_uninstall(a):
    from . import installer
    root = core.find_root()
    plan = installer.uninstall(root, apply=a.apply, purge=a.purge)
    report_changes(plan, a.apply, "uninstall", a.verbose)
    if a.apply and not a.purge:
        print("Kept: .workflow/config.json, context/, plans/, local/ (use --purge to remove them too).")
    return 0


def cmd_doctor(a):
    from . import doctor
    root = core.find_root()
    res = doctor.check(root)
    if out([{"level": l, "msg": m} for l, m in res], a.json):
        return 1 if any(l == "FAIL" for l, _ in res) else 0
    for level, msg in res:
        print("%-4s %s" % (level, msg))
    fails = sum(1 for l, _ in res if l == "FAIL")
    print("\n%s" % ("All checks passed." if not fails else "%d check(s) failed." % fails))
    return 1 if fails else 0


def cmd_scan(a):
    from . import scan
    root = core.find_root()
    r = scan.scan(root)
    if out(r, a.json):
        return 0
    print("Risk level: %s · files %d · source %d · tests %d" % (r["risk_level"], r["files"], r["source_files"], r["test_files"]))
    for x in r["risks"]:
        print("  ! " + x)
    print("Written: .workflow/context/project-map.md (+ .json)")
    return 0


def cmd_baseline(a):
    from . import scan
    root, cfg = root_cfg()
    rec = scan.baseline(root, cfg, a.gates or None)
    for r in rec["results"]:
        print("%-20s exit %-3s %s (%ss)" % (r["name"], r["exit"], r["summary"] or "", r["seconds"]))
    for s in rec["skipped"]:
        print("%-20s skipped — %s" % (s["name"], s["why"]))
    if not rec["results"]:
        print("No gate ran. Mark gates with \"safe\": true in .workflow/config.json once a human confirmed they cannot "
              "touch shared data.")
    print("Written: .workflow/context/baseline.md")
    return 0


def cmd_drift(a):
    from . import scan
    root, cfg = root_cfg()
    rows = scan.drift(root, a.base or cfg.get("trunk"))
    if out(rows, a.json):
        return 3 if rows else 0
    if not rows:
        print("✓ no dependency change vs %s" % (a.base or cfg.get("trunk")))
        return 0
    print("⚠ TECH STACK DRIFT vs %s — report to a human before finishing:" % (a.base or cfg.get("trunk")))
    for f, kind, dep, old, new in rows:
        print("  %-8s %s: %s %s%s%s" % (kind, f, dep, old, " → " if old and new else "", new))
    return 3


def cmd_plan(a):
    root, cfg = root_cfg()
    if a.action == "new":
        if not a.args or len(a.args) < 2:
            raise WfError("usage: wf plan new <feature|fix|change|chore> \"<title>\" [--local|--shared]")
        scope = "local" if a.local else ("shared" if a.shared else None)
        d = plans.new_plan(root, cfg, a.args[0], " ".join(a.args[1:]), scope=scope, branch=a.branch)
        print("Created %s plan: %s" % (plans.scope_of(root, d), os.path.relpath(os.path.join(d, "plan.md"), os.getcwd())))
        print("Fill every «…», then: wf plan lint %s → a human runs: wf approve %s" % (os.path.basename(d), os.path.basename(d)))
        return 0
    if a.action == "import":
        from . import importer
        if len(a.args) < 2:
            raise WfError("usage: wf plan import <source.md> \"<section heading text>\" [\"<title>\"] [--local|--shared]")
        scope = "local" if a.local else ("shared" if a.shared else None)
        target = None
        if a.replace:
            target = plans.resolve(root, a.replace)
            st = plans.state(root, cfg, target)
            started = [e for e in st["events"] if e.get("event", "").startswith("card.")]
            if st["state"] != "DRAFT" or started:
                raise WfError("only a DRAFT plan with no card activity can be replaced; %s is %s%s. "
                              "A signed plan stays as signed: edit it and sign again, or import a new draft"
                              % (st["id"], st["state"], " with card events" if started else ""), 2)
        d, lanes, n, todo = importer.import_plan(root, cfg, os.path.abspath(a.args[0]), a.args[1],
                                           title=a.args[2] if len(a.args) > 2 else None, scope=scope, branch=a.branch,
                                           replace=target)
        missing = [l for l in lanes if l not in (cfg.get("lanes") or [])]
        lane_txt = (" · lanes " + ", ".join(lanes)) if lanes else ""
        if target:
            print("Replaced %s with %d cards from the source%s (logged as plan.reimported)" % (os.path.basename(d), n, lane_txt))
        else:
            print("Imported %d cards into %s plan %s%s" % (n, plans.scope_of(root, d), os.path.basename(d), lane_txt))
        if missing:
            print("Add the lanes to .workflow/config.json: \"lanes\": %s" % json.dumps(sorted(set(lanes) | set(cfg.get("lanes") or []))))
        if todo:
            print("%d line(s) need a human to fill (marked «…»: the source plan did not say) — lint fails until they are filled" % todo)
        errs, warns = plans.lint(plans.load(d), cfg)
        print("lint: %d error(s), %d warning(s)" % (len(errs), len(warns)))
        for e in errs[:5]:
            print("  ERROR  " + e)
        print("Review it, then: wf plan lint %s → a human runs: wf approve %s" % (os.path.basename(d), os.path.basename(d)))
        print("Source changed later? wf plan import <source.md> \"<section>\" --replace %s" % os.path.basename(d))
        print(HELD % (os.path.basename(d), os.path.basename(d)))
        return 0
    if a.action == "list":
        rows = []
        for scope, d in plans.all_plan_dirs(root):
            st = plans.state(root, cfg, d)
            if not a.all and st["state"] in ("DONE", "CLOSED"):
                continue
            rows.append({"id": st["id"], "scope": scope, "state": st["state"], "progress": st["progress"],
                         "type": st["type"], "branch": st["branch"], "title": st["title"]})
        if out(rows, a.json):
            return 0
        if not rows:
            print("No open plans. Create one: wf plan new feature \"<title>\"" + (" (or --all)" if not a.all else ""))
        for r in rows:
            print("%-8s %-6s %-5s %-7s %-34s %s" % (r["state"], r["scope"], r["progress"], r["type"], r["id"], r["title"]))
        return 0
    if not a.args:
        raise WfError("plan id required")
    d = plans.resolve(root, a.args[0])
    if a.action == "show":
        st = plans.state(root, cfg, d)
        if out({k: v for k, v in st.items() if k not in ("plan", "events")}, a.json):
            return 0
        print_plan_summary(st, cfg)
        print("  file: %s" % os.path.relpath(os.path.join(d, "plan.md"), os.getcwd()))
        return 0
    if a.action == "lint":
        p = plans.load(d)
        errs, warns = plans.lint(p, cfg)
        if out({"errors": errs, "warnings": warns}, a.json):
            return 1 if errs else 0
        for e in errs:
            print("ERROR  " + e)
        for w in warns:
            print("WARN   " + w)
        print("%s: %d error(s), %d warning(s)%s" % (p["id"], len(errs), len(warns),
                                                    " — ready for a human to approve" if not errs else ""))
        return 1 if errs else 0
    raise WfError("unknown plan action %s" % a.action)


def cmd_approve(a):
    root, cfg = root_cfg()
    who = core.git_user(root)
    if a.stack:
        interactive_confirm("Unlock dependency changes for 12 h: %s\nType 'unlock' to confirm: " % a.stack, "unlock")
        core.save_json(core.local_path(root, "stack-approval.json"),
                       {"ts": __import__("time").time(), "reason": a.stack, "by": who, "at": core.iso()})
        core.append_jsonl(core.local_path(root, "guard.jsonl"),
                          {"v": 1, "ts": core.iso(), "event": "stack.unlocked", "by": who, "msg": a.stack})
        print("Dependency changes allowed for 12 h (logged).")
        return 0
    if a.go:
        hours = max(0.5, min(float(a.hours or 12), 24))
        pid = a.go if a.go == "*" else os.path.basename(plans.resolve(root, a.go))
        interactive_confirm("Let agents work on %s for %g h without a signed plan (recorded as 'go', not a signature)%s.\n"
                            "Type 'go' to confirm: " % (pid, hours, (": " + a.note) if a.note else ""), "go")
        until = core.now() + __import__("datetime").timedelta(hours=hours)
        rec = {"plan": pid, "until": until.isoformat(), "by": who, "at": core.iso(), "note": a.note or ""}
        core.save_json(core.local_path(root, "go.json"), rec)
        core.append_jsonl(core.local_path(root, "guard.jsonl"),
                          {"v": 1, "ts": core.iso(), "event": "go.granted", "by": who, "msg": "%s for %g h %s" % (pid, hours, a.note or "")})
        print("Go until %s for %s (logged). Signing the plan is still the normal way: wf approve %s" % (
            until.strftime("%H:%M"), pid, pid if pid != "*" else "<id>"))
        return 0
    if not a.id:
        raise WfError("usage: wf approve <plan id> | --revoke <id> | --stack \"<reason>\" | --go <id|*> [--hours N]")
    d = plans.resolve(root, a.id)
    if a.revoke:
        interactive_confirm("Revoke approval of %s? Type the plan id: " % os.path.basename(d), os.path.basename(d))
        plans.revoke(d, who)
        print("Approval revoked.")
        return 0
    st = plans.state(root, cfg, d)
    errs, warns = plans.lint(st["plan"], cfg)
    print_plan_summary(st, cfg)
    for w in warns:
        print("  WARN " + w)
    if errs:
        for e in errs:
            print("  ERROR " + e)
        raise WfError("fix the %d lint error(s) before approving" % len(errs), 3)
    interactive_confirm("\nApprove plan %s as %s? Type the plan id to confirm: " % (st["id"], who), st["id"])
    rec, _ = plans.approve(root, cfg, d, who, note=a.note or "")
    print("Approved %s (sha %s). Any later edit of plan.md needs a new approval." % (st["id"], rec["sha256"][:12]))
    return 0


def cmd_status(a):
    root, cfg = root_cfg()
    dirs = [plans.resolve(root, a.id)] if a.id else [d for _, d in plans.all_plan_dirs(root)]
    states = [plans.state(root, cfg, d) for d in dirs]
    if not a.id:
        states = [s for s in states if s["state"] not in ("DONE", "CLOSED")]
    if out([{k: v for k, v in s.items() if k not in ("plan", "events")} for s in states], a.json):
        return 0
    if not states:
        print("No open plans.")
    for st in states:
        print_plan_summary(st, cfg, lane=a.lane)
        ready = plans.ready_cards(st, lane=a.lane)
        if st["state"] in ("APPROVED", "ACTIVE") and ready:
            print("  ready: " + ", ".join(c["id"] for c in ready))
        print()
    return 0


def cmd_next(a):
    root, cfg = root_cfg()
    st = plans.state(root, cfg, plans.resolve(root, a.id))
    if st["state"] in ("DRAFT", "CHANGED"):
        raise WfError("plan %s is %s — needs a human approval first" % (st["id"], st["state"]), 3)
    ready = plans.ready_cards(st, lane=a.lane)
    if out([{"id": c["id"], "title": c["title"], "difficulty": c["difficulty"], "agent": c["planned_agent"],
             "lane": c["lane"]} for c in ready], a.json):
        return 0
    if not ready:
        waiting = [c["id"] + ":" + c["status"] for c in st["cards"].values() if c["status"] != "ACCEPTED"]
        print("Nothing ready. " + ("Waiting on: " + ", ".join(waiting) if waiting else "All cards accepted."))
    for c in ready:
        print("%-4s %-2s %-6s %-6s %s" % (c["id"], c["difficulty"] or "?", c["planned_agent"], c["lane"] or "-", c["title"]))
    return 0


def cmd_task(a):
    root, cfg = root_cfg()
    by = core.git_user(root)
    st = tasks.transition(root, cfg, a.id, a.card, a.action, agent=a.agent, msg=a.msg or "", workspace=a.workspace,
                          session=a.session, by=by, release=getattr(a, "release_dependents", False))
    c = st["cards"][a.card.upper()]
    if a.action == "defer" and c.get("released"):
        dependents = [x for x in st["order"] if c["id"] in st["cards"][x]["deps"]]
        print("released for dependents: %s (the card stays DEFERRED and shows in status and reports)" % (", ".join(dependents) or "none"))
    print("%s %s → %s%s" % (st["id"], c["id"], c["status"], (" (attempts %d/%d)" % (c["attempts"], cfg["max_attempts"])) if c["attempts"] else ""))
    if c["status"] == "BLOCKED" and a.action == "rework":
        print("3-strike rule: stop this card and ask a human (wf task reset by a human to retry).")
    if st["state"] == "DONE":
        print("All cards accepted — plan %s is DONE. Run the full gates and wf drift before reporting." % st["id"])
    return 0


def cmd_note(a):
    root, cfg = root_cfg()
    tasks.note(root, a.id, " ".join(a.msg), card=a.card, agent=a.agent, to=a.to, frm=a.lane)
    return 0


def cmd_close(a):
    root, cfg = root_cfg()
    if not a.reopen:
        interactive_confirm("Close plan %s? Type the plan id: " % a.id, os.path.basename(plans.resolve(root, a.id)))
    tasks.close(root, a.id, a.msg or "", reopen=a.reopen)
    print("Plan %s %s." % (a.id, "reopened" if a.reopen else "closed"))
    return 0


def cmd_log(a):
    root, cfg = root_cfg()
    dirs = [plans.resolve(root, a.id)] if a.id else [d for _, d in plans.all_plan_dirs(root)]
    evs = []
    for d in dirs:
        evs += core.read_jsonl(os.path.join(d, "activity.jsonl"))
    if not a.id:
        evs += core.read_jsonl(core.local_path(root, "guard.jsonl"))
    evs.sort(key=lambda e: e.get("ts") or "")
    evs = evs[-a.limit:]
    if out(evs, a.json):
        return 0
    for e in evs:
        print("%s  %-22s %-14s %-4s %-7s %s" % ((e.get("ts") or "")[:19].replace("T", " "), e.get("plan") or "-",
                                             e.get("event"), e.get("card") or "", e.get("agent") or e.get("by") or "",
                                             (e.get("msg") or e.get("target") or "")[:120]))
    return 0


def cmd_brief(a):
    from . import brief
    root, cfg = root_cfg()
    path, text = brief.render(root, cfg, a.id, a.card, agent=a.agent or "any", workspace=a.workspace)
    if a.json:
        st = plans.state(root, cfg, plans.resolve(root, a.id))
        r = brief.route(cfg, st["cards"][a.card.upper()], agent=a.agent)
        print(json.dumps(dict(r, brief=path, card=a.card.upper(), difficulty=st["cards"][a.card.upper()].get("difficulty"))))
    elif a.print:
        print(text)
    else:
        print(path)
    return 0


def session_summary(root, cfg, limit=1500):
    """What a fresh or compacted agent session needs first: open plans, what waits for a person, what is ready."""
    lines = []
    for _scope, d in plans.all_plan_dirs(root):
        try:
            st = plans.state(root, cfg, d)
        except Exception:
            continue
        if st["state"] in ("DONE", "CLOSED"):
            continue
        by = {}
        for cid in st["order"]:
            by.setdefault(st["cards"][cid]["status"], []).append(cid)
        bits = ["%s [%s] %s accepted" % (st["id"], st["state"], st["progress"])]
        if st["state"] in ("DRAFT", "CHANGED") and not core.go_active(root, st["id"]):
            bits.append("HELD: do not start cards; a person signs (wf approve %s) or opens wf approve --go" % st["id"])
        else:
            ready = [c["id"] for c in plans.ready_cards(st)]
            for label, ids in (("ready", ready), ("running", by.get("RUNNING", []) + by.get("RED", [])),
                               ("review", by.get("REVIEW", [])), ("blocked", by.get("BLOCKED", []))):
                if ids:
                    bits.append("%s %s" % (label, ",".join(ids[:8]) + ("…" if len(ids) > 8 else "")))
        lines.append("- " + " · ".join(bits))
    if not lines:
        return ""
    out = ("wf: this project runs the wf workflow (.workflow/playbooks/core.md). Open plans:\n" + "\n".join(lines) +
           "\nResume from the log, not memory: .workflow/wf status <id> · .workflow/wf log <id>")
    return out[:limit]


def cmd_hook(a):
    """Agent lifecycle hooks; never fail the agent."""
    try:
        root = core.find_root()
        cfg = core.load_config(root)
        text = session_summary(root, cfg) if a.event == "session-start" else ""
    except Exception:
        text = ""
    if text:
        print(text)
    return 0


def cmd_run(a):
    from . import brief
    root, cfg = root_cfg()
    via = a.via or cfg.get("via") or "direct"
    st = plans.state(root, cfg, plans.resolve(root, a.id))
    card = st["cards"].get(a.card.upper())
    if not card:
        raise WfError("no card %s in %s" % (a.card, st["id"]))
    ws = root
    if a.worktree and via != "orca":
        wid = "%s-%s" % (os.path.basename(plans.resolve(root, a.id))[:30], a.card.upper())
        ws, warn = brief.worktree_create(root, cfg, wid)
        print("worktree: %s" % ws)
        if warn:
            print("WARN " + warn)
    r = brief.route(cfg, card, agent=None if a.agent == "orca" else a.agent, model=a.model)
    if a.agent == "orca":
        via, r["agent"] = "orca", a.orca_agent or "claude"
    agent_name = r["agent"]
    runner = "orca" if via == "orca" else agent_name
    path, text = brief.render(root, cfg, a.id, a.card, agent=agent_name, workspace=ws)
    log = os.path.join(os.path.dirname(path), "%s.%s.log" % (a.card.upper(), runner))
    title = "wf %s %s" % (card["id"], (card.get("title") or "")[:60])
    cmd, code = brief.run(cfg, runner, path, ws, execute=a.exec, orca_agent=agent_name, log_path=log, model=r["model"],
                          effort=r["effort"], title=title, orca_worktree="new-child" if a.worktree else "current",
                          orca_name="wf-%s-%s" % (st["id"][:20], card["id"]))
    print("Route: %s · difficulty %s → agent %s%s%s%s · brief ~%d tokens" % (
        card["id"], card["difficulty"] or "?", agent_name, (" · model " + r["model"]) if r["model"] else "",
        (" · effort " + r["effort"]) if r["effort"] else "", " · via Orca" if via == "orca" else "", len(text) // 4))
    if not a.exec:
        print("Command (dry run — add --exec to start it):\n  " + cmd)
        return 0
    print("Ran: %s\nexit %s · output: %s" % (cmd, code, log))
    return 0 if code == 0 else 1


LANE_PROMPT = ("You are the lane {lane} manager for plan {plan} in this repository. Read AGENTS.md, then "
               ".workflow/playbooks/execute.md, and run it for your lane only: `.workflow/wf next {plan} --lane {lane}` "
               "gives the cards you may start; dispatch each with `.workflow/wf run {plan} <card> --via {via}` (it picks "
               "the agent and model for the card), review with the review playbook, and record every step with "
               "`.workflow/wf task …`. Ask other lanes with `.workflow/wf note {plan} \"…\" --lane {lane} --to lane-<x>`. "
               "Never approve plans or unlock the stack; stop and ask the person when the plan says so.")


def cmd_team(a):
    root, cfg = root_cfg()
    st = plans.state(root, cfg, plans.resolve(root, a.id))
    lanes = sorted({c["lane"] for c in st["cards"].values() if c.get("lane")} | {str(x).lower() for x in cfg.get("lanes") or []})
    if not lanes:
        raise WfError("plan %s has no lanes (card line `- Lane: a`, config lanes)" % st["id"])
    la = cfg.get("lane_agents") or {}
    default = (cfg.get("agents") or ["claude"])[0]
    via = cfg.get("via") or "direct"
    cmds = []
    for lane in lanes:
        agent = a.agent or la.get(lane) or default
        prompt = LANE_PROMPT.format(lane=lane, plan=st["id"], via="orca" if via == "orca" or a.exec else via)
        if a.here:
            cmd = ["orca", "agent", "launch", "--agent", agent, "--worktree", "path:" + root, "--prompt", prompt, "--json"]
        else:
            cmd = ["orca", "worktree", "create", "--name", "wf-lane-%s" % lane, "--agent", agent, "--prompt", prompt,
                   "--comment", "wf lane %s manager · plan %s" % (lane, st["id"]), "--json"]
        cmds.append((lane, agent, cmd))
    print("Plan %s [%s] · %d lane manager(s)%s" % (st["id"], st["state"], len(cmds), "" if a.exec else " · dry run (add --exec)"))
    if st["state"] in ("DRAFT", "CHANGED"):
        print("WARN the plan is %s: managers will wait until a human runs `wf approve %s`" % (st["state"], st["id"]))
    import shlex as _sh
    import subprocess as _sp
    for lane, agent, cmd in cmds:
        print("\nlane %s → %s\n  %s" % (lane, agent, " ".join(_sh.quote(x) for x in cmd)))
        if a.exec:
            r = _sp.run(cmd, capture_output=True, text=True)
            print("  exit %d %s" % (r.returncode, (r.stdout or r.stderr).strip()[:300]))
    return 0


def cmd_worktree(a):
    from . import brief
    root, cfg = root_cfg()
    if a.action == "list":
        for w in brief.worktree_list(root):
            print("%s  %s" % (w, brief.worktree_dir(root, w)))
        return 0
    if a.action == "setup":
        from . import installer
        done = installer.setup_worktree(root, cfg, os.getcwd())
        print("guard hooks added: " + ", ".join(done) if done else "worktree already guarded (or this is the main checkout)")
        return 0
    if not a.wid:
        raise WfError("worktree id required")
    if a.action == "create":
        path, warn = brief.worktree_create(root, cfg, a.wid)
        print(path)
        if warn:
            print("WARN " + warn, file=sys.stderr)
    elif a.action == "diff":
        for status, rel in brief.worktree_changes(root, a.wid):
            print("%s  %s" % (status, rel))
    elif a.action == "merge":
        res = brief.worktree_merge(root, a.wid)
        for r in res:
            print("%-8s %s" % r)
        bad = [r for r in res if r[0] == "CONFLICT"]
        if bad:
            print("%d conflict(s): keep both intents, never drop a test; ask a human if the design changes." % len(bad))
            return 1
    elif a.action == "remove":
        brief.worktree_remove(root, a.wid)
        print("removed " + a.wid)
    return 0


def cmd_report(a):
    from . import report
    root, cfg = root_cfg()
    specs = a.compare or ["%s..%s" % (a.since or (core.now() - __import__("datetime").timedelta(hours=24)).isoformat(),
                                      a.until or core.now().isoformat())]
    wins = report.run(root, cfg, specs)
    md = report.markdown_with_tips(wins, cfg.get("project") or "", cfg)
    if a.save:
        path = core.local_path(root, "eval", "report-%s.md" % core.now().strftime("%Y%m%d-%H%M%S"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(md)
        print("saved: %s" % os.path.relpath(path, root), file=sys.stderr)
    print(json.dumps({"windows": wins}, indent=2, default=str) if a.json else md)
    return 0


def cmd_usage(a):
    from . import usage
    root, cfg = root_cfg()
    r = usage.report(root, cfg, a.id, days=a.days)
    if out(r, a.json):
        return 0
    print("Token usage since %s (%d model calls from local transcripts)" % (r["since"][:10], r["records"]))
    for title, key in (("By agent/model", "by_agent"), ("By plan", "by_plan"), ("By card", "by_card")):
        print("\n" + title)
        rows = sorted(r[key].items(), key=lambda x: -x[1]["tokens"])
        if not rows:
            print("  none")
        for k, b in rows:
            print("  %-40s %12s tok  in %s · out %s · cache r/w %s/%s · %d calls%s" % (
                k, "{:,}".format(b["tokens"]), b["input"], b["output"], b["cache_read"], b["cache_write"], b["calls"],
                (" · $%.2f" % b["cost"]) if b["priced"] else ""))
    print("\nNot available locally: " + "; ".join(r["not_available"]))
    return 0


def cmd_skills(a):
    from . import installer
    root, cfg = root_cfg()
    cur = list(cfg.get("skills") or [])
    if a.action == "list":
        for name in core.SKILL_NAMES:
            pb, desc = installer.SKILLS["wf-" + name]
            print("%-3s wf-%-9s %s" % ("on" if name in cur else "off", name, desc[:100]))
        return 0
    bad = [n for n in a.names if n not in core.SKILL_NAMES]
    if bad or not a.names:
        raise WfError("skill names: %s" % ", ".join(core.SKILL_NAMES))
    new = sorted(set(cur) | set(a.names), key=core.SKILL_NAMES.index) if a.action == "enable" else \
        [n for n in cur if n not in a.names]
    plan, _ = installer.install(root, apply=True, skills=new)
    report_changes(plan, True, "skills")
    print("Skills on: " + (", ".join(new) or "none") + ". Agents pick them up in a new session.")
    return 0


def cmd_guard(a):
    from . import guard
    return guard.main(a.agent)


def cmd_dash(a):
    from . import dash
    root, cfg = root_cfg()
    dash.serve(root, cfg, port=a.port, open_browser=a.open)
    return 0


def build():
    p = argparse.ArgumentParser(prog="wf", add_help=False)
    p.add_argument("--version", action="version", version="wf " + VERSION)
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("init")
    s.add_argument("dir", nargs="?")
    s.set_defaults(fn=cmd_init, sync=False)
    s2 = sub.add_parser("sync")
    s2.set_defaults(fn=cmd_init, sync=True, dir=None)
    for x in (s, s2):
        x.add_argument("--apply", action="store_true")
        x.add_argument("--verbose", action="store_true")
        x.add_argument("--preset", choices=("claude",), help="claude: Claude only, S→haiku M→sonnet L/XL→opus, wf-worker subagent")
        x.add_argument("--tracking", choices=("shared", "private"))
        x.add_argument("--agents")
        x.add_argument("--mode", choices=("new", "legacy"))
        x.add_argument("--language")
        x.add_argument("--skills", help="comma list of: " + ",".join(core.SKILL_NAMES))
        x.add_argument("--profile", choices=core.PROFILES,
                       help="full: playbooks, skills and guard · guard: only the guard hook (projects with their own "
                            "agent workflow) · observe: nothing in agent config, CLI and dashboard only")
    s = sub.add_parser("uninstall")
    s.add_argument("--apply", action="store_true")
    s.add_argument("--verbose", action="store_true")
    s.add_argument("--purge", action="store_true")
    s.set_defaults(fn=cmd_uninstall)
    for name, fn in (("doctor", cmd_doctor), ("scan", cmd_scan)):
        s = sub.add_parser(name)
        s.add_argument("--json", action="store_true")
        s.set_defaults(fn=fn)
    s = sub.add_parser("baseline")
    s.add_argument("gates", nargs="*")
    s.set_defaults(fn=cmd_baseline)
    s = sub.add_parser("drift")
    s.add_argument("base", nargs="?")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_drift)
    s = sub.add_parser("plan")
    s.add_argument("action", choices=("new", "import", "list", "show", "lint"))
    s.add_argument("args", nargs="*")
    s.add_argument("--local", action="store_true")
    s.add_argument("--shared", action="store_true")
    s.add_argument("--branch")
    s.add_argument("--replace", metavar="DRAFT", help="import: rewrite this unsigned draft in place")
    s.add_argument("--all", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_plan)
    s = sub.add_parser("approve")
    s.add_argument("id", nargs="?")
    s.add_argument("--revoke", action="store_true")
    s.add_argument("--stack")
    s.add_argument("--go", metavar="PLAN", help="time-boxed go without a signature (human only); * = every plan")
    s.add_argument("--hours", type=float)
    s.add_argument("--note")
    s.set_defaults(fn=cmd_approve)
    s = sub.add_parser("status")
    s.add_argument("id", nargs="?")
    s.add_argument("--lane")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("next")
    s.add_argument("id")
    s.add_argument("--lane")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_next)
    s = sub.add_parser("task")
    s.add_argument("action", choices=("start", "red", "done", "accept", "rework", "block", "reset", "defer"))
    s.add_argument("id")
    s.add_argument("card")
    s.add_argument("--agent")
    s.add_argument("--msg")
    s.add_argument("--workspace")
    s.add_argument("--session")
    s.add_argument("--release-dependents", action="store_true", help="defer only: dependents may start (the plan allows working past this card)")
    s.set_defaults(fn=cmd_task)
    s = sub.add_parser("note")
    s.add_argument("id")
    s.add_argument("msg", nargs="+")
    s.add_argument("--card")
    s.add_argument("--to", help="lane or role the note is for (e.g. lane-b, main)")
    s.add_argument("--lane", help="lane writing the note")
    s.add_argument("--agent")
    s.set_defaults(fn=cmd_note)
    s = sub.add_parser("close")
    s.add_argument("id")
    s.add_argument("--msg")
    s.add_argument("--reopen", action="store_true")
    s.set_defaults(fn=cmd_close)
    s = sub.add_parser("log")
    s.add_argument("id", nargs="?")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_log)
    s = sub.add_parser("brief")
    s.add_argument("id")
    s.add_argument("card")
    s.add_argument("--agent")
    s.add_argument("--workspace")
    s.add_argument("--print", action="store_true")
    s.add_argument("--json", action="store_true", help="print the route (agent, model, effort) and the brief path")
    s.set_defaults(fn=cmd_brief)
    s = sub.add_parser("hook")
    s.add_argument("event", choices=("session-start",))
    s.set_defaults(fn=cmd_hook)
    s = sub.add_parser("run")
    s.add_argument("id")
    s.add_argument("card")
    s.add_argument("--agent", choices=("claude", "codex", "cursor", "gemini", "orca"))
    s.add_argument("--via", choices=("direct", "orca"), help="orca: Orca starts the agent (any platform, own worktree with --worktree)")
    s.add_argument("--model")
    s.add_argument("--orca-agent")
    s.add_argument("--exec", action="store_true")
    s.add_argument("--worktree", action="store_true")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("team")
    s.add_argument("id")
    s.add_argument("--agent", help="same agent for every lane (default: config lane_agents, then the first agent)")
    s.add_argument("--here", action="store_true", help="start the managers in this checkout (default: one Orca worktree per lane)")
    s.add_argument("--exec", action="store_true")
    s.set_defaults(fn=cmd_team)
    s = sub.add_parser("worktree")
    s.add_argument("action", choices=("create", "diff", "merge", "remove", "list", "setup"))
    s.add_argument("wid", nargs="?")
    s.set_defaults(fn=cmd_worktree)
    s = sub.add_parser("report")
    s.add_argument("--compare", nargs="+", metavar="START..END")
    s.add_argument("--since")
    s.add_argument("--until")
    s.add_argument("--save", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_report)
    s = sub.add_parser("usage")
    s.add_argument("id", nargs="?")
    s.add_argument("--days", type=int, default=30)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_usage)
    s = sub.add_parser("skills")
    s.add_argument("action", choices=("list", "enable", "disable"))
    s.add_argument("names", nargs="*")
    s.set_defaults(fn=cmd_skills)
    s = sub.add_parser("guard")
    s.add_argument("--agent", default="claude", choices=("claude", "codex", "cursor", "gemini"))
    s.set_defaults(fn=cmd_guard)
    s = sub.add_parser("dash")
    s.add_argument("--port", type=int)
    s.add_argument("--open", action="store_true")
    s.set_defaults(fn=cmd_dash)
    for h in ("help", "-h", "--help"):
        sub.add_parser(h).set_defaults(fn=lambda a: print(HELP) or 0)
    return p


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(HELP)
        return 0
    try:
        a = build().parse_args(argv)
        if not getattr(a, "fn", None):
            print(HELP)
            return 2
        return a.fn(a) or 0
    except WfError as e:
        print("wf: " + str(e), file=sys.stderr)
        return e.code
    except KeyboardInterrupt:
        return 130
