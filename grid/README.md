# Verify Grid (v0, internal dogfooding)

Verify Grid re-checks claimed results on more than one machine: does a merged Lean proof really
compile at the commit it was merged at, does the Lean kernel accept every declaration it rests
on, and does it depend only on the standard axioms. A result counts only when two machines agree.

What a `pass` means for a claimed solve since runner 0.1.0:

- the proof file compiled against the pinned statement, in a process of its own;
- a check file written by the runner accepted the guard (the proof's theorem has the type of the
  pinned statement) and printed the axioms;
- an audit program written by the runner, which reads the compiled modules as data and never
  loads the proof's syntax or runs its code, found the same axioms and re-checked the guard in
  the kernel, including that the proof is as universe polymorphic as the statement (for a guard
  in a form the audit does not know, the result is flagged instead; see the limits);
- a kernel replay (`leanchecker`) re-checked every declaration of the proof module and of the
  pinned statement modules in the Lean kernel, on top of their imports. By default the compiled
  files of Mathlib and the other imported libraries are trusted, and the result says so
  (`kernel_replay.scope` is `own-modules`, flag `replay_trusts_imports`). With `--fresh-replay`
  everything the proof depends on, Mathlib included, is re-checked from an empty environment
  (`scope` is `fresh`);
- the scan found nothing, and the proof file declares no elaborator, macro, parser, attribute
  handler, initializer or axiom;
- the axioms are within the task's allowed set (`propext`, `Classical.choice`, `Quot.sound` for
  every task today).

For a build replay and for a local project there is no separate proof file: a `pass` there means
the named modules built, the check file and the audit found the same allowed axioms for targets
that those modules declare, the kernel replay accepted the modules and the scan found nothing.
There is no guard and no proof-file footprint in those two cases.

It does not mean that the formal statement says what the original problem says. That is a
separate review. See "Limits you should know" for what a determined attacker could still do.

This is version 0. It runs on Sentria Inc.'s own machines only. There are no outside volunteers
yet, no upload, no leaderboard and no signed queue. Statement checks and runtime probes from the
plan are not built. Nothing here is announced.

## The one command

```bash
python3 -I grid/run.py run
```

It picks one open task from `grid/queue.json` that this machine can handle, runs it, and writes a
result file to `grid/results/<task>/<machine>-<timestamp>.json`.

Options:

- `--task ID`: run this task.
- `--max-hours N`: skip tasks estimated to take longer, and stop a run at that limit.
- `--cpu-only`: never take a task that needs an AI account. No v0 task does, so today this changes nothing.
- `--skip-if-lean-busy N`: do nothing if N or more `lean` processes are already running.
- `--fresh-replay`: kernel replay from an empty environment, imports included. About an hour on
  one core and 9 GB of RAM for a proof that imports Mathlib; the default takes seconds.
- `--no-sandbox`: compile and check the proof without the sandbox. The result is flagged.
- `--work-root DIR`, `--results-dir DIR`, `--keep`: where the work happens and whether to keep it.

Other commands: `python3 -I grid/run.py list` shows the queue,
`python3 -I grid/run.py verify TASK_ID` compares machines (see "How agreement works"), and
`python3 -I grid/run.py local ...` checks a project that is already on this machine (see
"Local projects").

