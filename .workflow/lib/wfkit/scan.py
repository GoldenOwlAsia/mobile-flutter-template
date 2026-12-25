"""Read-only discovery of a project (built for 10-year-old codebases), the gate baseline, and dependency drift."""
import json
import os
import re
import subprocess
import time

from . import core

MANIFEST_KINDS = {
    "package.json": "node", "composer.json": "php", "pubspec.yaml": "dart/flutter", "go.mod": "go",
    "Cargo.toml": "rust", "pyproject.toml": "python", "requirements.txt": "python", "Pipfile": "python",
    "setup.py": "python", "Gemfile": "ruby", "pom.xml": "java/maven", "build.gradle": "jvm/gradle",
    "build.gradle.kts": "jvm/gradle", "Podfile": "ios/cocoapods", "mix.exs": "elixir", "CMakeLists.txt": "c/c++",
    "Package.swift": "swift",
}
VERSION_FILES = (".nvmrc", ".node-version", ".tool-versions", ".php-version", ".python-version", ".ruby-version",
                 ".fvmrc", "runtime.txt", ".java-version")
KEY_DEPS = ("react", "next", "vue", "nuxt", "@angular/core", "svelte", "express", "@nestjs/core", "fastify", "koa",
            "typescript", "jquery", "laravel/framework", "yiisoft/yii2", "symfony/symfony", "symfony/framework-bundle",
            "cakephp/cakephp", "codeigniter4/framework", "slim/slim", "prisma", "sequelize", "typeorm", "mongoose",
            "jest", "mocha", "vitest", "phpunit/phpunit", "codeception/codeception", "pest", "cypress", "playwright",
            "@playwright/test", "webpack", "vite", "gulp", "grunt", "bower", "flutter", "flutter_bloc", "riverpod",
            "django", "flask", "fastapi", "rails", "spring-boot", "electron", "react-native", "expo")
TEST_PATTERNS = [
    (r"(^|/)(test|tests|__tests__|spec|specs)/", "test dir"),
    (r"\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs)$", "js test"),
    (r"Test\.php$|Cest\.php$", "php test"),
    (r"(^|/)test_[^/]+\.py$|_test\.py$", "python test"),
    (r"_test\.go$", "go test"),
    (r"_test\.dart$", "dart test"),
    (r"_spec\.rb$|_test\.rb$", "ruby test"),
    (r"(Test|Tests)\.(java|kt|cs)$", "jvm/.net test"),
]
GENERATED_DIRS = ("vendor/", "node_modules/", "dist/", "build/", "public/build/", "bower_components/", ".next/",
                  "coverage/", "Pods/", "generated/", "gen/")
GENERATED_FILES = ((r"\.min\.js$", "**/*.min.js"), (r"\.min\.css$", "**/*.min.css"), (r"\.g\.dart$", "**/*.g.dart"),
                   (r"\.freezed\.dart$", "**/*.freezed.dart"), (r"\.pb\.go$", "**/*.pb.go"),
                   (r"_pb2\.py$", "**/*_pb2.py"), (r"\.generated\.\w+$", "**/*.generated.*"))
SECRETISH = (r"(^|/)\.env(\.[^/]*)?$", r"\.pem$", r"\.key$", r"(^|/)id_rsa", r"credentials[^/]*\.json$",
             r"\.p12$", r"\.keystore$", r"\.jks$", r"(^|/)auth\.json$")
AGENT_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursorrules", ".cursor/rules", ".github/copilot-instructions.md",
               ".windsurfrules", ".clinerules", ".claude", ".codex", ".gemini", ".agents", ".kiro", ".github/instructions")
DOC_FILES = (("readme", "README*"), ("contributing", "CONTRIBUTING*"), ("changelog", "CHANGELOG*"),
             ("env example", ".env.example"), ("env example", ".env.sample"), ("env example", ".env.dist"),
             ("api", "openapi*.y*ml"), ("api", "openapi*.json"), ("api", "swagger*.y*ml"), ("api", "swagger*.json"),
             ("api", "*.postman_collection.json"), ("architecture", "ARCHITECTURE*"), ("security", "SECURITY*"))
