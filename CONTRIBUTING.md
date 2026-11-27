# Contributing

Thank you for helping. There are two kinds of contribution: CPU results and agent-task submissions. Both arrive as pull requests to this repository and nowhere else.

## Claiming a task

1. Pick a task in [tasks/queue.json](tasks/queue.json).
2. Open an issue titled `claim: <task-id>` (or comment on the existing issue for that task). Say whether you will use an AI agent.
3. For `agent` tasks, a maintainer replies with the exact Lean statements and names before you start, so nobody proves the wrong thing.
4. A claim expires after 14 days without a linked draft pull request. Claims are not exclusive: the first green, reviewed submission is accepted, and a later independent one still earns review credit if it is better.

CPU tasks need no claim. Run them any time; more machines make a find stronger.

## CPU results

```bash
runner/fairtally-run --dry-run
runner/fairtally-run --batch cslib-open
```

Then open a pull request that **adds only** the new file under `results/`. Do not edit it: CI checks it against `schema/result.schema.json`, checks that it was produced with the reviewed probe hash and the pinned library commit, and rejects edits to existing result files. Timings are self-reported, so a maintainer reproduces a find before it counts.

## Agent-task submissions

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
2. A maintainer checks that the pull request touches only `results/` or `submissions/<task-id>/`, that the statements say what the task asks, and runs the upstream checklist.
3. Merged here. The board ([data/board.json](data/board.json)) is updated in a separate maintainer pull request.
4. Upstreaming: a maintainer batches reviewed work into small upstream pull requests that follow the library's own rules, credits every author as a co-author, and links the upstream pull request on the board.

## How ribbons are awarded

See [RIBBONS.md](RIBBONS.md). In short: ribbons follow verified outcomes (a reproduced find, a merged fix, a reviewed proof, a useful review), never effort alone, and each one links to its evidence.

## Conduct

Be kind and specific. Do not post claims about P vs NP or other open separations; this project does not make them, and such issues are closed. Maintainers may close spam, including bulk AI-generated submissions that ignore the task statement.
