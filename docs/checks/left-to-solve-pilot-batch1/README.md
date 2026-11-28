# Left to Solve review pilot, batch 1 (2026-11-28)

A free pilot review for Left to Solve: independent statement-faithfulness checks. Sentria Inc., AI-assisted (Claude Code), every verdict checked a second time by an independent reviewer before release.

## Scope
- Repository: lefttosolve2/open-math-agents, evidence pinned to `e4cb99a2ec7551ff7c6de1505245664dbcb580aa`; site API fetched 2026-11-28 15:28 UTC.
- Selection: the 25 highest-points solves with status pending and no entry in `content/open_review.json` at fetch time (98 down to 63 points). The site's own review queue is not public, so we used this superset.
- Format: one object per problem id, `{id, verdict: confirmed | known | flagged | uncertain, routine, evidence: [urls], note}` in `reviews.json`.

## Result
| verdict | count |
|---|---|
| confirmed | 1 |
| known | 17 |
| flagged | 6 |
| uncertain | 1 |

While we worked, the site's own second review ruled on 18 of these 25 (at `cccab7d4f2655209ab1af31b564145f1fc550c72`, 16:01 UTC). Our independent verdicts matched on 16 of those 18. On the other 2 (`opg-infinite-distributivity-of-meet-over-join-for-a-principal-funcoid`, `arxiv-2311.12318`) we re-checked and adopted the site's label; the notes say why.

Not yet reviewed by the site at that commit (the 7 that carry new information):
`opg-blatter-specker-theorem-for-ternary-relations`, `opg-generalized-path-connectedness-in-proximity-spaces`, `opg-large-acyclic-induced-subdigraph-in-a-planar-oriented-graph`, `opg-outward-reloid-of-composition-vs-composition-of-outward-reloids`, `arxiv-2302.08394`, `Erdos332.erdos_332`, `mo-114101`.

## Compiled re-checks (added 2026-11-28, updated the same day)
After publication we compiled all 25 merged proofs against their pinned statements at `e4cb99a2ec7551ff7c6de1505245664dbcb580aa`, with our internal Verify Grid runner v0.0.2 (Lean v4.33.1, Linux). All 25 compile: 5 are confirmed on two machines, and 20 have run on one machine so far.

- **5 on two machines** (16 and 28 CPUs). On both machines each proof compiled, the target theorem used only `propext`, `Classical.choice` and `Quot.sound` (or fewer), and the check output was byte-identical: `wp-woodin`, `mo-309993`, `opg-generalized-path-connectedness-in-proximity-spaces`, `mo-114101`, `Erdos944.erdos_944`.
- **20 on one machine so far** (the 16 CPU machine). For 18 of them the target theorem uses only `propext`, `Classical.choice` and `Quot.sound`. A second-machine run of these 20 is the next step.
- **The other 2 of those 20**, `Erdos332.erdos_332` and `Erdos552.erdos_552.parts.i`, compile, and the submitted answer (`OMA.answer`) uses only those three axioms. The plain axiom report for `OMA.solution` also lists `sorryAx`, so our runner v0.0.2, which reads the plain report, records both as `fail`. The `sorryAx` comes only from the upstream formal-conjectures placeholder `answer := sorry` (`FormalConjectures/ErdosProblems/332.lean` line 45 and `552.lean` line 36 at `9097e2f`), not from the submitted proof: with the placeholder's value skipped, using the site's own `tools/oma_audit.lean` unchanged, the report lists only the three. Evidence: [placeholder-audit.txt for 332](https://github.com/ryananderson60/fairtally/blob/verify-grid-v0/grid/results/ltos-erdos332.erdos_332/placeholder-audit.txt), [placeholder-audit.txt for 552](https://github.com/ryananderson60/fairtally/blob/verify-grid-v0/grid/results/ltos-erdos552.erdos_552.parts.i/placeholder-audit.txt).

`Erdos944.erdos_944` matters most: the only check run on its merged PR 16263 was CANCELLED, and the 459 KB proof compiles in about a minute on each machine.
These results say a good-faith proof compiles against the pinned statement; they are not a defence against deliberately hostile metaprogramming (see the runner's README). They do not change any verdict above, which is about whether the statement matches the open question. Result files: [grid/results on the verify-grid-v0 branch](https://github.com/ryananderson60/fairtally/tree/verify-grid-v0/grid/results). Runner and task definitions: [draft PR #1](https://github.com/ryananderson60/fairtally/pull/1).

## Method and limits
- Read the whole statement and proof files (incl. variants) and the original source; compared the formal statement with the open question as posed; checked merged state and scanned for `sorry`, `axiom`, `native_decide`.
- No Lean was compiled for the verdicts; kernel acceptance is taken from the merged PRs (all 25 were later compiled, 5 of them on two machines, see above). PR 16263 (`Erdos944.erdos_944`) showed only a CANCELLED check run; it was later compiled, see above.
- Prior-art findings are searches; "known" cites the source that already established the result. For the largest proof files we read the header, outline and final theorem, not every line.
- Our general method and its known failure modes: [docs/method.md](../../method.md).
