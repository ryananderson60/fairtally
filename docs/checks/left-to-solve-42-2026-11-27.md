# Left to Solve: statement review of the 42 "open problems solved" entries

Fairtally (Sentria Inc.), 2026-11-27. Read-only review. Nothing was built from the Left to Solve repository.

## What we did

- Repository `GuillaumeBAUD-coder/open-math-agents` at commit `0d9381a` (2026-11-27 23:44 UTC). Live list from `https://lefttosolve.com/api/solved`, fetched 2026-11-27: 3,244 rows, of which 42 have outcome `open`. Those 42 are exactly the 42 `confirmed` entries in `content/open_review.json`.
- We read each Lean statement (from formal-conjectures at the pinned commit `9097e2f`, or the repository's own `statements/<id>.lean`) against its cited source: OEIS entries, erdosproblems.com, three MathOverflow questions, arXiv 2404.06445v3 Section 8, Zelinsky 2002 (JIS), and formal-conjectures docstrings.
- Cheap Python re-checks of five computational claims. A grep of all 42 proof files for banned constructs.

## What we did not do

- No build of the proofs. Their CI checks them; we did not rerun it.
- Novelty ("no earlier proof exists") was not searched beyond the sources above.
- The 355 pending entries were not sampled.

## Result

1. **No misformalized statement among the 42.** Every Lean statement matches its cited source under a reasonable reading. This agrees with the project's own review, which had already moved 16 entries to "misstated" and 241 to "known".
2. **Variant wording.** Five entries are labeled variants (rows 6, 7, 13, 15, 38). The site calls every variant a "special case". That fits row 6. Row 7 is a strengthening, row 13 a generalization, row 15 a separate question, row 38 a sub-claim of a refuted conjecture.
3. **One result, three rows.** Rows 2, 3 and 10 (VCDim) come from one development and have no literature source (they are formal-conjectures' own conjectures).
4. **Depth.** About 15 of the 42 are routine OEIS curve-fit or empirical remarks. They correctly answer the stated question, and the project's own review notes say so; the headline count does not.
5. **Proof files.** No `sorry`, `axiom`, `native_decide`, `implemented_by`, `extern` or `unsafe` outside comments in the 42 proof files. Their CI accepts only the axioms propext, Classical.choice and Quot.sound.

| Category | Count |
|---|---|
| Faithful (external source) | 33 |
| Faithful, source is formal-conjectures' own conjecture | 3 |
| Faithful, partly known before (credited in their review) | 1 |
| Variant, labeled | 5 |
| Possibly misformalized | 0 |

## Table

"P" = proof, "R" = refutation.

| # | Problem id | P/R | Category | One-line reason | Source |
|---|---|---|---|---|---|
| 1 | `OeisA260194.conjecture` | R | :3110 (3119) | Faithful | Recurrence shifted to index 0 matches the data (FC tests a_0..a_9). "Every d occurs as a difference" is literal. Our check: max difference 21 in the first 200k terms, 14/15/16 missing, consistent with the OEIS comment | https://oeis.org/A260194 |
| 2 | `VCDimConvex.hasAddVCNDimAtMost_n_two_of_convex_rn_add_one` | P | :4365 (4376) | Faithful (FC-internal) | Matches the docstring "VC_n at most 3" and the standard VC_n definition (`FormalConjecturesForMathlib/Combinatorics/Additive/VCDim.lean`). Nit: the name says `two`, the bound is 3. No literature source ("What's not in the literature") | FC file at 9097e2f |
| 3 | `VCDimConvex.exists_exponential_bound_...` | P | :4365 (4370) | Faithful (FC-internal) | Follows from #2 by monotonicity (3 <= 3^n). Same author, same development (identical line structure) | same |
| 4 | `OeisA79727.conjecture3` | P | :2256 (2257) | Faithful | Bala's Conjecture 3: a((p^2-1)/2) = p^2 mod p^4 for p in A003625. Literal | https://oeis.org/A079727 |
| 5 | `OeisA179524.conjecture4` | P | :1778 (1781) | Faithful | Sun 2010: n divides sum_{k<n}(20k+17)a(k). Literal; a(n) over Z | https://oeis.org/A179524 |
| 6 | `Erdos74.erdos_74.variants.sqrt` | R | :2393 (2398) | Variant, labeled | The "open even for f(n)=sqrt n" case. The main #74 is settled for slowly growing f only. The site says variant | https://www.erdosproblems.com/74 |
| 7 | `Erdos308.erdos_308.variants.all_N` | P | :849 (854) | Variant, labeled | "For every N >= 1" version. Croot gives large N only. It is a strengthening, not a "special case" (finding B) | https://www.erdosproblems.com/308 |
| 8 | `OeisA234360.conjecture_4` | R | :1627 (1629) | Faithful | Squared form avoids phi/2 when phi=1. The review shows the counterexample n=3998 works under the floor reading too | https://oeis.org/A234360 |
| 9 | `OeisA208425.conjecture_2` | P | :1537 (1545) | Faithful | Sun 2016 (ii) part 1. Divisions are exact since p = 1 mod 3. OEIS notes only (i) partly proved | https://oeis.org/A208425 |
| 10 | `VCDimConvex.hasAddVCNDimAtMost_two_two_of_convex_r3` | P | :864 (870) | Faithful (FC-internal) | n=2 case of the sharper bound that #2's proof also yields. Three rows rest on one result (finding C) | FC file |
| 11 | `OeisA234360.conjecture_1` | R | :2719 (2721) | Faithful | First clause "a(n) > 0 for n > 1". Adamczewski refuted only the other clause (n=1408) | https://oeis.org/A234360 |
| 12 | `OeisA110566.conjecture` | R | :113 (117) | Faithful | "Every odd number occurs" (Song 2022). Our check: n <= 3000 gives max v_3(a(n)) = 3, 27 occurs, 81 never. A112822 lists no first occurrence for 81 | https://oeis.org/A110566 |
| 13 | `Erdos1066.erdos_1066.variants.higher_dim` | R | :631 (661) | Variant, labeled | "g_d(n) >> n/d", read by FC with a constant independent of d (stated in the docstring, the only non-trivial reading). A generalization, not a special case | https://www.erdosproblems.com/1066 |
| 14 | `OeisA79727.conjecture2` | P | :3956 (3961) | Faithful | Bala's Conjecture 2: a(p(p-1)) = p^2 mod p^3. Literal | https://oeis.org/A079727 |
| 15 | `Erdos473.erdos_473.variants.finite` | P | :10619 (10628) | Variant, labeled | Segal's finite path question for all n >= 2. Distinct from the solved infinite question, so not a "special case". Novelty: She (arXiv 2609.19114) covers large n only, per the review; we could not confirm independently | https://www.erdosproblems.com/473 |
| 16 | `OeisA157237.conjecture` | R | :121 (124) | Faithful | `n <= 15` equals "n < 16", and the exception list is literal. Our check: for 2n-1 = 667623212539751 all 549 candidates = 1 mod 6 are composite | https://oeis.org/A157237 |
| 17 | `OeisA113258.conjecture` | R | :7385 (7386) | Faithful | "Is there a nontrivial power after a(4)=5^3?" as an existential; the index shift is checked by FC tests | https://oeis.org/A113258 |
| 18 | `mo-348551` | R | :101 (111) | Faithful (literal) | Nonnegative A, positive Perron root, ordered spectrum, unimodality as the asker defines it. Caveat: the counterexample is reducible; the asker may have meant primitive but did not say so | https://mathoverflow.net/questions/348551 |
| 19 | `oeis-a122251` | P | :202 (214) | Faithful; novelty unclear | Barry's general prime-p numerator formula; exponent ranges match. It follows from the classical Cauchy determinant (1+p(i+j) = x_i + y_j) plus a p-adic divisibility fact, so it may be folklore | https://oeis.org/A122251 |
| 20 | `oeis-a401159` | P | :185 (186) | Faithful | Both Mathar formulas; denominator 8 cleared. We checked T(3,3)=265 by hand | https://oeis.org/A401159 |
| 21 | `oeis-a229623` | P | :308 (309) | Faithful | Offset 1 with 0 as first term; nth (n-1) = 10^(n-18)+1 for n >= 21 (21st term is 1001) | https://oeis.org/A229623 |
| 22 | `oeis-a057663` | P | :69 (69) | Faithful | Gerasimov's iff, for k >= 1. Easy | https://oeis.org/A057663 |
| 23 | `arxiv-2404.06445` | R | :475 (475) | Faithful | Matches Section 8 of v3 verbatim: k-extendable incl. connected and order >= 2k+2, minimal, Conjecture 8.9 bound with no order threshold (8.11 has one, 8.9 does not) | https://arxiv.org/abs/2404.06445 |
| 24 | `mo-309804` | P | :3795 (3797) | Faithful | The asker's explicit question is "does m(A) >= 2trA/(2trA-1) always hold", which is what is stated. Equality was only a numerical remark. sSup is not trivialised (values bounded by 1, target in (0,1)) | https://mathoverflow.net/questions/309804 |
| 25 | `oeis-a033955` | P | :464 (471) | Faithful | 1-based n > 6 is 0-based n > 5; strict inequality | https://oeis.org/A033955 |
| 26 | `oeis-a214074` | R | :27 (35) | Faithful | Literal iff. Our check: 3438721 = 330*10421-209, 487891 prime, 2^n = 3^n = 3 mod 487891 | https://oeis.org/A214074 |
| 27 | `oeis-a283508` | P | :255 (257) | Faithful | All three Barker formulas plus Mathar's a(n)=A267623(n). The docstring discloses a Rule 641/643 inconsistency in the entry and follows the entry's program | https://oeis.org/A283508 |
| 28 | `oeis-a292727` | P | :1033 (1033) | Faithful, partly known | Four claims conjoined. The two iff claims follow from Neder (2019, A292726/A292727), as the review notes. a(4p), a(8p) are the new part | https://oeis.org/A292727 |
| 29 | `oeis-a379181` | R | :223 (276) | Faithful | Unique mode (Mathematica `Commonest==={Mean}`); term 1 = 10 matches. Refutes "ratio tends to 10" | https://oeis.org/A379181 |
| 30 | `oeis-a309417` | P | :614 (615) | Faithful | term 1 = 2 matches; fuel suffices | https://oeis.org/A309417 |
| 31 | `oeis-a108629` | P | :76 (91) | Faithful | g.f. branch and offset match; recurrence for n >= 6. Routine (algebraic g.f.) | https://oeis.org/A108629 |
| 32 | `oeis-a263244` | P | :394 (398) | Faithful | Conjunction of Barker's and Keller's formulas, literal | https://oeis.org/A263244 |
| 33 | `oeis-a354478` | P | :72 (79) | Faithful | Signed Stirling numbers; num/den -> 1. Easy | https://oeis.org/A354478 |
| 34 | `oeis-a263245` | P | :352 (356) | Faithful | Same automaton as #32 (base 2). Barker's "Empirical" closed form omitted but implied by the g.f. | https://oeis.org/A263245 |
| 35 | `mo-236762` | R | :547 (547) | Faithful | Yes/no question encoded as YES and refuted. Quantifying over all C*-algebras generated by a Cuntz family is justified in the docstring (O_infinity uniqueness). Matches the poster's suspicion for U = sigma | https://mathoverflow.net/questions/236762 |
| 36 | `oeis-a346644` | P | :36 (117) | Faithful | "k always exists" via Rat.den. Elementary (Dirichlet) | https://oeis.org/A346644 |
| 37 | `oeis-a262779` | P | :91 (118) | Faithful | Both Barker formulas, literal | https://oeis.org/A262779 |
| 38 | `OeisA69004.conjecture2.variants.without_upper_bound` | R | :3188 (3190) | Variant, labeled | Noe's lower bound plus three equalities; the upper half was refuted earlier (n=512720). A sub-conjunction, not a special case | https://oeis.org/A069004 |
| 39 | `gillibert-equal-halves` | R | :1069 (1072) | Faithful | Connected, vertex-transitive, even order, both halves connected and isomorphic. Source is a recent (17 Nov 2026) personal conjecture list | https://github.com/Gillibert/ConjecturesGillibert/blob/main/equal_halves_conjecture.tex |
| 40 | `OeisA46969.conjecture1` | P | :402 (405) | Faithful | "n > 2 in A005382" is p >= 7, i.e. p > 3 with p, 2p-1 prime | https://oeis.org/A046969 |
| 41 | `RefactorableNumber.zelinsky_refactorable_progression_conjecture` | P | :10 (26) | Faithful; novelty unclear | Matches Zelinsky 2002 Conjecture 32 verbatim (JIS 5, p. 8: "Any arithmetic progression ... which contains a tau number contains infinitely many"). The proof is a 3-step Dirichlet argument (n0 * p^(p-1)); it may be folklore | https://cs.uwaterloo.ca/journals/JIS/VOL5/Zelinsky/zelinsky9.pdf |
| 42 | `OeisA189409.conjecture_1` | R | :3 (6) | Faithful | "Always squarefree?" refuted by a(9) = 223092870^2+1 = 29^2 * ... (our check: divisible by 841). A 6-line computation | https://oeis.org/A189409 |
