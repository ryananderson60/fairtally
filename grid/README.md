# Verify Grid (v0, internal dogfooding)

Verify Grid re-checks claimed results on more than one machine: does a merged Lean proof really
compile at the commit it was merged at, and does a merged library module really build and depend
only on the standard axioms. A result counts only when two machines agree.

What a `pass` means in v0: a proof written in good faith compiles against the pinned statement
and uses only the allowed axioms. v0 does not defend against a proof written to cheat the
checker (see "Limits you should know").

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
- `--work-root DIR`, `--results-dir DIR`, `--keep`: where the work happens and whether to keep it.

Other commands: `python3 -I grid/run.py list` shows the queue, and
`python3 -I grid/run.py verify TASK_ID` compares machines (see "How agreement works").

Needs: Linux, WSL or macOS; Python 3.8 or newer (standard library only); `git`; and
[elan](https://lean-lang.org/install), which installs the pinned Lean toolchain on first use.

## What is in the queue

Each task in `grid/queue.json` has an id, a type, inputs pinned to exact commits, resource needs
(`ram_gb`, `disk_gb`, `est_minutes`, `needs_ai`), the expected outcome and a status
(`open`, `agreed` or `disagreed`).

| Type | What it checks |
|---|---|
| `claimed_solve_recheck` | A merged proof file from another project, at a pinned commit: does it compile against the pinned statement, and which axioms does it use? |
| `build_replay` | A merged library module at its merge commit: does it build, and which axioms do the named theorems use? |

The first tasks are eight merged solves from the Left to Solve catalogue (`lefttosolve2/open-math-agents`,
one commit) and two modules from cslib-frontier pull requests that Sentria Inc. wrote and that
were merged upstream. `expected` records what the claim implies (`pass`); it is not a result.
The `note` on each task records what the upstream pull request page showed when the task was
written.

A task checks that a proof compiles. It does not check that the formal statement says what the
original problem says. That is a separate review.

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
4. A static scan of the checked sources, with comments and strings removed. See "The scan".
5. `lake env lean --version`: elan installs the pinned toolchain if it is missing, and lake
   fetches the project's pinned dependencies.
6. `lake exe cache get` (the prebuilt Mathlib files), then `lake build` for the pinned statement
   or library modules. Lake's own artifact cache is pointed at an empty directory, so these
   modules are built here and not restored from an earlier build.
7. For a claimed solve: `lake env lean` compiles the proof file on its own into an .olean file.
   The proof may import only prebuilt packages and the modules the task builds.
8. `lake env lean` on a check file that the runner writes itself: it imports the pinned
   statement module and the compiled proof, checks one guard line and runs `#print axioms` for
   each target declaration. The guard says that the proof's theorem has the type of the pinned
   statement (or of its negation, for a disproof), with both named from the root namespace.
   Because the statement is imported next to the proof, a proof that declares the statement's
   name itself is rejected, and text that a proof prints is never read as the axiom report.

The runner itself starts `git`, `elan`, `lake` and `lean` (through `lake env`), plus `pgrep`
for `--skip-if-lean-busy` and `sysctl` on macOS. Each build command has a timeout, its own
process group and a small environment (`PATH`, `HOME`, a temp directory), so tokens in your
environment variables are not passed on. The runner never runs a script from a fetched
repository.

Limits you should know:

- v0 does not stop a hostile proof. Lean code can run programs while it is elaborated
  (elaborator attributes, notation, `initialize`, tactics that run meta code). A proof written
  to cheat could change what the check commands mean, or edit files in the work directory
  between steps, and get a `pass`. The scan flags the plain forms of this and is not a defence.
  The fix is a kernel replay (lean4checker) inside a real sandbox; it is not in v0.
- This is not a sandbox. `lake` evaluates the fetched project's lakefile and fetches its pinned
  dependencies, `lake exe cache get` builds and runs Mathlib's cache tool (which downloads with
  `curl`), and elaborating Lean can run code. All of that runs as you and can read files in your
  home directory. Run v0 only in a throwaway environment (WSL, a VM or a container). A proper
  sandbox is on the list before any outside volunteer runs it.
