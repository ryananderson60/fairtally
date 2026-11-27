# Scanner results (cslib-frontier at df95183f + local feat/candidates; WSL, 10 GB, LEAN_NUM_THREADS=4)

Each probe size runs in its own `lake env lean` process with a 120 s cap (`probes/run_probes.sh` in the original scanner notes; in this repo the runner does the same job);
times are the in-process `IO.monoMsNow` delta around the evaluation (raw lines in
`docs/scanner-raw-timings.txt`). One machine, wall time: indicative only.

## 1. `NBP.pathCount` / `NBP.paths` (BranchingProgram/Nondeterministic.lean:131): GENUINE

Ladder program, node `k` with rectifiers to nodes `k-1` and `k-2`; the answer is a Fibonacci
number (a one-pass table computes it with `n` additions).

| n | pathCount | time |
|---|---|---|
| 10 | 89 | 6 ms |
| 14 | 610 | 222 ms |
| 18 | 4,181 | 7,021 ms |
| 20 | 10,946 | 40,525 ms |
| 22, 24, 26, 28 | n/a | > 120 s (timeout) |

Growth ≈ ×2.4 per node: exponential in the number of nodes. `decide (P.Accepts x)` runs this
through the `Decidable` instance, so evaluating a nondeterministic branching program by `decide` or
`#eval` is exponential on any program with shared sub-DAGs.

Fix sketch (mirrors `Program.evalVector` / #8970): `pathsVector x : NBP ι α n → Vector ℕ n`, one
`push` per node (the new entry sums the earlier vector's entries at the heads of the switched-on
wires), plus `@[csimp] theorem paths_eq : @paths = fun … => (pathsVector …).get`. Public
declarations, so `@[csimp]` is allowed. About 40–60 lines; no statement changes; every proof keeps
using the structural `paths`. Effort: 1 session.

## 2. `rrvWeakDesign` (Li/LinearStrongExtractor.lean:440, via `rrvFunctions` / `rrvBuildPrefix`): GENUINE

Documented as "**Explicit computable** RRV weak design … deterministically produces". Probe: the
sum of the encoded elements of all `m = 3` blocks, `d = 2`, growing `t` (universe size `t·d`).

| t | result | time |
|---|---|---|
| 2 | 9 | 2 ms |
| 3 | 22 | 172 ms |
| 4 | 42 | 23,763 ms |
| 5, 6, 7, 8 | n/a | > 120 s (timeout) |

Growth ×86 then ×138 per unit of `t`: far worse than the `m · d^t`-style potential computation the
construction needs. Cause (by reading): `rrvBuildPrefix` returns `Fin u → Fin d` built by
`Fin.snoc chosen (argMinFin … (fun v => rrvPotential prev … (Fin.snoc chosen v)))`; `argMinFin`
calls its argument about twice per candidate and recurses, and `rrvPotential` applies the prefix
function at every coordinate for every earlier function. Each stored prefix is a closure that
re-runs these minimisations when applied (Lean can float the `let chosen := …` into the lambda),
so the cost compounds across coordinates and across the `m` functions (`rrvFunctions` feeds every
earlier function to the next).

Fix sketch: build each prefix as a `Vector (Fin d) u` (or `List`) by one pass; compute
`argMinFin` over a precomputed `Vector ℕ d` of potentials; keep the private recursive definitions
for proofs and add a `@[csimp]`-style bridge or reprove the two `private` lemmas against the vector
version (`private` defs cannot carry `@[csimp]`, so as in #8970 the fix is to redefine the private
function through the vector). Effort: 1–2 sessions.

## 3. `answersUpTo` (UniformLearning/AdaptiveCircuit.lean:84)

Adaptive queries where query `i` is the parity of all earlier answers (so it reads each one):

| q | time |
|---|---|
| 4 | 0 ms |
| 8 | 399 ms |
| 12 | > 120 s (timeout; q = 14–20 not run) |

Exponential: each stored answer is recomputed every time a later query reads it. Verdict: genuine
exponential evaluation, but LOW priority, because only theorem statements use `answersUpTo` in the
library (no executed client found). Fix if ever executed: build the answers as a `Vector Bool k`
in one pass.

## Verdicts on the static shortlist

See `candidates.md`. Deliberate exponential specs (not bugs): `Program.gateFormula` (circuit to
formula unfolding), `NBP.tests` (lists every path). False positives: functions returning values,
arrays or pairs (`parityProgram`, `childPass`, `rootPass`, `garble`, `powRot`). Low priority:
`HeldKarp.table` (function-update chain makes each lookup linear in the table size; entries are
computed once; Held–Karp is exponential by design and a Word-RAM version exists).
