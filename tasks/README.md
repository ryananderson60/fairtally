# Task queue format

All tasks live in `tasks/queue.json` (schema: `schema/queue.schema.json`). Only maintainers edit it. JSON was chosen over YAML so the runner and CI need nothing beyond the Python standard library.

## Common fields

| Field | Meaning |
|---|---|
| `id` | unique, lowercase with dashes |
| `kind` | `cpu-probe`, `static-scan`, `agent`, `library-scan`, `statement-review` or `lemma` |
| `track` | menu letter in join.txt: `A` (cpu-probe, static-scan), `B` (library-scan), `C` (statement-review), `D` (lemma), or `maintainer` (agent) |
| `claim` | `none` (run any time) or `issue` (open a GitHub issue titled `claim: <task-id>` first; it lapses after 72 h without a pull request) |
| `judge`, `credit` | what decides acceptance, and what credit follows, in plain words |
| `batch` | group name for `runner/fairtally-run --batch <name>` |
| `title`, `status`, `status_note` | human text; `status` is honest about what is known (for example `confirmed, fix in progress`, `open, not yet measured`) |
| `library` | key into `library.json` (repo, pinned commit, toolchain) |

## `cpu-probe`

```json
"probe": {
  "header": "tasks/probes/HeaderNBP.lean",
  "sha256": "<sha256 of the header, LF line endings>",
  "label": "nbp_pathCount",
  "expr": "(ladderNBP {n}).pathCount fun _ => true",
  "sizes": [10, 14, 18, 20, 22],
  "timeout_s": 120,
  "mem_mb": 8192,
  "build_modules": ["CslibFrontier.Computability.BranchingProgram.Nondeterministic"]
}
```

For each size `n`, the runner writes the header plus one line

```lean
#eval timeIt "<label> n=<n>" fun _ => toString (<expr with {n} replaced>)
```

and runs it with `lake env lean` from the library root. The header defines `timeIt`, which prints the value and the evaluation time in ms (`IO.monoMsNow`). After the first timeout, memory stop or error, larger sizes are skipped. The first `lake env lean` start also loads the imported `.olean` files, so wall time is recorded separately from evaluation time.

Adding a probe: a maintainer reviews the header (it must only build inputs and time evaluation, no IO beyond printing), records its sha256, and picks sizes whose expected answer is known (a ladder, a chain) so growth is easy to read.

## `static-scan`

Runs `runner/scan.py` (Python, no Lean) on the pinned checkout. `scan.args` may only contain `--dag`; `scan.top` is how many rows go into the result.

## `agent`

| Field | Meaning |
|---|---|
| `source` | where the task comes from (here: `docs/m4-design.md`) |
| `statement` | what to define and prove, in words; exact Lean statements are confirmed with a maintainer when the task is claimed |
| `check_decls` | fully qualified names CI checks with `#print axioms` (namespace `Fairtally.`) |
| `acceptance` | what must hold before a person signs off |
| `upstream_plan` | how a maintainer batches it upstream |
| `estimate` | rough size, an estimate only |

Agent tasks are never run by the CPU runner.

## `library-scan` (track B)

| Field | Meaning |
|---|---|
| `library` | key into `library.json`; the pinned commit the scan must use |
| `scan_target.src` | source folders passed to `runner/scan.py --src` |
| `scan_target.probe_timeout_s`, `probe_mem_mb` | limits for `tools/probe_own.py` |
| `scan_target.build_note` | what building the library costs, for the human's OK |

The result is one new file `scans/<task-id>/<handle>-<YYYY-MM-DD>.md` from `tasks/scan-template.md`. CI checks its path, field lines and commit; a second run judges any candidate.

## `statement-review` (track C)

| Field | Meaning |
|---|---|
| `library` | key into `library.json` (read only; nothing is built) |
| `review.decls` | declarations under review, as named in the source |
| `review.files` | `path` and `lines` to read at the pinned commit |
| `review.sources` | textbook sources to compare against |
| `review.prior_review` | an earlier review, when this task asks for a second one |

The result is one new file `reviews/<task-id>/<handle>.md` from `tasks/review-template.md`, judged by a maintainer.

## `lemma` (track D)

| Field | Meaning |
|---|---|
| `statement_file` | `tasks/statements/<task-id>.lean`: imports, CI-owned `Fairtally.Stmt.<x> : Prop` definitions, the line `-- fairtally: targets below`, then `theorem Fairtally.D.<x> : Fairtally.Stmt.<x> := by sorry` |
| `statement_sha256` | sha256 of the statement file (LF line endings); `tools/check_repo.py` checks it |
| `check_decls` | the `Fairtally.D.<x>` names; `tools/lean_check.py` appends `theorem _root_.Fairtally.Check.<x> : _root_.Fairtally.Stmt.<x> := _root_.Fairtally.D.<x>` and checks its axioms |

A submission is `submissions/<task-id>/Proof.lean`: the statement file with the same imports and an unchanged text above the marker, no `variable`, `include` or `omit`, and each `sorry` replaced. Only lemmas that are useful and not already in the library are listed; none is listed yet.