DOC_DIRS = (("docs", "docs"), ("docs", "doc"), ("docs", "documentation"), ("decisions", "docs/adr"),
            ("decisions", "docs/decisions"), ("decisions", "adr"), ("api", "postman"))
RULE_FILES = ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", "GEMINI.md", ".claude/project.md", "CONVENTIONS.md",
              ".cursorrules", ".windsurfrules", ".clinerules", ".github/copilot-instructions.md")
RULE_DIRS = (".claude/rules", ".cursor/rules", ".kiro/steering", ".github/instructions")
RULE_HEADING = re.compile(r"(?i)\b(rules?|never|always|must|conventions?|guidelines?|worker|stack|shared resources?|"
                          r"forbidden|do not|don't|security|constraints?|definition of done)\b")
CI_FILES = (".gitlab-ci.yml", ".github/workflows", "Jenkinsfile", "bitbucket-pipelines.yml", ".circleci",
            "azure-pipelines.yml", ".travis.yml", "Dockerfile", "docker-compose.yml", "compose.yml")
MIGRATION_DIRS = r"(^|/)(migrations?|db/migrate|database/migrations|alembic|prisma/migrations)/"
SOURCE_EXT = {".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".php", ".py", ".go", ".rb", ".java", ".kt", ".cs",
              ".dart", ".swift", ".m", ".rs", ".c", ".cc", ".cpp", ".h", ".scss", ".css", ".html", ".twig", ".blade.php",
              ".ex", ".exs", ".scala", ".sql"}


def list_files(root):
    out = core.git(root, "ls-files", "-z") if core.git_toplevel(root) else ""
    if out:
        return [f for f in out.split("\0") if f]
    files = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in (".git", "node_modules", "vendor", ".workflow")]
        for fn in fns:
            files.append(os.path.relpath(os.path.join(dp, fn), root).replace(os.sep, "/"))
    return files


def read_small(path, limit=400000):
    try:
        if os.path.getsize(path) > limit:
            return ""
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def manifest_info(root, rel):
    name = os.path.basename(rel)
    text = read_small(os.path.join(root, rel))
    info = {"path": rel, "kind": MANIFEST_KINDS.get(name, name), "deps": {}, "scripts": {}, "runtime": ""}
    if name == "package.json":
        try:
            d = json.loads(text)
        except ValueError:
            return info
        for sec in ("dependencies", "devDependencies"):
            info["deps"].update({k: v for k, v in (d.get(sec) or {}).items()})
        info["scripts"] = d.get("scripts") or {}
        info["runtime"] = "node " + ((d.get("engines") or {}).get("node") or "")
    elif name == "composer.json":
        try:
            d = json.loads(text)
        except ValueError:
            return info
        for sec in ("require", "require-dev"):
            info["deps"].update(d.get(sec) or {})
        info["scripts"] = {k: (" && ".join(v) if isinstance(v, list) else str(v)) for k, v in (d.get("scripts") or {}).items()}
        info["runtime"] = "php " + (info["deps"].get("php") or "")
    elif name == "pubspec.yaml":
        sdk = re.search(r"sdk:\s*['\"]?([^'\"\n]+)", text)
        info["runtime"] = "dart " + (sdk.group(1).strip() if sdk else "")
        for m in re.finditer(r"^\s{2}([a-z_][\w]*):\s*([^\n#]*)$", text, re.M):
            info["deps"][m.group(1)] = m.group(2).strip()
    elif name == "go.mod":
        gv = re.search(r"^go\s+(\S+)", text, re.M)
        info["runtime"] = "go " + (gv.group(1) if gv else "")
        for m in re.finditer(r"^\s*([\w./-]+\.[\w./-]+)\s+(v[\w.+-]+)", text, re.M):
            info["deps"][m.group(1)] = m.group(2)
    elif name in ("requirements.txt",):
        for line in text.splitlines():
            m = re.match(r"^\s*([A-Za-z0-9_.-]+)\s*([=<>!~]=?\s*[\w.*]+)?", line)
            if m and not line.strip().startswith(("#", "-")):
                info["deps"][m.group(1).lower()] = (m.group(2) or "").replace(" ", "")
    elif name == "pyproject.toml":
        rp = re.search(r"requires-python\s*=\s*\"([^\"]+)\"", text)
        info["runtime"] = "python " + (rp.group(1) if rp else "")
    elif name == "Gemfile":
        for m in re.finditer(r"^\s*gem\s+['\"]([^'\"]+)['\"](?:\s*,\s*['\"]([^'\"]+))?", text, re.M):
            info["deps"][m.group(1)] = m.group(2) or ""
        rv = re.search(r"^ruby\s+['\"]([^'\"]+)", text, re.M)
        info["runtime"] = "ruby " + (rv.group(1) if rv else "")
    return info