Needs: Linux, WSL or macOS; Python 3.8 or newer (standard library only); `git`; and
[elan](https://lean-lang.org/install), which installs the pinned Lean toolchain on first use.
The sandbox needs Linux with unprivileged user namespaces (`unshare` from util-linux).
With `--fresh-replay`, a kernel replay of a proof that imports Mathlib takes about an hour on
one core and about 9 GB of RAM (measured: 53 minutes and a 9.2 GB peak for one file on a Mathlib
of February 2026). The default replay of the task's own modules is quick.

## What is in the queue

Each task in `grid/queue.json` has an id, a type, inputs pinned to exact commits, resource needs
(`ram_gb`, `disk_gb`, `est_minutes`, `needs_ai`), the expected outcome and a status
(`open`, `agreed` or `disagreed`).

| Type | What it checks |
|---|---|
| `claimed_solve_recheck` | A merged proof file from another project, at a pinned commit: does it compile against the pinned statement, does the kernel replay accept it, and which axioms does it use? |
| `build_replay` | A merged library module at its merge commit: does it build, does the kernel replay accept it, and which axioms do the named theorems use? |

The tasks are merged solves from the Left to Solve catalogue (`lefttosolve2/open-math-agents`)
and two modules from cslib-frontier pull requests that Sentria Inc. wrote and that were merged
upstream. `expected` records what the claim implies; it is not a result. The `note` on each task
records what the upstream pull request page showed when the task was written.

Optional task fields: `inputs.catalog_placeholders` (see "Catalog placeholders") and the
`timeouts` keys `cache_min`, `build_min`, `proof_min`, `check_min`, `audit_min`, `replay_min`.

## What runs on your machine

For one task, in a fresh temporary directory that is deleted afterwards:

1. `git` fetches one commit of the pinned repository (no history, hooks off, your git config
   not used) and the runner checks the commit id and the `lean-toolchain` file against the task.
2. The runner downloads any extra pinned files (the proof, its statement) over HTTPS from
   github.com and raw.githubusercontent.com only, and checks each against the git blob hash
   stored in the queue.
3. For a claimed solve, the runner writes the statement file into the fetched workspace and
   adds one `[[lean_lib]]` entry for it to the workspace's `lakefile.toml`, as the upstream
   checker does.
4. The scan of the checked sources. See "The scan". If it finds, in the proof file, anything
   that runs code while Lean elaborates it, the proof is not compiled and the verdict is `fail`.
5. `lake env lean --version`: elan installs the pinned toolchain if it is missing, and lake
   fetches the project's pinned dependencies. Then `lake exe cache get` (the prebuilt Mathlib
   files) and `lake build` for the pinned statement or library modules. Lake's own artifact
   cache is pointed at an empty directory, so these modules are built here and not restored
   from an earlier build. The runner then records the pins (see "Pins") and asks lake once for
   the environment it gives `lean`; from here on it starts `lean` directly.
6. Proof step (claimed solve): `lean` compiles the proof file on its own into an .olean file
   in a directory of its own. The proof may import only prebuilt packages and the modules the
   task builds. On Linux this step runs in the sandbox (see "The sandbox"). The kernel replay
   tool is located (or built, for an old toolchain) before this step, and the step may leave
   nothing in its output directory but regular files named `VerifyGridProof.*`.
7. Check step: `lean` on a check file that the runner writes itself. It imports the pinned
   statement module and the compiled proof, checks one guard line and runs `#print axioms` for
   each target declaration. Because the statement is imported next to the proof, a proof that
   declares the statement's name itself is rejected, and text that a proof prints is never
   read as the axiom report. This step loads the proof's compiled file the normal way, so it
   also runs in the sandbox, with a temp directory the proof step never saw.
8. Audit step: `lean --run` on `grid/VerifyGridAudit.lean`, a program that imports only Lean's
   own library. It reads the compiled statement and proof as data (`importModules` without
   loading extensions): no syntax, macro, elaborator or initializer of the proof is loaded or
   run. It reports the axioms of each target again, the same report with catalog placeholders
   skipped, a kernel check of the guard (`Kernel.isDefEq` on the two declared types), which
   module declares each target, and whether the proof file declares constants whose type
   mentions Lean's elaborator, parser, macro, attribute or IO machinery, or declares axioms.
   The two axiom reports (check file and audit) must be equal. For a claimed solve the audit
   and the kernel replay run in the sandbox too: they run none of the proof's code, but they
   load a file the proof step wrote.
9. Kernel replay: `leanchecker VerifyGridProof <statement modules>` (for a build replay, the
   modules the task names). The tool loads the compiled files as data and sends every
   declaration of those modules through the Lean kernel again, on top of the environment their
   imports give. A declaration that was put into one of them without the kernel's approval
   fails here. This default scope does not re-check the imports: the compiled files of Mathlib
   and the other libraries are trusted as they come from the cache. The result records the
   scope in `kernel_replay.scope` (`own-modules`) and carries the flag `replay_trusts_imports`.
   With `--fresh-replay` the runner uses `leanchecker --fresh` instead: every declaration the
   proof depends on, imports included, is re-checked from an empty environment (`scope` is
   `fresh`, no flag). The result also records the tool, its sha256, every run, the exit code
   and the time. A failed or timed-out replay makes the verdict `fail`. Lean ships
   `leanchecker` with the toolchain since v4.28; for an older toolchain the runner builds
   `leanprover/lean4checker` at the tag of the same Lean version, once, under
   `~/.cache/verify-grid/lean4checker/`.
10. The runner compares a fingerprint of the fetched workspace (sources, build outputs and
    dependencies) taken before the proof step with one taken after the last step, and the hash
    of the compiled proof taken right after the proof step with one taken at the end. Any
    changed, new or removed file makes the verdict `fail`.

