# Design sketch: Word-RAM running time for `refute` (#4322 Milestone 4)

Copied into this repo on 2026-11-27 as the source for the m4-agent tasks. Later note: the phi row lemmas should be derived from the existing `Valid.phi_congr` and `phi_affine` theorems rather than re-proved by a new induction (an upstream review shelved a re-proof for this reason).

2026-11-27. Written by a planning agent from the upstream code at 1f332de7 + #8972. Two claims were spot-checked by hand: `phi` is set only at `initialState` (AffineDisperser4n.lean:104), `restrict` (Operations.lean:159) and `swap` (Operations.lean:612); and `Instr` has no oracle instruction (WordRAM/Defs.lean:255-266). Everything else is an estimate until a pilot confirms it.

Notation: N = n + C.size (bound on every name); E = 5n + 7·C.size (bound on steps and on equation names, #8971/#8972); L = number of circuit lines.

## Verdict
Feasible, conditional go. Functions in `State` are not a blocker. Estimate: 12k–15k lines in 11–13 PRs, about 25–35 agent sessions plus review rounds. Settle three questions with the maintainers first: how the oracle f is encoded, the word-width assumption, and the merge path for #8920. Then run a pilot (PRs A, B and `deleteGate` through both layers) and re-estimate.

## Layout (word width w ≥ N + 2)
- **params, aux, gates:** each is one bitmask word.
- **Arguments and literals:** an argument is coded as `const b ↦ b` and `node i ↦ i + 2`. A literal is `2·arg + neg`. `out` is one literal word.
- **Gate table:** indexed by J < N, three words per row: a 4-bit truth table, the left code and the right code. `subst` is a fixed bit permutation, and `IsAffineOp` is the parity of the truth table.
- **Equation table:** indexed by e < E, one word each: the terms mask in bits 0..N−1, the right-hand side at bit N, and an alive flag at bit N+1. The XORSAT row is the same packed format as #8920's `rowWord`.
- **Pairs:** a list of at most N 4-field records plus a count.
- **phi:** an explicit affine map stored as n row words, row i = (R_i mask, c_i), with phi val i = c_i ⊕ ⊕_{j∈R_i} val j. Each restriction or swap updates the rows that contain bit x, at O(n) per step. Validity gives R_i ⊆ params (via `Valid.phi_congr`), so the 2^d loop needs only the parameter values.

## Proof strategy
Two layers, following #8920.
1. **Pure concrete model:** a `CState` of words, related to the abstract state by `Rep cs S`. It must be a relation, because `gate` and `eqn` hold junk outside their domains. Prove that every primitive preserves `Rep`, then prove `cChoose = chooseStep?`, the 11 `applyStep` cases, and `evaluateAux` (via `Dense.decide`), `findAffineRep` and `findCounterexample`. One lemma, sorted `find?` equals an ascending bit scan, covers most of the searches.
2. **RAM:** `Code` for every concrete operation, with `ExecWithin` specs over a `StateAt` layout predicate, built from `Allocation`, `ListArray`, `CountingLoop`, `Call` and `MemoryWindow`. Tie-breaking must match the pure code exactly.

## Cost estimate
- `evaluateAux`: about 250 N² (using #8920's bound).
- `chooseStep?`: O(N²).
- `findAffineRep`: O(N³).
- `unitDelete`: O(N³), using a two-call membership test.
- Each point of the 2^d loop: O(nN + L + dN).
- **Total:** T ≤ c·(N⁴ + 2^d·N²), with c around 10³ to 10⁴, at w ≥ N + 2. Memory is O(N) words.

## PR plan (estimated lines)
- A: make #8920 callable: expose its code, generalize `exec_code` to any memory, add a frame lemma (300–500).
- B: encodings, `Rep`, the scan lemma and the phi row lemmas (1000–1300).
- C: concrete primitives (1200–1500).
- D: concrete `find*`/`chooseStep?` and composite `applyStep` cases. This is the hardest pure part, because of `andOnPairStep` (1200–1500).
- E: concrete `evaluateAux`, `findAffineRep`, `findCounterexample` and `allAssignments` indexing (1000–1300).
- F: RAM layout predicates and bitmask/scan combinators (800–1200).
- G1–G2: RAM primitives (about 1500).
- H1–H2: RAM searches and dispatch (about 1500).
- I: RAM `evaluateAux` and composite steps. This is the hardest RAM part, because of register pressure and elaboration time (about 1500).
- J: RAM initial-state builder, circuit and phi evaluation, and the 2^d loop (about 1500).
- K: main loop, encoding, `InputFits` and the final `ComputesInTime` theorem (600–900).

## Risks
1. The oracle f has no RAM instruction. Either pass f as a 2^n-word truth table (input placement is uncharged), or refactor `findCounterexample` to output its 2^d candidates. This needs maintainer sign-off.
2. #8920 is not merged yet, and its internals are private (handled by PR A).
3. The width assumption w ≥ N + 2 is not logarithmic. Multiword support would roughly double the effort.
4. Every deviation from the pure code's tie-breaking needs its own equality proof.
5. `Refuter.lean` is marked "upstream: candidate" and may change.
6. `wram_exec` may be slow on large `ram[]` blocks. The largest existing Word-RAM development is VariableElimination at 5036 lines.