def old_runtime_signals(manifests, version_files):
    sig = []
    blob = " ".join([m["runtime"] for m in manifests] + list(version_files.values()))
    for pat, msg in ((r"node\s*[\^~>=v]*\s*(0\.|[4-9]\b|1[0-5]\b)", "Node.js older than 16"),
                     (r"php\s*[\^~>=]*\s*(5\.|7\.[0-3])", "PHP older than 7.4"),
                     (r"python\s*[\^~>=]*\s*(2\.|3\.[0-6]\b)", "Python older than 3.7"),
                     (r"ruby\s*[\^~>=]*\s*(1\.|2\.[0-5])", "Ruby older than 2.6")):
        if re.search(pat, blob, re.I):
            sig.append(msg)
    for m in manifests:
        for dep in ("bower", "grunt", "gulp", "jquery", "angular", "backbone", "coffee-script", "coffeescript"):
            if dep in m["deps"]:
                sig.append("%s uses %s (legacy front-end tooling)" % (m["path"], dep))
    return sig


def doc_sources(root):
    import glob as _glob
    out = []
    for kind, pat in DOC_FILES:
        for p in sorted(_glob.glob(os.path.join(root, pat)))[:3]:
            if os.path.isfile(p):
                out.append({"kind": kind, "path": os.path.basename(p), "detail": "%d lines" % sum(1 for _ in open(p, errors="replace"))})
    for kind, d in DOC_DIRS:
        p = os.path.join(root, d)
        if os.path.isdir(p):
            n = sum(1 for _, _, fs in os.walk(p) for f in fs if f.lower().endswith((".md", ".mdx", ".rst", ".txt", ".adoc")))
            out.append({"kind": kind, "path": d, "detail": "%d doc files" % n})
    return out


def rule_sources(root):
    """Files that already hold agent/project rules, and the sections in them that look like rules."""
    import glob as _glob
    files = [f for f in RULE_FILES if os.path.isfile(os.path.join(root, f))]
    for d in RULE_DIRS:
        files += sorted(os.path.relpath(p, root) for p in _glob.glob(os.path.join(root, d, "**", "*"), recursive=True)
                        if os.path.isfile(p))[:10]
    out = []
    for rel in files:
        text = core.read_section(root, rel) or ""
        body = [l for l in text.split("\n") if l.strip() and not l.strip().startswith("@")]
        if not body:
            continue
        hits = [(i, t) for i, _, t in core.headings(text) if RULE_HEADING.search(t)]
        for i, t in hits[:6]:
            if core.read_section(root, rel, t):
                out.append({"path": rel, "section": t, "line": i + 1})
        if not hits and len(body) <= 60:
            out.append({"path": rel, "section": None, "line": 1})
    return out


