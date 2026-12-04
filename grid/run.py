"""Verify Grid runner (internal dogfooding).

    python3 -I grid/run.py run [--cpu-only] [--max-hours N] [--task ID]
    python3 -I grid/run.py verify TASK_ID [--write]
    python3 -I grid/run.py list
    python3 -I grid/run.py local --id NAME --project DIR --module M --target DECL ...

`run` picks one task from grid/queue.json that this machine can handle, fetches the pinned
sources into a fresh temporary directory, builds and checks them, and writes one result file to
grid/results/<task>/<machine>-<timestamp>.json. Always start it with `python3 -I` (isolated
mode), as shown.

`verify` compares the newest result of each machine for a task and says whether they agree.

`local` runs the same checks (scan, check file, audit, kernel replay, pin record) on a Lean
project that is already on this machine. It fetches nothing.

Trust model. The queue is ours and is trusted. Everything it points to (other people's
repositories and proof files) is untrusted: it is fetched into the temporary directory, checked
against the pinned commit and git blob hashes, and only ever handed to `lake` and `lean`. No
script from a fetched repository is run by this runner. Note that `lake` evaluates a project's
lakefile and that `lake exe cache get` builds and runs Mathlib's cache tool, so the pinned
workspace repository is trusted more than the proof file is.

What a proof file gets to do:

1. It is scanned as text first. A proof with a construct that runs code while it is elaborated
   (`initialize`, a custom elaborator, macro or attribute, `#eval`, `run_cmd` and the like) is
   flagged and is not compiled at all.
2. It is compiled on its own into an .olean file, in its own process. On Linux that process runs
   in a user-namespace sandbox with a root of its own: read-only views of the system
   directories, the toolchain and the work directory, one writable output directory, one
   writable temp directory, no home directory and no network.
3. It does not report on itself. Separate processes, sandboxed the same way, then look at the
   compiled file: a check file written by the runner (guard and `#print axioms`), an audit
   program written by the runner that reads the compiled modules as data and never loads the
   proof's syntax or runs its code, and a kernel replay (`leanchecker`) that re-checks every
   declaration of the proof module and of the pinned statement modules in the Lean kernel, on
   top of their imports. The compiled files of Mathlib and the other libraries are trusted by
   default; `--fresh-replay` re-checks those too (about an hour per proof).

What is still out of scope is listed in grid/README.md under "Limits you should know".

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

RUNNER_VERSION = "0.1.1"
RESULT_SCHEMA = "verify-grid-result/1"
QUEUE_SCHEMA = "verify-grid-queue/0"
TASK_TYPES = ("claimed_solve_recheck", "build_replay")
DEFAULT_ALLOWED_AXIOMS = ("propext", "Classical.choice", "Quot.sound")
PASS = "pass"
PASS_PLACEHOLDER = "pass_with_catalog_placeholder"
VERDICTS_EXPECTED = (PASS, PASS_PLACEHOLDER, "fail")

# ---- the scan ----------------------------------------------------------------------------
# Word lists by category. A hit in any category makes the verdict `fail`. A hit in one of
# EXEC_CATEGORIES in the proof file also means the proof is not compiled.
SCAN_WORDS = {
    "unfinished": ("sorry", "admit", "sorryAx"),
    "axiom": ("axiom", "opaque"),
    "native": ("native_decide", "native", "implemented_by", "extern", "ofReduceBool", "trustCompiler"),
    "debug": ("debug",),
    "initialize": ("initialize", "builtin_initialize"),
    "elaborator": ("notation", "notation3", "infix", "infixl", "infixr", "prefix", "postfix",
                   "binder_predicate", "simproc", "dsimproc", "simproc_decl", "dsimproc_decl"),
    # `plausible` and `slim_check` run instances the file itself can define.
    "environment": ("run_cmd", "run_tac", "run_meta", "run_elab", "modifyEnv", "setEnv", "addDecl",
                    "addAndCompile", "include_str", "plausible", "slim_check", "polyrith"),
    "meta": ("Lean", "Qq", "IO", "BaseIO", "EIO", "MetaM", "CoreM", "TermElabM", "CommandElabM",
             "TacticM", "MacroM", "Environment", "FilePath", "mkFilePath", "UV", "Meta",
             "Aesop", "RuleTac"),
}
# These are matched inside longer names too (macro_rules, command_elab, declare_syntax_cat).
SCAN_STEMS = ("macro", "elab", "syntax")
EXEC_CATEGORIES = ("initialize", "elaborator", "environment", "meta", "attribute", "unsafe", "parse")
# `#` commands. `#s` is also Mathlib's notation for the size of a finite set, so not every
# `#name` is a command. Lean reads `#name` as a command only when `name` is a command it knows,
# and a command may start in the middle of a line. So:
# - every command name found in Lean and in the packages a proof may import (listed here from
#   Lean 4.24 to 4.37 and the Mathlib versions pinned with them) is flagged wherever a `#`
#   is followed by it, unless it is in HASH_COMMANDS_OK. Like Lean, the scan takes the longest
#   known name that the text after `#` starts with, whatever stands before the `#` or after
#   the name (`open Nat#eval x` and `#evalmain` both hold the command `#eval`);
# - any other `#name` of three or more letters that stands in the first column or right
#   after `in` is flagged too (a command this list does not know yet).
HASH_COMMANDS_KNOWN = (
    "adaptation_note", "aesop_rules", "aesop_stats", "allow_unused_tactic", "browse", "check",
    "check_assertions", "check_copyright", "check_failure", "check_simp", "check_tactic",
    "check_tactic_failure", "check_title", "checkh", "clear_deprecations", "click_suggestions",
    "collapse", "computability", "conv", "copy", "count_heartbeats", "create_deprecated_module",
    "defeq_abuse", "demo", "deprecate", "discr_tree_key", "discr_tree_simp_key", "dlmf_tags",
    "dump_async_env_state", "ensure_defeq", "eval", "exit", "explode", "expr_graph", "find",
    "find_deleted_files", "find_home", "find_syntax", "go_to", "grind_lint", "guard",
    "guard_computable", "guard_expr", "guard_msgs", "guard_panic", "help", "html", "import_bumps",
    "import_diff", "import_path", "info_trees", "instances", "kerodon_tags", "leansearch", "lint",
    "list_linters", "lmfdb_tags", "log_keys", "long_instances", "long_names", "loogle",
    "min_imports", "minimize_imports", "moogle", "norm_imports", "norm_num", "numeric_proj_infos",
    "oeis_tags", "parse", "pibase_tags", "postprocess_traces", "pretty_current_imports", "print",
    "print_fun_prop_theorems", "pull", "push", "push_discr_tree", "push_neg", "reduce",
    "redundant_imports", "reexport", "reset_min_imports", "sample", "search", "show_decl_needs",
    "show_deprecated_modules", "show_imports", "show_kind", "show_new_reserved", "show_unused",
    "simp", "stacks_tags", "statesearch", "string_diagram", "synth", "test", "testInEmptyEnv",
    "time", "trans_imports", "unfold", "unused_transitive_imports", "version", "whats_new", "where",
    "whnf", "whnfR", "widget", "wikidata_tags", "with_exporting")
# Commands that only print what the elaborator or the kernel already computed. `#guard` and
# `#lint` are not here: they evaluate code that the file can define.
HASH_COMMANDS_OK = ("check", "print", "guard_msgs", "check_failure", "synth", "reduce", "simp", "norm_num",
                    "where", "help", "find", "explode", "instances", "count_heartbeats",
                    "adaptation_note", "guard_expr", "whnf", "whnfR", "conv", "push_neg")
# `set_option` names that only tune search, limits, linting, printing or elaboration details.
# Any other name is flagged.
OPTION_OK = ("maxHeartbeats", "maxRecDepth", "maxSynthPendingDepth", "synthInstance", "linter", "pp",
             "autoImplicit", "relaxedAutoImplicit", "backward", "tactic", "simprocs", "grind",
             "diagnostics", "exponentiation", "push_neg", "aesop", "Elab",
             "warningAsError", "warn", "hygiene", "quotPrecheck", "checkBinderAnnotations",
             "structureDiamondWarning", "structure", "wf", "match", "format",
             "allowUnsafeReducibility", "genInjectivity")
# `set_option` names that change what the kernel is asked, or debug behavior.
OPTION_KERNEL_DEBUG = ("debug", "bootstrap", "kernel", "compiler", "interpreter", "internal",
                       "experimental", "trustLevel")
# Attributes that register code (elaborators, parsers, initializers, linters, compiler
# overrides). A proof file that uses one is not compiled.
ATTR_DENY = ("init", "builtin_init", "command_elab", "term_elab", "tactic", "macro", "command_parser",
             "term_parser", "tactic_parser", "app_unexpander", "app_delab", "delab", "parenthesizer",
             "formatter", "combinator_parenthesizer", "combinator_formatter", "export", "extern",
             "implemented_by", "csimp", "norm_num", "positivity", "code_action_provider",
             "command_code_action", "hole_code_action", "tactic_code_action", "widget_module",
             "server_rpc_method", "run_builtin_parser_attribute_hooks", "run_parser_attribute_hooks",
             "env_linter", "simproc", "dsimproc", "deriving_handler", "inherit_doc_handler")
# Attributes that only tag a declaration for the simplifier, for instance search, for a tactic's
# lemma set or for printing. Any attribute that is neither here nor in ATTR_DENY is flagged as
# unlisted (the verdict is `fail`, a person looks; the file is still compiled).
ATTR_OK = ("simp", "simps", "expose", "no_expose", "instance", "reducible", "irreducible",
           "semireducible", "implicit_reducible", "inline", "always_inline", "noinline", "specialize",
           "ext", "norm_cast", "push_cast", "gcongr", "mono", "fun_prop", "measurability", "continuity",
           "aesop", "to_additive", "to_dual", "refl", "symm", "trans", "congr", "grind", "coe",
           "match_pattern", "nolint", "deprecated", "inherit_doc", "induction_eliminator",
           "cases_eliminator", "bound", "field_simps", "push", "pp_dot", "pp_nodot", "stacks", "class",
           "default_instance", "mk_iff", "reassoc", "elementwise", "to_app", "simp_arith", "defeq",
           "elab_as_elim")

# Packages that `lake exe cache get` provides prebuilt; a proof may import them freely.
PREBUILT_ROOTS = ("Mathlib", "Batteries", "Aesop", "Qq", "Plausible", "ProofWidgets", "ImportGraph",
                  "LeanSearchClient", "Cli", "Std", "Init", "Lean")
ALLOWED_HOSTS = ("github.com", "raw.githubusercontent.com")
MAX_FILE_BYTES = 5 * 1024 * 1024
LOG_TAIL_CHARS = 4000
CHECK_FILE = "VerifyGridCheck.lean"
AUDIT_FILE = "VerifyGridAudit.lean"
PROOF_MODULE = "VerifyGridProof"
PROOF_FILE = PROOF_MODULE + ".lean"
TOOLCHAIN_FILE = "lean-toolchain"
MANIFEST_FILE = "lake-manifest.json"
CHECKER_REPO = "https://github.com/leanprover/lean4checker"
PIN_SOURCES = ("source-file", "source-header", "runner")

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
TOOLCHAIN_RE = re.compile(r"^[A-Za-z0-9_./:-]{1,80}$")
NAME_RE = re.compile(r"^[A-Za-z_«][A-Za-z0-9_.'!?«»₀-ₜ]{0,200}$")
DEST_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./'-]{0,200}\.lean$")
LIB_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,60}$")
MACHINE_RE = re.compile(r"^[a-z0-9-]{1,48}$")
VERSION_TAG_RE = re.compile(r"^v\d+\.\d+\.\d+(-rc\d+)?$")
ERROR_LINE_RE = re.compile(r"(^|:)\d+:\d+: error", re.M)

HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE_PATH = os.path.join(HERE, "queue.json")
RESULTS_DIR = os.path.join(HERE, "results")
AUDIT_SOURCE = os.path.join(HERE, AUDIT_FILE)

# Runs a command in a root of its own, without network.
#
# The outer `unshare` (new user, mount, network, pid, ipc, uts and cgroup namespaces) builds an
# empty tmpfs root and binds into it, read-only, only what the step needs: the system
# directories, the Lean toolchain, the work directory and what the runner names. The step's
# output and temp directories are bound read-write. Then it pivots into that root. The home
# directory, /tmp, /run (sockets, the WSL interop socket), /mnt and /dev/shm do not exist
# inside. The inner `unshare` gives up the right to change the mounts back.
#
# Arguments: root out tmp cwd read-only-path... -- command...
SANDBOX_SH = r"""set -eu
root="$1"; out="$2"; tmp="$3"; cwd="$4"; shift 4
mount -t tmpfs -o mode=755 tmpfs "$root"
while [ "$1" != "--" ]; do
  p="$1"; shift
  if [ -L "$p" ]; then
    mkdir -p "$root$(dirname "$p")"
    ln -s "$(readlink "$p")" "$root$p"
  elif [ -d "$p" ]; then
    mkdir -p "$root$p"
    mount --rbind "$p" "$root$p"
  fi
