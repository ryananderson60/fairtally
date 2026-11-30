"""Static checks for Fairtally verified work (no Lean needed). CI runs this on every pull request.

    python -I tools/check_repo.py                       # check the whole tree
    python -I tools/check_repo.py --changed changes.txt # also check what a pull request touched
    python -I tools/check_repo.py --changed changes.txt --maintainer

`changes.txt` is the output of `git diff --name-status <base>...<head>`. Without --maintainer, a
pull request may only add files under results/, scans/ and reviews/, and add or change files under
submissions/<task>/.

Checks:
  1. tasks/queue.json, data/board.json, data/checks.json and results/*.json match the schemas in
     schema/, and site/checks.html is in sync with data/checks.json (tools/build_checks.py).
     data/claims.json matches its schema and rules, and site/claims.html is in sync with it
     (tools/build_claims.py). data/rsa2048.json passes its modulus checks and site/rsa-2048.html
     is in sync with it (tools/build_rsa2048.py).
  2. Every probe header matches the sha256 recorded in the queue.
  3. Every result file names a known task, the reviewed probe hash and the pinned library commit.
  4. Submissions live in submissions/<agent-or-lemma-task-id>/ and contain no banned constructs.
  5. Scans (track B) and reviews (track C) sit at the right path, name a task of the right kind
     and the pinned commit, and carry the required field lines.
  6. Locked paths are untouched (unless --maintainer).
"""
import argparse
import glob
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import schema_check  # noqa: E402
import build_checks  # noqa: E402
import build_claims  # noqa: E402
import build_rsa2048  # noqa: E402

# Banned anywhere in a submitted .lean file, comments included (strict on purpose).
BANNED = [
    (r"\bsorry\b", "sorry"),
    (r"\badmit\b", "admit"),
    (r"\baxiom\b", "axiom"),
    (r"\bnative_decide\b", "native_decide"),
    (r"\bimplemented_by\b", "implemented_by"),
    (r"\bextern\b", "extern"),
    (r"\bunsafe\b", "unsafe"),
    (r"\brun_cmd\b|\brun_elab\b|\brun_meta\b", "run_cmd / run_elab / run_meta"),
    (r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:local|scoped)\s+)?(?:elab|macro|macro_rules|elab_rules|syntax)\b", "custom elab / macro / syntax"),
    (r"set_option\s+debug\.", "set_option debug.*"),
    (r"#eval\b|#print\b|#exit\b", "#eval / #print / #exit (CI adds its own #print axioms)"),
    (r"\bIO\.|\bunsafeIO\b", "IO"),
    (r"^\s*import\s+Lean\b", "import Lean (metaprogramming)"),
]
ALLOWED_IMPORTS = ("CslibFrontier", "Mathlib", "Batteries", "Std", "Init")
LOCKED_OK_PREFIXES = ("results/", "submissions/", "scans/", "reviews/")
ADD_ONLY_PREFIXES = ("results/", "scans/", "reviews/")
STATEMENT_MARKER = "-- fairtally: targets below"
HANDLE = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
CONTRIB_MAX_BYTES = 200 * 1024
# folder: (task kind, file name pattern, required field lines, field that names the commit)
CONTRIB_KINDS = {
    "scans": ("library-scan", r"^" + HANDLE + r"-\d{4}-\d{2}-\d{2}\.md$",
              ["Task", "Scanner (GitHub handle)", "Agent and model", "Library commit", "Machine",
               "Scanner command", "Rows flagged by the scanner"], "Library commit"),
    "reviews": ("statement-review", r"^" + HANDLE + r"\.md$",
                ["Task", "Reviewer (GitHub handle)", "Agent and model", "Commit read",
                 "Files and lines read", "Sources used"], "Commit read"),
}
SUBMISSION_KINDS = ("agent", "lemma")


