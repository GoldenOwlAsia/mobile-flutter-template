"""One pre-action guard for every agent's hook system.

Input: the hook JSON on stdin (Claude Code / Codex PreToolUse, Cursor preToolUse / beforeShellExecution /
beforeReadFile, Gemini BeforeTool). Output when blocking: reason on stderr, a deny JSON on stdout (Cursor reads it),
exit code 2 (Claude, Codex and Gemini read it). Any internal error allows the action and is logged — a guard bug must
never wedge an agent. This is a guardrail against mistakes, not a sandbox: writes made by interpreters
(python -c, node -e) are not parsed.
"""
import json
import os
import re
import shlex
import sys
import time

from . import core, plans

STACK_TTL = 12 * 3600
READ_CMDS = r"cat|head|tail|less|more|bat|grep|egrep|rg|ag|awk|sed|cut|sort|uniq|diff|cp|mv|scp|rsync|tar|zip|" \
            r"base64|xxd|od|hexdump|strings|source|open|vi|vim|nano|code|python3?|node|ruby|perl|php|curl|nc|pbcopy|type|Get-Content|gc"
WRITE_CMD = re.compile(r"^\s*(?:sudo\s+)?(sed|gsed|perl|cp|mv|rm|install|ln|truncate|touch|mkdir)\b")
INSTALL = re.compile(
    r"\b(?:npm|pnpm)\s+(?:i|install|add|uninstall|remove|rm|un)(?:\s+-\S+)*\s+[^-\s;&|]"
    r"|\b(?:npm|pnpm)\s+(?:update|upgrade|up)\b|\byarn\s+(?:add|remove|upgrade|up)\b|\bbun\s+(?:add|remove|update)\b"
    r"|\bcomposer\s+(?:require|remove|update|upgrade)\b"
    r"|\b(?:flutter|dart)\s+pub\s+(?:add|remove|upgrade)\b"
    r"|\bpip3?\s+install\s+(?!-r\b)(?!--requirement)(?!-e\s+\.)\S|\buv\s+(?:add|remove|pip\s+install)\b"
    r"|\bpoetry\s+(?:add|remove|update)\b|\bpipenv\s+(?:install\s+\S|uninstall|update)"
    r"|\bgo\s+get\b|\bcargo\s+(?:add|remove|update)\b|\bbundle\s+(?:add|update)\b|\bgem\s+install\b"
    r"|\bbrew\s+(?:install|upgrade)\b|\bdotnet\s+add\s+\S+\s+package\b|\bpod\s+(?:update|install\s+--repo-update)\b"
    r"|\bnpx\s+(?:npm-check-updates|ncu)\b.*-u")
HUMAN_ONLY = re.compile(r"(?:^|[;&|(`\s])(?:\S*/)?(?:wf|wf\.cmd)\s+(?:approve|plan\s+approve|task\s+reset|close|uninstall)\b"
                        r"|-m\s+wfkit\s+(?:approve|task\s+reset|close|uninstall)\b")
WF_STATE_FILES = ("approval.json", "activity.jsonl", "stack-approval.json", "go.json")
WORKTREES = ".workflow/local/worktrees"


class Block(Exception):
    pass


# ---------- input normalisation ----------

