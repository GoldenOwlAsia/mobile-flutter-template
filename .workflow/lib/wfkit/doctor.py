"""Health check of an installed workflow, including a live self-test of the guard."""
import json
import os
import subprocess
import sys

from . import VERSION, core, guard, installer, plans


def check(root):
    out = []

    def add(level, msg):
        out.append((level, msg))

    if sys.version_info < (3, 8):
        add("FAIL", "Python %s — need 3.8+" % sys.version.split()[0])
    try:
        cfg = core.load_config(root)
    except core.WfError as e:
        add("FAIL", str(e))
        return out
    for p in core.config_problems(cfg):
        add("FAIL", "config: " + p)
    ver = (open(core.wf_path(root, "VERSION")).read().strip() if os.path.isfile(core.wf_path(root, "VERSION")) else "?")
    add("OK" if ver == VERSION else "WARN", "kit version %s (cli %s)" % (ver, VERSION))
    rules = core.wf_path(root, "context", "rules.md")
    if not os.path.isfile(rules):
        add("FAIL", "context/rules.md missing")
    else:
        text = open(rules, encoding="utf-8").read()
        ptrs = core.rule_pointers(text)
        for path, section in ptrs:
            if core.read_section(root, path, section) is None:
                add("WARN", "rules.md points to `%s`%s — not found (file moved or heading renamed)" % (
                    path, " › " + section if section else ""))
        if "«" in text:
            m = core.read_json(core.wf_path(root, "context", "project-map.json")) or {}
            found = sorted({d["path"] for d in m.get("docs") or []} | {p for p, _ in ptrs})
            add("WARN" if cfg.get("profile", "full") == "full" else "INFO",
                "context/rules.md still has template placeholders («…») — run the onboard playbook to fill them" +
                (" from what the project already has: " + ", ".join(found[:12]) if found else ""))
        else:
            add("OK", "project rules written")
    pm = core.wf_path(root, "context", "project-map.json")
    add("OK" if os.path.isfile(pm) else "WARN", "project map" + ("" if os.path.isfile(pm) else " missing — run: wf scan"))
    if cfg.get("mode") == "legacy" and not os.path.isfile(core.wf_path(root, "context", "baseline.json")):
        add("WARN", "legacy project without a baseline — mark safe gates in config.json, then: wf baseline")
    unsafe = [g["name"] for g in cfg.get("gates") or [] if not g.get("safe")]
    if unsafe:
        add("WARN", "gates not confirmed safe (never run automatically): " + ", ".join(unsafe))
    if not cfg.get("gates"):
        add("WARN", "no gates configured — agents cannot prove a card works (copy from context/project-map.md)")
    is_git = bool(core.git_toplevel(root))
    if is_git and cfg.get("tracking") == "shared":
        gi = os.path.join(root, ".gitignore")
        ok = os.path.isfile(gi) and ".workflow/local/" in open(gi, encoding="utf-8").read()
        add("OK" if ok else "FAIL", ".gitignore keeps .workflow/local/ out of git" if ok else ".gitignore lacks .workflow/local/ — run wf sync --apply")
        r = subprocess.run(["git", "-C", root, "check-ignore", "-q", "--no-index", ".workflow/local/plans/x/plan.md"])
        if r.returncode != 0:
            add("FAIL", "git does not ignore .workflow/local/ — local plans would be committed")
    agents_md = os.path.join(root, "AGENTS.md")
    alt = os.path.join(root, "CLAUDE.local.md")
    has_block = os.path.isfile(agents_md) and installer.BEGIN in open(agents_md, encoding="utf-8").read()
    full = cfg.get("profile", "full") == "full"
    if full:
        add("OK" if has_block or cfg.get("tracking") == "private" else "FAIL",
            "AGENTS.md workflow block" + ("" if has_block else " missing — run wf sync --apply"))
    if "claude" in cfg["agents"] and full:
        ok = any(os.path.isfile(p) and "@AGENTS.md" in open(p, encoding="utf-8").read()
                 for p in (os.path.join(root, "CLAUDE.md"), alt))
        add("OK" if ok else "FAIL", "Claude imports AGENTS.md" + ("" if ok else " — run wf sync --apply"))
    profile = cfg.get("profile", "full")
    add("OK", "profile %s%s" % (profile, {"guard": " (only the guard hook; the project's own workflow runs as is)",
                                          "observe": " (no hooks or skills; CLI and dashboard only)"}.get(profile, "")))
    for rel, entries in (installer.hook_docs(cfg["agents"], session=profile == "full").items() if profile != "observe" else []):
        target = installer.hook_target(root, rel, cfg.get("tracking") == "private", is_git)
        if target is None:
            add("WARN", "%s is a tracked team file: no wf guard for that agent in private mode" % rel)
            continue
        rel = target
        p = os.path.join(root, rel)
        try:
            doc = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
        except ValueError:
            add("FAIL", "%s is not valid JSON" % rel)
            continue
        missing = [ev for ev, _ in entries if not any(installer.is_ours(e) for e in (doc.get("hooks") or {}).get(ev, []))]
        add("FAIL" if missing else "OK", "guard hook in %s%s" % (rel, (" missing for " + ", ".join(missing)) if missing else ""))
    for name, payload, want in selftest_cases(root, cfg):
        got = guard.decide(payload, "claude", root=root, log=False)
        ok = bool(got) == want
        add("OK" if ok else "FAIL", "guard self-test: %s → %s" % (name, "blocked" if got else "allowed"))
    try:
        open(core.local_path(root, ".doctor-probe"), "a").close()
        os.remove(core.local_path(root, ".doctor-probe"))
    except OSError:
        pass
    for scope, d in plans.all_plan_dirs(root):
        try:
            st = plans.state(root, cfg, d)
        except Exception as e:
            add("FAIL", "plan %s unreadable: %s" % (os.path.basename(d), e))
            continue
        if st["state"] == "CHANGED":
            add("WARN", "plan %s changed after approval — re-approve or revert the edit" % st["id"])
        if st["state"] == "DRAFT":
            errs, _ = plans.lint(st["plan"], cfg)
            if errs:
                add("INFO", "plan %s is a draft with %d lint error(s)" % (st["id"], len(errs)))
        for c in st["cards"].values():
            if c["status"] in ("RUNNING", "RED") and c["started"]:
                t = core.parse_ts(c["started"])
                if t and (core.now() - t).total_seconds() > 24 * 3600:
                    add("WARN", "%s %s running for more than 24 h — stuck agent? (wf task block … or reset by a human)" % (st["id"], c["id"]))
    return out


