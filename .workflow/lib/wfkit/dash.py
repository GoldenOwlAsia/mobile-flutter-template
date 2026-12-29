"""Local read-only dashboard: plans, cards, live activity, guard blocks and token usage. Binds 127.0.0.1 only."""
import json
import os
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import agents, core, plans, usage

HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash.html")


def snapshot(root, cfg, limit=300):
    out, events = [], []
    for scope, d in plans.all_plan_dirs(root):
        try:
            st = plans.state(root, cfg, d)
        except Exception as e:
            out.append({"id": os.path.basename(d), "state": "ERROR", "title": str(e), "cards": [], "scope": scope})
            continue
        out.append(_plan_view(st))
        events += st["events"]
    for e in core.read_jsonl(core.local_path(root, "guard.jsonl"))[-100:]:
        events.append(e)
    events.sort(key=lambda e: e.get("ts") or "")
    return {"project": cfg.get("project"), "language": cfg.get("language") or "en", "lanes": cfg.get("lanes") or [],
            "generated": core.iso(), "plans": out, "events": events[-limit:], "settings": settings_view(root, cfg)}


DIFFS = ("S", "M", "L", "XL")
EFFORTS = ("", "low", "medium", "high", "xhigh", "max")
MODEL_OK = "abcdefghijklmnopqrstuvwxyz0123456789-._[]:/"


def settings_view(root, cfg):
    worker = os.path.join(root, ".claude", "agents", "wf-worker.md")
    wmodel = None
    if os.path.isfile(worker):
        for line in open(worker, encoding="utf-8").read().split("\n")[:12]:
            if line.startswith("model:"):
                wmodel = line.split(":", 1)[1].strip()
    return {"routing": {d: dict((cfg.get("routing") or {}).get(d) or {}) for d in DIFFS},
            "agents": cfg.get("agents") or [], "preset": cfg.get("preset"), "profile": cfg.get("profile"),
            "worker_model": wmodel, "changes": core.read_jsonl(core.local_path(root, "settings.jsonl"))[-5:]}


def save_routing(root, routing, who="dashboard"):
    """Validate and store routing from the dashboard; every change is logged in local/settings.jsonl."""
    path = core.wf_path(root, "config.json")
    cfg = core.read_json(path) or {}
    agents_ok = {"any"} | set(cfg.get("agents") or []) | {"claude", "codex", "cursor", "gemini", "orca"}
    new = {}
    for d in DIFFS:
        r = routing.get(d) or {}
        agent, model, effort = str(r.get("agent") or "any"), str(r.get("model") or "").strip(), str(r.get("effort") or "")
        if agent not in agents_ok or effort not in EFFORTS or len(model) > 60 or any(ch not in MODEL_OK for ch in model.lower()):
            raise ValueError("invalid value for %s" % d)
        new[d] = {"agent": agent, "model": model, "effort": effort}
    before = cfg.get("routing")
    cfg["routing"] = new
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)
    core.append_jsonl(core.local_path(root, "settings.jsonl"),
                      {"ts": core.iso(), "by": who, "key": "routing", "before": before, "after": new})
    return new


def _plan_view(st):
    v = {k: st[k] for k in ("id", "title", "type", "scope", "state", "progress", "branch", "owner")}
    v["approved_by"] = (st["approval"] or {}).get("approved_by")
    v["approved_at"] = (st["approval"] or {}).get("approved_at")
    v["goal"] = st["plan"]["sections"].get("Goal", "")
    v["file"] = os.path.relpath(os.path.join(st["dir"], "plan.md"), st["dir"].split("/.workflow/")[0])
    text = {c["id"]: c["fields"] for c in st["plan"]["cards"]}
    v["cards"] = [dict({k: val for k, val in st["cards"][c].items() if k != "windows"},
                       do=text[c].get("do", ""), done_when=text[c].get("done when", "")) for c in st["order"]]
    return v


def watched_files(root):
    fs = [core.local_path(root, "guard.jsonl")]
    for _, d in plans.all_plan_dirs(root):
        fs += [os.path.join(d, "activity.jsonl"), os.path.join(d, "plan.md"), os.path.join(d, "approval.json")]
    return fs


