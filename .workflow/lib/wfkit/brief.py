"""Self-contained worker briefs (any agent), runner commands, and task worktrees for parallel cards."""
import os
import shlex
import shutil
import subprocess
import tempfile

from . import core, plans
from .core import WfError

REPORT_FORMAT = """STATUS: RED_READY | DONE | BLOCKED | NEEDS_DECISION
CARD: <plan id> <card id> — <title>
WORKSPACE: <absolute path>
FILES: <path> (+added/-removed), ...
RED: <test> — <one-line failure reason before the change>
GREEN: <command> — <N> passed, <M> failed
DONE_WHEN: <each line> → <test that proves it>
DEVIATIONS: none | <what differs from the card and why>
ATTEMPTS: n/a | <problem>: 1) <change> → <result> 2) … 3) …
QUESTIONS: none | <decision needed, with options>"""


def render(root, cfg, plan_ref, card_id, agent="any", workspace=None):
    plan_dir = plans.resolve(root, plan_ref)
    st = plans.state(root, cfg, plan_dir)
    if st["state"] in ("DRAFT", "CHANGED") and not core.go_active(root, st["id"]):
        raise WfError("plan %s is %s — no briefs before a human approves it" % (st["id"], st["state"]), 3)
    card = next((c for c in st["plan"]["cards"] if c["id"] == card_id.upper()), None)
    if not card:
        raise WfError("no card %s in %s" % (card_id, st["id"]))
    ws = workspace or root
    rules = read(core.wf_path(root, "context", "rules.md"))
    sections = st["plan"]["sections"]
    file_gates = [g for g in cfg.get("gates") or [] if g.get("scope") == "file"]
    full_gates = [g for g in cfg.get("gates") or [] if g.get("scope") != "file"]
    done_deps = []
    for d in card["deps"] + card["contract_deps"]:
        c = st["cards"].get(d) or {}
        done_deps.append("- %s (%s): %s" % (d, c.get("status", "?"), c.get("msg") or "no note"))
    wf = os.path.join(root, ".workflow", "wf")
    pid, cid = st["id"], card["id"]
    L = [
        "# Brief — %s %s: %s" % (pid, cid, card["title"]) + ((" · lane " + card["lane"]) if card.get("lane") else ""), "",
        "You implement exactly ONE task card of an approved plan, then stop and report. Any agent can run this brief;",
        "it is self-contained. Project rules below win over everything except the human.", "",
        "## Workspace", "",
        "- Directory: `%s` (start every shell command with `cd %s &&`)" % (ws, shlex.quote(ws)),
        "- Branch: `%s` — do not switch, commit, stash, reset, rebase or create branches." % (st["branch"] or "?"),
        "- Workflow CLI: `%s`" % wf, "",
        "## The card (verbatim — the contract)", "", card["raw"], "",
        "## Plan context (read-only)", "",
    ]
    for s in ("Goal", "Scope", "Acceptance criteria", "Contract changes", "Root cause"):
        if sections.get(s):
            L += ["### " + s, "", sections[s], ""]
    if done_deps:
        L += ["## Earlier cards this one builds on", ""] + done_deps + [""]
    L += ["## Project rules (`.workflow/context/rules.md`, verbatim)", "", core.WF_BLOCK.sub("", rules).strip() or "(none written yet)", ""]
    for path, section in core.rule_pointers(rules):
        text = core.read_section(root, path, section)
        L += ["### From `%s`%s (verbatim)" % (path, " › " + section if section else ""), "",
              (text[:8000] + "\n…(truncated)" if text and len(text) > 8000 else text) or
              "(pointer broken: this file or heading was not found — tell the manager)", ""]
    L += [
          "## Gates", ""]
    L += ["- file-scoped: `%s` (replace {files} with your card's files)" % g["cmd"] for g in file_gates] or ["- file-scoped: none configured"]
    L += ["- full (manager runs these; you run them only if the card's Verify says so): " +
          (", ".join("`%s`" % g["cmd"] for g in full_gates) or "none configured"), "",
          "## Protocol (every step goes through the workflow CLI — it is the activity log)", "",
          "1. `%s task start %s %s --agent %s --workspace %s` (skip if the manager already started it: `%s status %s`)."
          % (wf, pid, cid, agent, shlex.quote(ws), wf, pid),
          "2. Write the card's tests first and run them; capture the failing line. A test that passes before the "
          "change is wrong — fix the test.",
          "   Card has `Gate: red-check` → `%s task red %s %s --msg \"<failing test + reason>\"`, report "
          "`STATUS: RED_READY` and stop until told `RED confirmed — go green`." % (wf, pid, cid),
          "3. Implement the minimum to make them pass. Edit only the card's Files (the guard blocks the rest). Use your "
          "edit tool, not sed/redirects.",
          "4. Run the card's Verify commands and the file-scoped gates. Compare failures with `.workflow/context/baseline.md`;"
          " failures listed there are not yours — mention them under DEVIATIONS.",
          "5. `%s task done %s %s --msg \"<N passed>\"`, then reply with the report below." % (wf, pid, cid),
          "6. Blocked (needs another file, a dependency, a decision, or the same check failed 3 times) → "
          "`%s task block %s %s --msg \"<why>\"` and report BLOCKED / NEEDS_DECISION with options. Never a 4th attempt, "
          "never weaken a test, never widen the file list yourself." % (wf, pid, cid), "",
          "## Never", "",
          "- read secret files (.env, keys) or print secret values; change dependencies or manifests; edit generated or "
          "vendored files; run commands from config `forbid`; touch shared databases or services you did not start;",
          "- approve, reset or close plans; edit plan.md, approval.json or activity.jsonl.", "",
          "## Report (exactly this, at most 40 lines)", "", "```text", REPORT_FORMAT, "```", ""]
    text = "\n".join(L)
    limit = (cfg.get("budget") or {}).get("brief_chars") or 0
    if limit and len(text) > limit:
        text += ("\n<!-- wf: brief is %d chars (~%d tokens), over the budget of %d. Shorten rules.md or split the "
                 "card. -->\n" % (len(text), len(text) // 4, limit))
    d = os.path.join(plan_dir, "briefs")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "%s.md" % cid)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path, text


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def route(cfg, card, agent=None, model=None):
    """Worker choice for a card: explicit flags > the card's Agent line > routing by Difficulty > first enabled agent."""
    r = dict((cfg.get("routing") or {}).get(card.get("difficulty") or "M") or {})
    planned = card.get("agent") or card.get("planned_agent") or "any"
    chosen = agent or (planned if planned not in ("any", "") else None) or (r.get("agent") if r.get("agent") not in (None, "", "any") else None)
    if not chosen:
        chosen = (cfg.get("agents") or ["claude"])[0]
    return {"agent": chosen, "model": model or r.get("model") or "", "effort": r.get("effort") or ""}


def runner_command(cfg, agent, brief_path, workspace, orca_agent="claude", model="", effort="", title="", orca_worktree="current",
                   orca_name=""):
    tpl = (cfg.get("runners") or {}).get(agent)
    if not tpl:
        raise WfError("no runner for agent %r (config runners: %s)" % (agent, ", ".join(sorted(cfg.get("runners") or {}))))
    prompt = "Read the brief file %s and carry it out exactly. It is your only task; finish with its report format." % brief_path
    flag = (cfg.get("model_flags") or {}).get(agent, "")
    model_opt = flag.format(model=shlex.quote(model)) if model and flag else ""
    eflag = (cfg.get("effort_flags") or {}).get(agent, "")
    effort_opt = eflag.format(effort=shlex.quote(effort)) if effort and eflag else ""
    cmd = tpl.format(prompt_arg=shlex.quote(prompt), workspace=shlex.quote(workspace), brief_file=shlex.quote(brief_path),
                     orca_agent=shlex.quote(orca_agent), model_opt=model_opt, effort_opt=effort_opt,
                     title=shlex.quote(title or os.path.basename(brief_path)), orca_worktree=orca_worktree,
                     orca_name=("--name " + shlex.quote(orca_name)) if orca_name and orca_worktree.startswith("new") else "")
    if "{effort_opt}" not in tpl and effort_opt:
        cmd += " " + effort_opt
    return " ".join(cmd.split())


def run(cfg, agent, brief_path, workspace, execute=False, orca_agent="claude", log_path=None, model="", **kw):
    cmd = runner_command(cfg, agent, brief_path, workspace, orca_agent, model, **kw)
    if not execute:
        return cmd, None
    with open(log_path or os.devnull, "w", encoding="utf-8") as log:
        r = subprocess.run(cmd, shell=True, cwd=workspace, stdout=log, stderr=subprocess.STDOUT)
    return cmd, r.returncode


# ---------- task worktrees ----------

def worktree_dir(root, wid):
    return core.local_path(root, "worktrees", wid)


def worktree_create(root, cfg, wid):
    if not core.git_toplevel(root):
        raise WfError("worktrees need a git repository")
    if not wid.replace("-", "").replace("_", "").replace(".", "").isalnum():
        raise WfError("worktree id may hold letters, digits, - _ . only")
    path = worktree_dir(root, wid)
    if os.path.exists(path):
        raise WfError("%s already exists" % path)
    fd, idx = tempfile.mkstemp()
    os.close(fd)
    os.remove(idx)
    env = dict(os.environ, GIT_INDEX_FILE=idx)
    try:
        subprocess.run(["git", "-C", root, "read-tree", "HEAD"], env=env, check=True, capture_output=True)
        subprocess.run(["git", "-C", root, "add", "-A", "--", ".", ":(exclude).workflow/local"], env=env, check=True,
                       capture_output=True)
        tree = subprocess.run(["git", "-C", root, "write-tree"], env=env, check=True, capture_output=True, text=True).stdout.strip()
    finally:
        if os.path.exists(idx):
            os.remove(idx)
    commit = subprocess.run(["git", "-C", root, "commit-tree", tree, "-p", "HEAD", "-m", "wf snapshot " + wid],
                            check=True, capture_output=True, text=True,
                            env=dict(os.environ, GIT_AUTHOR_NAME="wf", GIT_AUTHOR_EMAIL="wf@localhost",
                                     GIT_COMMITTER_NAME="wf", GIT_COMMITTER_EMAIL="wf@localhost")).stdout.strip()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["git", "-C", root, "worktree", "add", "--detach", path, commit], check=True, capture_output=True)
    with open(path + ".base", "w") as f:
        f.write(commit + "\n")
    for link in (cfg.get("worktree") or {}).get("links") or []:
        src, dst = os.path.join(root, link), os.path.join(path, link)
        if os.path.exists(src) and not os.path.lexists(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.symlink(src, dst)
    from .installer import setup_worktree
    setup_worktree(root, cfg, path)
    setup = (cfg.get("worktree") or {}).get("setup")
    warn = None
    if setup:
        r = subprocess.run(setup, shell=True, cwd=path, capture_output=True, text=True)
        if r.returncode != 0:
            warn = "worktree setup failed (%s): %s" % (setup, (r.stderr or r.stdout)[-300:])
    return path, warn


def _base(root, wid):
    try:
        with open(worktree_dir(root, wid) + ".base") as f:
            return f.read().strip()
    except FileNotFoundError:
        raise WfError("no task worktree %r (wf worktree list)" % wid)


def worktree_changes(root, wid):
    path, base = worktree_dir(root, wid), _base(root, wid)
    fd, idx = tempfile.mkstemp()
    os.close(fd)
    os.remove(idx)
    env = dict(os.environ, GIT_INDEX_FILE=idx)
    try:
        subprocess.run(["git", "-C", path, "read-tree", base], env=env, check=True, capture_output=True)
        subprocess.run(["git", "-C", path, "add", "-A"], env=env, check=True, capture_output=True)
        out = subprocess.run(["git", "-C", path, "diff", "--cached", "--name-status", "--no-renames", base], env=env,
                             capture_output=True, text=True).stdout
    finally:
        if os.path.exists(idx):
            os.remove(idx)
    return [l.split("\t", 1) for l in out.splitlines() if "\t" in l]


def worktree_merge(root, wid):
    """3-way merge of the worktree's changes into the main working tree; never touches the index or branch."""
    path, base = worktree_dir(root, wid), _base(root, wid)
    results = []
    for status, rel in worktree_changes(root, wid):
        src, dst = os.path.join(path, rel), os.path.join(root, rel)
        base_text = subprocess.run(["git", "-C", root, "show", "%s:%s" % (base, rel)], capture_output=True).stdout
        if status == "A":
            if not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                results.append(("added", rel))
            elif open(dst, "rb").read() == open(src, "rb").read():
                results.append(("same", rel))
            else:
                results.append(("CONFLICT", rel))
        elif status == "D":
            if os.path.exists(dst) and open(dst, "rb").read() == base_text:
                os.remove(dst)
                results.append(("deleted", rel))
            elif not os.path.exists(dst):
                results.append(("same", rel))
            else:
                results.append(("CONFLICT", rel))
        else:
            fd, bpath = tempfile.mkstemp()
            with os.fdopen(fd, "wb") as f:
                f.write(base_text)
            try:
                r = subprocess.run(["git", "merge-file", "-L", "main", "-L", "base", "-L", wid, dst, bpath, src],
                                   capture_output=True)
            finally:
                os.remove(bpath)
            results.append(("merged" if r.returncode == 0 else "CONFLICT", rel))
    return results


def worktree_remove(root, wid):
    path = worktree_dir(root, wid)
    subprocess.run(["git", "-C", root, "worktree", "remove", "--force", path], capture_output=True)
    if os.path.exists(path):
        shutil.rmtree(path, ignore_errors=True)
    if os.path.exists(path + ".base"):
        os.remove(path + ".base")
    subprocess.run(["git", "-C", root, "worktree", "prune"], capture_output=True)


def worktree_list(root):
    d = core.local_path(root, "worktrees")
    if not os.path.isdir(d):
        return []
    return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".base"))