def scan(root, write=True):
    files = list_files(root)
    is_git = bool(core.git_toplevel(root))
    git_info = {}
    if is_git:
        first = core.git(root, "log", "--reverse", "--format=%ad", "--date=short").split("\n")[0]
        git_info = {
            "branch": core.current_branch(root), "trunk": core.git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"),
            "first_commit": first, "last_commit": core.git(root, "log", "-1", "--format=%ad", "--date=short"),
            "commits": core.git(root, "rev-list", "--count", "HEAD"),
            "contributors": len(set(core.git(root, "log", "--format=%an").split("\n"))) if first else 0,
            "dirty": len([l for l in core.git(root, "status", "--porcelain").split("\n") if l.strip()]),
            "submodules": os.path.isfile(os.path.join(root, ".gitmodules")),
            "worktrees": max(0, len([l for l in core.git(root, "worktree", "list").split("\n") if l.strip()]) - 1),
        }
    exts, src_count, big = {}, 0, []
    tests = {}
    generated, secrets, migrations = set(), [], set()
    for f in files:
        if f.startswith(".workflow/"):
            continue
        ext = os.path.splitext(f)[1].lower()
        exts[ext] = exts.get(ext, 0) + 1
        is_test = False
        for pat, label in TEST_PATTERNS:
            if re.search(pat, f):
                tests[label] = tests.get(label, 0) + 1
                is_test = True
                break
        if ext in SOURCE_EXT and not is_test:
            src_count += 1
        for g in GENERATED_DIRS:
            if f.startswith(g):
                generated.add(g)
            elif ("/" + g) in f:
                generated.add(f[: f.find("/" + g) + 1 + len(g)])
        for rx, glob in GENERATED_FILES:
            if re.search(rx, f):
                generated.add(glob)
        if any(re.search(p, f) for p in SECRETISH) and not re.search(r"\.(example|sample|dist|template)$", f):
            secrets.append(f)
        m = re.search(MIGRATION_DIRS, f)
        if m:
            migrations.add(f[: m.end()])
    for f in files:
        if os.path.splitext(f)[1].lower() in SOURCE_EXT and not any(f.startswith(g) for g in generated if g.endswith("/")):
            p = os.path.join(root, f)
            try:
                if os.path.getsize(p) > 10000:
                    with open(p, "rb") as fh:
                        n = fh.read().count(b"\n")
                    if n > 1500:
                        big.append((n, f))
            except OSError:
                pass
    big.sort(reverse=True)
    manifests = [manifest_info(root, f) for f in files if os.path.basename(f) in MANIFEST_KINDS
                 and "node_modules/" not in f and "vendor/" not in f and f.count("/") <= 3]
    version_files = {f: read_small(os.path.join(root, f)).strip()[:60] for f in files if os.path.basename(f) in VERSION_FILES}
    agent_files = [a for a in AGENT_FILES if os.path.exists(os.path.join(root, a))]
    ci = [c for c in CI_FILES if os.path.exists(os.path.join(root, c))]
    test_total = sum(tests.values())
    gates = suggest_gates(root, manifests, files)
    risks = []
    if test_total == 0:
        risks.append("no automated tests found — write characterization tests before changing behaviour")
    elif src_count and test_total / max(src_count, 1) < 0.05:
        risks.append("very few tests (%d test files for %d source files)" % (test_total, src_count))
    if secrets:
        risks.append("secret-looking files are tracked in git: %s — rotate and remove (do not open them)" % ", ".join(secrets[:5]))
    if big:
        risks.append("%d source files over 1500 lines (largest: %s, %d lines) — edit narrowly" % (len(big), big[0][1], big[0][0]))
    if len({m["kind"] for m in manifests}) > 1:
        risks.append("several stacks in one repo: %s" % ", ".join(sorted({m["kind"] for m in manifests})))
    if migrations:
        risks.append("database migrations present (%s) — schema cards run alone; never edit an applied migration" % ", ".join(sorted(migrations)[:3]))
    if any(g.endswith(("vendor/", "node_modules/")) for g in generated):
        risks.append("dependencies are committed (vendor/ or node_modules/) — protected path")
    risks += old_runtime_signals(manifests, version_files)
    if git_info.get("dirty"):
        risks.append("%s uncommitted change(s) in the working tree — never sweep them into a card" % git_info["dirty"])
    years = 0
    if git_info.get("first_commit"):
        try:
            years = int(time.strftime("%Y")) - int(git_info["first_commit"][:4])
        except ValueError:
            years = 0
    score = (2 if test_total == 0 else 0) + (1 if years >= 5 else 0) + (1 if len(files) > 2000 else 0) + \
            (1 if big else 0) + (1 if secrets else 0) + (1 if old_runtime_signals(manifests, version_files) else 0)
    level = "high" if score >= 4 else "medium" if score >= 2 else "low"
    result = {
        "scanned_at": core.iso(), "root": os.path.basename(root), "git": git_info, "files": len(files),
        "source_files": src_count, "top_extensions": sorted(exts.items(), key=lambda x: -x[1])[:10],
        "manifests": [dict(path=m["path"], kind=m["kind"], runtime=m["runtime"].strip(), key_deps=key_deps(m),
                           dep_count=len(m["deps"]), scripts=sorted(m["scripts"])[:15]) for m in manifests],
        "version_files": version_files, "tests": tests, "test_files": test_total, "ci": ci,
        "agent_files": agent_files, "generated": sorted(generated), "big_files": [f for _, f in big[:10]],
        "migrations": sorted(migrations), "secret_files_tracked": len(secrets), "risks": risks,
        "risk_level": level, "suggested_gates": gates, "docs": doc_sources(root), "rule_sources": rule_sources(root),
        "suggested_protected_paths": sorted(g + "**" if g.endswith("/") else g for g in generated),
    }
    if write:
        write_map(root, result)
    return result