def normalize(data, agent):
    """-> (kind, paths, command, cwd) with kind in read|write|shell|other."""
    cwd = data.get("cwd") or (data.get("workspace_roots") or [None])[0] or os.getcwd()
    hook = data.get("hook_event_name") or ""
    tool = data.get("tool_name") or data.get("toolName") or ""
    ti = data.get("tool_input") or data.get("toolInput") or data.get("input") or {}
    if isinstance(ti, str):
        try:
            ti = json.loads(ti)
        except ValueError:
            ti = {"command": ti}
    if hook == "beforeShellExecution" or ("command" in data and not tool):
        return "shell", [], data.get("command") or "", cwd
    if hook == "beforeReadFile" or (not tool and data.get("file_path") and "content" in data):
        return "read", [data.get("file_path")], "", cwd
    t = tool.lower()
    cmd = ti.get("command") or ti.get("cmd") or ""
    if isinstance(cmd, list):
        cmd = " ".join(cmd[2:]) if len(cmd) >= 3 and cmd[0] in ("bash", "sh", "zsh") and cmd[1] in ("-c", "-lc") \
            else " ".join(cmd)
    if t in ("bash", "shell", "run_shell_command", "terminal", "run_terminal_cmd", "local_shell", "exec_command", "shell_command") or (cmd and not ti.get("file_path")):
        if "apply_patch" in cmd or "*** Begin Patch" in cmd:
            return "write", patch_paths(cmd), "", cwd
        return "shell", [], cmd, cwd
    if t == "apply_patch" or "patch" in ti and isinstance(ti.get("patch"), str):
        return "write", patch_paths(ti.get("patch") or ti.get("input") or ""), "", cwd
    paths = [ti.get(k) for k in ("file_path", "path", "target_file", "notebook_path", "absolute_path", "filePath")
             if isinstance(ti.get(k), str)]
    if isinstance(ti.get("paths"), list):
        paths += [p for p in ti["paths"] if isinstance(p, str)]
    write_tools = ("edit", "write", "multiedit", "notebookedit", "str_replace", "strreplace", "edit_file", "write_file",
                   "replace", "create_file", "delete_file", "search_replace", "applypatch", "delete")
    read_tools = ("read", "read_file", "readfile", "grep", "glob", "view", "cat", "read_many_files", "search_file_content")
    if t in write_tools or any(w in t for w in ("write", "edit", "replace", "delete")):
        return "write", paths, "", cwd
    if t in read_tools or "read" in t:
        return "read", paths, "", cwd
    return "other", paths, "", cwd


def patch_paths(patch):
    return [m.group(2).strip() for m in re.finditer(r"\*\*\* (Update|Add|Delete) File:\s*(.+)", patch)]


# ---------- checks ----------

def rel(root, cwd, p):
    return core.rel_to(root, os.path.join(cwd, os.path.expanduser(p)))


def is_secret(r, cfg, abs_path=""):
    if r is None:
        base = os.path.basename(abs_path)
        return core.glob_match(base, cfg["secret_paths"]) and not core.glob_match(base, cfg["secret_allow"])
    return core.glob_match(r, cfg["secret_paths"]) and not core.glob_match(r, cfg["secret_allow"])


def stack_approved(root):
    rec = core.read_json(core.local_path(root, "stack-approval.json")) or {}
    return bool(rec.get("ts")) and time.time() - float(rec["ts"]) < STACK_TTL


def project_rel(root, abs_path):
    """Path relative to the checkout it lives in: task worktrees map back to repo-relative paths."""
    r = core.rel_to(root, abs_path)
    if r and r.startswith(WORKTREES + "/"):
        return "/".join(r.split("/")[4:]) or "."
    if r is None:
        d = abs_path if os.path.isdir(abs_path) else os.path.dirname(abs_path)
        while d and not os.path.isdir(d):
            d = os.path.dirname(d)
        top = core.git_toplevel(d) if d else ""
        if top and os.path.realpath(core.git_main_root(top)) == os.path.realpath(root):
            return core.rel_to(top, abs_path)
    return r


DEP_KEYS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "bundleDependencies",
            "bundledDependencies", "overrides", "resolutions", "pnpm", "engines", "packageManager", "workspaces",
            "require", "require-dev", "conflict", "replace", "provide", "repositories", "minimum-stability")
JSON_MANIFESTS = ("package.json", "composer.json")