done
shift
mkdir -p "$root$out" "$root$tmp" "$root/proc" "$root/dev"
mount --bind "$out" "$root$out"
mount --bind "$tmp" "$root$tmp"
for d in null zero urandom random full; do
  : > "$root/dev/$d"
  mount --bind "/dev/$d" "$root/dev/$d"
done
mount -t proc proc "$root/proc"
while read -r _ mp _; do
  case "$mp" in
    "$root$out"|"$root$tmp"|"$root/proc"|"$root/proc/"*|"$root/dev/"*) ;;
    "$root"/*) mount -o remount,bind,ro "$mp" 2>/dev/null || exit 97 ;;
  esac
done < /proc/self/mounts
cd "$root"
mkdir .old
pivot_root . .old
umount -l /.old
rmdir /.old
mount -o remount,bind,ro /
cd "$cwd"
exec unshare --user --map-root-user -- "$@"
"""
SANDBOX_SYSTEM_DIRS = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc")
# Run inside the sandbox once per task. Arguments: a file in the real home directory that must
# not be visible, the output directory, the lean binary.
SANDBOX_PROBE_SH = r"""[ ! -e "$1" ] || exit 96
for d in . / /usr /etc; do
  if ( : > "$d/.verify-grid-probe" ) 2>/dev/null; then exit 95; fi
done
[ ! -e /run ] || exit 94
[ ! -e /mnt ] || exit 94
[ ! -e /dev/shm ] || exit 94
( : > "$2/.verify-grid-probe" ) 2>/dev/null || exit 93
"$3" --version > /dev/null 2>&1 || exit 92
exit 0
"""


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


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    except OSError:
        return None
    return h.hexdigest()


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
    need(inp.get("build_modules"), "a task needs at least one module in build_modules")
    for k, v in (t.get("timeouts") or {}).items():
        need(k in ("cache_min", "build_min", "proof_min", "check_min", "audit_min", "replay_min")
             and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0, "bad timeouts")
    for lib in inp.get("extra_libs") or []:
        need(LIB_RE.match(lib), "bad extra lib name")
    for m in inp.get("build_modules") or []:
        need(NAME_RE.match(m), "bad module name")
        need(m != PROOF_MODULE, "a build module cannot be named %s" % PROOF_MODULE)
    need(inp.get("target_decls"), "no target declarations")
    for d in inp["target_decls"]:
        need(NAME_RE.match(d), "bad declaration name")
    need(isinstance(inp.get("catalog_placeholders") or [], list), "catalog_placeholders must be a list")
    for d in inp.get("catalog_placeholders") or []:
        need(isinstance(d, str) and NAME_RE.match(d), "bad placeholder name")
    for p in inp.get("scan_paths") or []:
        need(DEST_RE.match(p) and ".." not in p and not p.startswith(("/", ".")), "bad scan path")
    need(isinstance(inp.get("guard", ""), str) and "\n" not in inp.get("guard", ""),
         "guard must be one line")
    needs = t.get("needs") or {}
    for k in ("ram_gb", "disk_gb", "est_minutes"):
        need(isinstance(needs.get(k), (int, float)) and needs[k] > 0, "needs.%s missing" % k)
    need(isinstance(needs.get("needs_ai"), bool), "needs.needs_ai missing")
    need((t.get("expected") or {}).get("verdict") in VERDICTS_EXPECTED, "expected.verdict missing")
    need((t.get("expected") or {}).get("verdict") != PASS_PLACEHOLDER or inp.get("catalog_placeholders"),
         "expected verdict %s needs catalog_placeholders" % PASS_PLACEHOLDER)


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


# ---------------------------------------------------------------- the scan

_SAFE_BEFORE_COMMENT = " \t\r\n()[]{}⟨⟩,;_'!?»"
_CHAR_LITERAL_RE = re.compile(r"'(?:\\(?:x[0-9a-fA-F]{2}|u\{?[0-9a-fA-F]+\}?|.)|[^\\'\n])'", re.S)


def _ident_char(c):
    return c.isalnum() or c in "_'!?»"


def lex_lean(src):
    """Remove comments and plain string literals from Lean source, keeping line numbers.

    Returns (code, problems). `problems` lists (line, what) for every place where this simple
    lexer cannot be sure it reads the file the way Lean does. The scan reports each of them, so a
    file that could hide code from the scan fails instead of passing.

    A string literal that holds `{` is reported and kept as it is: it may be an interpolated
    string, whose braces hold code.
    """
    out = []
    problems = []
    i, n = 0, len(src)

    def problem(what):
        problems.append((src.count("\n", 0, i) + 1, what))

    while i < n:
        c = src[i]
        two = src[i:i + 2]
        prev = src[i - 1] if i else "\n"
        if two in ("--", "/-"):
            if not (prev.isalnum() or prev in _SAFE_BEFORE_COMMENT):
                problem("a comment start right after a symbol")
            if two == "--":
                while i < n and src[i] != "\n":
                    i += 1
                continue
            depth = 1
            i += 2
            while i < n and depth:
                t = src[i:i + 2]
                if t == "/-":
                    depth += 1
                    i += 2
                elif t == "-/":
                    depth -= 1
                    i += 2
                else:
                    if src[i] == "\n":
                        out.append("\n")
                    i += 1
            if depth:
                problem("a comment that is never closed")
            out.append(" ")
        elif c == '"':
            j, hashes = i - 1, 0
            while j >= 0 and src[j] == "#":
                hashes += 1
                j -= 1
            if j >= 0 and src[j] == "r" and (j == 0 or not _ident_char(src[j - 1])):
                problem("a raw string literal")
                end = src.find('"' + "#" * hashes, i + 1)
                if end < 0:
                    problem("a string that is never closed")
                    end = n
                out.append('""' + "\n" * src.count("\n", i, end))
                i = end + 1 + hashes
                continue
            k = i + 1
            while k < n and src[k] != '"':
                k += 2 if src[k] == "\\" else 1
            if k >= n:
                problem("a string that is never closed")
                k = n
            content = src[i + 1:k]
            if "{" in content:
                # It may be an interpolated string: its braces hold code, and that code can hold
                # further string literals, which this lexer does not follow.
                problem("a string literal that holds a brace")
                out.append('"' + content + '"')
            else:
                out.append('""' + "\n" * content.count("\n"))
            i = k + 1
        elif c == "'":
            if src[i:i + 3] == "'\"'" or src[i:i + 4] == "'\\\"'":
                problem("a character literal that holds a double quote")
            m = None if _ident_char(prev) else _CHAR_LITERAL_RE.match(src, i)
            if m:
                out.append("' '" + "\n" * m.group(0).count("\n"))
                i = m.end()
            else:
                out.append(c)
                i += 1
        elif c == "«":
            k = src.find("»", i + 1)
            if k < 0:
                problem("a quoted name that is never closed")
                k = n - 1
            content = src[i:k + 1]
            if any(x in content for x in ('"', "--", "/-", "\n")):
                problem("a quoted name that holds a quote, a comment mark or a line break")
            out.append(content)
            i = k + 1
        else:
            out.append(c)
            i += 1
    return "".join(out), problems


def strip_lean_comments(src):
    """Comments and plain strings removed, line numbers kept (see lex_lean)."""
    return lex_lean(src)[0]


def _word_re(tok):
    return re.compile(r"(?<![A-Za-z0-9_'!?])" + re.escape(tok) + r"(?![A-Za-z0-9_'!?])")


_WORD_PATTERNS = [(cat, tok, _word_re(tok)) for cat, toks in sorted(SCAN_WORDS.items()) for tok in toks]
_STEM_PATTERNS = [(tok, re.compile(r"(?<![A-Za-z0-9])" + tok + r"(?![A-Za-z0-9])")) for tok in SCAN_STEMS]
_UNSAFE_RE = re.compile(r"(?<![A-Za-z0-9_'!?])unsafe[A-Za-z0-9_]*")
# Aesop's rule phase, as in `aesop (add unsafe 50% apply foo)`: the word, then a percentage or a
# rule builder. It is still reported, but it does not stop the proof from being compiled.
_AESOP_UNSAFE_RE = re.compile(r"(?<![A-Za-z0-9_'!?.])unsafe(?=[ \t]+(?:\d+%|apply\b|forward\b|destruct\b"
                              r"|constructors\b|cases\b))")
_REGISTER_RE = re.compile(r"(?<![A-Za-z0-9_'!?])(?:register|declare)_[A-Za-z0-9_]+")
_HASH_RE = re.compile(r"#([A-Za-z_][A-Za-z0-9_]*)")
_HASH_COMMAND_RE = re.compile(r"(?:^|(?<![A-Za-z0-9_'!?])in\s+)#([a-z_][A-Za-z0-9_]{2,})[!?]?")
_HASH_KNOWN_LONGEST_FIRST = sorted(HASH_COMMANDS_KNOWN, key=len, reverse=True)
# The attribute `elab_as_elim` only changes how applications of a theorem are elaborated.
_BENIGN_STEM_WORDS_RE = re.compile(r"(?<![A-Za-z0-9_'!?])elab_as_elim(?![A-Za-z0-9_'!?])")
# A tactic configuration is a term that Lean evaluates. One that holds a function or a `do`
# block can carry code (`solve_by_elim (config := { discharge := fun g => do ... })`).
_CONFIG_RE = re.compile(r"(?<![A-Za-z0-9_'!?])config\s*:=")
_CONFIG_CODE_RE = re.compile(r"(?<![A-Za-z0-9_'!?])(?:fun|do)(?![A-Za-z0-9_'!?])|λ|←|<-|=>|↦")
# Aesop's `tactic` rule builder runs a tactic the file can define: `(add safe tactic t)`,
# `@[aesop norm tactic]`.
_AESOP_TACTIC_RE = re.compile(r"(?<![A-Za-z0-9_'!?])(?:safe|unsafe|norm)(?![A-Za-z0-9_'!?])[^\n)\]]*?"
                              r"(?<![A-Za-z0-9_'!?])tactic(?![A-Za-z0-9_'!?])")


def _hash_command(name):
    """The command Lean reads at `#name...`: the longest known command name that `name` starts with."""
    for known in _HASH_KNOWN_LONGEST_FIRST:
        if name.startswith(known):
            return known
    return None
_OPTION_RE = re.compile(r"(?<![A-Za-z0-9_'!?])set_option\s+([^\s()]+)")
_ATTR_OPEN_RE = re.compile(r"@\[|(?<![A-Za-z0-9_'!?])attribute\s*\[|\(\s*attr\s*:=")
_ATTR_NAME_RE = re.compile(r"^(?:(?:local|scoped)\s+)?-?\s*«?([A-Za-z_][A-Za-z0-9_.]*)»?")
_NATIVE_FLAG_RE = re.compile(r"\+\s*native(?![A-Za-z0-9_'!?])")


def _attribute_names(code):
    """(offset, name) for every attribute named in `@[...]`, `attribute [...]` and `(attr := ...)`.

    The name is None for an entry this simple reader cannot name.
    """
    found = []
    for m in _ATTR_OPEN_RE.finditer(code):
        depth, k, start = 1, m.end(), m.end()
        while k < len(code) and depth:
            if code[k] in "[(":
                depth += 1
            elif code[k] in "])":
                depth -= 1
            elif code[k] == "," and depth == 1:
                found.append((start, code[start:k]))
                start = k + 1
            k += 1
        found.append((start, code[start:max(start, k - 1)]))
    out = []
    for off, text in found:
        if not text.strip():
            continue
        am = _ATTR_NAME_RE.match(text.strip())
        out.append((off, am.group(1) if am else None))
    return out


def scan_source(label, src, skip=(), proof=False):
    """Best-effort scan of one file. `skip` names tokens that are expected in this file.

    Returns a list of hits {file, line, token, category}. `proof` adds the checks that only make
    sense for a submitted proof file (its header).
    """
    code, problems = lex_lean(src)
    hits = []
    seen = set()

    def hit(line, token, category):
        if token in skip or (line, token) in seen:
            return
        seen.add((line, token))
        hits.append({"file": label, "line": line, "token": token, "category": category})

    for line, what in problems:
        hit(line, "unclear lexing: " + what, "parse")
    for lineno, line in enumerate(code.split("\n"), 1):
        for cat, tok, pat in _WORD_PATTERNS:
            if pat.search(line):
                hit(lineno, tok, cat)
        stem_line = _BENIGN_STEM_WORDS_RE.sub(" ", line)
        for tok, pat in _STEM_PATTERNS:
            if pat.search(stem_line):
                hit(lineno, tok, "elaborator")
        if _AESOP_TACTIC_RE.search(line):
            hit(lineno, "aesop tactic rule", "environment")
        if _UNSAFE_RE.search(_AESOP_UNSAFE_RE.sub("", line)):
            hit(lineno, "unsafe", "unsafe")
        elif _AESOP_UNSAFE_RE.search(line):
            hit(lineno, "unsafe", "aesop-rule-phase")
        for m in _REGISTER_RE.finditer(line):
            hit(lineno, m.group(0), "elaborator")
        for m in _HASH_RE.finditer(line):
            known = _hash_command(m.group(1))
            if known and known not in HASH_COMMANDS_OK:
                hit(lineno, "#" + known, "environment")
        for m in _HASH_COMMAND_RE.finditer(line):
            if _hash_command(m.group(1)) is None:
                hit(lineno, "#" + m.group(1), "environment")
        if _NATIVE_FLAG_RE.search(line):
            hit(lineno, "+native", "native")

    def line_of(offset):
        return code.count("\n", 0, offset) + 1

    for m in _OPTION_RE.finditer(code):
        head = m.group(1).split(".")[0]
        if head in OPTION_KERNEL_DEBUG:
            hit(line_of(m.start()), "set_option " + m.group(1), "option-kernel-debug")
        elif head not in OPTION_OK:
            hit(line_of(m.start()), "set_option " + m.group(1), "option-unlisted")
    for m in _CONFIG_RE.finditer(code):
        depth, k = 0, m.end()
        while k < len(code) and depth >= 0:
            if code[k] in "([{⟨":
                depth += 1
            elif code[k] in ")]}⟩":
                depth -= 1
            k += 1
        if _CONFIG_CODE_RE.search(code[m.end():k]):
            hit(line_of(m.start()), "config with code", "environment")
    for off, name in _attribute_names(code):
        if name is None:
            hit(line_of(off), "attribute (unreadable)", "attribute")
        elif name in ATTR_DENY or name.startswith("builtin_"):
            hit(line_of(off), "attribute " + name, "attribute")
        elif name not in ATTR_OK:
            hit(line_of(off), "attribute " + name, "attribute-unlisted")
    if proof:
        first = re.match(r"\s*([A-Za-z_]+)", code)
        if first and first.group(1) in ("module", "prelude"):
            hit(line_of(first.start(1)), "header " + first.group(1), "header")
    hits.sort(key=lambda h: (h["line"], h["token"]))
    return hits


def exec_hits(hits, label="proof"):
    """The hits that mean the proof would run code while it is compiled."""
    return [h for h in hits if h["file"] == label and h["category"] in EXEC_CATEGORIES]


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


def run_step(name, cmd, cwd, env, timeout_s, log, steps, deadline, shown=None, sandbox=None):
    """Run one command in its own process group, with a timeout. Returns (exit code, output).

    `sandbox` is None or {root, out, tmp, ro}: the command then runs in a root of its own that
    holds read-only binds of the system directories and of the paths in `ro`, with `out` and
    `tmp` writable, and without network (see SANDBOX_SH).
    """
    left = deadline - time.time()
    timeout_s = max(1, min(timeout_s, left))
    if shown is None:
        shown = " ".join(os.path.basename(cmd[0]) if i == 0 else c for i, c in enumerate(cmd))
    say("%s: %s (timeout %d min%s)" % (name, shown, timeout_s // 60, ", sandboxed" if sandbox else ""))
    log.write("\n===== %s: %s =====\n" % (name, shown))
    real = sandbox_wrap(cmd, sandbox, cwd) if sandbox else cmd
    t0 = time.time()
    out_path = log.path + "." + name
    timed_out = False
    with open(out_path, "w", encoding="utf-8", errors="replace") as out:
        try:
            p = subprocess.Popen(real, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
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
                  "sandboxed": bool(sandbox), "duration_s": round(time.time() - t0, 1)})
    return rc, output


def sandbox_wrap(cmd, box, cwd):
    """The command line that runs `cmd` in the sandbox. box: {root, out, tmp, ro}."""
    return (["unshare", "--user", "--map-root-user", "--mount", "--net", "--pid", "--ipc", "--uts",
             "--cgroup", "--fork", "--kill-child", "sh", "-c", SANDBOX_SH, "sh",
             box["root"], box["out"], box["tmp"], cwd]
            + list(SANDBOX_SYSTEM_DIRS) + list(box["ro"]) + ["--"] + list(cmd))


def sandbox_env(env, tmp_dir):
    """The environment of a sandboxed step: no home directory, a temp directory of its own."""
    env = dict(env)
    env["HOME"] = tmp_dir
    env["TMPDIR"] = tmp_dir
    sysroot = env.get("LEAN_SYSROOT")
    env["PATH"] = os.pathsep.join(([os.path.join(sysroot, "bin")] if sysroot else [])
                                  + ["/usr/sbin", "/usr/bin", "/sbin", "/bin"])
    return env


def sandbox_probe(ctx, out_dir, tmp_dir, ro):
    """Return (kind, note). kind is "userns" when the sandbox works on this machine, else "none"."""
    if platform.system() != "Linux" or not shutil.which("unshare"):
        return "none", "no user-namespace sandbox on this system"
    canary = os.path.join(os.path.expanduser("~"), ".config", "verify-grid", "machine-id")
    if not os.path.isfile(canary):
        return "none", "sandbox probe has no file in the home directory to test with"
    box = {"root": ctx.sandbox_root, "out": out_dir, "tmp": tmp_dir, "ro": ro}
    cmd = sandbox_wrap(["sh", "-c", SANDBOX_PROBE_SH, "sh", canary, out_dir, ctx.lean], box, ctx.src)
    try:
        p = subprocess.run(cmd, cwd=ctx.src, env=sandbox_env(ctx.lean_env, tmp_dir), stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "none", "sandbox probe did not run (%s)" % type(e).__name__
    try:
        os.remove(os.path.join(out_dir, ".verify-grid-probe"))
    except OSError:
        pass
    if p.returncode != 0:
        return "none", "sandbox probe failed (exit %d)" % p.returncode
    return "userns", ("own root with read-only binds of the system directories, the toolchain and the work "
                      "directory; the step's output and temp directories writable; no home directory, "
                      "no /run, no /mnt, no network")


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


class Ctx:
    """What one run carries around: directories, the log, the steps and the time limit."""

    def __init__(self, work, src, max_hours, timeouts):
        self.work = work
        self.src = src
        self.tmp = os.path.join(work, "tmp")
        os.makedirs(self.tmp, exist_ok=True)
        self.env = child_env(self.tmp)
        self.pairs = [(os.path.realpath(work), "<work>"), (work, "<work>"),
                      (os.path.realpath(src), "<project>"), (os.path.expanduser("~"), "~")]
        self.log = Log(os.path.join(work, "run.log"), self.pairs)
        self.steps = []
        self.t0 = time.time()
        self.deadline = self.t0 + (max_hours * 3600 if max_hours is not None else 24 * 3600)
        self.limits = dict({"cache_min": 45, "build_min": 60, "proof_min": 60, "check_min": 20,
                            "audit_min": 20, "replay_min": 240}, **(timeouts or {}))
        self.lean_env = None
        self.lean = None
        self.sysroot = None
        # the mount point of the sandbox root; next to the work directory, never inside it
        self.sandbox_root = work.rstrip(os.sep) + ".root"
        self.sandbox_ro = None  # set when the sandbox works: the read-only paths every step gets

    def box(self, out_dir, tmp_dir):
        """Sandbox settings for one step, or None when there is no sandbox."""
        if self.sandbox_ro is None:
            return None
        return {"root": self.sandbox_root, "out": out_dir, "tmp": tmp_dir, "ro": self.sandbox_ro}

    def step(self, name, cmd, minutes, cwd=None, env=None, shown=None, sandbox=None):
        env = env or self.env
        if sandbox:
            env = sandbox_env(env, sandbox["tmp"])
        return run_step(name, cmd, cwd or self.src, env, minutes * 60, self.log,
                        self.steps, self.deadline, shown=shown, sandbox=sandbox)

    def quiet(self, cmd, cwd=None, timeout=120):
        """Run a short command whose output must not go into the stored log."""
        try:
            p = subprocess.run(cmd, cwd=cwd or self.src, env=self.env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,
                               universal_newlines=True)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise TaskError("cannot run %s: %s" % (os.path.basename(cmd[0]), e))
        return p.returncode, p.stdout


def new_result(task_id, task_type, task_hash, machine, toolchain):
    return {
        "schema": RESULT_SCHEMA,
        "runner_version": RUNNER_VERSION,
        "task_id": task_id,
        "task_type": task_type,
        "task_sha256": task_hash,
        "machine": machine,
        "started_at": now_iso(),
        "toolchain": {"pinned": toolchain, "lean_version": None},
        "pins": {},
        "inputs_verified": {"workspace_commit": None, "files": []},
        "steps": [],
        "scan": {"files_scanned": 0, "hits": []},
        "sandbox": {"kind": "none", "note": "not reached"},
        "axioms": {},
        "audit": None,
        "kernel_replay": {"ran": False, "ok": False, "runs": []},
        "integrity": {"checked": False, "changed": []},
        "flags": [],
        "exit_code": None,
        "verdict": "error",
        "reasons": [],
    }


def fetch_workspace(ctx, ws, result):
    """Fetch one commit of the pinned repository: no history, no hooks, no submodules."""
    git = tool_path("git")
    gitc = [git, "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never",
            "-c", "advice.detachedHead=false"]
    for name, cmd in (
            ("git-init", gitc + ["init", "-q", "."]),
            ("git-fetch", gitc + ["fetch", "-q", "--depth", "1", check_url(ws["repo"]), ws["commit"]]),
            ("git-checkout", gitc + ["checkout", "-q", "--detach", "FETCH_HEAD"])):
        rc, _ = ctx.step(name, cmd, 20)
        if rc != 0:
            raise TaskError("%s failed (exit %d)" % (name, rc))
    _, head = ctx.quiet(gitc + ["rev-parse", "HEAD"])
    head = head.strip()
    if head != ws["commit"]:
        raise TaskError("workspace is at %s, expected %s" % (head, ws["commit"]))
    result["inputs_verified"]["workspace_commit"] = head


def lake_environment(ctx, lake):
    """Ask lake once for the environment it gives `lean`; later steps start `lean` directly.

    The output is not logged: it holds PATH, which can name directories outside the scrub list.
    """
    rc, out = ctx.quiet([lake, "env", "printenv"], timeout=30 * 60)
    ctx.steps.append({"name": "lake-env", "cmd": "lake env printenv (output not stored)", "exit_code": rc,
                      "timed_out": False, "sandboxed": False, "duration_s": 0.0})
    if rc != 0:
        raise TaskError("lake env failed (exit %d)" % rc)
    env = dict(ctx.env)
    for line in out.split("\n"):
        k, sep, v = line.partition("=")
        if sep and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
            env[k] = v
    sysroot = env.get("LEAN_SYSROOT", "")
    lean = os.path.join(sysroot, "bin", "lean")
    if not sysroot or not os.path.isfile(lean):
        raise TaskError("lake env did not name a usable Lean sysroot")
    ctx.lean_env, ctx.lean, ctx.sysroot = env, lean, sysroot
    return env


def with_lean_path(env, extra):
    env = dict(env)
    env["LEAN_PATH"] = os.pathsep.join([p for p in (env.get("LEAN_PATH", ""), extra) if p])
    return env


# ---------------------------------------------------------------- pins

def read_manifest(src):
    """(sha256, packages) from the workspace's resolved manifest, or (None, []) without one."""
    path = os.path.join(src, MANIFEST_FILE)
    if not os.path.isfile(path):
        return None, []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        pkgs = [{"name": str(p.get("name")), "rev": p.get("rev"), "input_rev": p.get("inputRev"),
                 "url": p.get("url")} for p in data.get("packages") or [] if isinstance(p, dict)]
    except (OSError, ValueError, AttributeError):
        return sha256_file(path), []
    return sha256_file(path), sorted(pkgs, key=lambda p: p["name"])


def record_pins(ctx, result, toolchain_source, mathlib_source, note=None):
    """Record the toolchain and the Mathlib commit this run really used, and where they came from.

    Sources: "source-file" (a file in the checked source pins it), "source-header" (the source
    only names it in a comment) or "runner" (the source does not say; whoever set up the run
    chose). Any "runner" sets the flag `pins_chosen_by_runner`.
    """
    manifest_sha, pkgs = read_manifest(ctx.src)
    mathlib = next((p for p in pkgs if p["name"].lower() == "mathlib"), None)
    checkout = None
    mdir = os.path.join(ctx.src, ".lake", "packages", "mathlib")
    git = tool_path("git")
    if git and os.path.isdir(mdir):
        rc, out = ctx.quiet([git, "-c", "safe.directory=*", "-C", mdir, "rev-parse", "HEAD"])
        checkout = out.strip() if rc == 0 and COMMIT_RE.match(out.strip()) else None
    pins = {
        "toolchain": _read(os.path.join(ctx.src, TOOLCHAIN_FILE)).strip() or None,
        "lean_version": result["toolchain"]["lean_version"],
        "toolchain_source": toolchain_source,
        "mathlib_commit": checkout or (mathlib or {}).get("rev"),
        "mathlib_commit_manifest": (mathlib or {}).get("rev"),
        "mathlib_commit_checkout": checkout,
        "mathlib_source": mathlib_source if (mathlib or checkout) else "not-used",
        "manifest_sha256": manifest_sha,
        "packages": pkgs,
        "chosen_by_runner": "runner" in (toolchain_source, mathlib_source if (mathlib or checkout) else ""),
    }
    if note:
        pins["note"] = note
    result["pins"] = pins
    if pins["chosen_by_runner"]:
        add_flag(result, "pins_chosen_by_runner")
    if mathlib and checkout and mathlib.get("rev") != checkout:
        return "Mathlib checkout %s differs from the manifest (%s)" % (checkout, mathlib.get("rev"))
    return None


def add_flag(result, flag):
    if flag not in result["flags"]:
        result["flags"].append(flag)
        result["flags"].sort()


# ---------------------------------------------------------------- integrity

def snapshot(root, hashed=()):
    """{relative path: fingerprint} for every file under `root` (git data left out).

    Files named in `hashed` (relative paths or directories) are fingerprinted by sha256, the rest
    by size and modification time, which is cheap and catches plain edits only.
    """
    snap = {}
    hashed = tuple(h.rstrip("/") for h in hashed)
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root)
            try:
                if any(rel == h or rel.startswith(h + os.sep) for h in hashed):
                    snap[rel] = sha256_file(path)
                else:
                    st = os.lstat(path)
                    snap[rel] = "%d:%d" % (st.st_size, st.st_mtime_ns)
            except OSError:
                snap[rel] = "unreadable"
    return snap


def snapshot_diff(before, after, limit=20):
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    return changed[:limit], len(changed)


# ---------------------------------------------------------------- kernel replay and audit

def find_checker(ctx, toolchain, lake):
    """The kernel replay tool for this toolchain: {tool, source, path, sha256, ...}.

    Lean ships `leanchecker` with the toolchain since v4.28. For an older toolchain the runner
    builds lean4checker from its own repository at the tag of the same Lean version.
    """
    path = os.path.join(ctx.sysroot, "bin", "leanchecker")
    if os.path.isfile(path):
        return {"tool": "leanchecker", "source": "toolchain", "path": path, "sha256": sha256_file(path)}
    tag = toolchain.rsplit(":", 1)[-1]
    if not VERSION_TAG_RE.match(tag):
        raise TaskError("no kernel replay tool for toolchain %s" % toolchain)
    cache = os.path.join(os.path.expanduser("~"), ".cache", "verify-grid", "lean4checker", tag)
    binary = os.path.join(cache, ".lake", "build", "bin", "lean4checker")
    git = tool_path("git")
    gitc = [git, "-c", "core.hooksPath=/dev/null", "-c", "advice.detachedHead=false"]
    if not os.path.isfile(binary):
        shutil.rmtree(cache, ignore_errors=True)
        os.makedirs(cache)
        for name, cmd in (
                ("checker-init", gitc + ["init", "-q", "."]),
                ("checker-fetch", gitc + ["fetch", "-q", "--depth", "1", CHECKER_REPO, "refs/tags/" + tag]),
                ("checker-checkout", gitc + ["checkout", "-q", "--detach", "FETCH_HEAD"])):
            rc, _ = ctx.step(name, cmd, 20, cwd=cache)
            if rc != 0:
                raise TaskError("could not fetch lean4checker %s (%s, exit %d)" % (tag, name, rc))
        have = _read(os.path.join(cache, TOOLCHAIN_FILE)).strip()
        if have != toolchain:
            raise TaskError("lean4checker %s is for toolchain %r, task uses %r" % (tag, have, toolchain))
        rc, _ = ctx.step("checker-build", [lake, "build", "lean4checker"], 30, cwd=cache)
        if rc != 0 or not os.path.isfile(binary):
            raise TaskError("could not build lean4checker %s (exit %d)" % (tag, rc))
        with open(os.path.join(cache, "verify-grid-built.json"), "w", encoding="utf-8") as f:
            json.dump({"sha256": sha256_file(binary), "toolchain": toolchain}, f)
    # A reused build must still be the one this runner made, for this toolchain. This catches a
    # damaged or swapped file by accident; the cache is trusted like the toolchain under ~/.elan.
    try:
        with open(os.path.join(cache, "verify-grid-built.json"), encoding="utf-8") as f:
            built = json.load(f)
    except (OSError, ValueError):
        built = {}
    if (built.get("sha256") != sha256_file(binary) or built.get("toolchain") != toolchain
            or _read(os.path.join(cache, TOOLCHAIN_FILE)).strip() != toolchain):
        raise TaskError("the cached lean4checker build for %s does not match its record; delete %s" % (tag, cache))
    _, head = ctx.quiet(gitc + ["-C", cache, "rev-parse", "HEAD"])
    return {"tool": "lean4checker", "source": "built from %s at tag %s" % (CHECKER_REPO, tag),
            "commit": head.strip(), "path": binary, "sha256": sha256_file(binary)}


def kernel_replay(ctx, result, checker, env, fresh_modules, plain_modules=(), sandbox=None):
    """Replay modules in the Lean kernel. Returns the reasons it gives for a `fail`.

    `fresh_modules` are replayed with `--fresh`: every declaration they depend on, imports
    included, is checked again from an empty environment. `plain_modules` are replayed on top of
    their imports (their own declarations only), which is quick.
    """
    reasons = []
    scope = "fresh" if fresh_modules else "own-modules"
    kr = {"ran": True, "ok": True, "scope": scope,
          "scope_note": ("every declaration the modules depend on, imports included, is re-checked from an "
                         "empty environment" if scope == "fresh" else
                         "only the declarations of the named modules are re-checked, on top of their imports; "
                         "the compiled files of Mathlib and the other imported libraries are trusted"),
          "tool": checker["tool"], "tool_source": checker["source"],
          "tool_sha256": checker["sha256"], "runs": []}
    if checker.get("commit"):
        kr["tool_commit"] = checker["commit"]
    result["kernel_replay"] = kr
    if scope != "fresh":
        add_flag(result, "replay_trusts_imports")
    jobs = [("fresh", [m]) for m in fresh_modules]
    if plain_modules:
        jobs.append(("on-imports", list(plain_modules)))
    if not jobs:
        kr["ok"] = False
        return ["kernel replay did not run: the task names no module to replay"]
    for idx, (mode, mods) in enumerate(jobs):
        name = "kernel-replay" if idx == 0 else "kernel-replay-%d" % (idx + 1)
        cmd = [checker["path"]] + (["--fresh"] if mode == "fresh" else []) + mods
        rc, out = ctx.step(name, cmd, ctx.limits["replay_min"], env=env, sandbox=sandbox)
        timed_out = ctx.steps[-1]["timed_out"]
        ok = rc == 0 and not timed_out
        kr["runs"].append({"mode": mode, "modules": mods, "exit_code": rc, "timed_out": timed_out,
                           "ok": ok, "duration_s": ctx.steps[-1]["duration_s"]})
        if timed_out:
            reasons.append("kernel replay timed out (%s)" % ", ".join(mods))
        elif not ok:
            reasons.append("kernel replay failed (%s)" % ", ".join(mods))
    kr["ok"] = bool(kr["runs"]) and all(r["ok"] for r in kr["runs"])
    kr["duration_s"] = round(sum(r["duration_s"] for r in kr["runs"]), 1)
    return reasons


_GUARD_NAME = r"(?:_root_\.)?([^\s()]+)"
GUARD_FORMS = (
    (re.compile(r"^example : type_of%% @%s := %s$" % (_GUARD_NAME, _GUARD_NAME)), "plain"),
    (re.compile(r"^example : ¬ \(type_of%% @%s\) := %s$" % (_GUARD_NAME, _GUARD_NAME)), "neg"),
    (re.compile(r"^example : %s = %s → type_of%% @%s := %s$" % ((_GUARD_NAME,) * 4)), "eq"),
)


def guard_args(guard):
    """Audit arguments that restate a guard line, or [] when the line has another form."""
    for pat, form in GUARD_FORMS:
        m = pat.match((guard or "").strip())
        if not m or not all(NAME_RE.match(g) for g in m.groups()):
            continue
        if form == "eq":
            a, b, stmt, proof = m.groups()
            return ["--guard-statement", stmt, "--guard-proof", proof, "--guard-eq", a, b]
        stmt, proof = m.groups()
        return ["--guard-statement", stmt, "--guard-proof", proof] + (["--guard-neg"] if form == "neg" else [])
    return []


def run_audit(ctx, result, env, modules, proof_module, targets, placeholders, guard, sandbox=None):
    """Start the audit program in its own process. Returns its report, or None if it failed."""
    adir = os.path.join(ctx.work, "audit")
    os.makedirs(adir, exist_ok=True)
    path = os.path.join(adir, AUDIT_FILE)
    shutil.copyfile(AUDIT_SOURCE, path)
    nonce = "VGAUDIT-" + secrets.token_hex(12)
    cmd = [ctx.lean, "--run", path, "--nonce", nonce]
    for m in modules:
        cmd += ["--module", m]
    if proof_module:
        cmd += ["--module", proof_module, "--proof-module", proof_module]
    for d in targets:
        cmd += ["--target", d]
    for d in placeholders:
        cmd += ["--skip", d]
    cmd += guard_args(guard)
    shown = "lean --run %s %s" % (AUDIT_FILE, " ".join(a for a in cmd[5:]))
    rc, out = ctx.step("audit", cmd, ctx.limits["audit_min"], env=env, shown=shown, sandbox=sandbox)
    report = None
    lines = [l for l in out.split("\n") if l.startswith(nonce + " ")]
    if rc == 0 and len(lines) == 1:
        try:
            report = json.loads(lines[0][len(nonce) + 1:])
        except ValueError:
            report = None
    if not isinstance(report, dict) or report.get("schema") != "verify-grid-audit/0":
        report = None
    if report:
        # the audit sorts names the way Lean does; the runner compares and stores them sorted as text
        for key in ("axioms", "axioms_placeholder_skipped"):
            if isinstance(report.get(key), dict):
                report[key] = {d: sorted(v) if isinstance(v, list) else v for d, v in report[key].items()}
    result["audit"] = report
    result["audit_program_sha256"] = sha256_file(path)
    return report


# Environment extensions that hold parser tables, macros, elaborators, initializers, attribute
# handlers and compiler overrides. A proof module that adds entries to one of them changes how a
# file that imports it is read or what runs when it is loaded. Matched on the extension's name,
# because the exact names differ between Lean versions.
EXTENSION_DENY_RE = re.compile(
    r"parserExt|macroAttribute|[Ee]labAttribute|[iI]nitAttr|[uU]nexpander|[dD]elab|[pP]arenthesizer"
    r"|[fF]ormatter|attributeExtension|[sS]improc|implementedBy|externAttr|exportAttr|CSimp|csimp"
    r"|[cC]odeAction|[wW]idget|metaExt")


def _short(names, limit=5):
    names = list(names)
    return ", ".join(names[:limit]) + (" (and %d more)" % (len(names) - limit) if len(names) > limit else "")


def judge(targets, check_axioms, audit, allowed, placeholders, proof_module, guard, target_modules=None):
    """Turn the two axiom reports into reasons and flags. Pure: no files, no processes.

    `check_axioms` is what the check file printed (`#print axioms`); `audit` is the audit
    program's report (or None). `target_modules` are the modules a target may be declared in (the
    proof module for a claimed solve, the checked modules otherwise).
    Returns (reasons, flags, placeholder_used).
    """
    if target_modules is None:
        target_modules = [proof_module] if proof_module else []
    reasons, flags = [], []
    allowed = set(allowed)
    placeholder_used = False
    if audit is None:
        reasons.append("audit failed")
    plain = (audit or {}).get("axioms") or {}
    skipped = (audit or {}).get("axioms_placeholder_skipped") or {}
    ph = (audit or {}).get("placeholders") or {}
    ph_problem = None
    for p in placeholders:
        info = ph.get(p)
        if audit is None:
            break
        if not isinstance(info, dict):
            ph_problem = "catalog placeholder %s is not declared" % p
        elif proof_module and info.get("module") == proof_module:
            ph_problem = "catalog placeholder %s is declared by the proof file" % p
        elif info.get("module") is None:
            ph_problem = "catalog placeholder %s has no known module" % p
        elif info.get("kind") not in ("def", "opaque"):
            ph_problem = "catalog placeholder %s is a %s, not a definition" % (p, info.get("kind"))
        elif "sorryAx" not in (info.get("axioms") or []):
            ph_problem = "catalog placeholder %s is not a `sorry` upstream" % p
        if ph_problem:
            reasons.append(ph_problem)
            break
    for d in sorted(targets):
        ax = check_axioms.get(d)
        if ax is None:
            reasons.append("no single axiom report for %s" % d)
            continue
        if audit is not None and not (isinstance(plain.get(d), list) and sorted(plain[d]) == sorted(ax)):
            reasons.append("axiom reports differ for %s (check file and audit)" % d)
            continue
        sk = skipped.get(d)
        if audit is not None and placeholders and not (isinstance(sk, list) and set(sk) <= set(ax)):
            # skipping a value can only remove axioms from the report
            reasons.append("the placeholder-skipped axiom report for %s is not part of the plain report" % d)
            continue
        extra = set(ax) - allowed
        if not extra:
            continue
        if (placeholders and not ph_problem and audit is not None and extra == {"sorryAx"}
                and isinstance(sk, list) and not (set(sk) - allowed)):
            placeholder_used = True
            continue
        reasons.append("%s uses other axioms: %s" % (d, ", ".join(sorted(extra))))
    if audit is not None:
        fp = audit.get("proof_module")
        if proof_module:
            if not isinstance(fp, dict) or fp.get("error"):
                reasons.append("audit could not read the proof module")
            else:
                if fp.get("meta_typed"):
                    reasons.append("proof file declares elaborator, parser, macro, attribute or IO "
                                   "constants: %s" % _short(fp["meta_typed"]))
                if fp.get("axioms_declared"):
                    reasons.append("proof file declares axioms: %s" % _short(fp["axioms_declared"]))
                bad = sorted(n for n in (fp.get("extension_entries") or {}) if EXTENSION_DENY_RE.search(n))
                if bad:
                    reasons.append("proof file adds entries to parser, macro, elaborator, initializer or "
                                   "attribute tables: %s" % _short(bad))
        for d in sorted(targets):
            info = (audit.get("targets") or {}).get(d)
            if not isinstance(info, dict):
                continue  # no such declaration: already reported through the missing axiom report
            if info.get("module") not in target_modules:
                reasons.append("%s is not declared by %s" % (
                    d, "the proof file" if proof_module else "the checked module"))
            if info.get("unsafe"):
                reasons.append("%s is marked unsafe" % d)
            if info.get("kind") not in ("theorem", "def"):
                reasons.append("%s is a %s, not a theorem or definition" % (d, info.get("kind")))
        g = (audit.get("guard_kernel") or {}).get("status")
        if guard and g == "mismatch":
            reasons.append("kernel guard check failed: %s" % (audit["guard_kernel"].get("detail") or "mismatch"))
        elif guard and g != "ok":
            flags.append("guard_not_rechecked_by_kernel")
    if placeholder_used:
        flags.append("catalog_placeholder")
    return reasons, flags, placeholder_used


def check_and_replay(ctx, result, reasons, spec):
    """The shared tail of a run: check file, audit, kernel replay, verdict inputs.

    spec: modules (imported by the check file), proof (bool), targets, guard, placeholders,
    allowed, sandbox (bool), env (for lean), checker, fresh, plain.
    """
    cdir = os.path.join(ctx.work, "check")
    ctmp = os.path.join(ctx.work, "check-tmp")
    scratch = os.path.join(ctx.work, "scratch")
    for d in (cdir, ctmp, scratch):
        os.makedirs(d, exist_ok=True)
    body = "".join("import %s\n" % mod for mod in spec["modules"])
    if spec["proof"]:
        body += "import %s\n" % PROOF_MODULE
    if spec["guard"]:
        body += "\n" + spec["guard"] + "\n"
    body += "".join("\n#print axioms %s\n" % d for d in spec["targets"])
    check_path = os.path.join(cdir, CHECK_FILE)
    with open(check_path, "w", encoding="utf-8", newline="\n") as out:
        out.write(body)
    sandbox = ctx.box(cdir, ctmp) if spec["sandbox"] else None
    rc, check_out = ctx.step("check", [ctx.lean, check_path], ctx.limits["check_min"],
                             env=dict(spec["env"], TMPDIR=ctmp), shown="lean " + CHECK_FILE, sandbox=sandbox)
    result["exit_code"] = rc
    if ctx.steps[-1]["timed_out"]:
        reasons.append("check timed out")
    elif rc != 0:
        reasons.append("check failed (guard or axiom report)")
    elif ERROR_LINE_RE.search(check_out):
        reasons.append("check reported errors")
    result["axioms"] = parse_axioms(check_out, spec["targets"])
    proof_module = PROOF_MODULE if spec["proof"] else None
    # The audit and the replay never run the proof's code, but they do load a compiled file that
    # the proof step wrote, so they get the same read-only, no-network sandbox with a scratch
    # directory of their own.
    later = ctx.box(scratch, scratch) if spec["sandbox"] else None
    later_env = dict(spec["env"], TMPDIR=scratch)
    audit = run_audit(ctx, result, later_env, spec["modules"], proof_module, spec["targets"],
                      spec["placeholders"], spec["guard"], sandbox=later)
    more, flags, _ = judge(spec["targets"], result["axioms"], audit, spec["allowed"],
                           spec["placeholders"], proof_module, spec["guard"], spec["target_modules"])
    reasons.extend(more)
    for f in flags:
        add_flag(result, f)
    reasons.extend(kernel_replay(ctx, result, spec["checker"], later_env, spec["fresh"], spec["plain"],
                                 sandbox=later))
    return check_out


def finish(ctx, result, reasons, check_out, expected):
    """Verdict, scrubbed log and the fields every result carries."""
    kr = result.get("kernel_replay") or {}
    if result["verdict"] != "error" and not reasons:
        # A pass needs every layer to have run. This is a second lock on top of the step logic.
        if not (kr.get("ran") and kr.get("ok") and kr.get("runs")):
            reasons.append("kernel replay did not run")
        if not isinstance(result.get("audit"), dict):
            reasons.append("audit did not run")
    if not result.get("pins"):
        # The run stopped before the pins were resolved: record what is known.
        result["pins"] = {
            "toolchain": _read(os.path.join(ctx.src, TOOLCHAIN_FILE)).strip() or None,
            "lean_version": result["toolchain"]["lean_version"], "toolchain_source": None,
            "mathlib_commit": None, "mathlib_source": None, "manifest_sha256": None, "packages": [],
            "chosen_by_runner": None, "note": "the run stopped before the pins were resolved"}
    if result["verdict"] != "error":
        if reasons:
            result["verdict"] = "fail"
        elif "catalog_placeholder" in result["flags"]:
            result["verdict"] = PASS_PLACEHOLDER
        else:
            result["verdict"] = PASS
    ctx.log.close()
    text = ctx.log.scrubbed()
    result["steps"] = ctx.steps
    result["reasons"] = [scrub(r, ctx.pairs) for r in reasons]
    result["duration_s"] = round(time.time() - ctx.t0, 1)
    result["log_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    result["log_tail"] = text[-LOG_TAIL_CHARS:]
    result["check_output_sha256"] = hashlib.sha256(scrub(check_out, ctx.pairs).encode("utf-8")).hexdigest()
    result["expected_verdict"] = expected
    result["matches_expected"] = result["verdict"] == expected
    try:
        os.rmdir(ctx.sandbox_root)
    except OSError:
        pass
    return result


def execute(task, work, args, machine, fetch_ws=fetch_workspace, fetch=fetch_file):
    """Fetch, build and check one task inside `work`. Returns the result dictionary."""
    inp = task["inputs"]
    ws = inp["workspace"]
    work = os.path.realpath(work)  # the sandbox needs one spelling of every path
    src = os.path.join(work, "src")
    os.makedirs(src)
    ctx = Ctx(work, src, args.max_hours, task.get("timeouts"))
    lake = tool_path("lake")
    result = new_result(task["id"], task["type"], task_sha256(task), machine, ws["toolchain"])
    reasons = []
    check_out = ""
    result["verdict"] = "pending"
    try:
        # 1. The pinned workspace.
        fetch_ws(ctx, ws, result)
        for rel in (TOOLCHAIN_FILE, "lakefile.toml", MANIFEST_FILE, CHECK_FILE, PROOF_FILE):
            no_symlink(src, rel)
        pinned = _read(os.path.join(src, TOOLCHAIN_FILE)).strip()
        if pinned != ws["toolchain"]:
            raise TaskError("lean-toolchain is %r, task pins %r" % (pinned, ws["toolchain"]))
        # Pins come from the source when the fetched commit itself holds them.
        manifest_in_source = os.path.isfile(os.path.join(src, MANIFEST_FILE))

        # 2. Extra pinned files (proof, statements, reductions), each checked by git blob hash.
        proof_text = None
        scan_items = []
        for f in inp.get("files") or []:
            data = fetch(f["url"])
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
                               ("sorry",) if f["role"] == "statement" else (), f["role"] == "proof"))
        for rel in inp.get("scan_paths") or []:
            p = os.path.join(src, rel)
            if not os.path.realpath(p).startswith(os.path.realpath(src) + os.sep) or not os.path.isfile(p):
                raise TaskError("scan path missing in workspace: %s" % rel)
            scan_items.append((rel, _read(p), (), False))
        if inp.get("extra_libs"):
            lf = os.path.join(src, "lakefile.toml")
            if not os.path.isfile(lf):
                raise TaskError("extra_libs needs a lakefile.toml in the workspace")
            with open(lf, "a", encoding="utf-8", newline="\n") as out:
                for lib in inp["extra_libs"]:
                    out.write('\n[[lean_lib]]\nname = "%s"\nglobs = ["%s.+"]\n' % (lib, lib))

        # 3. Static scan of the checked sources (comments and plain strings removed).
        for label, text, skip, is_proof in scan_items:
            result["scan"]["hits"].extend(scan_source(label, text, skip, proof=is_proof))
        if proof_text is not None:
            # The proof is compiled by `lean` directly, so every workspace module it imports
            # must be one the task builds first. Anything else is a queue mistake, not a verdict.
            for mod in re.findall(r"(?<![A-Za-z0-9_'!?.])import\s+(?:all\s+)?(\S+)",
                                  strip_lean_comments(proof_text)):
                if mod not in (inp.get("build_modules") or []) and mod.split(".")[0] not in PREBUILT_ROOTS:
                    raise TaskError("proof imports %s, which the task does not build" % mod)
        result["scan"]["files_scanned"] = len(scan_items)
        runs_code = exec_hits(result["scan"]["hits"])

        # 4. Toolchain, Mathlib cache, imported modules.
        rc, out = ctx.step("lean-version", [lake, "env", "lean", "--version"], 30)
        if rc != 0:
            raise TaskError("lake could not set up the pinned toolchain (exit %d)" % rc)
        m = re.search(r"Lean \(version [^)]*\)", out)
        result["toolchain"]["lean_version"] = m.group(0) if m else None
        if inp.get("mathlib_cache", True):
            rc, _ = ctx.step("cache-get", [lake, "exe", "cache", "get"], ctx.limits["cache_min"])
            if rc != 0:
                raise TaskError("lake exe cache get failed (exit %d)" % rc)
        build_rc = 0
        if inp.get("build_modules"):
            build_rc, _ = ctx.step("build", [lake, "build"] + list(inp["build_modules"]), ctx.limits["build_min"])
            if build_rc != 0:
                reasons.append("build timed out" if ctx.steps[-1]["timed_out"] else "build failed")
        why = record_pins(ctx, result, "source-file", "source-file" if manifest_in_source else "runner",
                          None if manifest_in_source else "the fetched commit has no manifest; lake resolved the packages at run time")
        if why:
            reasons.append(why)
        result["exit_code"] = build_rc

        if build_rc == 0:
            lean_env = lake_environment(ctx, lake)
            proof_out = os.path.join(work, "proof-out")
            os.makedirs(proof_out)
            env = with_lean_path(lean_env, proof_out)
            # The replay tool is found (or, for an old toolchain, built) before any proof code can
            # run, and every later step gets a temp directory the proof step never saw.
            checker = find_checker(ctx, ws["toolchain"], lake)
            proof_tmp = os.path.join(work, "proof-tmp")
            os.makedirs(proof_tmp)
            os.makedirs(ctx.sandbox_root, exist_ok=True)
            ro = [os.path.realpath(ctx.sysroot), os.path.realpath(work)]
            if not os.path.realpath(checker["path"]).startswith(os.path.realpath(ctx.sysroot) + os.sep):
                ro.append(os.path.dirname(os.path.realpath(checker["path"])))
            kind, note = sandbox_probe(ctx, proof_out, proof_tmp, ro)
            if getattr(args, "no_sandbox", False):
                kind, note = "none", "turned off with --no-sandbox"
            result["sandbox"] = {"kind": kind, "note": note}
            sandboxed = kind == "userns"
            if sandboxed:
                ctx.sandbox_ro = ro
            if proof_text is not None and not sandboxed:
                add_flag(result, "proof_not_sandboxed")

            # 5. The proof is compiled on its own, to an .olean in a directory of its own. Its
            #    messages stay in the log and are never read for the verdict.
            proof_rc = 0
            if proof_text is not None and runs_code:
                proof_rc = 1
                result["exit_code"] = None
                reasons.append("proof not compiled: the scan found code that runs during compilation")
            elif proof_text is not None:
                with open(os.path.join(src, PROOF_FILE), "w", encoding="utf-8", newline="\n") as out:
                    out.write(proof_text)
                hashed = [PROOF_FILE, os.path.join(".lake", "build")] + [
                    f["dest"] for f in inp.get("files") or [] if f.get("dest")]
                before = snapshot(src, hashed)
                olean = os.path.join(proof_out, PROOF_MODULE + ".olean")
                proof_rc, proof_out_text = ctx.step(
                    "proof", [ctx.lean, "-o", olean, PROOF_FILE], ctx.limits["proof_min"],
                    env=dict(env, TMPDIR=proof_tmp), shown="lean -o %s.olean %s" % (PROOF_MODULE, PROOF_FILE),
                    sandbox=ctx.box(proof_out, proof_tmp))
                result["exit_code"] = proof_rc
                if ctx.steps[-1]["timed_out"]:
                    reasons.append("proof timed out")
                elif proof_rc != 0:
                    reasons.append("does not compile")
                elif ERROR_LINE_RE.search(proof_out_text):
                    proof_rc = 1
                    reasons.append("compiler reported errors")
                elif not os.path.isfile(olean):
                    proof_rc = 1
                    reasons.append("compiler wrote no .olean file")
                stray = sorted(n for n in os.listdir(proof_out)
                               if not n.startswith(PROOF_MODULE + ".")
                               or os.path.islink(os.path.join(proof_out, n))
                               or not os.path.isfile(os.path.join(proof_out, n)))
                if stray:
                    proof_rc = proof_rc or 1
                    reasons.append("proof step wrote unexpected files: %s" % _short(stray))
                proof_files = {n: sha256_file(os.path.join(proof_out, n)) for n in sorted(os.listdir(proof_out))}
                result["proof_olean_sha256"] = proof_files.get(PROOF_MODULE + ".olean")

            # 6. Check file, audit and kernel replay: three more processes, none of them the
            #    proof's own.
            if proof_rc == 0:
                spec = {
                    "modules": list(inp.get("build_modules") or []), "proof": proof_text is not None,
                    "targets": list(inp["target_decls"]), "guard": inp.get("guard"),
                    "placeholders": list(inp.get("catalog_placeholders") or []),
                    "allowed": (task.get("expected") or {}).get("axioms_subset_of") or DEFAULT_ALLOWED_AXIOMS,
                    "sandbox": sandboxed and proof_text is not None, "env": env,
                    "checker": checker,
                    "target_modules": [PROOF_MODULE] if proof_text is not None else list(inp.get("build_modules") or []),
                }
                own = ([PROOF_MODULE] if proof_text is not None else []) + list(inp.get("build_modules") or [])
                if getattr(args, "fresh_replay", False):
                    spec["fresh"] = own[:1] if proof_text is not None else own
                    spec["plain"] = own[1:] if proof_text is not None else []
                else:
                    spec["fresh"], spec["plain"] = [], own
                check_out = check_and_replay(ctx, result, reasons, spec)
                if proof_text is not None:
                    changed, total = snapshot_diff(before, snapshot(src, hashed))
                    now = {n: sha256_file(os.path.join(proof_out, n)) for n in sorted(os.listdir(proof_out))}
                    moved = sorted(os.path.join("proof-out", n) for n in set(now) | set(proof_files)
                                   if now.get(n) != proof_files.get(n))
                    changed, total = (changed + moved)[:20], total + len(moved)
                    result["integrity"] = {"checked": True, "changed": changed, "changed_count": total}
                    if total:
                        reasons.append("files in the work directory changed while the proof was compiled "
                                       "or checked: %s" % _short(changed))
        for tok in sorted({h["token"] for h in result["scan"]["hits"]}):
            reasons.append("scan found %s" % tok)
    except TaskError as e:
        result["verdict"] = "error"
        reasons.append(str(e))
        say("error: %s" % e)
    return finish(ctx, result, reasons, check_out, task["expected"]["verdict"])


def write_result(result, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = os.path.join(out_dir, "%s-%s.json" % (result["machine"]["id"], stamp))
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    kr = result.get("kernel_replay") or {}
    say("verdict: %s%s" % (result["verdict"],
                           " (" + "; ".join(result["reasons"]) + ")" if result["reasons"] else ""))
    say("kernel replay: %s" % ("not run" if not kr.get("ran") else "%s in %s s (scope: %s)" % (
        "passed" if kr.get("ok") else "FAILED", kr.get("duration_s"), kr.get("scope"))))
    say("flags: %s" % (", ".join(result["flags"]) or "none"))
    say("expected: %s, axioms: %s" % (result["expected_verdict"], json.dumps(result["axioms"])))
    say("result: %s" % out_path)
    return out_path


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
                   and r.get("schema") == RESULT_SCHEMA and r.get("task_sha256") == task_sha256(t)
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
    write_result(result, os.path.join(args.results_dir or RESULTS_DIR, chosen["id"]))
    return 0 if result["verdict"] != "error" else 1


# ---------------------------------------------------------------- local projects

def execute_local(args, work, machine):
    """Check a Lean project that is already on this machine. Nothing is fetched."""
    src = os.path.realpath(args.project)
    if not os.path.isfile(os.path.join(src, TOOLCHAIN_FILE)):
        raise SystemExit("%s has no %s" % (args.project, TOOLCHAIN_FILE))
    for name in [args.module] + list(args.target) + list(args.placeholder or []):
        if not NAME_RE.match(name):
            raise SystemExit("bad name: %s" % name)
    toolchain = _read(os.path.join(src, TOOLCHAIN_FILE)).strip()
    work = os.path.realpath(work)
    ctx = Ctx(work, src, args.max_hours, {"replay_min": args.replay_min} if args.replay_min else None)
    lake = tool_path("lake")
    spec_hash = hashlib.sha256(json.dumps(
        {"id": args.id, "module": args.module, "targets": args.target, "placeholders": args.placeholder or []},
        sort_keys=True).encode("utf-8")).hexdigest()
    result = new_result(args.id, "local_replay", spec_hash, machine, toolchain)
    result["sandbox"] = {"kind": "none", "note": "a local project is built by lake in place; no separate proof step"}
    reasons = []
    check_out = ""
    result["verdict"] = "pending"
    try:
        rel = args.source or (args.module.replace(".", os.sep) + ".lean")
        text_path = os.path.join(src, rel)
        if not os.path.isfile(text_path):
            raise TaskError("source file not found: %s" % rel)
        with open(text_path, "rb") as f:
            data = f.read()
        result["inputs_verified"]["files"].append({
            "path": rel, "role": "proof", "git_blob_sha1": git_blob_sha1(data),
            "sha256": hashlib.sha256(data).hexdigest()})
        result["scan"]["hits"] = scan_source(rel, data.decode("utf-8", errors="replace"), proof=True)
        result["scan"]["files_scanned"] = 1
        rc, out = ctx.step("lean-version", [lake, "env", "lean", "--version"], 30)
        if rc != 0:
            raise TaskError("lake could not set up the toolchain (exit %d)" % rc)
        m = re.search(r"Lean \(version [^)]*\)", out)
        result["toolchain"]["lean_version"] = m.group(0) if m else None
        build_rc, _ = ctx.step("build", [lake, "build", args.module], ctx.limits["build_min"])
        result["exit_code"] = build_rc
        if build_rc != 0:
            reasons.append("build timed out" if ctx.steps[-1]["timed_out"] else "build failed")
        why = record_pins(ctx, result, args.toolchain_source, args.mathlib_source, args.pins_note)
        # In this mode the two sources are what the person who started the run said; the runner
        # cannot check them.
        result["pins"]["sources_declared_by"] = "operator"
        if why:
            reasons.append(why)
        if build_rc == 0:
            env = lake_environment(ctx, lake)
            spec = {
                "modules": [args.module], "proof": False, "targets": list(args.target), "guard": None,
                "placeholders": list(args.placeholder or []), "allowed": DEFAULT_ALLOWED_AXIOMS,
                "sandbox": False, "env": env, "checker": find_checker(ctx, toolchain, lake),
                "target_modules": [args.module],
                "fresh": [args.module] if args.fresh_replay else [],
                "plain": [] if args.fresh_replay else [args.module],
            }
            check_out = check_and_replay(ctx, result, reasons, spec)
        for tok in sorted({h["token"] for h in result["scan"]["hits"]}):
            reasons.append("scan found %s" % tok)
    except TaskError as e:
        result["verdict"] = "error"
        reasons.append(str(e))
        say("error: %s" % e)
    return finish(ctx, result, reasons, check_out, PASS)


def cmd_local(args):
    for tool in ("git", "elan", "lake"):
        if not tool_path(tool):
            raise SystemExit("%s not found. Install git and elan (https://lean-lang.org/install) first." % tool)
    if not ID_RE.match(args.id):
        raise SystemExit("bad id")
    machine, _ = machine_info()
    work = tempfile.mkdtemp(prefix="verify-grid-local-", dir=args.work_root or tempfile.gettempdir())
    try:
        result = execute_local(args, work, machine)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    write_result(result, os.path.join(args.results_dir, args.id))
    return 0 if result["verdict"] != "error" else 1


# ---------------------------------------------------------------- agreement

def lean_key(version):
    """Version number and commit from `lean --version`; the platform part differs by machine."""
    m = re.search(r"version ([^,)]+).*?commit ([0-9a-f]+)", version or "")
    return [m.group(1), m.group(2)] if m else [version]


def agreement_view(r):
    """The fields two runs of the same task must have in common."""
    audit = r.get("audit") or {}
    kr = r.get("kernel_replay") or {}
    pins = r.get("pins") or {}
    return {
        "task_sha256": r.get("task_sha256"),
        "verdict": r.get("verdict"),
        "reasons": sorted(r.get("reasons") or []),
        "step_exit_codes": [[s["name"], s["exit_code"]] for s in r.get("steps") or []
                            if not s["name"].startswith("checker-")],
        "exit_code": r.get("exit_code"),
        "axioms": r.get("axioms"),
        "audit_axioms": audit.get("axioms"),
        "audit_axioms_placeholder_skipped": audit.get("axioms_placeholder_skipped"),
        "kernel_replay": [kr.get("ran"), kr.get("ok"), kr.get("scope"),
                          [[x.get("mode"), x.get("modules"), x.get("exit_code")] for x in kr.get("runs") or []]],
        # whether the proof step was sandboxed depends on the machine, so that flag is left out
        "flags": sorted(f for f in r.get("flags") or [] if f != "proof_not_sandboxed"),
        "scan_hits": sorted([h["file"], h["line"], h["token"]] for h in (r.get("scan") or {}).get("hits") or []),
        "toolchain": [(r.get("toolchain") or {}).get("pinned")] + lean_key((r.get("toolchain") or {}).get("lean_version")),
        "pins": [pins.get("toolchain"), pins.get("mathlib_commit"), pins.get("manifest_sha256"),
                 pins.get("chosen_by_runner")],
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
    stale = old = 0
    current = []
    for r in results_for(args.task):
        if r.get("verdict") == "error":
            continue
        if r.get("schema") != RESULT_SCHEMA:
            old += 1
            continue
        if r.get("task_sha256") != want:
            stale += 1
            continue
        current.append(r)
        mid = (r.get("machine") or {}).get("id")
        if mid and (mid not in newest or r.get("started_at", "") > newest[mid].get("started_at", "")):
            newest[mid] = r
    if old:
        say("%d result(s) ignored: made by an older runner (no kernel replay, no audit)" % old)
    if stale:
        say("%d result(s) ignored: made for an older version of this task" % stale)
    for r in current:
        mid = (r.get("machine") or {}).get("id")
        if mid in newest and r.get("verdict") != newest[mid].get("verdict"):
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
            "schema": "verify-grid-agreement/1", "task_id": args.task, "task_sha256": want,
            "runner_version": RUNNER_VERSION,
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
    ap = argparse.ArgumentParser(description="Verify Grid runner (internal dogfooding).")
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
    r.add_argument("--fresh-replay", action="store_true",
                   help="kernel replay from an empty environment, imports included (about an hour and 9 GB "
                        "for a proof that imports Mathlib); the default re-checks the task's own modules only")
    r.add_argument("--no-sandbox", action="store_true",
                   help="compile and check the proof without the sandbox (the result is flagged)")
    v = sub.add_parser("verify", help="compare the results of two or more machines for a task")
    v.add_argument("task")
    v.add_argument("--write", action="store_true", help="write agreement.json and set the queue status")
    sub.add_parser("list", help="show the queue")
    lo = sub.add_parser("local", help="check a Lean project that is already on this machine")
    lo.add_argument("--id", required=True, help="a name for the result (lower case, digits, . _ -)")
    lo.add_argument("--project", required=True, help="the project directory (it must already resolve and build)")
    lo.add_argument("--module", required=True, help="the module that holds the proof")
    lo.add_argument("--source", help="the module's source file, relative to the project (default: from the module name)")
    lo.add_argument("--target", action="append", required=True, help="a declaration to report on (repeat)")
    lo.add_argument("--placeholder", action="append", help="a catalog placeholder to skip in the second report (repeat)")
    lo.add_argument("--toolchain-source", choices=PIN_SOURCES, default="runner",
                    help="where the toolchain pin came from (default: runner, which flags the result)")
    lo.add_argument("--mathlib-source", choices=PIN_SOURCES, default="runner",
                    help="where the Mathlib commit came from (default: runner, which flags the result)")
    lo.add_argument("--pins-note", help="one line on how the pins were chosen")
    lo.add_argument("--results-dir", required=True, help="write the result under this directory")
    lo.add_argument("--work-root", help="where the temporary directory is made (default: system temp)")
    lo.add_argument("--max-hours", type=float, help="stop the run at this limit")
    lo.add_argument("--replay-min", type=float, help="time limit for the kernel replay, in minutes")
    lo.add_argument("--fresh-replay", action="store_true",
                    help="kernel replay from an empty environment, imports included (default: the module only)")
    args = ap.parse_args()
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "list":
        return cmd_list(args)
    if args.cmd == "local":
        return cmd_local(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
