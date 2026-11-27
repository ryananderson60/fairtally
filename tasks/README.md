# Task queue format

All tasks live in `tasks/queue.json` (schema: `schema/queue.schema.json`). Only maintainers edit it. JSON was chosen over YAML so the runner and CI need nothing beyond the Python standard library.

## Common fields

| Field | Meaning |
|---|---|
| `id` | unique, lowercase with dashes |
| `kind` | `cpu-probe`, `static-scan` or `agent` |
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