def manifest_after(abs_path, ti):
    """The manifest text after this Write/Edit, or None when it cannot be known."""
    try:
        with open(abs_path, encoding="utf-8") as f:
            cur = f.read()
    except OSError:
        return None
    if isinstance(ti.get("content"), str):
        return ti["content"]
    edits = ti.get("edits") if isinstance(ti.get("edits"), list) else ([ti] if "old_string" in ti else [])
    if not edits:
        return None
    for e in edits:
        old, new = e.get("old_string"), e.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or not old or old not in cur:
            return None
        cur = cur.replace(old, new) if e.get("replace_all") else cur.replace(old, new, 1)
    return cur


def only_non_dependency_change(abs_path, ti):
    """stack_lock "deps": a package.json/composer.json edit that leaves every dependency key as it was."""
    if not ti or os.path.basename(abs_path) not in JSON_MANIFESTS:
        return False
    after = manifest_after(abs_path, ti)
    if after is None:
        return False
    try:
        with open(abs_path, encoding="utf-8") as f:
            before = json.load(f)
        after = json.loads(after)
    except ValueError:
        return False
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    return all(before.get(k) == after.get(k) for k in DEP_KEYS)


def check_path(root, cfg, cwd, kind, path, ti=None):
    abs_path = os.path.normpath(os.path.join(cwd, os.path.expanduser(path)))
    r = project_rel(root, abs_path)
    enf = cfg["enforce"]
    if enf.get("secrets") and is_secret(r, cfg, abs_path):
        raise Block("Secrets: %s is a secret file — never read or write it. Use the variable names from "
                    ".env.example; ask a human to run commands that need real values." % (r or abs_path))
    if kind != "write" or r is None:
        return
    if r.startswith(".workflow/") and os.path.basename(r) in WF_STATE_FILES:
        raise Block("Workflow state: %s is written only by the wf command (wf task …, wf approve)." % r)
    if enf.get("stack_lock") and core.glob_match(r, cfg["manifests"]) and not stack_approved(root) \
            and not (enf["stack_lock"] == "deps" and only_non_dependency_change(abs_path, ti)):
        raise Block("Tech-stack lock: %s is a dependency manifest. STOP and tell the human what to add/remove/upgrade, "
                    "why, and the alternative inside the current stack. Only a human unlocks it: wf approve --stack "
                    "\"<reason>\" (12 h)." % r)
    if r.startswith(".workflow/") or r in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
        return
    if core.glob_match(r, cfg.get("protected_paths")):
        if not running_card_allows(root, cfg, r, protected=True):
            raise Block("Protected path: %s is generated/vendored (config protected_paths). Regenerate it with its "
                        "tool, or get a card with '- Allow protected: <reason>' approved." % r)
    if enf.get("plan_gate"):
        msg = plan_gate(root, cfg, r)
        if msg:
            raise Block(msg)


def running_cards(root, cfg):
    branch = core.current_branch(root)
    out = []
    for _, d in plans.all_plan_dirs(root):
        try:
            st = plans.state(root, cfg, d)
        except Exception:
            continue
        if st["state"] not in ("APPROVED", "ACTIVE", "BLOCKED"):
            continue
        if branch and st["branch"] and st["branch"] != branch:
            continue
        for cid in st["order"]:
            c = st["cards"][cid]
            if c["status"] in ("RUNNING", "RED"):
                card = next(x for x in st["plan"]["cards"] if x["id"] == cid)
                out.append((st, card))
    return out


def running_card_allows(root, cfg, r, protected=False):
    for _, card in running_cards(root, cfg):
        if core.glob_match(r, card["files"]) and (not protected or card["allow_protected"]):
            return True
    return False


def plan_gate(root, cfg, r):
    run = running_cards(root, cfg)
    if not run and core.go_active(root):
        return None
    if not run:
        return ("Plan gate: no card is running on this branch, so source edits are blocked. Flow: write a plan "
                "(wf plan new) → a human approves (wf approve <id>) → wf task start <id> <card> → edit only that card's "
                "Files.")
    if cfg["enforce"].get("card_scope") and not any(core.glob_match(r, card["files"]) for _, card in run):
        names = "; ".join("%s %s: %s" % (st["id"], card["id"], ", ".join(card["files"])) for st, card in run)
        return ("Card scope: %s is not in the Files of any running card (%s). Need another file → stop and report "
                "BLOCKED/NEEDS_DECISION; the plan must be changed and re-approved." % (r, names))
    return None