def write_map(root, result):
    core.save_json(core.wf_path(root, "context", "project-map.json"), result)
    with open(core.wf_path(root, "context", "project-map.md"), "w", encoding="utf-8") as f:
        f.write(render_map(result))


def key_deps(m):
    return {k: v for k, v in m["deps"].items() if k in KEY_DEPS or k.split("/")[-1] in KEY_DEPS}


def suggest_gates(root, manifests, files):
    gates = []
    for m in manifests:
        d = os.path.dirname(m["path"])
        prefix = ("cd %s && " % d) if d else ""
        s = m["scripts"]
        if m["kind"] == "node":
            for name in ("test", "test:unit", "lint", "typecheck", "build"):
                if name in s:
                    gates.append({"name": "%s%s" % ((d + ":") if d else "", name), "cmd": prefix + "npm run " + name,
                                  "scope": "full", "safe": False, "why": "package.json script: " + s[name][:80]})
        elif m["kind"] == "php":
            if "test" in s:
                gates.append({"name": (d + ":" if d else "") + "test", "cmd": prefix + "composer test", "scope": "full",
                              "safe": False, "why": "composer script"})
            elif os.path.exists(os.path.join(root, d, "vendor/bin/phpunit")) or "phpunit/phpunit" in m["deps"]:
                gates.append({"name": (d + ":" if d else "") + "phpunit", "cmd": prefix + "vendor/bin/phpunit",
                              "scope": "full", "safe": False, "why": "phpunit in require-dev"})
            gates.append({"name": (d + ":" if d else "") + "php-lint", "cmd": "php -l {files}", "scope": "file",
                          "safe": True, "why": "syntax check of the changed PHP files"})
        elif m["kind"] == "dart/flutter":
            gates.append({"name": "flutter-test", "cmd": prefix + "flutter test", "scope": "full", "safe": False, "why": "pubspec"})
            gates.append({"name": "dart-analyze", "cmd": prefix + "dart analyze {files}", "scope": "file", "safe": True, "why": "pubspec"})
        elif m["kind"] == "go":
            gates.append({"name": "go-test", "cmd": prefix + "go test ./...", "scope": "full", "safe": False, "why": "go.mod"})
            gates.append({"name": "go-vet", "cmd": prefix + "go vet ./...", "scope": "full", "safe": True, "why": "go.mod"})
        elif m["kind"] == "python":
            gates.append({"name": "pytest", "cmd": prefix + "python -m pytest -q", "scope": "full", "safe": False, "why": m["path"]})
    if os.path.isfile(os.path.join(root, "Makefile")):
        targets = re.findall(r"^(test|lint|check)\s*:", read_small(os.path.join(root, "Makefile")), re.M)
        for t in targets:
            gates.append({"name": "make-" + t, "cmd": "make " + t, "scope": "full", "safe": False, "why": "Makefile"})
    seen, out = set(), []
    for g in gates:
        if g["name"] not in seen:
            seen.add(g["name"])
            out.append(g)
    return out