The runner itself starts `git`, `elan`, `lake`, `lean` and `leanchecker`, plus `unshare` and
`sh` for the sandbox, `pgrep` for `--skip-if-lean-busy` and `sysctl` on macOS. Each command has
a timeout, its own process group and a small environment (`PATH`, `HOME`, a temp directory), so
tokens in your environment variables are not passed on. The runner never runs a script from a
fetched repository.

## The sandbox

On Linux the proof step, the check step, the audit and the kernel replay of a claimed solve run
under `unshare` in new user, mount, network, process, IPC, UTS and cgroup namespaces, in a root
directory of their own. That root is an empty tmpfs into which the runner binds, read-only, only
the system directories (`/usr`, `/etc` and the links beside them), the Lean toolchain and the
work directory. The step's output directory and a temp directory are bound read-write; a few
device files and a fresh `/proc` are added. The process then pivots into that root, and a second
user namespace takes away the right to change the mounts.

Inside, nothing of the home directory is present except the bare path down to the toolchain
(and to the work directory, if that lies under home), so no keys, tokens or shell history can
be read. `/run` (sockets, including the WSL interop socket), `/mnt` (the Windows drives under
WSL) and `/dev/shm` do not exist, and of `/tmp` only the work directory, if it lies there. There
is no network interface. The user name is still visible, through `/etc/passwd` and the paths.

The runner tests this once per task from the inside (a file of the real home directory must be
invisible; the workspace, `/`, `/usr` and `/etc` must refuse a write; `/run`, `/mnt` and
`/dev/shm` must be absent; the output directory must accept a write; `lean --version` must run)
and records the outcome in `sandbox`. If the test fails, or on macOS, or with `--no-sandbox`,
the steps run without it and the result carries the flag `proof_not_sandboxed`.

## The scan

The scan works on the text of the proof, of a fetched statement file and, for a build replay, of
the named module files. It is a first layer, not the judge: the audit and the kernel replay look
at the compiled result and do not depend on it. Any hit makes the verdict `fail` with the reason
shown, so a person looks at it. It is deliberately strict and can flag harmless code.

Comments and plain string literals are removed first. Where the runner's lexer cannot be sure it
reads the file the way Lean does, it reports that as a hit of its own instead of guessing: a raw
string literal, a character literal that holds a double quote, a quoted name `«...»` that holds
a quote or a comment mark, a comment start glued to an operator, an unclosed comment or string,
and a string literal that holds `{` (it may be an interpolated string, whose braces hold code).

Hits by category:

| Category | What is flagged |
|---|---|
| `unfinished` | `sorry`, `admit`, `sorryAx`. In a statement file `sorry` is not flagged: a statement keeps its one `sorry` by design. |
| `axiom` | `axiom`, `opaque` |
| `native` | `native_decide`, `native`, `implemented_by`, `extern`, `ofReduceBool`, `trustCompiler`, `+native` |
| `unsafe` | any name with a part that starts with `unsafe` |
| `aesop-rule-phase` | `unsafe` as Aesop's rule phase (`aesop (add unsafe 50% apply h)`). Reported like before; it does not stop the compile. |
| `debug` | `debug` |
| `initialize` | `initialize`, `builtin_initialize` |
| `elaborator` | any name built from `macro`, `elab` or `syntax` (such as `macro_rules`, `command_elab`, `by_elab`, `declare_syntax_cat`; the plain attribute `elab_as_elim` is exempt), `notation`, `notation3`, `infix`, `infixl`, `infixr`, `prefix`, `postfix`, `binder_predicate`, `simproc`, `dsimproc`, and every `register_...` or `declare_...` command |
| `attribute` | attributes that register code, inside `@[...]`, `attribute [...]` or `(attr := ...)`: `init`, `command_elab`, `term_elab`, `tactic`, `macro`, the parser, unexpander, delaborator and formatter attributes, `export`, `extern`, `implemented_by`, `csimp`, `norm_num`, `positivity`, `env_linter`, `simproc`, the code action and widget attributes, every `builtin_...` attribute, and any attribute entry the scan cannot name |
| `attribute-unlisted` | any other attribute that is not on the list of plain tagging attributes (`simp`, `ext`, `instance`, `reducible`, `norm_cast`, `gcongr`, `to_additive`, `aesop`, `grind` and the like) |
| `environment` | `run_cmd`, `run_elab`, `run_meta`, `run_tac`, `modifyEnv`, `setEnv`, `addDecl`, `addAndCompile`, `include_str`, `plausible`, `slim_check`, `polyrith`; a tactic configuration `(config := ...)` that holds a function, a `do` block or an arrow; Aesop's `tactic` rule builder (`(add safe tactic t)`, `@[aesop norm tactic]`); every `#` command known in Lean 4.24 to 4.37 and the Mathlib versions pinned with them, wherever a `#` is followed by its name (also glued to other text, as in `open Nat#eval x`), except a short list that only prints what was already computed (`#check`, `#print`, `#guard_msgs`, `#check_failure`, `#synth`, `#reduce`, `#simp`, `#norm_num`, `#where`, `#help`, `#find`, `#explode`, `#instances`, `#count_heartbeats`, `#adaptation_note`, `#guard_expr`, `#whnf`, `#conv`, `#push_neg`); and any other `#name` of three or more letters in the first column or after `in`. `#eval`, `#guard`, `#lint` and `#exit` are among the flagged ones. `#s` for the size of a finite set is not a command and is not flagged. |
| `meta` | `Lean`, `Qq`, `IO`, `BaseIO`, `EIO`, `MetaM`, `CoreM`, `TermElabM`, `CommandElabM`, `TacticM`, `MacroM`, `Environment`, `FilePath`, `mkFilePath`, `UV`, `Meta`, `Aesop`, `RuleTac` |
| `option-kernel-debug` | `set_option` for a name under `debug`, `bootstrap`, `kernel`, `compiler`, `interpreter`, `internal`, `experimental` or `trustLevel` |
| `option-unlisted` | `set_option` for any name that is not on the list of options that only tune search, limits, linting, printing and elaboration details (`maxHeartbeats`, `maxRecDepth`, `synthInstance.*`, `linter.*`, `pp.*`, `autoImplicit`, `backward.*`, `tactic.*`, `Elab.*`, `warningAsError` and a few more). `trace.*` and `profiler.*` are not on it: the profiler can write a file. |
| `header` | a proof file that starts with `module` or `prelude` |
| `parse` | the lexer cases above |

A proof file with a hit in `initialize`, `elaborator`, `attribute`, `environment`, `meta`,
`unsafe` or `parse` is not compiled.

## Catalog placeholders

Some catalog statements ask for a value and leave it open upstream, in the formal-conjectures
style: `answer(sorry)` or `def answer := sorry`. A solution supplies its own answer and proves
the statement under the hypothesis that the placeholder equals it. The plain `#print axioms` of
such a solution lists `sorryAx`, because it follows the placeholder's value.

A task names these placeholders in `inputs.catalog_placeholders`. The audit then prints a second
report in which the value of each placeholder is not looked at (its type still is), as
`tools/oma_audit.lean` of Left to Solve does. The plain report is kept next to it in the result
(`axioms`, `audit.axioms` and `audit.axioms_placeholder_skipped`).

The verdict is `pass_with_catalog_placeholder`, with the flag `catalog_placeholder`, when all of
this holds: the plain report is the allowed axioms plus `sorryAx` and nothing else; the
placeholder-skipped report is within the allowed axioms; every named placeholder exists, is
declared outside the proof file, is a definition (`def` or `opaque`, never a theorem) and itself
depends on `sorryAx`. A `sorry` of
the proof's own still shows in the second report and fails. If the plain report is already
clean, the verdict is a plain `pass`.

The runner does not judge the answer. A solution that supplies an answer which makes the
statement trivial (for a statement of the form "answer if and only if P", the answer P itself)
gets this verdict too. Whether the supplied answer is the kind of answer the problem asks for is
part of the statement review, which a person does.

## Pins

Every result records in `pins` what the run really used: the toolchain file's content, the
output of `lean --version`, the Mathlib commit (from the resolved manifest and from the checked
out package, which must agree), the sha256 of the manifest and every package revision in it.

It also records where each pin came from: `source-file` (a file in the checked source pins it),
`source-header` (the source only names it in a comment) or `runner` (the source does not say and
whoever set up the run chose). If the toolchain or the Mathlib commit is `runner`, the result
carries the flag `pins_chosen_by_runner`. For a queue task the toolchain always comes from the
fetched commit; the Mathlib pin counts as `source-file` only if that commit holds a resolved
manifest. For a local project the two sources are what the person who started the run declared
(`pins.sources_declared_by` is `operator`); the runner cannot check them.

