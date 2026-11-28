"""Verify Grid v0 runner (internal dogfooding).

    python3 -I grid/run.py run [--cpu-only] [--max-hours N] [--task ID]
    python3 -I grid/run.py verify TASK_ID [--write]
    python3 -I grid/run.py list

`run` picks one task from grid/queue.json that this machine can handle, fetches the pinned
sources into a fresh temporary directory, builds and checks them with lake and lean only, and
writes one result file to grid/results/<task>/<machine>-<timestamp>.json. Always start it with
`python3 -I` (isolated mode), as shown.

`verify` compares the newest result of each machine for a task and says whether they agree.

Trust model. The queue is ours and is trusted. Everything it points to (other people's
repositories and proof files) is untrusted: it is fetched into the temporary directory, checked
against the pinned commit and git blob hashes, and only ever handed to `lake` and `lean`. No
script from a fetched repository is run by this runner. Note that `lake` evaluates a project's
lakefile, that `lake exe cache get` builds and runs Mathlib's cache tool, and that elaborating
Lean can run code with access to the home directory, so this is not a sandbox: v0 is meant for
a throwaway environment (WSL, a VM or a container) on our own machines.

A proof does not report on itself: it is compiled on its own to an .olean file, and the guard
and `#print axioms` then run in a second file written by the runner, which imports the pinned
statement and the compiled proof.

Known limit, stated plainly: v0 does not stop a hostile proof. Lean code can run arbitrary
programs while it is elaborated (elaborator attributes, notation, `initialize`, tactics that run
meta code), so a proof written to cheat could change what the check commands mean or edit files
in the work directory, and get a `pass`. The scan flags the plain forms of this and is not a
defence. A `pass` here means: a proof written in good faith compiles against the pinned
statement with the allowed axioms. A kernel replay (lean4checker) inside a real sandbox is the
fix and is not in v0.

Python 3.8+, standard library only. Linux, WSL and macOS.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

RUNNER_VERSION = "0.0.2"
RESULT_SCHEMA = "verify-grid-result/0"
QUEUE_SCHEMA = "verify-grid-queue/0"
TASK_TYPES = ("claimed_solve_recheck", "build_replay")
DEFAULT_ALLOWED_AXIOMS = ("propext", "Classical.choice", "Quot.sound")
SCAN_TOKENS = ("sorry", "admit", "axiom", "native_decide", "implemented_by", "extern", "unsafe",
               "opaque", "sorryAx", "ofReduceBool", "trustCompiler", "run_cmd", "#exit", "#eval",
               "debug", "notation", "notation3", "infix", "infixl", "infixr", "prefix", "postfix",
               "binder_predicate", "run_tac", "run_meta", "initialize", "builtin_initialize", "Lean")
# These three are matched inside longer names too (macro_rules, command_elab, declare_syntax_cat).
SCAN_STEMS = ("macro", "elab", "syntax")
# Packages that `lake exe cache get` provides prebuilt; a proof may import them freely.
PREBUILT_ROOTS = ("Mathlib", "Batteries", "Aesop", "Qq", "Plausible", "ProofWidgets", "ImportGraph",
                  "LeanSearchClient", "Cli", "Std", "Init")
ALLOWED_HOSTS = ("github.com", "raw.githubusercontent.com")
MAX_FILE_BYTES = 5 * 1024 * 1024
LOG_TAIL_CHARS = 4000
CHECK_FILE = "VerifyGridCheck.lean"
PROOF_MODULE = "VerifyGridProof"
PROOF_FILE = PROOF_MODULE + ".lean"

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
TOOLCHAIN_RE = re.compile(r"^[A-Za-z0-9_./:-]{1,80}$")
NAME_RE = re.compile(r"^[A-Za-z_«][A-Za-z0-9_.'!?«»₀-ₜ]{0,200}$")
DEST_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./'-]{0,200}\.lean$")
LIB_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,60}$")
MACHINE_RE = re.compile(r"^[a-z0-9-]{1,48}$")

HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE_PATH = os.path.join(HERE, "queue.json")
RESULTS_DIR = os.path.join(HERE, "results")


class TaskError(Exception):
    """The task could not be run to a verdict (bad queue entry, fetch failure, wrong pin)."""


def say(msg):
    print("[verify-grid] " + msg, flush=True)


def now_iso():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- machine

def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _sysctl(name):
    try:
        return subprocess.run(["sysctl", "-n", name], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=10,
                              universal_newlines=True).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def ram_gb():
    """(total, available) in GB, rounded down; available is None when unknown."""
    info = _read("/proc/meminfo")
    if info:
        vals = dict(re.findall(r"^(\w+):\s+(\d+) kB", info, re.M))
        total = int(vals.get("MemTotal", 0)) // (1024 * 1024)
        avail = int(vals["MemAvailable"]) // (1024 * 1024) if "MemAvailable" in vals else None
        return total, avail
    mem = _sysctl("hw.memsize")
    return (int(mem) // (1024 ** 3) if mem.isdigit() else 0), None


def machine_token():
    """A random id for this machine, made once and kept locally. It carries no personal data."""
    base = os.path.join(os.path.expanduser("~"), ".config", "verify-grid")
    path = os.path.join(base, "machine-id")
    tok = _read(path).strip()
    if not re.match(r"^[0-9a-f]{8}$", tok):
        tok = secrets.token_hex(4)
        os.makedirs(base, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(tok + "\n")
    return tok


def machine_info():
    total, avail = ram_gb()
    system = platform.system()
    release = platform.release()
    info = {
        "os": system,
        "os_release": release,
        "arch": platform.machine(),
        "cpu_count": os.cpu_count() or 0,
        "ram_gb": total,
        "wsl": "microsoft" in release.lower(),
    }
    info["id"] = "%s-%dc-%dg-%s" % (system.lower(), info["cpu_count"], total, machine_token())
    return info, avail


def tool_path(name):
    p = shutil.which(name)
    if p:
        return p
    cand = os.path.join(os.path.expanduser("~"), ".elan", "bin", name)
    return cand if os.path.isfile(cand) and os.access(cand, os.X_OK) else None


def child_env(tmp):
    """A small environment for every child process: no tokens or other variables leak in."""
    path = os.environ.get("PATH", "/usr/bin:/bin")
    elan_bin = os.path.join(os.path.expanduser("~"), ".elan", "bin")
    if os.path.isdir(elan_bin) and elan_bin not in path.split(os.pathsep):
        path = elan_bin + os.pathsep + path
    env = {
        "PATH": path,
        "HOME": os.path.expanduser("~"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TMPDIR": tmp,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        # An empty Lake artifact cache for every run: a project that turns that cache on would
        # otherwise restore modules built earlier on this machine instead of building them.
        "LAKE_CACHE_DIR": os.path.join(tmp, "lake-cache"),
    }
    if os.environ.get("ELAN_HOME"):
        env["ELAN_HOME"] = os.environ["ELAN_HOME"]
    return env


def lean_process_count():
    try:
        out = subprocess.run(["pgrep", "-c", "-x", "lean"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=10, universal_newlines=True).stdout
        return int(out.strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


# ---------------------------------------------------------------- queue

def load_queue():
    with open(QUEUE_PATH, encoding="utf-8") as f:
        q = json.load(f)
    if q.get("schema") != QUEUE_SCHEMA:
        raise SystemExit("queue.json: schema is not %s" % QUEUE_SCHEMA)
    return q


def check_url(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS or u.username or u.port:
        raise TaskError("url not allowed: %s" % url)
    return url


def validate_task(t):
    """Raise TaskError unless the task entry is well formed. Nothing is fetched here."""
    def need(cond, msg):
        if not cond:
            raise TaskError("task %s: %s" % (t.get("id"), msg))

    need(isinstance(t.get("id"), str) and ID_RE.match(t["id"]), "bad id")
    need(t.get("type") in TASK_TYPES, "unknown type")
    inp = t.get("inputs") or {}
    ws = inp.get("workspace") or {}
    check_url(ws.get("repo", ""))
    need(COMMIT_RE.match(ws.get("commit", "")), "workspace commit must be 40 hex characters")
    need(TOOLCHAIN_RE.match(ws.get("toolchain", "")), "bad toolchain pin")
    roles = []
    for f in inp.get("files") or []:
        check_url(f.get("url", ""))
        need(re.search(r"/[0-9a-f]{40}/", f["url"]), "file url is not pinned to a commit")
        need(COMMIT_RE.match(f.get("git_blob_sha1", "")), "file needs git_blob_sha1")
        need(f.get("role") in ("proof", "statement", "reduction"), "bad file role")
        if f["role"] == "proof":
            need("dest" not in f, "a proof file has no dest; it is compiled as %s" % PROOF_FILE)
        else:
            need(DEST_RE.match(f.get("dest", "")) and ".." not in f["dest"]
                 and not f["dest"].startswith(("/", ".")), "bad dest")
        roles.append(f["role"])
    need(roles.count("proof") <= 1, "at most one proof file")
    if t["type"] == "claimed_solve_recheck":
        need(roles.count("proof") == 1, "a claimed-solve re-check needs one proof file")
        need(inp.get("guard"), "a claimed-solve re-check needs a guard line")
        need(inp.get("build_modules"), "a claimed-solve re-check needs its statement module in build_modules")
    for k, v in (t.get("timeouts") or {}).items():
        need(k in ("cache_min", "build_min", "proof_min", "check_min")
             and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0, "bad timeouts")
    for lib in inp.get("extra_libs") or []:
        need(LIB_RE.match(lib), "bad extra lib name")
    for m in inp.get("build_modules") or []:
        need(NAME_RE.match(m), "bad module name")
    need(inp.get("target_decls"), "no target declarations")
    for d in inp["target_decls"]:
        need(NAME_RE.match(d), "bad declaration name")
    for p in inp.get("scan_paths") or []:
        need(DEST_RE.match(p) and ".." not in p and not p.startswith(("/", ".")), "bad scan path")
    need(isinstance(inp.get("guard", ""), str) and "\n" not in inp.get("guard", ""),
         "guard must be one line")
    needs = t.get("needs") or {}
    for k in ("ram_gb", "disk_gb", "est_minutes"):
        need(isinstance(needs.get(k), (int, float)) and needs[k] > 0, "needs.%s missing" % k)
    need(isinstance(needs.get("needs_ai"), bool), "needs.needs_ai missing")
    need((t.get("expected") or {}).get("verdict") in ("pass", "fail"), "expected.verdict missing")


def task_sha256(t):
    """Hash of what defines the work. Status and notes may change without changing the task."""
    core = {k: t[k] for k in ("id", "type", "inputs", "expected") if k in t}
    blob = json.dumps(core, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def results_for(task_id, root=None):
    d = os.path.join(root or RESULTS_DIR, task_id)
    out = []
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if name.endswith(".json") and name != "agreement.json":
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    r = json.load(f)
                r["_file"] = name
                out.append(r)
    return out


def fits(t, machine, avail, free_gb, args):
    """Return None if this machine can take the task, else the reason it cannot."""
    needs = t["needs"]
    if needs["needs_ai"]:
        return "needs an AI account (v0 runs CPU tasks only)"
    if machine["ram_gb"] < needs["ram_gb"]:
        return "needs %s GB RAM, machine has %s" % (needs["ram_gb"], machine["ram_gb"])
    if avail is not None and avail < needs["ram_gb"] / 2.0:
        return "needs %s GB RAM, only %s GB available right now" % (needs["ram_gb"], avail)
    if free_gb < needs["disk_gb"]:
        return "needs %s GB disk, %d GB free" % (needs["disk_gb"], free_gb)
    if args.max_hours is not None and needs["est_minutes"] > args.max_hours * 60:
        return "estimated %s min is over --max-hours" % needs["est_minutes"]
    return None


# ---------------------------------------------------------------- running

class Log:
    def __init__(self, path, scrub_pairs):
        self.path = path
        self.scrub_pairs = scrub_pairs
        self.f = open(path, "w", encoding="utf-8", errors="replace")

    def write(self, text):
        self.f.write(text)
        self.f.flush()

    def close(self):
        self.f.close()

    def scrubbed(self):
        with open(self.path, encoding="utf-8", errors="replace") as f:
            return scrub(f.read(), self.scrub_pairs)


def scrub(text, pairs):
    """Remove the work directory, the home directory and the user name from stored text."""
    for old, new in pairs:
        if old:
            text = text.replace(old, new)
    user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
    if len(user) > 2:
        text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(user) + r"(?![A-Za-z0-9])", "<user>", text)
    return text


def run_step(name, cmd, cwd, env, timeout_s, log, steps, deadline):
    """Run one command in its own process group, with a timeout. Returns (exit code, output)."""
    left = deadline - time.time()
    timeout_s = max(1, min(timeout_s, left))
    shown = " ".join(os.path.basename(cmd[0]) if i == 0 else c for i, c in enumerate(cmd))
    say("%s: %s (timeout %d min)" % (name, shown, timeout_s // 60))
    log.write("\n===== %s: %s =====\n" % (name, shown))
    t0 = time.time()
    out_path = log.path + "." + name
    timed_out = False
    with open(out_path, "w", encoding="utf-8", errors="replace") as out:
        try:
            p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                 stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            raise TaskError("cannot start %s: %s" % (shown, e))
        try:
            rc = p.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            rc = 124
        try:
            os.killpg(p.pid, signal.SIGKILL)  # also ends anything the step left running
        except OSError:
            pass
        p.wait()
    with open(out_path, encoding="utf-8", errors="replace") as f:
        output = f.read()
    os.remove(out_path)
    log.write(output)
    log.write("\n===== %s: exit %d%s =====\n" % (name, rc, " (timeout)" if timed_out else ""))
    steps.append({"name": name, "cmd": shown, "exit_code": rc, "timed_out": timed_out,
                  "duration_s": round(time.time() - t0, 1)})
    return rc, output


def git_blob_sha1(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def fetch_file(url):
    req = urllib.request.Request(check_url(url), headers={"User-Agent": "verify-grid/" + RUNNER_VERSION})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            if urllib.parse.urlsplit(r.geturl()).hostname not in ALLOWED_HOSTS:
                raise TaskError("redirected off the allowed hosts: %s" % url)
            data = r.read(MAX_FILE_BYTES + 1)
    except OSError as e:
        raise TaskError("fetch failed: %s (%s)" % (url, e))
    if len(data) > MAX_FILE_BYTES:
        raise TaskError("file is over %d bytes: %s" % (MAX_FILE_BYTES, url))
    return data


def strip_lean_comments(src):
    """Blank out comments and string literals, keeping line numbers."""
    out = []
    i, n, depth = 0, len(src), 0
    while i < n:
        two = src[i:i + 2]
        if depth:
            if two == "/-":
                depth += 1
                i += 2
            elif two == "-/":
                depth -= 1
                i += 2
            else:
                if src[i] == "\n":
                    out.append("\n")
                i += 1
        elif two == "/-":
            depth = 1
            i += 2
        elif two == "--":
            while i < n and src[i] != "\n":
                i += 1
        elif src[i:i + 3] == "'\"'":
            out.append("' '")
            i += 3
        elif src[i:i + 4] == "'\\\"'":
            out.append("'  '")
            i += 4
        elif src[i] == '"':
            i += 1
            while i < n and src[i] != '"':
                if src[i] == "\n":
                    out.append("\n")
                i += 2 if src[i] == "\\" else 1
            i += 1
            out.append('""')
        else:
            out.append(src[i])
            i += 1
    return "".join(out)


def scan_source(label, src, skip=()):
    """Best-effort word scan. `skip` names tokens that are expected in this file."""
    pats = [(tok, re.compile(r"(?<![A-Za-z0-9_'!?])" + re.escape(tok) + r"(?![A-Za-z0-9_'!?])"))
            for tok in SCAN_TOKENS if tok not in skip]
    pats += [(tok, re.compile(r"(?<![A-Za-z0-9])" + tok + r"(?![A-Za-z0-9])")) for tok in SCAN_STEMS]
    hits = []
    for lineno, line in enumerate(strip_lean_comments(src).split("\n"), 1):
        for tok, pat in pats:
            if pat.search(line):
                hits.append({"file": label, "line": lineno, "token": tok})
    return hits


def parse_axioms(output, decls):
    """Read `#print axioms` reports. A declaration without exactly one report maps to None."""
    res = {}
    for d in decls:
        none = re.findall(r"'%s' does not depend on any axioms" % re.escape(d), output)
        some = re.findall(r"'%s' depends on axioms: \[(.*?)\]" % re.escape(d), output, re.S)
        if len(none) + len(some) != 1:
            res[d] = None
        elif none:
            res[d] = []
        else:
            res[d] = sorted(x.strip() for x in some[0].replace("\n", " ").split(",") if x.strip())
    return res


def no_symlink(src, rel):
    """Refuse a workspace that ships a symbolic link where the runner reads or writes."""
    if os.path.islink(os.path.join(src, rel)):
        raise TaskError("workspace has a symbolic link at %s" % rel)


def execute(task, work, args, machine):
    """Fetch, build and check one task inside `work`. Returns the result dictionary."""
    inp = task["inputs"]
    ws = inp["workspace"]
    tmp = os.path.join(work, "tmp")
    src = os.path.join(work, "src")
    os.makedirs(tmp)
    os.makedirs(src)
    env = child_env(tmp)
    git, lake = tool_path("git"), tool_path("lake")
    pairs = [(os.path.realpath(work), "<work>"), (work, "<work>"), (os.path.expanduser("~"), "~")]
    log = Log(os.path.join(work, "run.log"), pairs)
    steps = []
    t0 = time.time()
    deadline = t0 + (args.max_hours * 3600 if args.max_hours is not None else 24 * 3600)
    limits = dict({"cache_min": 45, "build_min": 60, "proof_min": 60, "check_min": 20}, **(task.get("timeouts") or {}))
    result = {
        "schema": RESULT_SCHEMA,
        "runner_version": RUNNER_VERSION,
        "task_id": task["id"],
        "task_type": task["type"],
        "task_sha256": task_sha256(task),
        "machine": machine,
        "started_at": now_iso(),
        "toolchain": {"pinned": ws["toolchain"], "lean_version": None},
        "inputs_verified": {"workspace_commit": None, "files": []},
        "steps": steps,
        "scan": {"files_scanned": 0, "hits": []},
        "axioms": {},
        "exit_code": None,
        "verdict": "error",
        "reasons": [],
    }
    reasons = result["reasons"]
    check_out = ""
    try:
        # 1. The pinned workspace: one commit, no history, no hooks, no submodules.
        gitc = [git, "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never",
                "-c", "advice.detachedHead=false"]
        for name, cmd in (
                ("git-init", gitc + ["init", "-q", "."]),
                ("git-fetch", gitc + ["fetch", "-q", "--depth", "1", check_url(ws["repo"]), ws["commit"]]),
                ("git-checkout", gitc + ["checkout", "-q", "--detach", "FETCH_HEAD"])):
            rc, _ = run_step(name, cmd, src, env, 20 * 60, log, steps, deadline)
            if rc != 0:
                raise TaskError("%s failed (exit %d)" % (name, rc))
        try:
            head = subprocess.run(gitc + ["rev-parse", "HEAD"], cwd=src, env=env, stdout=subprocess.PIPE,
                                  universal_newlines=True, timeout=60).stdout.strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            raise TaskError("git rev-parse failed: %s" % e)
        if head != ws["commit"]:
            raise TaskError("workspace is at %s, expected %s" % (head, ws["commit"]))
        result["inputs_verified"]["workspace_commit"] = head
        for rel in ("lean-toolchain", "lakefile.toml", CHECK_FILE, PROOF_FILE):
            no_symlink(src, rel)
        pinned = _read(os.path.join(src, "lean-toolchain")).strip()
        if pinned != ws["toolchain"]:
            raise TaskError("lean-toolchain is %r, task pins %r" % (pinned, ws["toolchain"]))

        # 2. Extra pinned files (proof, statements, reductions), each checked by git blob hash.
        proof_text = None
        scan_items = []
        for f in inp.get("files") or []:
            data = fetch_file(f["url"])
            blob = git_blob_sha1(data)
            if blob != f["git_blob_sha1"]:
                raise TaskError("hash mismatch for %s: got %s" % (f["url"], blob))
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                raise TaskError("file is not UTF-8: %s" % f["url"])
            rel = f.get("dest") or PROOF_FILE
            result["inputs_verified"]["files"].append({
                "path": rel, "role": f["role"], "git_blob_sha1": blob,
                "sha256": hashlib.sha256(data).hexdigest()})
            if f["role"] == "proof":
                proof_text = text
            else:
                dest = os.path.join(src, rel)
                if not os.path.realpath(dest).startswith(os.path.realpath(src) + os.sep):
                    raise TaskError("dest escapes the workspace: %s" % rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "w", encoding="utf-8", newline="\n") as out:
                    out.write(text)
            # a statement keeps its one `sorry` by design; everything else is scanned in it too
            scan_items.append((rel if f["role"] != "proof" else "proof", text,
                               ("sorry",) if f["role"] == "statement" else ()))
        for rel in inp.get("scan_paths") or []:
            p = os.path.join(src, rel)
            if not os.path.realpath(p).startswith(os.path.realpath(src) + os.sep) or not os.path.isfile(p):
                raise TaskError("scan path missing in workspace: %s" % rel)
            scan_items.append((rel, _read(p), ()))
        if inp.get("extra_libs"):
            lf = os.path.join(src, "lakefile.toml")
            if not os.path.isfile(lf):
                raise TaskError("extra_libs needs a lakefile.toml in the workspace")
            with open(lf, "a", encoding="utf-8", newline="\n") as out:
                for lib in inp["extra_libs"]:
                    out.write('\n[[lean_lib]]\nname = "%s"\nglobs = ["%s.+"]\n' % (lib, lib))

        # 3. Static scan of the checked sources (comments and strings removed).
        for label, text, skip in scan_items:
            result["scan"]["hits"].extend(scan_source(label, text, skip))
        if proof_text is not None:
            # The proof is compiled by `lean` directly, so every workspace module it imports
            # must be one the task builds first. Anything else is a queue mistake, not a verdict.
            for mod in re.findall(r"^\s*(?:public\s+)?import\s+(?:all\s+)?(\S+)", strip_lean_comments(proof_text), re.M):
                if mod not in (inp.get("build_modules") or []) and mod.split(".")[0] not in PREBUILT_ROOTS:
                    raise TaskError("proof imports %s, which the task does not build" % mod)
        result["scan"]["files_scanned"] = len(scan_items)

        # 4. Toolchain, Mathlib cache, imported modules.
        rc, out = run_step("lean-version", [lake, "env", "lean", "--version"], src, env,
                           30 * 60, log, steps, deadline)
        if rc != 0:
            raise TaskError("lake could not set up the pinned toolchain (exit %d)" % rc)
        m = re.search(r"Lean \(version [^)]*\)", out)
        result["toolchain"]["lean_version"] = m.group(0) if m else None
        if inp.get("mathlib_cache", True):
            rc, _ = run_step("cache-get", [lake, "exe", "cache", "get"], src, env,
                             limits["cache_min"] * 60, log, steps, deadline)
            if rc != 0:
                raise TaskError("lake exe cache get failed (exit %d)" % rc)
        build_rc = 0
        if inp.get("build_modules"):
            build_rc, _ = run_step("build", [lake, "build"] + list(inp["build_modules"]), src, env,
                                   limits["build_min"] * 60, log, steps, deadline)
            if build_rc != 0:
                reasons.append("build timed out" if steps[-1]["timed_out"] else "build failed")

        # 5. The proof is compiled on its own, to an .olean next to the workspace's own build
        #    output. Its messages stay in the log and are never read for the verdict.
        proof_rc = 0
        if build_rc == 0 and proof_text is not None:
            olean = os.path.join(".lake", "build", "lib", "lean", PROOF_MODULE + ".olean")
            os.makedirs(os.path.join(src, os.path.dirname(olean)), exist_ok=True)
            with open(os.path.join(src, PROOF_FILE), "w", encoding="utf-8", newline="\n") as out:
                out.write(proof_text)
            proof_rc, proof_out = run_step("proof", [lake, "env", "lean", "-o", olean, PROOF_FILE],
                                           src, env, limits["proof_min"] * 60, log, steps, deadline)
            if steps[-1]["timed_out"]:
                reasons.append("proof timed out")
            elif proof_rc != 0:
                reasons.append("does not compile")
            elif re.search(r"(^|:)\d+:\d+: error", proof_out, re.M):
                proof_rc = 1
                reasons.append("compiler reported errors")

        # 6. The check file is written by the runner alone: the pinned statement modules, the
        #    compiled proof, the guard and `#print axioms`.
        if build_rc == 0 and proof_rc == 0:
            body = "".join("import %s\n" % mod for mod in inp.get("build_modules") or [])
            if proof_text is not None:
                body += "import %s\n" % PROOF_MODULE
            if inp.get("guard"):
                body += "\n" + inp["guard"] + "\n"
            body += "".join("\n#print axioms %s\n" % d for d in inp["target_decls"])
            with open(os.path.join(src, CHECK_FILE), "w", encoding="utf-8", newline="\n") as out:
                out.write(body)
            rc, check_out = run_step("check", [lake, "env", "lean", CHECK_FILE], src, env,
                                     limits["check_min"] * 60, log, steps, deadline)
            result["exit_code"] = rc
            if steps[-1]["timed_out"]:
                reasons.append("check timed out")
            elif rc != 0:
                reasons.append("check failed (guard or axiom report)")
            elif re.search(r"(^|:)\d+:\d+: error", check_out, re.M):
                reasons.append("check reported errors")
            allowed = set((task.get("expected") or {}).get("axioms_subset_of") or DEFAULT_ALLOWED_AXIOMS)
            result["axioms"] = parse_axioms(check_out, inp["target_decls"])
            for d, ax in sorted(result["axioms"].items()):
                if ax is None:
                    reasons.append("no single axiom report for %s" % d)
                elif set(ax) - allowed:
                    reasons.append("%s uses other axioms: %s" % (d, ", ".join(sorted(set(ax) - allowed))))
        elif build_rc == 0:
            result["exit_code"] = proof_rc
        else:
            result["exit_code"] = build_rc
        for tok in sorted({h["token"] for h in result["scan"]["hits"]}):
            reasons.append("scan found %s" % tok)
        result["verdict"] = "pass" if not reasons else "fail"
    except TaskError as e:
        result["verdict"] = "error"
        reasons.append(str(e))
        say("error: %s" % e)
    finally:
        log.close()
    text = log.scrubbed()
    result["reasons"] = [scrub(r, pairs) for r in reasons]
    result["duration_s"] = round(time.time() - t0, 1)
    result["log_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    result["log_tail"] = text[-LOG_TAIL_CHARS:]
    result["check_output_sha256"] = hashlib.sha256(scrub(check_out, pairs).encode("utf-8")).hexdigest()
    result["expected_verdict"] = task["expected"]["verdict"]
    result["matches_expected"] = result["verdict"] == task["expected"]["verdict"]
    return result


def cmd_run(args):
    for tool in ("git", "elan", "lake"):
        if not tool_path(tool):
            raise SystemExit("%s not found. Install git and elan (https://lean-lang.org/install) first." % tool)
    if platform.system() not in ("Linux", "Darwin"):
        raise SystemExit("v0 runs on Linux, WSL and macOS only.")
    queue = load_queue()
    machine, avail = machine_info()
    if args.skip_if_lean_busy is not None:
        n = lean_process_count()
        if n is None or n >= args.skip_if_lean_busy:
            say("machine is busy (%s lean processes); not starting" % n)
            return 3
    work_root = args.work_root or tempfile.gettempdir()
    free_gb = shutil.disk_usage(work_root).free // (1024 ** 3)
    chosen = None
    for t in queue["tasks"]:
        if args.task and t.get("id") != args.task:
            continue
        try:
            validate_task(t)
        except TaskError as e:
            say("skipping: %s" % e)
            continue
        if not args.task:
            if t.get("status") != "open":
                continue
            if any(r.get("machine", {}).get("id") == machine["id"] and r.get("verdict") != "error"
                   for r in results_for(t["id"], args.results_dir)):
                continue  # this machine already has a result; leave it for a second machine
        why = fits(t, machine, avail, free_gb, args)
        if why:
            say("%s: skipped, %s" % (t["id"], why))
            continue
        chosen = t
        break
    if not chosen:
        say("no task for this machine right now")
        return 3
    say("task %s (%s) on %s" % (chosen["id"], chosen["type"], machine["id"]))
    want = chosen["inputs"]["workspace"]["toolchain"]
    try:
        have = subprocess.run([tool_path("elan"), "toolchain", "list"], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=60, universal_newlines=True).stdout
    except (OSError, subprocess.TimeoutExpired):
        have = ""
    say("toolchain %s: %s" % (want, "installed" if want in have else "not installed yet; elan will download it"))
    work = tempfile.mkdtemp(prefix="verify-grid-", dir=work_root)
    try:
        result = execute(chosen, work, args, machine)
    finally:
        if args.keep:
            say("kept work directory %s" % work)
        else:
            shutil.rmtree(work, ignore_errors=True)
    out_dir = os.path.join(args.results_dir or RESULTS_DIR, chosen["id"])
    os.makedirs(out_dir, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = os.path.join(out_dir, "%s-%s.json" % (machine["id"], stamp))
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    say("verdict: %s%s" % (result["verdict"],
                           " (" + "; ".join(result["reasons"]) + ")" if result["reasons"] else ""))
    say("expected: %s, axioms: %s" % (result["expected_verdict"], json.dumps(result["axioms"])))
    say("result: %s" % out_path)
    return 0 if result["verdict"] != "error" else 1


# ---------------------------------------------------------------- agreement

def lean_key(version):
    """Version number and commit from `lean --version`; the platform part differs by machine."""
    m = re.search(r"version ([^,)]+).*?commit ([0-9a-f]+)", version or "")
    return [m.group(1), m.group(2)] if m else [version]


def agreement_view(r):
    """The fields two runs of the same task must have in common."""
    return {
        "task_sha256": r.get("task_sha256"),
        "verdict": r.get("verdict"),
        "reasons": sorted(r.get("reasons") or []),
        "step_exit_codes": [[s["name"], s["exit_code"]] for s in r.get("steps") or []],
        "exit_code": r.get("exit_code"),
        "axioms": r.get("axioms"),
        "scan_hits": sorted([h["file"], h["line"], h["token"]] for h in (r.get("scan") or {}).get("hits") or []),
        "toolchain": [(r.get("toolchain") or {}).get("pinned")] + lean_key((r.get("toolchain") or {}).get("lean_version")),
        "inputs_verified": r.get("inputs_verified"),
    }


def cmd_verify(args):
    if not ID_RE.match(args.task):
        raise SystemExit("bad task id")
    queue = load_queue()
    task = next((t for t in queue["tasks"] if t.get("id") == args.task), None)
    if not task:
        raise SystemExit("no such task in queue.json: %s" % args.task)
    want = task_sha256(task)
    newest = {}
    stale = 0
    for r in results_for(args.task):
        if r.get("verdict") == "error":
            continue
        if r.get("task_sha256") != want:
            stale += 1
            continue
        mid = (r.get("machine") or {}).get("id")
        if mid and (mid not in newest or r.get("started_at", "") > newest[mid].get("started_at", "")):
            newest[mid] = r
    if stale:
        say("%d result(s) ignored: made for an older version of this task" % stale)
    for r in results_for(args.task):
        mid = (r.get("machine") or {}).get("id")
        if (mid in newest and r.get("task_sha256") == want and r.get("verdict") != "error"
                and r.get("verdict") != newest[mid].get("verdict")):
            say("note: %s has an earlier result with verdict %s (%s); only its newest is compared"
                % (mid, r.get("verdict"), r["_file"]))
    if len(newest) < 2:
        say("%s: %d machine(s) with a result; agreement needs 2" % (args.task, len(newest)))
        return 2
    mids = sorted(newest)
    base = agreement_view(newest[mids[0]])
    diffs = []
    for mid in mids[1:]:
        other = agreement_view(newest[mid])
        for k in base:
            if base[k] != other[k]:
                diffs.append({"field": k, mids[0]: base[k], mid: other[k]})
    agree = not diffs
    same_out = len({newest[m].get("check_output_sha256") for m in mids}) == 1
    say("%s: %s across %d machines (%s)" % (args.task, "AGREE" if agree else "DISAGREE",
                                           len(mids), ", ".join(mids)))
    say("verdict %s, expected %s; check output byte-identical: %s"
        % (base["verdict"], task["expected"]["verdict"], "yes" if same_out else "no"))
    for d in diffs:
        say("differs: " + json.dumps(d, ensure_ascii=False))
    if args.write:
        summary = {
            "schema": "verify-grid-agreement/0", "task_id": args.task, "task_sha256": want,
            "checked_at": now_iso(), "agree": agree, "machines": mids,
            "results": [newest[m]["_file"] for m in mids], "verdict": base["verdict"] if agree else None,
            "matches_expected": agree and base["verdict"] == task["expected"]["verdict"],
            "check_output_identical": same_out, "differences": diffs,
        }
        path = os.path.join(RESULTS_DIR, args.task, "agreement.json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(summary, f, indent=1, ensure_ascii=False, sort_keys=True)
            f.write("\n")
        task["status"] = "agreed" if agree else "disagreed"
        with open(QUEUE_PATH, "w", encoding="utf-8", newline="\n") as f:
            json.dump(queue, f, indent=1, ensure_ascii=False)
            f.write("\n")
        say("wrote %s and set status to %s" % (path, task["status"]))
    return 0 if agree else 1


def cmd_list(args):
    queue = load_queue()
    for t in queue["tasks"]:
        try:
            validate_task(t)
            ok = "ok"
        except TaskError as e:
            ok = "INVALID: %s" % e
        res = [r for r in results_for(t["id"]) if r.get("verdict") != "error"] if ok == "ok" else []
        print("%-46s %-22s %-9s %2d result(s) on %d machine(s)  %s" % (
            t.get("id"), t.get("type"), t.get("status"), len(res),
            len({r["machine"]["id"] for r in res}), "" if ok == "ok" else ok))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Verify Grid v0 runner (internal dogfooding).")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="run one task this machine can handle")
    r.add_argument("--cpu-only", action="store_true",
                   help="never take a task that needs an AI account (v0 never does; kept for the spec)")
    r.add_argument("--max-hours", type=float, help="skip longer tasks and stop a run at this limit")
    r.add_argument("--task", help="run this task id, whatever its status")
    r.add_argument("--work-root", help="where the temporary directory is made (default: system temp)")
    r.add_argument("--results-dir", help="write the result under this directory instead of grid/results")
    r.add_argument("--skip-if-lean-busy", type=int, metavar="N",
                   help="do nothing if N or more lean processes are already running")
    r.add_argument("--keep", action="store_true", help="keep the temporary directory (debugging)")
    v = sub.add_parser("verify", help="compare the results of two or more machines for a task")
    v.add_argument("task")
    v.add_argument("--write", action="store_true", help="write agreement.json and set the queue status")
    sub.add_parser("list", help="show the queue")
    args = ap.parse_args()
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "list":
        return cmd_list(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