def render_map(r):
    g = r.get("git") or {}
    L = ["# Project map — %s" % r["root"], "",
         "Generated by `wf scan` on %s. Read-only facts; re-run `wf scan` after big changes. Do not edit by hand —" % r["scanned_at"],
         "put decisions and rules in `rules.md`.", "",
         "## Risk level: **%s**" % r["risk_level"], ""]
    L += ["- " + x for x in r["risks"]] or ["- none detected"]
    L += ["", "## Repository", "",
          "| Fact | Value |", "| --- | --- |",
          "| Files tracked | %s (source %s) |" % (r["files"], r["source_files"]),
          "| First / last commit | %s / %s |" % (g.get("first_commit", "n/a"), g.get("last_commit", "n/a")),
          "| Commits / contributors | %s / %s |" % (g.get("commits", "n/a"), g.get("contributors", "n/a")),
          "| Branch now | %s |" % g.get("branch", "n/a"),
          "| Uncommitted changes | %s |" % g.get("dirty", "n/a"),
          "| Top extensions | %s |" % ", ".join("%s %d" % (e or "(none)", n) for e, n in r["top_extensions"]), "",
          "## Stacks", "", "| Manifest | Kind | Runtime | Key dependencies | Scripts |", "| --- | --- | --- | --- | --- |"]
    for m in r["manifests"]:
        L.append("| `%s` | %s | %s | %s | %s |" % (m["path"], m["kind"], m["runtime"] or "-",
                                                  ", ".join("%s %s" % kv for kv in list(m["key_deps"].items())[:10]) or "-",
                                                  ", ".join(m["scripts"]) or "-"))
    if not r["manifests"]:
        L.append("| (none found) | | | | |")
    if r["version_files"]:
        L += ["", "Runtime pins: " + ", ".join("`%s` = %s" % kv for kv in r["version_files"].items())]
    L += ["", "## Tests", "", "Test files: %d (%s)" % (r["test_files"], ", ".join("%s %d" % kv for kv in r["tests"].items()) or "none"),
          "", "## Suggested gates (NOT trusted until a human runs them and sets `safe: true` in config.json)", "",
          "| Name | Command | Scope | Why |", "| --- | --- | --- | --- |"]
    for gt in r["suggested_gates"]:
        L.append("| %s | `%s` | %s | %s |" % (gt["name"], gt["cmd"], gt["scope"], gt["why"]))
    L += ["", "## Generated / vendored (suggested protected_paths)", ""]
    L += ["- `%s`" % p for p in r["suggested_protected_paths"]] or ["- none"]
    L += ["", "## Large files (edit narrowly)", ""] + (["- `%s`" % f for f in r["big_files"]] or ["- none"])
    L += ["", "## Migrations", ""] + (["- `%s`" % f for f in r["migrations"]] or ["- none"])
    L += ["", "## CI / containers (owned by DevOps — report problems, do not redesign)", "",
          ", ".join(r["ci"]) or "none", "",
          "## Existing docs and rules (read these first; wf points to them, never copies them)", "",
          "| Kind | Path | Detail |", "| --- | --- | --- |"]
    L += ["| %s | `%s` | %s |" % (d["kind"], d["path"], d["detail"]) for d in r.get("docs") or []] or ["| (none found) | | |"]
    L += ["", "Rule sections (pointed to from `rules.md`, pasted into every brief):", ""]
    L += ["- `%s`%s (line %d)" % (x["path"], " › " + x["section"] if x["section"] else " (whole file)", x["line"])
          for x in r.get("rule_sources") or []] or ["- none found"]
    L += ["", "## Existing agent instructions (coexist; never overwrite)", "",
          ", ".join(r["agent_files"]) or "none", ""]
    return "\n".join(L)


# ---------- baseline ----------

COUNT_PATTERNS = [
    (r"Tests:\s+(?:(\d+) failed, )?(?:\d+ skipped, )?(\d+) passed", "jest"),
    (r"(\d+) passing.*?(?:(\d+) failing)?", "mocha"),
    (r"OK \((\d+) tests?", "phpunit-ok"),
    (r"Tests: (\d+), Assertions: \d+(?:, Failures: (\d+))?", "phpunit"),
    (r"(\d+) passed(?:, (\d+) failed)?", "pytest"),
    (r"# pass (\d+)\s+# fail (\d+)", "node-test"),
]


def run_gate(root, gate, timeout=1800):
    t0 = time.time()
    try:
        r = subprocess.run(gate["cmd"], shell=True, cwd=root, capture_output=True, text=True, timeout=timeout)
        out, code = (r.stdout or "") + (r.stderr or ""), r.returncode
    except subprocess.TimeoutExpired:
        out, code = "timeout after %ds" % timeout, 124
    return {"name": gate["name"], "cmd": gate["cmd"], "exit": code, "seconds": round(time.time() - t0, 1),
            "summary": summarize(out), "tail": out[-1500:]}