def mask_quotes(part):
    if re.search(r"\b(?:bash|sh|zsh|eval)\b", part):
        return part
    return re.sub(r"""(>>?\|?\s*)?('[^']*'|"[^"]*")""", lambda m: m.group(0) if m.group(1) else "Q", part)


def shell_write_targets(part, cwd):
    targets = []
    scan = mask_quotes(part)
    for m in re.finditer(r"(?<![0-9&<>=])>>?\|?\s*([^\s;|&<>()]+)", scan):
        targets.append(m.group(1))
    for m in re.finditer(r"\btee\s+(?:-a\s+)?([^\s;|&<>()]+)", scan):
        targets.append(m.group(1))
    m = WRITE_CMD.search(part)
    if m:
        cmd = m.group(1)
        try:
            toks = shlex.split(part)
        except ValueError:
            toks = part.split()
        if toks and toks[0] == "sudo":
            toks = toks[1:]
        toks = [t for t in toks if not re.match(r"^\d*[<>]", t)]
        flags = [t for t in toks[1:] if t.startswith("-")]
        args = [t for t in toks[1:] if not t.startswith("-")]
        if cmd in ("sed", "gsed", "perl"):
            inplace = any(f.startswith("--in-place") or (not f.startswith("--") and "i" in f[1:]) for f in flags)
            args = [a for a in args if os.path.isfile(os.path.join(cwd, os.path.expanduser(a)))] if inplace else []
        elif cmd in ("cp", "mv", "install", "ln"):
            args = args[-1:]
        targets += args
    out = []
    for t in targets:
        t = t.strip("'\"")
        if t and not t.startswith(("&", "/dev/", "$")):
            out.append(t)
    return out


def strip_heredocs(cmd):
    return re.sub(r"(<<-?\s*['\"]?(\w+)['\"]?[^\n]*)\n.*?\n\s*\2\s*(\n|$)", r"\1\n", cmd, flags=re.S)


HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")
SHELLS = re.compile(r"(?:^|[;&|(\s])(?:\S*/)?(?:ba|z|da|k)?sh\b(?:\s+-\w+)*\s*$")


def without_data_heredocs(cmd):
    """Drop heredoc bodies fed to a non-shell program (python, cat, tee): they are data, not commands."""
    lines, out, i = cmd.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        m = HEREDOC.search(line)
        if not m or SHELLS.search(line[:m.start()]):
            continue
        while i < len(lines) and lines[i].strip() != m.group(2):
            i += 1
        i += 1
    return "\n".join(out)


PATCH_CMD = re.compile(r"(?:^|[;&|(\s])(?:git\s+(?:-C\s+\S+\s+)?(?:apply|am)|patch)\b")
RESTORE_CMD = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:checkout|restore)\b[^\n;&|]*?\s--\s+([^\n;&|]+)")
DIFF_PATHS = re.compile(r"^(?:\+\+\+|---)\s+(?:[ab]/)?(\S+)|^diff --git a/\S+ b/(\S+)|^\*\*\* (?:Update|Add|Delete) File:\s*(\S+)", re.M)
INTERP = re.compile(r"(?:^|[;&|(\s])(?:python3?|node|deno|bun|ruby|perl|php)\b")


def diff_paths(text):
    return [p for m in DIFF_PATHS.finditer(text) for p in m.groups() if p and p != "/dev/null"]


def patch_targets(cmd, cwd):
    """Files a git apply / patch / git checkout -- / git restore would rewrite."""
    out = []
    if PATCH_CMD.search(cmd):
        out += diff_paths(cmd)
        for tok in re.findall(r"[^\s'\"<>|;&()]+\.(?:patch|diff)\b", cmd):
            f = os.path.join(cwd, os.path.expanduser(tok))
            try:
                if os.path.getsize(f) <= 4 << 20:
                    with open(f, encoding="utf-8", errors="replace") as fh:
                        out += diff_paths(fh.read())
            except OSError:
                pass
    for m in RESTORE_CMD.finditer(cmd):
        out += [t for t in m.group(1).split() if not t.startswith("-")]
    return out