- Mathlib comes from its prebuilt cache, and Lake may reuse its own local build cache. v0 does
  not rebuild Mathlib or the other dependencies from source.
- When the statement lives in the pinned workspace repository itself (the Erdos tasks, where it
  is a formal-conjectures file), the scan does not read it.
- The downloads are large: several GB of disk per task, stored under the temporary directory
  and in the usual `~/.elan` and `~/.cache/mathlib`.

## The scan

The scan is a second layer, not the judge, and it is best effort: it works on words, not on
parsed Lean. It flags these words in the proof and in a fetched statement file (and, for a build
replay, in the named module files): `sorry`, `admit`, `axiom`, `native_decide`,
`implemented_by`, `extern`, `unsafe`, `opaque`, `sorryAx`, `ofReduceBool`, `trustCompiler`,
`run_cmd`, `#exit`, `#eval`, `debug`, `notation`, `notation3`, `infix`, `infixl`, `infixr`,
`prefix`, `postfix`, `binder_predicate`, `run_tac`, `run_meta`, `initialize`,
`builtin_initialize`, `Lean`, and any name built from `macro`, `elab` or `syntax` (such as
`macro_rules` or `command_elab`). Any hit makes the verdict `fail` with the reason shown, so a
person looks at it. It is deliberately strict and can flag harmless code. In a statement file
`sorry` is not flagged: a statement keeps its one `sorry` by design.

## Privacy

A result file holds: the task id and a hash of the task; a machine entry with OS name, kernel
release, CPU architecture, CPU count, RAM in GB and whether it is WSL; a random machine id made
once and kept in `~/.config/verify-grid/machine-id`; the toolchain; each command with its exit
code and duration; the commit and file hashes that were checked; the scan hits; the axioms; the
verdict and its reasons; the start time and duration; the runner version; the last 4000
characters of the log, the sha256 of the whole log and the sha256 of the check step's output.

The runner does not record the host name, the user name or the IP address. Before the log is
hashed and stored it replaces the home directory, the work directory and the user name (taken
from `USER` or `LOGNAME`). Other absolute paths that a tool prints (for example a custom
`ELAN_HOME`) would not be replaced, so read a result file before you commit it. v0 uploads nothing. A result file leaves a machine only
when someone commits it.

## How agreement works

```bash
python3 -I grid/run.py verify TASK_ID
```

It takes the newest result from each machine (results with verdict `error` and results made for
an older version of the task are ignored) and compares: the task hash, the verdict and its
reasons, the exit code of every step, the axioms of every target declaration, the scan hits, the
toolchain (pin, version and commit) and the hashes of the fetched inputs. If there are at least
two machines and every one of them has the same values, it prints `AGREE` and exits 0; otherwise
it prints each difference and exits 1. With fewer than two machines it exits 2. Only the newest
result of a machine is compared; if an earlier one had a different verdict, `verify` says so. It also reports whether the output of the check step was
byte-identical; timings and full logs are not expected to match and are not compared.

`--write` records the outcome in `grid/results/<task>/agreement.json` and sets the task's status
in the queue.

Verdicts: `pass` (compiled, guard holds, axioms within the task's allowed set, which is
`propext`, `Classical.choice` and `Quot.sound` for every task today, and the scan is clean),
`fail` (with reasons), `error` (the task could not be run, for example a download failed; it is
not evidence either way). `run` exits 0 when it reached a verdict, `pass` or `fail`, 1 on
`error` and 3 when it took no task. Two machines agreeing on `fail` is a result too: it means
the failure reproduces, and a person then reads the reasons. Nothing is called verified from one
machine's result alone.

Limit: a machine is identified by its CPU count, its RAM and a random id it made for itself.
v0 trusts that two ids are two machines, which is fine while every machine is ours and is not
enough for outside volunteers.
