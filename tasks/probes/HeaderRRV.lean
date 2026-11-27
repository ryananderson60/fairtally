import CslibFrontier.Foundations.Combinatorics.AffineDisperser.Li.LinearStrongExtractor
import CslibFrontier.MachineLearning.UniformLearning.AdaptiveCircuit

/-!
Runtime probes for scanner candidates (local triage, not upstream).

* `rrvWeakDesign` (Li/LinearStrongExtractor.lean): advertised as an explicit computable design,
  built from the private `rrvBuildPrefix` / `rrvFunctions`.
* `answersUpTo` (UniformLearning/AdaptiveCircuit.lean): adaptive query answers stored as
  `Fin k → Bool` built by `Fin.snoc` over the previous answers.
-/

open Cslib

def timeIt (label : String) (f : Unit → String) : IO Unit := do
  let t0 ← IO.monoMsNow
  let v := f ()
  IO.println s!"{label} -> {v}"
  let t1 ← IO.monoMsNow
  IO.println s!"  {t1 - t0} ms"

/-- All blocks of the RRV design for parameters `t`, `d = 2`, `m`: sum of the encoded elements. -/
def rrvSum (t m : ℕ) : ℕ :=
  (List.finRange m).foldl (fun acc i =>
    acc + ((Cslib.AffineDisperser.Li.rrvWeakDesign t 2 m (by decide)).block i).sum (fun x => x.val)) 0

/-- Adaptive queries: query `i` is the parity of all earlier answers (so it reads every one). -/
def adaptiveQ (q : ℕ) : (i : Fin q) → (Fin i → Bool) → Unit → Bool :=
  fun i a _ => (List.finRange i).foldl (fun acc j => acc ^^ a j) true

def answersAll (q : ℕ) : ℕ :=
  let a := Cslib.MachineLearning.UniformLearning.QueryLearner.answersUpTo (ι := Unit)
    (adaptiveQ q) (fun g => g ()) q le_rfl
  (List.finRange q).foldl (fun acc j => acc + (a j).toNat) 0