def interpreter_targets(cmd, names):
    """Protected files a python/node/ruby/… snippet opens for writing, by literal or by a variable holding it."""
    if not INTERP.search(cmd):
        return []
    out = []
    for name in names:
        lit = r"['\"]([^'\"\s]*\b%s)['\"]" % re.escape(name)
        found = [m.group(1) for m in re.finditer(lit, cmd)]
        if not found:
            continue
        refs = [lit] + [r"\b%s\b" % re.escape(v) for v in re.findall(r"\b(\w+)\s*=\s*(?:Path\()?" + lit, cmd)
                        for v in ([v[0]] if isinstance(v, tuple) else [v])]
        for ref in refs:
            write = (r"open\(\s*%s\s*,\s*['\"][wax]" % ref, r"(?:writeFileSync|writeFile|appendFileSync|outputFile)\(\s*%s" % ref,
                     r"%s\s*\)?\s*\.(?:write_text|write_bytes|open\(\s*['\"][wax])" % ref, r"File\.write\(\s*%s" % ref,
                     r"file_put_contents\(\s*%s" % ref)
            if any(re.search(w, cmd) for w in write):
                out += found
                break
    return out


DATA_FLAG = re.compile(r"""(--(?:body|message|msg|note|title|prompt|comment|text|description|subject)|-m)(=|\s+)("(?:[^"\\]|\\.)*"|'[^']*')""")


def without_flag_text(cmd):
    """Quoted values of message-style flags are prose sent somewhere, not files the command reads."""
    return DATA_FLAG.sub(lambda m: m.group(1) + m.group(2) + "Q", cmd)


def check_shell(root, cfg, cwd, cmd):
    if HUMAN_ONLY.search(without_data_heredocs(cmd)):
        raise Block("Human-only command: approving plans, resetting a blocked card, closing a plan and uninstalling are "
                    "decisions for a human. Stop and ask them to run it in their own terminal.")
    for pat in cfg.get("forbid") or []:
        try:
            hit = re.search(pat, cmd, re.M)
        except re.error:
            continue
        if hit:
            raise Block("Project rule (config forbid): `%s` is never run by an agent here. If it is really needed, a "
                        "human runs it." % hit.group(0).strip())
    body = without_flag_text(strip_heredocs(cmd))
    if cfg["enforce"].get("secrets"):
        for part in re.split(r"[;&|\n]+", body):
            if not re.search(r"\b(%s)\b|(^|\s)\.\s+\S|<\s*\S" % READ_CMDS, part):
                continue
            for tok in re.findall(r"[^\s'\"<>|;&()=]+", part):
                if "/" in tok or tok.startswith(".") or "." in tok:
                    abs_path = os.path.normpath(os.path.join(cwd, os.path.expanduser(tok)))
                    if is_secret(core.rel_to(root, abs_path), cfg, abs_path) and not tok.startswith("-"):
                        raise Block("Secrets: the command reads %s. Never read secret files; use variable names "
                                    "from .env.example." % tok)
    if cfg["enforce"].get("stack_lock") and INSTALL.search(body) and not stack_approved(root):
        raise Block("Tech-stack lock: `%s` changes dependencies. STOP and report what, why, and the in-stack "
                    "alternative; a human unlocks with: wf approve --stack \"<reason>\" (12 h). Plain installs from "
                    "the lockfile (npm ci, composer install, pub get) are allowed." % INSTALL.search(body).group(0).strip())
    for t in patch_targets(cmd, cwd):
        check_path(root, cfg, cwd, "write", t)
    names = [m for m in cfg["manifests"] if not any(ch in m for ch in "*?[/")] + list(WF_STATE_FILES)
    for t in interpreter_targets(cmd, names):
        check_path(root, cfg, cwd, "write", t)
    here = cwd
    for part in re.split(r"&&|\|\||;|\n|\|", body):
        m = re.match(r"\s*(?:builtin\s+)?cd\s+(?:--\s+)?(['\"]?)([^\s'\";&|]+)\1\s*$", part)
        if m:
            here = os.path.normpath(os.path.join(here, os.path.expanduser(m.group(2))))
            continue
        for t in shell_write_targets(part, here):
            check_path(root, cfg, here, "write", t)


