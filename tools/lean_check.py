"""CI-owned Lean check for one agent-task submission.

    python -I tools/lean_check.py imports  --file submissions/<task>/X.lean
    python -I tools/lean_check.py check    --lib-dir <pinned library checkout> --task <task-id>

`imports` prints the modules a submission imports (CI builds them from cache first).
`check` elaborates every .lean file of the submission with `lake env lean --json` from the
pinned library root, with `#print axioms` lines for each name in the task's check_decls
appended by this script (submissions may not contain #print themselves). It fails if Lean
reports any error, if a declaration is missing, or if a declaration depends on an axiom other
than propext, Classical.choice and Quot.sound.

The axiom messages are matched by the line numbers of the appended commands, so a submission
cannot fake them by printing text.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}


def imports_of(path):
    mods = []
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^\s*import\s+([\w.]+)", line)
        if m:
            mods.append(m.group(1))
    return mods


def parse_messages(out):
    """Yield (line, severity, text) from `lean --json` output; fall back to plain text."""
    msgs = []
    for raw in out.splitlines():
        raw = raw.strip()
        if raw.startswith("{"):
            try:
                m = json.loads(raw)
                msgs.append(((m.get("pos") or {}).get("line"), m.get("severity"), m.get("data", "")))
                continue
            except ValueError:
                pass
        m = re.match(r"^.*?:(\d+):(\d+): (error|warning|info)?:?\s*(.*)$", raw)
        if m:
            msgs.append((int(m.group(1)), m.group(3) or "info", m.group(4)))
    return msgs


def axioms_in(text):
    if "does not depend on any axioms" in text:
        return set()
    m = re.search(r"depends on axioms:\s*\[([^\]]*)\]", text, re.S)
    if not m:
        return None
    return {a.strip() for a in m.group(1).split(",") if a.strip()}


def check(lib_dir, task_id, timeout):
    queue = json.load(open(os.path.join(ROOT, "tasks", "queue.json"), encoding="utf-8"))
    task = next((t for t in queue["tasks"] if t["id"] == task_id and t["kind"] == "agent"), None)
    if not task:
        print("FAIL unknown agent task " + task_id)
        return 1
    files = sorted(glob.glob(os.path.join(ROOT, "submissions", task_id, "*.lean")))
    if not files:
        print("FAIL no .lean files in submissions/" + task_id)
        return 1
    # All files of a submission are concatenated in name order into one checked file, so the
    # check_decls can live in any of them. Imports are hoisted to the top.
    imports, bodies = [], []
    for f in files:
        for line in open(f, encoding="utf-8").read().replace("\r\n", "\n").splitlines():
            (imports if re.match(r"^\s*import\s", line) else bodies).append(line)
        bodies.append("")
    seen = set()
    imports = [i for i in imports if not (i.strip() in seen or seen.add(i.strip()))]
    lines = imports + [""] + bodies + [""]
    probe_lines = {}
    for name in task["check_decls"]:
        lines.append("#print axioms " + name)
        probe_lines[len(lines)] = name
    tmp = tempfile.mkdtemp(prefix="fairtally-check-")
    try:
        path = os.path.join(tmp, "Submission.lean")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        try:
            p = subprocess.run(["lake", "env", "lean", "--json", path], cwd=lib_dir,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            print("FAIL lean timed out after %d s" % timeout)
            return 1
        msgs = parse_messages(p.stdout)
        failed = False
        for line, sev, text in msgs:
            if sev == "error":
                print("FAIL lean error at line %s: %s" % (line, text[:400]))
                failed = True
        for ln, name in probe_lines.items():
            found = [t for (l, s, t) in msgs if l == ln and s != "error"]
            axs = axioms_in(found[0]) if found else None
            if axs is None:
                print("FAIL %s: no axiom report (missing declaration?)" % name)
                failed = True
            elif not axs <= ALLOWED_AXIOMS:
                print("FAIL %s depends on %s" % (name, ", ".join(sorted(axs - ALLOWED_AXIOMS))))
                failed = True
            else:
                print("ok   %s: axioms %s" % (name, sorted(axs) or "none"))
        if p.returncode != 0 and not failed:
            print("FAIL lean exited with %d" % p.returncode)
            print(p.stdout[-1500:])
            failed = True
        return 1 if failed else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("imports")
    a.add_argument("--file", action="append", required=True)
    c = sub.add_parser("check")
    c.add_argument("--lib-dir", required=True)
    c.add_argument("--task", required=True)
    c.add_argument("--timeout", type=int, default=1800)
    args = ap.parse_args()
    if args.cmd == "imports":
        mods = []
        for f in args.file:
            mods += [m for m in imports_of(f) if m not in mods]
        print(" ".join(mods))
        return 0
    return check(args.lib_dir, args.task, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