def summarize(out):
    m = re.search(r"# pass (\d+)\s+# fail (\d+)", out)
    if m:
        return "%s passed, %s failed" % (m.group(1), m.group(2))
    m = re.search(r"Tests:\s+(?:(\d+) failed, )?(?:\d+ skipped, )?(\d+) passed", out)
    if m:
        return "%s passed, %s failed" % (m.group(2), m.group(1) or 0)
    m = re.search(r"(\d+) passed(?:, (\d+) failed)?", out)
    if m:
        return "%s passed, %s failed" % (m.group(1), m.group(2) or 0)
    m = re.search(r"(\d+) passing", out)
    if m:
        f = re.search(r"(\d+) failing", out)
        return "%s passed, %s failed" % (m.group(1), f.group(1) if f else 0)
    m = re.search(r"OK \((\d+) tests?", out)
    if m:
        return "%s passed, 0 failed" % m.group(1)
    return ""


def baseline(root, cfg, names=None):
    results, skipped = [], []
    for g in cfg.get("gates") or []:
        if names and g["name"] not in names:
            continue
        if not g.get("safe"):
            skipped.append((g["name"], "safe is not true — a human must confirm it cannot touch shared data"))
            continue
        if "{files}" in g["cmd"]:
            skipped.append((g["name"], "file-scoped gate — runs per card, not in the baseline"))
            continue
        results.append(run_gate(root, g))
    rec = {"at": core.iso(), "commit": core.git(root, "rev-parse", "--short", "HEAD"), "results": results,
           "skipped": [{"name": n, "why": w} for n, w in skipped]}
    core.save_json(core.wf_path(root, "context", "baseline.json"), rec)
    L = ["# Baseline — %s @ %s" % (rec["at"], rec["commit"] or "n/a"), "",
         "Known state of the gates before any change. A failure listed here is not caused by a card; any other "
         "failure is new and must be explained.", "", "| Gate | Exit | Result | Seconds |", "| --- | --- | --- | --- |"]
    for r in results:
        L.append("| %s | %s | %s | %s |" % (r["name"], r["exit"], r["summary"] or ("ok" if r["exit"] == 0 else "failed"), r["seconds"]))
    if skipped:
        L += ["", "Skipped:"] + ["- %s — %s" % s for s in skipped]
    with open(core.wf_path(root, "context", "baseline.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return rec


# ---------- drift ----------

DRIFT_FILES = ("package.json", "composer.json", "pubspec.yaml", "go.mod", "requirements.txt", "Gemfile")


def drift(root, base=None):
    """Dependency changes vs base (default trunk). -> list of (file, kind, dep, old, new)."""
    base = base or "HEAD"
    if not core.git(root, "rev-parse", "--verify", "--quiet", base + "^{commit}"):
        raise core.WfError("unknown base %r" % base)
    files = [f for f in list_files(root) if os.path.basename(f) in DRIFT_FILES and "node_modules/" not in f
             and "vendor/" not in f]
    untracked = core.git(root, "ls-files", "--others", "--exclude-standard")
    files += [f for f in untracked.split("\n") if f and os.path.basename(f) in DRIFT_FILES and f not in files]
    out = []
    for f in files:
        old_text = core.git(root, "show", "%s:%s" % (base, f))
        tmp_old = {"deps": {}}
        if old_text:
            tmp_old = parse_text(f, old_text)
        new = manifest_info(root, f) if os.path.exists(os.path.join(root, f)) else {"deps": {}}
        o, n = tmp_old["deps"], new["deps"]
        for k in sorted(set(o) | set(n)):
            if k not in o:
                out.append((f, "ADDED", k, "", n[k]))
            elif k not in n:
                out.append((f, "REMOVED", k, o[k], ""))
            elif o[k] != n[k]:
                kind = "MAJOR" if major(o[k]) != major(n[k]) else "CHANGED"
                out.append((f, kind, k, o[k], n[k]))
    return out


def parse_text(rel, text):
    import tempfile
    d = tempfile.mkdtemp()
    try:
        p = os.path.join(d, os.path.basename(rel))
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        return manifest_info(d, os.path.basename(rel))
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def major(v):
    m = re.search(r"(\d+)", v or "")
    return m.group(1) if m else v