def decide(data, agent, root=None, log=True):
    """Returns None (allow) or the block reason."""
    kind, paths, cmd, cwd = normalize(data, agent)
    try:
        root = root or core.find_root(cwd)
    except core.WfError:
        return None
    cfg = core.load_config(root)
    try:
        if kind == "shell":
            check_shell(root, cfg, cwd, cmd)
        ti = data.get("tool_input") or data.get("toolInput") or data.get("input") or {}
        for p in paths:
            if p:
                check_path(root, cfg, cwd, kind, p, ti if isinstance(ti, dict) else None)
    except Block as b:
        if log:
            log_block(root, agent, kind, paths, cmd, str(b))
        return str(b)
    return None


def log_block(root, agent, kind, paths, cmd, reason):
    try:
        core.append_jsonl(core.local_path(root, "guard.jsonl"),
                          {"v": 1, "ts": core.iso(), "event": "guard.blocked", "agent": agent, "kind": kind,
                           "target": (paths[0] if paths else cmd)[:200], "msg": reason[:300]})
    except OSError:
        pass


VI = {"Secrets": "bí mật (.env, khóa) — không đọc, không ghi",
      "Workflow state": "file trạng thái của wf — chỉ lệnh wf được ghi",
      "Tech-stack lock": "đổi thư viện/stack — cần người duyệt: wf approve --stack \"<lý do>\"",
      "Protected path": "đường dẫn được bảo vệ — hỏi lead",
      "Human-only command": "lệnh chỉ người được chạy — tự chạy trong terminal của bạn",
      "Project rule (config forbid)": "luật riêng của dự án cấm lệnh này",
      "Plan gate": "chưa có plan được ký cho việc này — nhờ agent viết plan, rồi bạn ký: wf approve <id>",
      "Card scope": "file nằm ngoài phạm vi thẻ — agent phải dừng và báo"}


def localized(reason, root=None):
    """Prefix a one-line summary in the project's language; the English detail stays for the agent."""
    try:
        lang = core.load_config(root or core.find_root()).get("language")
    except Exception:
        lang = None
    head = VI.get(reason.split(":", 1)[0]) if lang == "vi" else None
    return ("wf chặn: %s\n%s" % (head, reason)) if head else reason


def deny_output(agent, reason):
    msg = "⛔ " + reason
    return {"permission": "deny", "decision": "deny", "continue": True, "reason": msg,
            "userMessage": msg, "agentMessage": msg, "user_message": msg, "agent_message": msg,
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": msg}}


def allow_output(agent):
    return {"permission": "allow", "continue": True} if agent == "cursor" else None


def main(agent, stdin=None, stdout=None, stderr=None):
    stdin, stdout, stderr = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    try:
        raw = stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        reason = decide(data, agent)
    except Exception as e:  # never wedge the agent on a guard bug
        try:
            root = core.find_root()
            core.append_jsonl(core.local_path(root, "guard-errors.jsonl"), {"ts": core.iso(), "error": repr(e)})
        except Exception:
            pass
        reason = None
    if reason:
        reason = localized(reason)
        stderr.write("⛔ " + reason + "\n")
        stdout.write(json.dumps(deny_output(agent, reason)) + "\n")
        return 0 if agent == "cursor" else 2
    out = allow_output(agent)
    if out:
        stdout.write(json.dumps(out) + "\n")
    return 0
