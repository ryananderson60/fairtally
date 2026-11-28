# FrontierMath: Erdős, a 10-statement faithfulness check

Prepared 2026-11-28 by Sentria Inc. (drafted with an AI assistant, Claude; every claim below was checked against the files cited). Sent to Epoch AI via its contact form on 2026-11-28.

## What was checked

- Statements: `epoch-research/LeanOpenProblems`, `apn/data/erdos/Isolated/` at commit `6d71225` (the shipped task files). Upstream source: formal-conjectures (FC) at pin `f5f23b44` (2026-09-18), vendored as `apn/data/erdos/Sources/`.
- Informal side: the docstrings (which quote erdosproblems.com), Terence Tao's `teorth/erdosproblems` status data (`data/problems.yaml`, commit `3d9fd1c`, 2026-11-24), FC `main` at `f606af16` (2026-11-27), and the cited literature. erdosproblems.com itself was not scraped.
- Per statement: offsets and index ranges, quantifier order, junk values (division by zero, `sInf ∅ = 0`, `ncard` of infinite sets, real `liminf`/`sSup` of unbounded sets), the exact claim (asymptotic or for all n, constants), and whether the current status matches "open".
- Not done: no FC build and no re-check of linked proofs. Elaboration questions for problems 30, 242 and 647 were checked by compiling copies against Mathlib (appendix).

## Summary

All 10 sampled statements look like faithful formalizations. The main finding is about status: for several of the 68 selected statements, a solution or formal proof has been recorded since the 2026-09-18 pin, so the benchmark may be scoring tasks with a known, public answer.

## The 10 sampled statements

| Problem | Lean name, file:line | Verdict | Evidence |
|---|---|---|---|
| 1 | `Erdos1.erdos_1`, Iso `Erdos1.erdos_1.lean:45` | Faithful | `∃ C > 0, ∀ N A, IsSumDistinctSet A N → N ≠ 0 → C * 2^\|A\| < N` is "N ≫ 2^n"; `N ≠ 0` needed for A = ∅. Status: disproved (teorth "disproved (Lean)", 2026-09-03); the shipped file removes FC's negation as documented. |
| 3 | `Erdos3.erdos_3`, Iso `Erdos3.erdos_3.lean:31` | Faithful; status changed | Divergence and arbitrarily long APs encoded correctly. FC #6898 (merged 2026-10-11) marks it solved with a linked Lean proof (openai/math); FC main statement is the same proposition. |
| 7 | `Erdos7.erdos_7`, Iso `Erdos7.erdos_7.lean:32` | Faithful | Covering system with distinct odd moduli encoded correctly. teorth: open. |
| 20 | `Erdos20.erdos_20`, Iso `Erdos20.erdos_20.lean:42` | Faithful | `sInf` set nonempty by Erdős–Rado; no junk values. teorth: open. |
| 30 | `Erdos30.erdos_30`, Iso `Erdos30.erdos_30.lean:37` | Faithful | `h N - √N` elaborates in ℝ (compiled); matches `√N + O_ε(N^ε)`. teorth: open. |
| 41 | `Erdos41.erdos_41`, Iso `Erdos41.erdos_41.lean:51` | Faithful | Real `liminf` junk value cannot occur (ratio bounded for B₃ sets). teorth: open. |
| 97 | `Erdos97.erdos_97`, Iso `Erdos97.erdos_97.lean:75` | Faithful; status changed | teorth records it disproved (informal, 2026-10-16); FC still says open. |
| 107 | `Erdos107.erdos_107`, Iso `Erdos107.erdos_107.lean:46` | Faithful | `sInf` over an upward-closed nonempty set; small values match `2^(n-2)+1`. |
| 138 | `Erdos138.erdos_138`, Iso `Erdos138.erdos_138.lean:62` | Faithful; status changed | FC #6898 marks it solved with a linked Lean proof; identical statement on FC main. |
| 1057 | `Erdos1057.erdos_1057`, Iso `Erdos1057.erdos_1057.lean:52` | Faithful | Carmichael definition and `log C(x)/log x → 1` match "C(x) = x^{1-o(1)}". |

## Status sweep over all 68 selected statements

| Statement | At pin | Now | Source |
|---|---|---|---|
| Erdos3, 138, 184, 371, 431, 952, 970 | research open | solved, Lean proof linked | FC #6898 |
| Erdos508.HadwigerNelsonProblem.eq5 | research open | answered: FC main marks `6 ≤ χ(ℝ²)` solved and links a Lean proof in openai/math (the FC theorem body itself is `sorry`) | FC main `ErdosProblems/508.lean` (f606af16, line 77-81) |
| Erdos97 | research open | disproved (informal) | teorth 2026-10-16; FC still open |
| Erdos595 | research open | "not disprovable" | teorth 2026-10-26 |

We did not check that every linked proof is exactly the shipped proposition; for 3 and 138 we compared statement text and found the same proposition.

## Suggested actions (for Epoch to weigh)

1. Mark or rescore the 7 statements with linked Lean proofs and `508.eq5`: their proofs are public, and models trained after October 2026 may have seen them.
2. Check 97 against the disproof teorth cites, and consider telling FC, which still lists it as open.
3. Note on 595 that, per teorth, a disproof is impossible.

## Appendix: elaboration checks

- `Erdos647.erdos_647`: elaborates as `iSup (fun m : Fin n => (m : ℕ) + σ 0 (m : ℕ)) ≤ n + 2` in ℕ (no wraparound, no Prop supremum).
- `Erdos30`: `h N - √N` is `↑(h N) - √↑N : ℝ`.
- `Erdos242`: `1/x + 1/y + 1/z` with each variable cast to ℚ.

## Correction (2026-11-28)

An earlier version of this report and of our note to Epoch said formal-conjectures main *proves* `6 ≤ χ(ℝ²)`. That was wrong: FC main marks the statement solved and links a Lean proof in openai/math, but the FC theorem body is `sorry`. The row above now says so. We have not checked the linked proof.
