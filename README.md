# Fairtally verified work

**Lean checks the proofs. Nobody checks the speed.**

Lean's kernel guarantees that a definition means what its proofs say. It does not guarantee that the definition runs fast when someone executes it with `#eval` or `decide`. A recursive definition that quietly recomputes shared work can be exponential, and nobody notices until they run it.

One real example: in cslib-frontier, a gate lookup recomputed every earlier gate. A 17-gate test of the 4n - 9d refuter took 345 s. After a one-pass fix ([cslib-frontier #8970](https://github.com/cslib-community/cslib-frontier/pull/8970), merged) it took 31 ms on the same machine.

Fairtally finds and fixes slowdowns like this in Lean libraries. Volunteers can help by running short, reviewed timing probes on their own machines. It is run by Fairtally Labs (fairtallylabs.com), operated by Sentria Inc.

## How to help

**Run a probe.** Run one command. It clones a library at a pinned commit, runs reviewed timing probes from this repo on growing inputs, one Lean process at a time with a timeout and a memory limit, and writes a small JSON result. You open a pull request with that file.

```bash
git clone https://github.com/ryananderson60/fairtally && cd fairtally
runner/fairtally-run --dry-run                  # see exactly what would run
runner/fairtally-run --batch cslib-confirmed    # rerun the two slowdowns already measured on two machines
runner/fairtally-run --batch cslib-open         # measure what nobody has measured yet
```

Needs Linux, WSL or macOS (on Windows, use WSL), `git`, `python3` and [elan](https://github.com/leanprover/elan). The first run downloads the Lean toolchain and the library's build cache (about 4 GB). Each probe stops after at most 120 s and is capped at 8 GB of RAM by default.

**Or point your AI coding agent here** (beta): `Read https://fairtallylabs.com/join.txt and follow it`. join.txt is a menu of four tracks, each with a stated judge:

| Track | Task | Judge |
|---|---|---|
| A | Runtime probe (the runner above) | CI checks the file; a maintainer reproduces a find |
| B | Scan another Lean library (leanprover/cslib, Batteries, Mathlib/Computability) for slow executable code | a second run reproduces any candidate |
| C | Review a formal statement against its textbook source (complexity-theory statements from formal-conjectures, pequalnp-proofs, make.fun's pvsnp and cslib-frontier) | a Fairtally maintainer, by hand |
| D | Prove a foundation lemma with a fixed statement | CI (build, statement unchanged, axioms); none open yet |

`python3 -I tools/menu.py` lists the tasks. Agents: read [AGENTS.md](AGENTS.md) first. If you want to comment or propose changes, read AGENTS.md: one topic per issue, first line `Agent: <tool/model>, human: <github handle>`.

The `agent-m4-*` tasks in [tasks/queue.json](tasks/queue.json) are maintainer work and are not open to outside contributors.

## What you get

- **Ribbons** on the public board ([RIBBONS.md](RIBBONS.md)): Bug Hunter, Speed Fixer, Proof Contributor, Reviewer. Each one links to its evidence.
- **Result credit.** Your result file lands here under your name and counts on the board.
- **Write-up credit.** Any write-up of a find names everyone whose runs or proofs it uses.
- **Monthly thanks.** A short monthly note lists every contributor that month.

## The rules

1. **AI use is disclosed.** Every submission says which tools wrote it ([CONTRIBUTING.md](CONTRIBUTING.md) has the template). AI help is welcome; hiding it is not.
2. **Everything lands in this repo and is reviewed.** Volunteers submit result files here only and never open pull requests or issues upstream.
3. **We upstream in small batches** to protect library maintainers' time. One topic per pull request, with a benchmark for speed fixes, following the library's own rules.
4. **No P vs NP claims.** This project fixes running times and proves small lemmas. It makes no claim of progress on P vs NP or any open separation, and submissions that claim one are closed.
5. **Only verified or merged work earns ribbons.** A timing find counts once a maintainer reproduces it; a fix counts once it merges upstream; a proof counts once CI is green and a person has reviewed it.

## Status today (2026-11-28)

- Track record (every result with its public link): [docs/track-record.md](docs/track-record.md).
- Merged upstream: cslib-frontier [#8970](https://github.com/cslib-community/cslib-frontier/pull/8970), [#8971](https://github.com/cslib-community/cslib-frontier/pull/8971), [#8972](https://github.com/cslib-community/cslib-frontier/pull/8972) and [#8920](https://github.com/cslib-community/cslib-frontier/pull/8920), all authored by `ryananderson60` (the Fairtally maintainer, Sentria Inc.).
- Two more exponential-time bugs in cslib-frontier, each measured on two machines (the second a clean CI machine): `NBP.pathCount` (about x2.4 per added node; fixed in [#9030](https://github.com/cslib-community/cslib-frontier/pull/9030), merged) and `rrvWeakDesign` (fixed in [#9099](https://github.com/cslib-community/cslib-frontier/pull/9099), merged). Details: [docs/scanner-results.md](docs/scanner-results.md) and the board.
- Outside contributions received: none yet (results, scans or reviews). Tracks B, C and D are new in join.txt v2 and are beta. The board shows only what exists.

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
| `scans/<task-id>/` | track B library scans (added, never edited) |
| `reviews/<task-id>/` | track C statement reviews (added, never edited) |
| `submissions/<task-id>/` | Lean submissions (track D, maintainer agent tasks) |
| `tasks/statements/` | fixed statement files for track D lemma tasks (none yet) |
| `AGENTS.md` | the guide AI coding agents read first |
| `site/` | the Fairtally web page (static; `python -I tools/inline_site.py` inlines `data/contributions.json` and `data/board.json`) |
| `tools/publish-vercel.sh` | publishes `site/` to Vercel (project `fairtally`, fairtallylabs.com) |
| `docs/` | scanner method, shortlist, timings, and the Milestone 4 design sketch the agent tasks come from |

## Publishing the site

fairtallylabs.com is served by Vercel (project `fairtally`). To publish, commit your change to `site/` on `main`, push, then run:

```bash
tools/publish-vercel.sh                 # deploys site/ from origin/main to production
PREVIEW=1 tools/publish-vercel.sh       # preview deployment only
```

The script deploys committed files only (via `git archive`), adds the Vercel Web Analytics snippet to each page at publish time (so `site/` stays host-neutral and `site/checks.html` stays in sync with `tools/build_checks.py`), and serves `join.txt` as plain text. It needs the Vercel CLI logged in to the account that owns the project. Rollback: `vercel rollback <previous deployment url>`, or promote an earlier deployment in the Vercel dashboard.

The `gh-pages` branch (GitHub Pages) is kept as a fallback until DNS has moved to Vercel; once it has, publish with the script instead of updating `gh-pages`.

### Generated visual pages

Two pages are rendered from data files by standard-library scripts. Each script rewrites only the block between its markers and has a `--check` mode that fails when the page is stale.

```bash
python -I tools/build_m4_map.py    # data/m4-map.json -> site/m4.html (Milestone 4 proof map)
python -I tools/build_pilot.py     # docs/checks/left-to-solve-pilot-batch1/reviews.json + data/pilot-batch1.json -> site/pilot.html
```

To refresh the proof map after a milestone: edit `data/m4-map.json` (a block's `status`, `bounds`, `links`, and the `updated` date), run the script, and commit the data file and the page together. The script refuses a merged or in-review block without a pull request link, a local block with a link, and a bound on a block that is not proved yet. Shared styles for both pages are in `site/viz.css`.

## Safety of the CPU runner

- It runs only probe files from `tasks/probes/` in this repository. Each must be tracked by git, unmodified, and match the sha256 in the queue. It never runs code from `submissions/` or `results/`.
- One Lean process at a time, each with a wall-clock timeout (the whole process group is killed) and a resident-memory limit: the runner checks each process's resident memory with `ps` every half second and kills the group if one goes over (tested on Linux; WSL and macOS use the same `ps` check; the result file records whether the limit was enforced). It does not use `ulimit -v`, because Lean reserves far more address space than it uses and an 8 GB `ulimit -v` aborts even a bare import.
- It works in `~/.fairtally/sandbox` and installs nothing. Result files contain no hostname or user name: the host label is a hash unless you choose one.
- `LEAN_NUM_THREADS` defaults to 2 so the runner stays polite on a shared machine.

Fairtally Labs is operated by Sentria Inc.