The pins are filled in after the build step. A run that stops earlier (verdict `error`) records
the toolchain file it found and a note that the pins were not resolved.

## Local projects

```bash
python3 -I grid/run.py local --id NAME --project DIR --module M --target DECL [--target DECL ...] \
    --toolchain-source source-header --mathlib-source runner --pins-note "..." --results-dir OUT
```

This runs the scan (of the one source file of module M, not of other files in the project), the
build (`lake build M`, which does nothing if the module is built), the check file, the audit,
the kernel replay (of module M; with `--fresh-replay`, of everything M depends on) and the pin
record on a Lean project that is already on this machine. It fetches nothing and there is no separate proof step, so there is
no sandbox: use it only for sources you already decided to build. The two `--...-source` options
default to `runner`, so a result is flagged unless you say where the pins came from. Each target
must be declared in the module you name.

## Privacy

A result file holds: the task id and a hash of the task; a machine entry with OS name, kernel
release, CPU architecture, CPU count, RAM in GB and whether it is WSL; a random machine id made
once and kept in `~/.config/verify-grid/machine-id`; the toolchain and pins; each command with
its exit code and duration; the commit and file hashes that were checked; the scan hits; the
axioms; the audit report; the kernel replay record; the flags; the verdict and its reasons; the
start time and duration; the runner version; the last 4000 characters of the log, the sha256 of
the whole log and the sha256 of the check step's output.

The runner does not record the host name, the user name or the IP address. Before the log is
hashed and stored it replaces the home directory, the work directory and the user name (taken
from `USER` or `LOGNAME`). The environment that lake reports is never written to the log. Other
absolute paths that a tool prints (for example a custom `ELAN_HOME`) would not be replaced, so
read a result file before you commit it. v0 uploads nothing. A result file leaves a machine only
when someone commits it.

## How agreement works

```bash
python3 -I grid/run.py verify TASK_ID
```

It takes the newest result from each machine and compares: the task hash, the verdict and its
reasons, the exit code of every step, the axioms of every target declaration from both reports,
the kernel replay outcome and scope, the flags, the scan hits, the toolchain (pin, version and commit),
the pins and the hashes of the fetched inputs. Ignored: results with verdict `error`, results
made for an older version of the task, and results made by a runner before 0.1.0 (they have no
kernel replay and no audit). If there are at least two machines and every one of them has the
same values, it prints `AGREE` and exits 0; otherwise it prints each difference and exits 1.
With fewer than two machines it exits 2. Only the newest result of a machine is compared; if an
earlier one had a different verdict, `verify` says so. It also reports whether the output of the
check step was byte-identical; timings and full logs are not expected to match and are not
compared. The flag `proof_not_sandboxed` depends on the machine and is not compared.

`--write` records the outcome in `grid/results/<task>/agreement.json` and sets the task's status
in the queue. The `agreement.json` files and `agreed` statuses written before runner 0.1.0 are
agreements of the older check (compile, guard, axioms); they say nothing about kernel replay.

Verdicts: `pass`, `pass_with_catalog_placeholder` (see above), `fail` (with reasons), `error`
(the task could not be run, for example a download failed or no kernel replay tool exists for the
toolchain; it is not evidence either way). `run` exits 0 when it reached a verdict, 1 on `error`
and 3 when it took no task. Two machines agreeing on `fail` is a result too: it means the
failure reproduces, and a person then reads the reasons. Nothing is called verified from one
machine's result alone.

Limit: a machine is identified by its CPU count, its RAM and a random id it made for itself.
v0 trusts that two ids are two machines, which is fine while every machine is ours and is not
enough for outside volunteers.

## Tests

```bash
python3 -I grid/tests/test_run.py           # lexer, scan, verdict logic, queue checks; no Lean needed
python3 -I grid/tests/test_integration.py   # tiny Lean projects end to end; needs elan, a few minutes
```

The end-to-end tests include three hostile proofs with the scan switched off on purpose: a
theorem added to the environment without the kernel (caught by the kernel replay), a proof that
rewrites `#print axioms` for the check file (caught by the audit), and an initializer that tries
to write files (stopped by the sandbox, and never run by the audit or the replay).

## Limits you should know

- The workspace repository is trusted more than the proof. `lake` evaluates the fetched
  project's lakefile and fetches its pinned dependencies, and `lake exe cache get` builds and
  runs Mathlib's cache tool (which downloads with `curl`). None of that is sandboxed. A queue
  entry must only name workspace repositories we are willing to build. Run v0 in a throwaway
  environment (WSL, a VM or a container).
