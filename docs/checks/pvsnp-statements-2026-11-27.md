# P vs NP in Lean: statement review of pequalnp and Left to Solve

Fairtally (Sentria Inc.), 2026-11-27. Read-only review. Nothing was built or run from either repository. This reviews how P and NP are **defined**; neither project claims P vs NP is solved, and neither do we.

## Shared foundation

Both projects define P and NP on Mathlib's `Turing.TM2ComputableInPolyTime` (`Mathlib/Computability/TuringMachine/Computable.lean`). One machine has one polynomial time bound, fixed before the input is chosen, so the bound is uniform. Finitely many stacks, labels and states. Our judgement: not degenerate (multi-stack machines with finite control are polynomially equivalent to multitape machines). Neither project has a machine-checked theorem linking this model to a standard multitape machine.

## pequalnp (`open-goat/pequalnp-proofs` at `05af733`)

- Definitions: `lean/PEqualNP/Defs/Base.lean` lines 55-64 (`P`, `NP`), Mathlib only, Lean v4.36.0.
- NP uses the standard verifier form (Arora-Barak Def. 2.1): a polynomial-time relation and a polynomial certificate bound, quantified in the usual order. Inputs are raw bit lists.
- Supporting theorems stated in the repository (we did not build them): P ⊆ NP, P ⊊ EXP, NP ⊆ EXP, NP ⊊ NEXP, Cook-Levin, 3-SAT NP-complete, 2-SAT in P, a Baker-Gill-Solovay oracle. If sound, they rule out a collapsed or vacuous model.
- No top-level `P ≠ NP` target theorem; the goal is stated on the website. README: "No statement here says that P versus NP is settled."
- **Verdict: faithful.** Concerns are low: no frozen top-level target file, no model-equivalence theorem.

## Left to Solve (`GuillaumeBAUD-coder/open-math-agents` at `a3788a0`)

- The statement is imported from google-deepmind/formal-conjectures at `9097e2f`: `theorem P_ne_NP : P ≠ NP` in `FormalConjectures/Millennium/PvsNP.lean` (body `sorry` by the formal-conjectures convention; the type is the target).
- Definitions: `FormalConjecturesForMathlib/Computability/Complexity.lean` lines 81-96. Same verifier form. Bit lists use a self-delimiting encoding of 3 bits per bit, which is polynomially equivalent to the identity.
- P vs NP is listed as open. There is no proof file for it.
- **Verdict: likely faithful.** Concerns are low: little internal evidence against a collapsed model (no Cook-Levin or P ⊊ EXP against these exact definitions), and the definitions sit outside Mathlib review.

## For reference

cslib-frontier defines `P enc` and `NP enc` over multitape machines with an explicit encoding, and certificates of exact length. These are standard, polynomially equivalent variants. No project proves the equivalence formally.
