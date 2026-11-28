"""Fairtally verified work: CPU volunteer runner (called by runner/fairtally-run).

Runs reviewed probe files from tasks/probes against a pinned Lean library and times growing
input sizes, one Lean process at a time, each with a timeout and a memory limit. Writes
results/<host>-<date>.json.

Trust model: the only Lean code this runner executes is a probe header from tasks/probes plus
one `#eval` line built from the task's `expr` template in tasks/queue.json. Before running, it
checks that every file it relies on is tracked by git and unmodified, and that each probe header
matches the sha256 recorded in the queue. Contributor submissions (submissions/, results/) are
never executed.

Python 3.8+, standard library only.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

RUNNER_VERSION = "0.1.1"
RESULT_SCHEMA = "fairtally-result/1"
RUNNABLE_KINDS = ("cpu-probe", "static-scan")
LABEL_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
HOST_RE = re.compile(r"^[a-z0-9-]{1,32}$")
MEM_HINTS = ("resident memory", "out of memory", "bad_alloc", "cannot allocate", "memory exhausted")


def log(msg):
    print("[fairtally] " + msg, flush=True)


def die(msg, code=2):
    print("[fairtally] error: " + msg, file=sys.stderr, flush=True)
    sys.exit(code)


def now_iso():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def scrub(text):
    """Remove the home directory and user name from text that goes into a result file."""
    home = os.path.expanduser("~")
    if home and home != "~":
        text = text.replace(home, "~")
    user = os.environ.get("USER") or os.environ.get("LOGNAME")
    if user and len(user) > 2:
        text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(user) + r"(?![A-Za-z0-9])", "<user>", text)
    return text


def sha256_normalized(path):
    with open(path, "rb") as f:
        data = f.read()
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def run_capture(cmd, cwd=None, timeout=60):
    try:
        p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout, universal_newlines=True)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


# ---------------------------------------------------------------- trust checks

def git_tracked_and_clean(repo, rel_paths):
    """Return a list of problems; empty means every path is tracked and unmodified."""
    problems = []
    code, _ = run_capture(["git", "-C", repo, "rev-parse", "--is-inside-work-tree"])
    if code != 0:
        return ["this runner must be run from a git clone of the verified-work repository"]
    for rel in rel_paths:
        code, _ = run_capture(["git", "-C", repo, "ls-files", "--error-unmatch", "--", rel])
        if code != 0:
            problems.append(rel + " is not tracked by git")
            continue
        code, out = run_capture(["git", "-C", repo, "status", "--porcelain", "--", rel])
        if code != 0 or out.strip():
            problems.append(rel + " has local changes (" + out.strip()[:80] + ")")
    return problems


def check_probe_path(repo, rel):
    probes_dir = os.path.realpath(os.path.join(repo, "tasks", "probes"))
    full = os.path.join(repo, rel)
    if os.path.islink(full):
        return None, rel + " is a symlink"
    real = os.path.realpath(full)
    if not real.startswith(probes_dir + os.sep) or not real.endswith(".lean"):
        return None, rel + " is not a .lean file inside tasks/probes"
    if not os.path.isfile(real):
        return None, rel + " does not exist"
    return real, None


def validate_task(repo, task):
    """Static checks on one runnable task. Returns a list of problems."""
    problems = []
    if task.get("kind") == "cpu-probe":
        pr = task.get("probe") or {}
        real, err = check_probe_path(repo, pr.get("header", ""))
        if err:
            problems.append(err)
        elif sha256_normalized(real) != pr.get("sha256"):
            problems.append(pr.get("header") + " does not match the reviewed sha256 in the queue")
        if not LABEL_RE.match(str(pr.get("label", ""))):
            problems.append("label must match " + LABEL_RE.pattern)
        expr = pr.get("expr", "")
        if not isinstance(expr, str) or "{n}" not in expr or "\n" in expr or "\r" in expr:
            problems.append("expr must be one line containing {n}")
        elif re.search(r"\{(?!n\})", expr.replace("{n}", "")):
            problems.append("expr may only use the {n} placeholder")
        sizes = pr.get("sizes")
        if not sizes or not all(isinstance(s, int) and not isinstance(s, bool) and 0 <= s <= 10000 for s in sizes):
            problems.append("sizes must be a non-empty list of integers 0..10000")
        for key, lo, hi in (("timeout_s", 1, 3600), ("mem_mb", 256, 65536)):
            v = pr.get(key)
            if not isinstance(v, int) or not lo <= v <= hi:
                problems.append("%s must be an integer in %d..%d" % (key, lo, hi))
        for mod in pr.get("build_modules", []):
            if not re.match(r"^[A-Z][A-Za-z0-9_]*(\.[A-Z][A-Za-z0-9_]*)*$", mod):
                problems.append("bad module name " + repr(mod))
    elif task.get("kind") == "static-scan":
        sc = task.get("scan") or {}
        for a in sc.get("args", []):
            if a not in ("--dag",):
                problems.append("scan arg not allowed: " + repr(a))
    return problems


# ---------------------------------------------------------------- environment

def group_peak_rss_kb(pgid):
    """Largest resident set (KiB) of any process in the group, or None if ps is unusable."""
    code, out = run_capture(["ps", "-A", "-o", "pgid=,rss="], timeout=10)
    if code != 0:
        return None
    peak = 0
    for ln in out.splitlines():
        parts = ln.split()
        if len(parts) == 2 and parts[0] == str(pgid) and parts[1].isdigit():
            peak = max(peak, int(parts[1]))
    return peak


def memory_limit_supported():
    # Resident-memory watchdog via ps (Linux, WSL, macOS). Not `ulimit -v`: Lean maps far more
    # address space than it uses, so an 8 GB `ulimit -v` cap aborts even a bare import
    # ("failed to create thread") at about 1.7 GB resident (CI run 46085987981).
    return group_peak_rss_kb(os.getpgrp()) is not None


def machine_info(lib_dir=None):
    info = {
        "os": platform.system(),
        "os_release": platform.release(),
        "arch": platform.machine(),
        "wsl": "microsoft" in platform.release().lower(),
        "cpu_count": os.cpu_count(),
        "mem_total_mb": None,
        "lean_version": None,
        "lake_version": None,
        "lean_num_threads": os.environ.get("LEAN_NUM_THREADS"),
    }
    try:
        if os.path.exists("/proc/meminfo"):
            with open("/proc/meminfo") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        info["mem_total_mb"] = int(line.split()[1]) // 1024
        elif platform.system() == "Darwin":
            code, out = run_capture(["sysctl", "-n", "hw.memsize"])
            if code == 0:
                info["mem_total_mb"] = int(out.strip()) // (1024 * 1024)
    except (OSError, ValueError):
        pass
    if lib_dir and shutil.which("lake"):
        code, out = run_capture(["lake", "--version"], cwd=lib_dir, timeout=300)
        if code == 0:
            info["lake_version"] = out.strip().splitlines()[-1][:200]
        code, out = run_capture(["lake", "env", "lean", "--version"], cwd=lib_dir, timeout=300)
        if code == 0:
            info["lean_version"] = out.strip().splitlines()[-1][:200]
    return info


def other_lean_running():
    if not shutil.which("pgrep"):
        return False
    code, out = run_capture(["pgrep", "-x", "lean"])
    return code == 0 and bool(out.strip())


def acquire_lock(sandbox):
    """One runner per sandbox, so at most one Lean process from us at a time."""
    os.makedirs(sandbox, exist_ok=True)
    path = os.path.join(sandbox, ".lock")
    fh = open(path, "w")
    try:
        import fcntl
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (ImportError, OSError):
        die("another fairtally runner is using " + sandbox)
    return fh


def run_limited(cmd, cwd, timeout_s, mem_mb, mem_ok):
    """Run with a hard wall-clock timeout and a resident-memory cap; on either, the whole
    process group is killed. The cap applies to each process in the group (like a per-process
    ulimit), measured as resident memory every half second."""
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, universal_newlines=True,
                            start_new_session=True)
    timed_out, over, chunks = False, None, []
    while True:
        try:
            out, _ = proc.communicate(timeout=0.5)
            chunks.append(out or "")
            break
        except subprocess.TimeoutExpired:
            pass
        if time.monotonic() - t0 > timeout_s:
            timed_out = True
        elif mem_ok:
            rss = group_peak_rss_kb(proc.pid)
            if rss is not None and rss > mem_mb * 1024:
                over = rss // 1024
        if timed_out or over:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            out, _ = proc.communicate()
            chunks.append(out or "")
            break
    if over:
        chunks.append("\nfairtally: killed, resident memory %d MB over the %d MB limit\n" % (over, mem_mb))
    wall_ms = int((time.monotonic() - t0) * 1000)
    return proc.returncode, "".join(chunks), wall_ms, timed_out


# ---------------------------------------------------------------- library checkout

def prepare_library(lib_name, lib, sandbox, build_timeout, mem_ok, build_mem_mb):
    lib_dir = os.path.join(sandbox, "libs", "%s-%s" % (lib_name, lib["commit"][:12]))
    if os.path.isdir(os.path.join(lib_dir, ".git")):
        code, head = run_capture(["git", "-C", lib_dir, "rev-parse", "HEAD"])
        if code != 0 or head.strip() != lib["commit"]:
            die("%s exists but is not at the pinned commit; delete it and rerun" % lib_dir)
        code, st = run_capture(["git", "-C", lib_dir, "status", "--porcelain", "--untracked-files=no"])
        if st.strip():
            die("%s has local changes; delete it and rerun" % lib_dir)
        log("reusing " + lib_dir)
    else:
        os.makedirs(os.path.dirname(lib_dir), exist_ok=True)
        log("cloning %s at %s" % (lib["repo"], lib["commit"]))
        code, out = run_capture(["git", "clone", "--filter=blob:none", "--no-checkout",
                                 lib["repo"], lib_dir], timeout=1800)
        if code != 0:
            die("clone failed: " + scrub(out)[-400:])
        code, out = run_capture(["git", "-C", lib_dir, "checkout", "--detach", lib["commit"]],
                                timeout=1800)
        if code != 0:
            die("checkout of the pinned commit failed: " + scrub(out)[-400:])
    tc_path = os.path.join(lib_dir, "lean-toolchain")
    if os.path.exists(tc_path):
        with open(tc_path) as f:
            tc = f.read().strip()
        if tc != lib["toolchain"]:
            die("lean-toolchain is %r, library.json pins %r" % (tc, lib["toolchain"]))

    cache = []
    for step in lib.get("cache_steps", []):
        if "/" in step[0] and not os.path.exists(os.path.join(lib_dir, step[0])):
            cache.append({"step": " ".join(step), "status": "absent"})
            continue
        log("cache: " + " ".join(step))
        code, out, wall, to = run_limited(step, lib_dir, build_timeout, build_mem_mb, mem_ok)
        cache.append({"step": " ".join(step), "status": "timeout" if to else ("ok" if code == 0 else "failed"),
                      "wall_ms": wall})
    return lib_dir, cache


def build_modules(lib_dir, modules, built, build_timeout, mem_ok, build_mem_mb):
    todo = [m for m in modules if m not in built]
    if not todo:
        return True, None
    log("lake build " + " ".join(todo))
    code, out, wall, to = run_limited(["lake", "build"] + todo, lib_dir, build_timeout,
                                      build_mem_mb, mem_ok)
    if to or code != 0:
        return False, ("timeout" if to else "exit %s" % code) + ": " + scrub(out)[-400:]
    built.update(todo)
    return True, None


# ---------------------------------------------------------------- tasks

def probe_source(header_text, label, size, expr):
    line = '#eval timeIt "%s n=%d" fun _ => toString (%s)' % (label, size, expr.replace("{n}", str(size)))
    return header_text.rstrip("\n") + "\n\n" + line + "\n"


def parse_probe_output(out, label):
    value, eval_ms = None, None
    for ln in out.splitlines():
        m = re.search(re.escape(label) + r" n=\d+ -> (.*)$", ln)
        if m:
            value = m.group(1).strip()[:200]
        m = re.match(r"^\s*(\d+) ms\s*$", ln)
        if m:
            eval_ms = int(m.group(1))
    return value, eval_ms


def analyse(runs):
    ok = [r for r in runs if r["status"] == "ok" and r["eval_ms"] is not None]
    pairs = []
    for a, b in zip(ok, ok[1:]):
        if a["eval_ms"] >= 20 and b["size"] > a["size"]:
            g = (b["eval_ms"] / a["eval_ms"]) ** (1.0 / (b["size"] - a["size"]))
            pairs.append({"from": a["size"], "to": b["size"], "growth_per_unit": round(g, 3)})
    hint = "not enough data"
    if len(pairs) >= 2:
        gs = [p["growth_per_unit"] for p in pairs]
        if min(gs) >= 1.5:
            hint = "exponential-looking"
        elif max(gs) < 1.3:
            hint = "polynomial-looking"
        else:
            hint = "unclear"
    first_stop = next((r["size"] for r in runs if r["status"] in ("timeout", "memory_limit")), None)
    return {"pairs": pairs, "hint": hint, "largest_ok_size": ok[-1]["size"] if ok else None,
            "first_stop_size": first_stop,
            "note": "Hint only, from one machine. A maintainer reproduces a find before it counts."}


def run_probe_task(repo, task, lib_dir, sandbox, args, mem_ok):
    pr = task["probe"]
    header_path, _ = check_probe_path(repo, pr["header"])
    with open(header_path, encoding="utf-8") as f:
        header_text = f.read().replace("\r\n", "\n")
    timeout_s = min(pr["timeout_s"], args.max_timeout) if args.max_timeout else pr["timeout_s"]
    mem_mb = min(pr["mem_mb"], args.mem_mb) if args.mem_mb else pr["mem_mb"]
    work = os.path.join(sandbox, "work", task["id"])
    os.makedirs(work, exist_ok=True)
    runs, stopped = [], False
    for size in pr["sizes"]:
        if stopped:
            runs.append({"size": size, "status": "skipped", "exit_code": None, "wall_ms": None,
                         "eval_ms": None, "value": None, "note": "skipped after an earlier stop"})
            continue
        path = os.path.join(work, "probe_%s_%d.lean" % (pr["label"], size))
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(probe_source(header_text, pr["label"], size, pr["expr"]))
        log("%s n=%d (timeout %ds, mem %d MB)" % (task["id"], size, timeout_s, mem_mb))
        code, out, wall, to = run_limited(["lake", "env", "lean", path], lib_dir, timeout_s, mem_mb, mem_ok)
        value, eval_ms = parse_probe_output(out, pr["label"])
        low = out.lower()
        if to:
            status, note = "timeout", "killed after %d s" % timeout_s
        elif code == 0 and eval_ms is not None:
            status, note = "ok", None
        elif any(h in low for h in MEM_HINTS) or (mem_ok and code in (-9, 137)):
            status, note = "memory_limit", "hit the %d MB limit" % mem_mb
        else:
            status, note = "error", scrub(out)[-300:]
        runs.append({"size": size, "status": status, "exit_code": code, "wall_ms": wall,
                     "eval_ms": eval_ms, "value": value, "note": note})
        log("  -> %s%s" % (status, "" if eval_ms is None else ", %d ms in eval" % eval_ms))
        if status in ("timeout", "memory_limit", "error"):
            stopped = True
    return {"task_id": task["id"], "kind": task["kind"], "status": "done",
            "probe_sha256": pr["sha256"], "expr": pr["expr"], "timeout_s": timeout_s,
            "mem_mb": mem_mb, "runs": runs, "analysis": analyse(runs)}


def run_scan_task(repo, task, lib_dir):
    sc = task.get("scan") or {}
    cmd = [sys.executable, "-I", os.path.join(repo, "runner", "scan.py"), lib_dir] + sc.get("args", [])
    t0 = time.monotonic()
    code, out = run_capture(cmd, timeout=sc.get("timeout_s", 600))
    wall = int((time.monotonic() - t0) * 1000)
    rows = []
    lines = out.splitlines()
    if code == 0 and lines:
        head = lines[0].split("\t")
        for ln in lines[1:1 + int(sc.get("top", 50))]:
            cells = ln.split("\t")
            if len(cells) == len(head):
                row = dict(zip(head, cells))
                for k in ("score", "line", "rec_calls", "captured", "multi_call_lines"):
                    if k in row and row[k].isdigit():
                        row[k] = int(row[k])
                rows.append(row)
    return {"task_id": task["id"], "kind": task["kind"], "status": "done" if code == 0 else "error",
            "wall_ms": wall, "total_rows": max(len(lines) - 1, 0) if code == 0 else None,
            "rows": rows, "note": None if code == 0 else scrub(out)[-300:]}


# ---------------------------------------------------------------- main

def select_tasks(queue, batch):
    tasks = queue["tasks"]
    if batch in (None, "", "all"):
        return [t for t in tasks if t.get("kind") in RUNNABLE_KINDS]
    wanted = set(batch.split(","))
    chosen = [t for t in tasks if t.get("batch") in wanted or t.get("id") in wanted]
    unknown = wanted - {t.get("batch") for t in tasks} - {t.get("id") for t in tasks}
    if unknown:
        die("unknown batch or task: " + ", ".join(sorted(unknown)))
    skipped = [t["id"] for t in chosen if t.get("kind") not in RUNNABLE_KINDS]
    if skipped:
        log("not CPU tasks, skipped (see CONTRIBUTING.md): " + ", ".join(skipped))
    return [t for t in chosen if t.get("kind") in RUNNABLE_KINDS]


def main():
    ap = argparse.ArgumentParser(description="Fairtally CPU volunteer runner")
    ap.add_argument("--repo", required=True, help=argparse.SUPPRESS)
    ap.add_argument("--batch", default=None, help="batch name, task id, comma list, or 'all' (default: all CPU tasks)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and checks; clone, build and run nothing")
    ap.add_argument("--list", action="store_true", help="list batches and tasks")
    ap.add_argument("--sandbox", default=os.path.expanduser("~/.fairtally/sandbox"),
                    help="where the library is cloned and probes are written (default ~/.fairtally/sandbox)")
    ap.add_argument("--out", default=None, help="results directory (default <repo>/results)")
    ap.add_argument("--host-label", default=None,
                    help="name for the result file; default is a hash of the hostname (no hostname is recorded)")
    ap.add_argument("--max-timeout", type=int, default=None, help="cap every per-run timeout (seconds)")
    ap.add_argument("--mem-mb", type=int, default=None, help="cap every per-run memory limit (MB)")
    ap.add_argument("--build-timeout", type=int, default=3600, help="timeout for cache fetch and lake build (seconds)")
    ap.add_argument("--build-mem-mb", type=int, default=12288, help="memory limit for lake build (MB)")
    args = ap.parse_args()

    repo = os.path.realpath(args.repo)
    with open(os.path.join(repo, "tasks", "queue.json"), encoding="utf-8") as f:
        queue = json.load(f)
    with open(os.path.join(repo, "library.json"), encoding="utf-8") as f:
        libraries = json.load(f)["libraries"]

    if args.list:
        for t in queue["tasks"]:
            print("%-16s %-28s %-12s %s" % (t.get("batch"), t["id"], t["kind"], t.get("status")))
        return

    tasks = select_tasks(queue, args.batch)
    if not tasks:
        die("no CPU tasks selected")

    needed = ["tasks/queue.json", "library.json", "runner/runner.py", "runner/scan.py", "runner/fairtally-run"]
    problems = []
    for t in tasks:
        if t["kind"] == "cpu-probe":
            needed.append(t["probe"]["header"])
        if t.get("library") not in libraries:
            problems.append("%s: unknown library %r" % (t["id"], t.get("library")))
        problems += ["%s: %s" % (t["id"], p) for p in validate_task(repo, t)]
    problems += git_tracked_and_clean(repo, sorted(set(needed)))
    if problems:
        die("refusing to run:\n  " + "\n  ".join(problems))

    host = args.host_label or "host-" + hashlib.sha256(socket.gethostname().encode()).hexdigest()[:8]
    if not HOST_RE.match(host):
        die("--host-label must match " + HOST_RE.pattern)
    mem_ok = memory_limit_supported()
    sandbox = os.path.realpath(os.path.expanduser(args.sandbox))

    if args.dry_run:
        log("dry run: nothing will be cloned, built, run or written")
        log("host label: %s   sandbox: %s" % (host, sandbox))
        log("memory limit (resident-memory watchdog): %s" % ("supported" if mem_ok else "NOT supported here (timeouts still apply)"))
        for name in sorted({t["library"] for t in tasks}):
            lib = libraries[name]
            log("library %s: %s @ %s (%s)" % (name, lib["repo"], lib["commit"], lib["toolchain"]))
            log("  would run cache steps: " + "; ".join(" ".join(s) for s in lib.get("cache_steps", [])))
        for t in tasks:
            if t["kind"] == "cpu-probe":
                pr = t["probe"]
                log("%s [%s]: lake build %s" % (t["id"], t["status"], " ".join(pr["build_modules"])))
                log("  sizes %s, timeout %ds, mem %d MB, header %s (sha256 ok)" % (
                    pr["sizes"], pr["timeout_s"], pr["mem_mb"], pr["header"]))
                log("  eval line: " + probe_source("", pr["label"], pr["sizes"][0], pr["expr"]).strip())
            else:
                log("%s [%s]: python3 runner/scan.py <lib> %s" % (t["id"], t["status"], " ".join(t["scan"].get("args", []))))
        log("all trust checks passed")
        return

    if other_lean_running():
        log("note: another lean process is running on this machine; timings may be noisy")
    lock = acquire_lock(sandbox)
    started = now_iso()
    results, lib_meta, info = [], None, None
    for name in sorted({t["library"] for t in tasks}):
        lib = libraries[name]
        lib_dir, cache = prepare_library(name, lib, sandbox, args.build_timeout, mem_ok, args.build_mem_mb)
        info = machine_info(lib_dir)
        lib_meta = {"name": name, "repo": lib["repo"], "commit": lib["commit"],
                    "toolchain": lib["toolchain"], "cache": cache}
        built = set()
        for t in [t for t in tasks if t["library"] == name]:
            if t["kind"] == "static-scan":
                results.append(run_scan_task(repo, t, lib_dir))
                continue
            ok, err = build_modules(lib_dir, t["probe"]["build_modules"], built, args.build_timeout,
                                    mem_ok, args.build_mem_mb)
            if not ok:
                results.append({"task_id": t["id"], "kind": t["kind"], "status": "build_failed",
                                "probe_sha256": t["probe"]["sha256"], "runs": [], "note": err})
                continue
            results.append(run_probe_task(repo, t, lib_dir, sandbox, args, mem_ok))

    code, head = run_capture(["git", "-C", repo, "rev-parse", "HEAD"])
    date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    doc = {
        "schema": RESULT_SCHEMA,
        "runner_version": RUNNER_VERSION,
        "host": host,
        "date": date,
        "started_at": started,
        "finished_at": now_iso(),
        "repo_commit": head.strip() if code == 0 else None,
        "machine": info,
        "limits": {"mem_limit_enforced": mem_ok, "one_process_at_a_time": True},
        "library": lib_meta,
        "tasks": results,
    }
    out_dir = args.out or os.path.join(repo, "results")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "%s-%s.json" % (host, date))
    k = 2
    while os.path.exists(path):
        path = os.path.join(out_dir, "%s-%s-%d.json" % (host, date, k))
        k += 1
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    lock.close()
    log("wrote " + os.path.relpath(path, repo))
    log("to contribute it: open a pull request that adds only this file (see CONTRIBUTING.md)")


if __name__ == "__main__":
    main()
