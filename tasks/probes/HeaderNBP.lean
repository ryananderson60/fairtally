import CslibFrontier.Computability.BranchingProgram.Nondeterministic

/-!
Runtime probe for `NBP.paths` / `NBP.pathCount` (BranchingProgram/Nondeterministic.lean), which
`decide (P.Accepts x)` executes through the `Decidable` instance.

Ladder program: node `k ≥ 2` has two rectifiers (always on), to nodes `k - 1` and `k - 2`; node 1
has one rectifier to the target. The path count is a Fibonacci number, so it has `O(n)` bits and a
one-pass table computes it with `O(n)` additions; plain recursion visits every path.
-/

open Cslib.BranchingPrograms

def timeIt (label : String) (f : Unit → String) : IO Unit := do
  let t0 ← IO.monoMsNow
  let v := f ()
  IO.println s!"{label} -> {v}"
  let t1 ← IO.monoMsNow
  IO.println s!"  {t1 - t0} ms"

/-- The ladder program with `n + 1` nodes. -/
def ladderNBP : (n : ℕ) → NBP Unit Bool (n + 1)
  | 0 => .target
  | n + 1 =>
    let wires : List (NBP.Wire Unit Bool (n + 1)) :=
      if h : 1 ≤ n then [⟨⟨n, by omega⟩, none⟩, ⟨⟨n - 1, by omega⟩, none⟩] else [⟨⟨n, by omega⟩, none⟩]
    .node (ladderNBP n) wires

