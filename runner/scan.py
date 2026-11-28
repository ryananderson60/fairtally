"""Static pass of the runtime-bug scanner.

Flags computable recursive definitions whose recursive call is captured inside a lambda
(`fun ... =>`), a `Fin.lastCases`/`Fin.cons`/`Fin.snoc`, or a `Wire.elim`: the result of the
recursion is a function that re-runs the recursion on every application (the #8970 shape,
`programGateLit`). Definitions with a `@[csimp]` replacement are skipped.

With `--dag`, keep only definitions whose signature or body mentions a shared (DAG-like)
structure: `Program`, `Wire`, `Line`, branching programs, `Fin.lastCases`/`Fin.snoc` prefix
tables. Tree recursion (formulas, syntax) is linear and is not the #8970 shape.

Usage: python -I scan.py <repo-root> [--dag] [--src DIR ...] > candidates.tsv

`--src DIR` (repeatable) names the source folders to scan, relative to <repo-root>. The default is
`CslibFrontier`. For another library pass its own folders, for example `--src Mathlib/Computability`
or `--src Batteries`. Without `--dag` the scan is not limited to the #8970 DAG shapes, which is the
right setting for libraries other than cslib-frontier.
"""
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

root = sys.argv[1]
dag_only = '--dag' in sys.argv
src_dirs = [sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a == '--src'] or ['CslibFrontier']
for d in src_dirs:
    if os.path.isabs(d) or '..' in d.replace(chr(92), '/').split('/'):
        sys.exit('scan.py: --src must be a folder inside the repo root: ' + d)
    if not os.path.isdir(os.path.join(root, d)):
        sys.exit('scan.py: --src folder not found (check the spelling): ' + os.path.join(root, d))

DEF_RE = re.compile(
    r"^(?:@\[[^\]]*\]\s*)?(?:private |protected )*(noncomputable )?(?:partial )?def\s+([\w.']+)",
    re.M)
STOP_RE = re.compile(
    r"^(?:@\[|/-|--|end\b|section\b|namespace\b|open\b|variable\b|"
    r"(?:private |protected )*(?:noncomputable )?"
    r"(?:theorem|lemma|instance|abbrev|structure|inductive|def|example)\b)",
    re.M)
CAPTURE_RE = re.compile(r"fun\b[^=\n]*=>|Fin\.lastCases|Fin\.cons|Fin\.snoc|Wire\.elim|Wire\.lastCases")
DAG_RE = re.compile(r"\bProgram\b|\bWire\b|\bLine\b|BranchingProgram|Fin\.lastCases|Fin\.snoc|Wire\.lastCases")
CSIMP_RE = re.compile(r"@\[csimp\]\s*(?:private )?theorem\s+[\w.']+\s*:\s*@([\w.']+)\s*=")

files = []
csimp_targets = set()
for dirpath, _, names in (w for d in src_dirs for w in os.walk(os.path.join(root, d))):
    for name in names:
        if name.endswith('.lean'):
            path = os.path.join(dirpath, name)
            text = open(path, encoding='utf-8').read()
            files.append((path, text))
            for m in CSIMP_RE.finditer(text):
                csimp_targets.add(m.group(1).split('.')[-1])

rows = []
for path, text in files:
    defs = list(DEF_RE.finditer(text))
    for i, m in enumerate(defs):
        if m.group(1):
            continue
        full = m.group(2).rstrip('.')
        short = full.split('.')[-1]
        if short in csimp_targets:
            continue
        start = m.end()
        end = defs[i + 1].start() if i + 1 < len(defs) else len(text)
        nxt = STOP_RE.search(text, start, end)
        body = text[start:nxt.start()] if nxt else text[start:end]
        call = re.compile(r"(?<![\w'])(?:\w+\.)?" + re.escape(short) + r"(?![\w'])")
        calls = [c.start() for c in call.finditer(body)]
        if not calls:
            continue
        captured = 0
        for c in calls:
            line_start = body.rfind('\n', 0, c) + 1
            if CAPTURE_RE.search(body[max(line_start - 200, 0):c]):
                captured += 1
        multi = sum(1 for ln in body.splitlines() if len(call.findall(ln)) >= 2)
        # Rule 2 (the #8970 shape): the definition returns a function, and the recursive result is
        # bound by `let x := <rec>` and then used at least twice.
        header = text[m.start():start + (body.find(':=') if ':=' in body else 0)]
        ret_fn = bool(re.search(r":[^:]*→[^:]*$", header.replace(chr(10), ' ')))
        reuse = 0
        for lm in re.finditer(r"let\s+(\w+)\s*:=\s*(?:\w+\.)?" + re.escape(short) + r"(?![\w'])", body):
            var = lm.group(1)
            reuse = max(reuse, len(re.findall(r"(?<![\w'])" + re.escape(var) + r"(?![\w'])", body[lm.end():])))
        fn_shape = ret_fn and reuse >= 2
        if captured == 0 and multi == 0 and not fn_shape:
            continue
        sig = text[m.start():start + 300]
        dagish = bool(DAG_RE.search(sig + body))
        if dag_only and not dagish:
            continue
        rel = os.path.relpath(path, root).replace('\\', '/')
        lineno = text.count('\n', 0, m.start()) + 1
        score = 2 * captured + 3 * multi + (3 if dagish else 0) + (8 if fn_shape else 0)
        rows.append((score, rel, lineno, full, len(calls), captured, multi, 'fn_shape' if fn_shape else ''))

rows.sort(reverse=True)
print('score\tfile\tline\tdef\trec_calls\tcaptured\tmulti_call_lines\tshape')
for r in rows:
    print('\t'.join(str(x) for x in r))