def selftest_cases(root, cfg):
    cwd = root
    sec, stack = cfg["enforce"].get("secrets"), cfg["enforce"].get("stack_lock") and not guard.stack_approved(root)
    cases = [
        ("read .env", {"tool_name": "Read", "tool_input": {"file_path": os.path.join(cwd, ".env")}, "cwd": cwd}, sec),
        ("read .env.example", {"tool_name": "Read", "tool_input": {"file_path": os.path.join(cwd, ".env.example")}, "cwd": cwd}, False),
        ("cat .env", {"tool_name": "Bash", "tool_input": {"command": "cat .env"}, "cwd": cwd}, sec),
        ("edit package.json", {"tool_name": "Edit", "tool_input": {"file_path": os.path.join(cwd, "package.json")}, "cwd": cwd}, stack),
        ("npm install a package", {"tool_name": "Bash", "tool_input": {"command": "npm install left-pad"}, "cwd": cwd}, stack),
        ("npm ci", {"tool_name": "Bash", "tool_input": {"command": "npm ci"}, "cwd": cwd}, False),
        ("agent approves a plan", {"tool_name": "Bash", "tool_input": {"command": ".workflow/wf approve x"}, "cwd": cwd}, True),
        ("edit approval.json", {"tool_name": "Write", "tool_input": {"file_path": os.path.join(cwd, ".workflow/plans/x/approval.json")}, "cwd": cwd}, True),
    ]
    return [(n, p, bool(w)) for n, p, w in cases]
