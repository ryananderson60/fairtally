# leanprover/cslib: Program.eval and Program.depths exponential when executed

Found with the Fairtally runtime scanner; reproduced on two machines (WSL and a clean GitHub-hosted ubuntu-24.04 runner). leanprover/cslib commit 18852ce9cdcbfdcf13c30603238b560c8abc0639, Lean v4.37.0-rc1.


`Cslib.Circuits.Program.eval` (Cslib/Computability/Circuit/Program.lean:311-320, commit 18852ce9)
is defined as

```lean
  | .gate p line =>
      let prior := p.eval i x
      Fin.lastCases (line.eval i x prior) prior
```

In compiled code (`#eval`, programs, `native_decide`) this is exponential in the number of gates on any
program with shared gates: `prior` is a function, so each lookup re-evaluates the earlier gates, and
`Fin.lastCases` receives the last-gate value as a strict argument, so it is computed even for lookups of
earlier gates. `Program.depths` (lines 351-358) has the same shape.

Reproduction (one binary operation interpreted as `Nat` addition; gate k = add(gate k-1, gate k-2)):

| last gate index | `Program.eval` | `Program.depths` |
|---|---|---|
| 14 | 0.32 s | 0.42 s |
| 16 | 1.9 s | 2.5 s |
| 18 | 11.3 s | 14.3 s |
| 20 | 64.6 s | 84.5 s |
| 22 | > 120 s | > 120 s |

GitHub-hosted ubuntu-24.04 runner, 2 vCPU, Lean v4.37.0-rc1, one process per size; a second machine shows
the same x2.4 per gate. Probe file: Probe.lean.tmpl and run_probe.sh in this folder.

Nothing in the repository executes this on large inputs today (the tests check 2-gate circuits by `rfl`
and `decide`), so CI is unaffected. Suggested fix: a one-pass `Program.evalVector : Vector U gateCount`
(one `push` per gate), a lemma `(p.evalVector i x)[j] = p.eval i x j`, and
`@[csimp] theorem eval_eq_evalFast : @Program.eval = @Program.evalFast`, leaving the structural
definition for proofs; the same for `depths`. About 65 lines including a test. A sketch compiles against
this commit and evaluates 10,001 gates in 0.16 s.
