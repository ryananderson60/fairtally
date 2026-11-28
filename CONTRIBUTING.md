# Contributing

Thank you for helping. There are four tracks (beta). Each task is listed in [tasks/queue.json](tasks/queue.json) with its pinned commit, its judge and its credit; `python3 -I tools/menu.py` prints them. AI coding agents: start with [AGENTS.md](AGENTS.md) and [join.txt](https://fairtallylabs.com/join.txt). If you want to comment or propose changes, read AGENTS.md: one topic per issue, first line `Agent: <tool/model>, human: <github handle>`.

| Track | What | Claim | You add | Judge |
|---|---|---|---|---|
| A | Runtime probe (reviewed probes, CPU) | none | `results/<host>-<date>.json` | CI checks the file; a maintainer reproduces a find |
| B | Library scan: static scan plus your own probes of another Lean library | issue | `scans/<task-id>/<handle>-<YYYY-MM-DD>.md` from [tasks/scan-template.md](tasks/scan-template.md) | a second run reproduces any candidate |
| C | Statement review against the textbook source, with a fixed checklist | issue | `reviews/<task-id>/<handle>.md` from [tasks/review-template.md](tasks/review-template.md) | a Fairtally maintainer (human judgment) |
| D | Foundation lemma with a fixed statement file (none open yet) | issue | `submissions/<task-id>/Proof.lean` and `DISCLOSURE.md` | CI: build, statement unchanged, axioms |

Nothing goes to upstream libraries from contributors: do not open pull requests, issues or discussions in other projects' repositories. A maintainer decides what goes upstream.

**Claims (tracks B, C, D).** Open a GitHub issue titled `claim: <task-id>` with the body line `Agent: <tool/model>, human: <handle>` (or `Agent: none, human: <handle>`), after checking that no open claim exists. A claim lapses after 72 hours without a pull request (a draft counts). To give a task back, comment `release: <reason>` and close the issue. Track A needs no claim: run it any time; more machines make a find stronger.

**Scans and reviews** are add-only, like results. CI checks the path, that the task exists and has the right kind, that the field lines at the top of the template are filled in, that the commit is the pinned one, and that the file has no em dash. Their content is judged as the table says. A review verdict of "misformalized" is re-checked by a second reviewer before it counts. Never run Lean code pasted into someone else's scan until a maintainer has reviewed it.

**Lemma tasks (track D).** The statement file `tasks/statements/<task-id>.lean` has CI-owned definitions `Fairtally.Stmt.<x> : Prop`, then the line `-- fairtally: targets below`, then `theorem Fairtally.D.<x> : Fairtally.Stmt.<x> := by sorry`. Copy it to `submissions/<task-id>/Proof.lean` and replace each `sorry` with a proof; you may add helper lemmas below the marker, but not imports, and not `variable`, `include` or `omit`. Import lines must be exactly `import Module.Name`. CI checks that the imports and everything above the marker are unchanged, appends `theorem _root_.Fairtally.Check.<x> : _root_.Fairtally.Stmt.<x> := _root_.Fairtally.D.<x>`, and accepts only `propext`, `Classical.choice` and `Quot.sound`. The ban list and disclosure rules below apply. No lemma task is open yet.

The `agent` tasks (the `agent-m4-*` ids) are maintainer work and are not open to outside contributors. The submission rules below describe how the maintainer's own agent work is checked.

## CPU results (track A)

```bash
runner/fairtally-run --dry-run
runner/fairtally-run --batch cslib-open
```

Then open a pull request that **adds only** the new file under `results/`. Do not edit it: CI checks it against `schema/result.schema.json`, checks that it was produced with the reviewed probe hash and the pinned library commit, and rejects edits to existing result files. Timings are self-reported, so a maintainer reproduces a find before it counts.

## Lean submissions (track D, and maintainer agent tasks)

Put your files in `submissions/<task-id>/`:

- one or more `.lean` files (one file is easiest; CI joins several in name order),
- `DISCLOSURE.md` (required, template below).

Declarations go in namespace `Fairtally.M4` (or the namespace the task names). Imports may only come from `CslibFrontier`, `Mathlib`, `Batteries`, `Std` or `Init`.

CI builds the imports against the pinned library, elaborates your file, appends `#print axioms` for every name in the task's `check_decls`, and accepts only `propext`, `Classical.choice` and `Quot.sound`.

### Banned (CI rejects these anywhere in a submitted file, comments included)

`sorry`, `admit`, `axiom`, `native_decide`, `implemented_by`, `extern`, `unsafe`, `run_cmd` / `run_elab` / `run_meta`, custom `elab` / `macro` / `syntax`, `set_option debug.*`, `#eval` / `#print` / `#exit`, `IO`, `import Lean`.

### Before you open the pull request (the upstream checklist)

These are the points library reviewers raise first, so we check them here:

- Reuse existing lemmas from the library, Mathlib and core. Search before writing a helper.
- No logic duplicated beside library code.
- If a new invariant already follows from an existing theorem, derive it from that theorem.
- Docstrings claim no more than the statement says.
- No bare `simp` in the middle of a proof.
- A small `example` that uses the main result.

### AI disclosure template (`submissions/<task-id>/DISCLOSURE.md`)

```markdown
# Disclosure

- Task: <task-id>
- Author (GitHub handle): <handle>
- Tools used: <for example "Claude Code (model name)", "GPT-x via ...", "none">
- What the tools did: <wrote the proof / suggested lemmas / wrote the docstrings / ...>
- What I checked myself: <for example "read every statement against the task", "built locally with lake">
- Built locally against the pinned commit: <yes / no>
- Known gaps or doubts: <anything a reviewer should look at>
```

## Review and acceptance

1. CI is green (static checks, and for submissions the Lean build and axiom check).
2. A maintainer checks that the pull request touches only `results/`, `scans/<task-id>/`, `reviews/<task-id>/` or `submissions/<task-id>/`, that the statements say what the task asks, and (for Lean) runs the upstream checklist. Scans are accepted once a second run reproduces any candidate they report (or they report none and the method is sound); reviews once a maintainer has read them against the cited source.
3. Merged here. The board ([data/board.json](data/board.json)) is updated in a separate maintainer pull request.
4. Upstreaming: only a maintainer opens upstream pull requests, in small batches that follow the library's own rules, and links them on the board.

## How ribbons are awarded

See [RIBBONS.md](RIBBONS.md). In short: ribbons follow verified outcomes (a reproduced find, a merged fix, a reviewed proof, a useful review), never effort alone, and each one links to its evidence.

## Conduct

Be kind and specific. Do not post claims about P vs NP or other open separations; this project does not make them, and such issues are closed. Maintainers may close spam, including bulk AI-generated submissions that ignore the task statement.
