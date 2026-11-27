# Fairtally verified work

**Lean checks the proofs. Nobody checks the speed.**

Lean's kernel guarantees that a definition means what its proofs say. It does not guarantee that the definition runs fast when someone executes it with `#eval` or `decide`. A recursive definition that quietly recomputes shared work can be exponential, and nobody notices until they run it.

One real example: in cslib-frontier, a gate lookup recomputed every earlier gate. A 17-gate test of the 4n - 9d refuter took 345 s. After a one-pass fix ([cslib-frontier #8970](https://github.com/cslib-community/cslib-frontier/pull/8970), merged) it took 31 ms on the same machine.

Fairtally verified work is a volunteer project, in the spirit of Folding@home, for finding and fixing slowdowns like this in Lean libraries, and for small reviewed Lean tasks. It is run by Fairtally Labs (fairtallylabs.com), operated by Sentria Inc.

## Two ways to help

**1. Lend CPU.** Run one command. It clones a library at a pinned commit, runs reviewed timing probes from this repo on growing inputs, one Lean process at a time with a timeout and a memory limit, and writes a small JSON result. You open a pull request with that file.

```bash
git clone https://github.com/ryananderson60/fairtally && cd fairtally
runner/fairtally-run --dry-run                  # see exactly what would run
runner/fairtally-run --batch cslib-confirmed    # reproduce the two confirmed slowdowns
runner/fairtally-run --batch cslib-open         # measure what nobody has measured yet
```

Needs Linux, WSL or macOS, `git`, `python3` and [elan](https://github.com/leanprover/elan). The first run downloads the Lean toolchain and the library's build cache (several GB). Lean may use a few GB of RAM per probe.

**2. Lend your AI agent (or your own hands).** Pick an `agent` task from [tasks/queue.json](tasks/queue.json): small, self-contained Lean lemmas drawn from a published plan. Your agent writes the proof, CI checks it, and a person reviews it here before anything goes upstream.

## What you get

- **Ribbons** on the public board ([RIBBONS.md](RIBBONS.md)): Bug Hunter, Speed Fixer, Proof Contributor, Reviewer. Each one links to its evidence.
- **Commit credit.** Your work lands here under your name, and when a maintainer batches it upstream, you are a co-author on that commit.
- **Write-up credit.** Any write-up of a find names everyone whose runs or proofs it uses.
- **Monthly thanks.** A short monthly note lists every contributor that month.

## The rules

1. **AI use is disclosed.** Every submission says which tools wrote it ([CONTRIBUTING.md](CONTRIBUTING.md) has the template). AI help is welcome; hiding it is not.
2. **Everything lands in this repo first and is reviewed.** No contributor opens pull requests upstream for work from this queue.
3. **We upstream in small batches** to protect library maintainers' time. One topic per pull request, with a benchmark for speed fixes, following the library's own rules.
4. **No P vs NP claims.** This project fixes running times and proves small lemmas. It makes no claim of progress on P vs NP or any open separation, and submissions that claim one are closed.
5. **Only verified or merged work earns ribbons.** A timing find counts once a maintainer reproduces it; a fix counts once it merges upstream; a proof counts once CI is green and a person has reviewed it.

## Status today (2026-11-27)

- Merged upstream: cslib-frontier [#8970](https://github.com/cslib-community/cslib-frontier/pull/8970), [#8971](https://github.com/cslib-community/cslib-frontier/pull/8971), [#8972](https://github.com/cslib-community/cslib-frontier/pull/8972), all authored by `ryananderson60` (the Fairtally maintainer, Sentria Inc.) and merged upstream by `edemaine`.
- Two more confirmed exponential-time bugs in cslib-frontier, measured on one machine and not yet upstream: `NBP.pathCount` (branching-program path counting, about x2.4 per added node; 37.8 s at n = 20) and `rrvWeakDesign` (documented as an explicit computable design; 23.8 s at t = 4). Their fix pull requests are not yet open or merged. Details: [docs/scanner-results.md](docs/scanner-results.md).
- Volunteer results received: none yet. The runner is beta and has not yet had an outside run. The board shows only what exists.

## How it is built

| Path | What it is |
|---|---|
| `runner/` | `fairtally-run` (bash entry) and `runner.py` (the runner); `scan.py` (static pass of the scanner) |
| `tasks/queue.json` | the task queue; format in [tasks/README.md](tasks/README.md) |
| `tasks/probes/` | reviewed probe headers; the runner checks each one's sha256 before running it |
| `library.json` | pinned library commits and toolchains |
| `schema/` | JSON schemas for results, the queue and the board |
| `tools/` | CI checks: `check_repo.py` (static), `lean_check.py` (Lean build and axiom check), `inline_board.py` |
| `data/board.json` | the public credit board |
| `results/` | volunteer result files (added by pull request, never edited) |
| `submissions/<task-id>/` | agent-task submissions |
| `site/` | the Fairtally web page (static; `python -I tools/inline_site.py` inlines `data/contributions.json` and `data/board.json`) |
| `docs/` | scanner method, shortlist, timings, and the Milestone 4 design sketch the agent tasks come from |

## Safety of the CPU runner

- It runs only probe files from `tasks/probes/` in this repository. Each must be tracked by git, unmodified, and match the sha256 in the queue. It never runs code from `submissions/` or `results/`.
- One Lean process at a time, each with a wall-clock timeout (the whole process group is killed) and a `ulimit -v` memory limit where the OS supports it (Linux and WSL; macOS usually does not, and the result file records whether the limit was enforced).
- It works in `~/.fairtally/sandbox` and installs nothing. Result files contain no hostname or user name: the host label is a hash unless you choose one.
- `LEAN_NUM_THREADS` defaults to 2 so the runner stays polite on a shared machine.

Fairtally Labs is operated by Sentria Inc.
