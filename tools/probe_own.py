"""Run a probe file you wrote yourself (track B, library scans) with the runner's limits.

    python3 -I tools/probe_own.py --lib-dir ~/fairtally-scan/cslib \\
        --file ~/fairtally-scan/probes/MyProbe.lean --sizes 10,14,18,20,22

The probe file is a header (imports, input builders, a `timeIt` helper) whose last line is one
`#eval` containing the placeholder `{n}`, for example

    #eval timeIt "myDef n={n}" fun _ => toString (myDef (chain {n}))

For each size, in order, it writes the file with `{n}` replaced to a temporary folder and runs
`lake env lean` from the library root, one process at a time, with a wall-clock timeout (default
120 s, at most 600 s) and the runner's resident-memory watchdog (default 8192 MB). On either
limit the whole process group is killed and larger sizes are skipped. One process per size is
deliberate: Lean may hold back printed output until a process exits, so a run that times out
mid-file would lose every earlier timing.

What it does not do: it does not check what your probe does. You wrote it, so read it first: it
must only build inputs, evaluate and print. Never use it on Lean code someone else wrote (for
example a probe pasted into a scan in scans/) until a maintainer has reviewed that code.
Linux, WSL and macOS only (the watchdog uses `ps`).
"""
import argparse
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "runner"))
import runner  # noqa: E402  (the CPU runner; only its limit helpers are used)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lib-dir", required=True, help="root of the library checkout (has a lakefile)")
    ap.add_argument("--file", required=True, help="your probe .lean file, with {n} in its #eval line")
    ap.add_argument("--sizes", required=True, help="comma-separated sizes, smallest first, e.g. 10,14,18")
    ap.add_argument("--timeout", type=int, default=120, help="wall-clock seconds per size, 1..600 (default 120)")
    ap.add_argument("--mem-mb", type=int, default=8192, help="resident-memory cap in MB (default 8192)")
    args = ap.parse_args()
    if not 1 <= args.timeout <= 600:
        sys.exit("--timeout must be 1..600")
    try:
        sizes = [int(s) for s in args.sizes.split(",") if s.strip()]
    except ValueError:
        sys.exit("--sizes must be integers separated by commas")
    if not sizes or not all(0 <= s <= 100000 for s in sizes):
        sys.exit("--sizes must be integers in 0..100000")
    lib = os.path.realpath(os.path.expanduser(args.lib_dir))
    probe = os.path.realpath(os.path.expanduser(args.file))
    if not os.path.isfile(probe) or not probe.endswith(".lean"):
        sys.exit("--file must be an existing .lean file")
    if not any(os.path.isfile(os.path.join(lib, n)) for n in ("lakefile.lean", "lakefile.toml")):
        sys.exit("--lib-dir has no lakefile: " + lib)
    text = open(probe, encoding="utf-8").read()
    if "{n}" not in text:
        sys.exit("the probe file has no {n} placeholder")
    mem_ok = runner.memory_limit_supported()
    if not mem_ok:
        print("warning: memory watchdog not supported here; only the timeout applies", file=sys.stderr)
    tmp = tempfile.mkdtemp(prefix="fairtally-probe-")
    status = 0
    try:
        for n in sizes:
            path = os.path.join(tmp, "Probe_%d.lean" % n)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text.replace("{n}", str(n)))
            code, out, wall_ms, timed_out = runner.run_limited(["lake", "env", "lean", path], lib,
                                                                args.timeout, args.mem_mb, mem_ok)
            print("== size %d: exit %s, wall %d ms%s" % (n, code, wall_ms, ", TIMEOUT" if timed_out else ""))
            sys.stdout.write(out.replace(tmp + os.sep, ""))
            if timed_out or code != 0:
                print("== stopping: larger sizes skipped")
                status = 1
                break
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("probe_own: memory limit %s" % ("enforced" if mem_ok else "not enforced"))
    return status


if __name__ == "__main__":
    sys.exit(main())