def load(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return json.load(f)


def sha256_normalized(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def check_schemas(errs):
    errs += schema_check.check_file(os.path.join(ROOT, "schema/queue.schema.json"), os.path.join(ROOT, "tasks/queue.json"))
    errs += schema_check.check_file(os.path.join(ROOT, "schema/board.schema.json"), os.path.join(ROOT, "data/board.json"))
    errs += schema_check.check_file(os.path.join(ROOT, "schema/checks.schema.json"), os.path.join(ROOT, "data/checks.json"))
    errs += schema_check.check_file(build_claims.SCHEMA, build_claims.DATA)
    for p in sorted(glob.glob(os.path.join(ROOT, "results", "*.json"))):
        errs += schema_check.check_file(os.path.join(ROOT, "schema/result.schema.json"), p)


def check_queue(queue, libraries, errs):
    ids = set()
    for t in queue.get("tasks", []):
        if t["id"] in ids:
            errs.append("tasks/queue.json: duplicate id " + t["id"])
        ids.add(t["id"])
        if t.get("library") not in libraries:
            errs.append("tasks/queue.json: %s names unknown library %r" % (t["id"], t.get("library")))
        if t["kind"] == "cpu-probe":
            pr = t.get("probe") or {}
            path = os.path.join(ROOT, pr.get("header", ""))
            if not os.path.isfile(path):
                errs.append("%s: probe header %s is missing" % (t["id"], pr.get("header")))
            elif sha256_normalized(path) != pr.get("sha256"):
                errs.append("%s: %s does not match its recorded sha256" % (t["id"], pr.get("header")))
        if t["kind"] in SUBMISSION_KINDS and not t.get("check_decls"):
            errs.append("%s: %s task needs check_decls" % (t["id"], t["kind"]))
        if t["kind"] == "lemma":
            sf = os.path.join(ROOT, t.get("statement_file", ""))
            if not t.get("statement_file") or not os.path.isfile(sf):
                errs.append("%s: statement file %s is missing" % (t["id"], t.get("statement_file")))
            elif sha256_normalized(sf) != t.get("statement_sha256"):
                errs.append("%s: %s does not match its recorded sha256" % (t["id"], t["statement_file"]))
            elif STATEMENT_MARKER not in open(sf, encoding="utf-8").read().splitlines():
                errs.append("%s: %s has no '%s' line" % (t["id"], t["statement_file"], STATEMENT_MARKER))
        if t["kind"] == "library-scan" and not (t.get("scan_target") or {}).get("src"):
            errs.append("%s: library-scan task needs scan_target.src" % t["id"])
        if t["kind"] == "statement-review" and not (t.get("review") or {}).get("files"):
            errs.append("%s: statement-review task needs review.files" % t["id"])


def check_results(queue, libraries, errs):
    by_id = {t["id"]: t for t in queue.get("tasks", [])}
    for p in sorted(glob.glob(os.path.join(ROOT, "results", "*.json"))):
        rel = os.path.relpath(p, ROOT).replace("\\", "/")
        try:
            doc = json.load(open(p, encoding="utf-8"))
        except ValueError:
            continue  # already reported by the schema check
        if not isinstance(doc, dict):
            continue
        lib = (doc.get("library") or {})
        pin = libraries.get(lib.get("name"), {})
        if lib.get("commit") != pin.get("commit"):
            errs.append("%s: library commit %s is not the pinned %s" % (rel, lib.get("commit"), pin.get("commit")))
        for t in doc.get("tasks") or []:
            q = by_id.get(t.get("task_id"))
            if not q:
                errs.append("%s: unknown task %r" % (rel, t.get("task_id")))
                continue
            if q["kind"] != t.get("kind"):
                errs.append("%s: task %s kind mismatch" % (rel, q["id"]))
            if q["kind"] == "cpu-probe" and t.get("probe_sha256") != q["probe"]["sha256"]:
                errs.append("%s: task %s was run with an unreviewed probe" % (rel, q["id"]))


def field_lines(text):
    """The '- Name: value' lines of a scan or review, as a dict (first occurrence wins)."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^- ([^:]{1,60}):\s*(.*?)\s*$", line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2)
    return out


def check_contributions(queue, libraries, errs):
    by_id = {t["id"]: t for t in queue.get("tasks", [])}
    for folder, (kind, name_re, fields, commit_field) in CONTRIB_KINDS.items():
        for path in sorted(glob.glob(os.path.join(ROOT, folder, "**", "*"), recursive=True)):
            if os.path.isdir(path):
                continue
            rel = os.path.relpath(path, ROOT).replace("\\", "/")
            parts = rel.split("/")
            if parts[-1] == ".gitkeep" and len(parts) == 2:
                continue
            task = by_id.get(parts[1]) if len(parts) == 3 else None
            if not task or task["kind"] != kind:
                errs.append("%s: must be %s/<%s-task-id>/<file>.md" % (rel, folder, kind))
                continue
            if not re.match(name_re, parts[2]):
                errs.append("%s: file name must match %s" % (rel, name_re))
                continue
            if os.path.getsize(path) > CONTRIB_MAX_BYTES:
                errs.append("%s: larger than %d KB" % (rel, CONTRIB_MAX_BYTES // 1024))
                continue
            try:
                text = open(path, encoding="utf-8").read()
            except UnicodeDecodeError:
                errs.append("%s: not UTF-8 text" % rel)
                continue
            got = field_lines(text)
            for f in fields:
                v = got.get(f, "")
                if not v or v.startswith("<"):
                    errs.append("%s: field line '- %s: ...' is missing or not filled in" % (rel, f))
            if got.get("Task") not in (None, "", parts[1]):
                errs.append("%s: Task field %r does not match the folder %s" % (rel, got.get("Task"), parts[1]))
            pin = libraries.get(task.get("library"), {}).get("commit")
            if got.get(commit_field) and not got.get(commit_field).startswith("<") and got.get(commit_field) != pin:
                errs.append("%s: %s %s is not the pinned %s" % (rel, commit_field, got.get(commit_field), pin))
            if "\u2014" in text:
                errs.append("%s: contains an em dash; use a comma, colon or period" % rel)


def check_submissions(queue, errs):
    agent_ids = {t["id"] for t in queue.get("tasks", []) if t["kind"] in SUBMISSION_KINDS}
    for path in sorted(glob.glob(os.path.join(ROOT, "submissions", "**", "*"), recursive=True)):
        if os.path.isdir(path):
            continue
        rel = os.path.relpath(path, ROOT).replace("\\", "/")
        parts = rel.split("/")
        if parts[-1] == ".gitkeep" and len(parts) == 2:
            continue
        if len(parts) < 3 or parts[1] not in agent_ids:
            errs.append("%s: submissions must be under submissions/<agent-or-lemma-task-id>/" % rel)
            continue
        if not (rel.endswith(".lean") or parts[-1] in ("DISCLOSURE.md", "README.md")):
            errs.append("%s: only .lean files, DISCLOSURE.md and README.md are accepted" % rel)
            continue
        if not rel.endswith(".lean"):
            continue
        text = open(path, encoding="utf-8").read()
        for i, line in enumerate(text.splitlines(), 1):
            for pat, name in BANNED:
                if re.search(pat, line):
                    errs.append("%s:%d: banned construct: %s" % (rel, i, name))
            if re.match(r"^\s*import\b", line) and not re.match(r"^import [\w.]+$", line.rstrip()):
                errs.append("%s:%d: an import line must be exactly 'import Module.Name' with nothing else on it" % (rel, i))
            m = re.match(r"^\s*import\s+([\w.]+)", line)
            if m and not m.group(1).split(".")[0] in ALLOWED_IMPORTS:
                errs.append("%s:%d: import %s is not from %s" % (rel, i, m.group(1), ", ".join(ALLOWED_IMPORTS)))
    for tid in agent_ids:
        d = os.path.join(ROOT, "submissions", tid)
        if glob.glob(os.path.join(d, "*.lean")) and not os.path.isfile(os.path.join(d, "DISCLOSURE.md")):
            errs.append("submissions/%s: DISCLOSURE.md (AI use) is required, see CONTRIBUTING.md" % tid)


def check_checks_page(errs):
    """site/checks.html must be the rendering of data/checks.json."""
    try:
        with open(build_checks.DATA, encoding="utf-8") as f:
            data = json.load(f)
        with open(build_checks.PAGE, encoding="utf-8") as f:
            page = f.read()
    except (OSError, ValueError):
        return  # the schema check already reports unreadable JSON
    m = build_checks.BLOCK.search(page)
    if not m:
        errs.append("site/checks.html: no checks:begin/end block")
    elif m.group(2) != "\n" + build_checks.render(data) + "\n":
        errs.append("site/checks.html is stale: run python -I tools/build_checks.py")


def check_claims_page(errs):
    """site/claims.html must be the rendering of data/claims.json, and the data must pass its rules."""
    try:
        with open(build_claims.DATA, encoding="utf-8") as f:
            data = json.load(f)
        with open(build_claims.PAGE, encoding="utf-8") as f:
            page = f.read()
    except (OSError, ValueError):
        return  # the schema check already reports unreadable JSON
    if schema_check.check_file(build_claims.SCHEMA, build_claims.DATA):
        return  # reported by check_schemas
    errs += build_claims.validate(data)
    m = build_claims.BLOCK.search(page)
    if not m:
        errs.append("site/claims.html: no claims:begin/end block")
    elif m.group(2) != "\n" + build_claims.render(data) + "\n":
        errs.append("site/claims.html is stale: run python -I tools/build_claims.py")


def check_rsa_page(errs):
    """site/rsa-2048.html must be the rendering of data/rsa2048.json, and the modulus must pass its checks."""
    with open(build_rsa2048.DATA, encoding="utf-8") as f:
        data = json.load(f)
    with open(build_rsa2048.PAGE, encoding="utf-8") as f:
        page = f.read()
    bad = build_rsa2048.validate(data)
    errs += bad
    if not bad:
        errs += build_rsa2048.stale(page, data)


def check_changes(changes_path, maintainer, errs):
    for line in open(changes_path, encoding="utf-8"):
        cells = line.rstrip("\n").split("\t")
        if len(cells) < 2:
            continue
        status, paths = cells[0], cells[1:]
        for p in paths:
            if maintainer:
                continue
            if not p.startswith(LOCKED_OK_PREFIXES):
                errs.append("%s: locked path (only maintainers change it)" % p)
            elif p.startswith(ADD_ONLY_PREFIXES) and not status.startswith("A"):
                errs.append("%s: files under results/, scans/ and reviews/ may only be added, never edited or deleted" % p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--changed", help="output of git diff --name-status base...head")
    ap.add_argument("--maintainer", action="store_true", help="allow changes to locked paths")
    args = ap.parse_args()
    errs = []
    check_schemas(errs)
    queue = load("tasks/queue.json")
    libraries = load("library.json")["libraries"]
    check_queue(queue, libraries, errs)
    check_results(queue, libraries, errs)
    check_submissions(queue, errs)
    check_contributions(queue, libraries, errs)
    check_checks_page(errs)
    check_claims_page(errs)
    check_rsa_page(errs)
    if args.changed:
        check_changes(args.changed, args.maintainer, errs)
    for e in errs:
        print("FAIL " + e)
    print("%d problem(s)" % len(errs))
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