- A fetched statement file and the modules of a build replay are compiled by `lake build`
  outside the sandbox. They are scanned, and a hit fails the task, but they are built anyway.
- The scan is text matching, not a Lean parser, and its word lists are lists: a Lean or Mathlib
  feature that runs code and is on none of them gets through. It is the only layer that keeps a
  hostile proof from being compiled at all. Names are matched as written, so code reached only
  through dot notation on a value, or through a namespace the lists do not know, is not seen.
  Known examples of the class: tactics whose configuration or extension points accept code
  (the scan flags the forms it knows: `config := ` with a function, Aesop tactic rules,
  norm_num and positivity extensions), and tactics that start a program of the toolchain
  (`bv_decide` runs a SAT solver).
- The scan is also strict in the other direction. Honest proofs fail it when they use `local
  notation` or `local infix`, an Aesop rule in the `unsafe` phase, a `set_option` or an
  attribute that is on no list, a string literal with `{` in it, or an identifier that is
  exactly one of the flagged words (`IO`, `UV`, `Meta`, `native`, `debug`, `prefix`, ...). A
  person then reads the hit; the lists are meant to grow.
- A compiled Lean file (.olean) is a memory image that Lean maps and trusts; Lean does not
  validate it. If a proof gets code past the scan, that code runs in the proof step and can
  write any bytes as its output file, including a file built to take over the process that
  loads it. The check file, the audit and the kernel replay all load that file. On Linux they
  load it inside the sandbox, so such a takeover is confined to it, but it could still forge
  the output of all three and so the verdict. The defense against this case is the scan alone.
  Stated plainly: the later layers catch a proof that cheats within Lean's own rules of the
  game (a theorem added without the kernel, a rewritten `#print axioms`, an initializer); they
  do not catch a proof that attacks the Lean binaries themselves.
- Without the sandbox (macOS, `--no-sandbox`, or a failed sandbox test) code that got past the
  scan runs with the user's full rights. It could change files that later steps trust
  (Mathlib's compiled files, the toolchain, the replay tool); the work directory fingerprint
  catches plain edits only, since it uses size and time for dependency files. Count a result
  with the flag `proof_not_sandboxed` as a check of a proof written in good faith.
- Inside the sandbox a proof can read the system directories, the toolchain and the work
  directory, use CPU and memory until the timeout, and fill the two writable directories. The
  sandbox is not a virtual machine: it relies on the kernel's namespaces, and a kernel bug
  would defeat it. The network namespace removes IP networking and abstract sockets; socket
  families that are not tied to it (VSOCK between a virtual machine or WSL and its host) are
  not filtered, because the runner uses no system call filter.
- For a toolchain older than v4.28 the replay tool is built once and kept under
  `~/.cache/verify-grid/lean4checker/`. A later run reuses it after comparing it with the hash
  recorded at build time. That cache is trusted like the toolchain under `~/.elan`: something
  that can write there as the user can replace both.
- The kernel replay uses the Lean kernel that ships with the pinned toolchain. It is not an
  independent checker: a bug in that kernel, or in the `leanchecker` binary, is not caught. The
  replay skips declarations marked unsafe or partial, so the runner separately fails a target
  that is unsafe or is not a theorem or definition. The replay confirms that every declaration
  is accepted by the kernel. It does not confirm that the theorem is the one the problem asks
  for: the guard and the audit do that, by comparing types with the pinned statement.
- The audit rebuilds the guard for the three guard forms the queue uses today. For any other
  form, or when the two sides of a placeholder equation have universe parameters, only the
  elaborated guard in the check file counts, and the result is flagged
  `guard_not_rechecked_by_kernel`. The elaborated guard alone would accept a proof that is less
  universe polymorphic than the statement.
- For a catalog placeholder the supplied answer is not judged (see "Catalog placeholders").
- Mathlib comes from its prebuilt cache and is not rebuilt from source. The default kernel
  replay does not re-check it: a result with the flag `replay_trusts_imports` rests on the
  compiled library files being what the cache served. `--fresh-replay` re-checks every library
  declaration the proof depends on in the kernel, but still does not show that the compiled
  files match Mathlib's source.
- When the statement lives in the pinned workspace repository itself (the Erdos tasks, where it
  is a formal-conjectures file), the scan does not read it.
- The downloads are large: several GB of disk per task, stored under the temporary directory
  and in the usual `~/.elan` and `~/.cache/mathlib`.