def fingerprint(root):
    sig = []
    for f in watched_files(root):
        try:
            s = os.stat(f)
            sig.append((f, s.st_mtime_ns, s.st_size))
        except OSError:
            sig.append((f, 0, 0))
    return tuple(sig)


class Background:
    """Usage and Orca data are slow to collect: refresh them off the request path."""

    def __init__(self, root, cfg, interval=60):
        self.root, self.cfg, self.interval = root, cfg, interval
        self.usage, self.orca, self.error, self.agents = None, None, None, []
        self.lock = threading.Lock()
        self.stop = threading.Event()

    def refresh(self):
        try:
            u = usage.report(self.root, self.cfg, days=14)
        except Exception as e:
            u, self.error = None, "usage: %r" % e
        o = None
        if shutil.which("orca"):
            try:
                r = subprocess.run(["orca", "worktree", "ps", "--json"], capture_output=True, text=True, timeout=8)
                o = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip().startswith(("{", "[")) else None
            except (OSError, ValueError, subprocess.TimeoutExpired):
                o = None
        with self.lock:
            self.usage, self.orca = u, o

    def refresh_agents(self):
        try:
            rows = agents.collect(self.root, self.cfg)
        except Exception as e:
            rows, self.error = [], "agents: %r" % e
        with self.lock:
            self.agents = rows

    def loop(self):
        tick = 0
        while not self.stop.is_set():
            if tick % max(1, self.interval // 10) == 0:
                self.refresh()
            self.refresh_agents()
            tick += 1
            self.stop.wait(10)


def make_handler(root, cfg, bg):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                with open(HTML, encoding="utf-8") as f:
                    return self.send(200, f.read(), "text/html; charset=utf-8")
            if path == "/api/state":
                s = snapshot(root, core.load_config(root))
                with bg.lock:
                    s["usage"], s["orca"], s["agents"] = bg.usage, bg.orca, bg.agents
                return self.send(200, json.dumps(s, default=str), "application/json")
            if path == "/api/stream":
                return self.stream()
            self.send(404, "not found", "text/plain")

        def do_POST(self):
            path = self.path.split("?")[0]
            host = (self.headers.get("Host") or "").split(":")[0]
            origin = self.headers.get("Origin") or ""
            local = host in ("127.0.0.1", "localhost") and (not origin or origin.split("//")[-1].split(":")[0] in ("127.0.0.1", "localhost"))
            if path != "/api/settings" or not local or self.headers.get("X-WF-Admin") != "1":
                return self.send(403, "forbidden", "text/plain")
            try:
                n = min(int(self.headers.get("Content-Length") or 0), 20000)
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                saved = save_routing(root, body.get("routing") or {}, who=core.git_user(root) or "dashboard")
            except (ValueError, json.JSONDecodeError) as e:
                return self.send(400, json.dumps({"error": str(e)}), "application/json")
            return self.send(200, json.dumps({"routing": saved}), "application/json")

        def stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            last, beats = None, 0
            try:
                while True:
                    fp = fingerprint(root)
                    if fp != last:
                        last = fp
                        self.wfile.write(b"event: change\ndata: {}\n\n")
                        self.wfile.flush()
                    beats += 1
                    if beats % 15 == 0:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                    time.sleep(1)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

    return H


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # on Windows SO_REUSEADDR lets a second server share a busy port


def bind(port, default, handler):
    """An explicit --port must be free; the default moves on to the next free port, so each project gets its own."""
    if port is not None:
        return Server(("127.0.0.1", port), handler)
    for p in range(default, default + 20):
        try:
            return Server(("127.0.0.1", p), handler)
        except OSError:
            continue
    raise core.WfError("ports %d-%d are all in use; pass --port" % (default, default + 19))


def serve(root, cfg, port=None, open_browser=False, ready=None):
    bg = Background(root, cfg)
    threading.Thread(target=bg.loop, daemon=True).start()
    srv = bind(port, cfg.get("dash_port", 7788), make_handler(root, cfg, bg))
    srv.daemon_threads = True
    url = "http://127.0.0.1:%d/" % srv.server_address[1]
    if ready:
        ready(srv, url)
    else:
        print("wf dashboard of %s: %s  (Ctrl+C to stop; read-only, local only)" % (os.path.basename(root), url), flush=True)
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        bg.stop.set()
        srv.server_close()
