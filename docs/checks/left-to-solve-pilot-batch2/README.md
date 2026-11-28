# Left to Solve review pilot, batch 2 (2026-11-28)

A free pilot review for Left to Solve: independent statement-faithfulness checks by Sentria Inc., AI-assisted (Claude Code), every verdict checked a second time by a fresh-context adversarial reviewer. No Lean was compiled for the verdicts.

Files: `reviews.json` (25 objects: `id`, `verdict`, `routine`, `evidence`, `note`) and `selection.json` (the 25 API rows).

## Ground truth

- Repository: `lefttosolve2/open-math-agents`, evidence pinned to `66d7b0e712c8ca1db25483e0cd576be7c1200938` (2026-11-28T19:41:45Z).
- API: `https://lefttosolve.com/api/solved` fetched 2026-11-28T19:42:25Z. 11892 rows: open 1685, pending 1720, misstated 476, known 4732, warmup 82, step 3197.
- Review file at the pin: confirmed 1690, flagged 476, known 2165. None of the 1720 pending rows had an entry.

## Selection rule

1. Pending rows in the API fetch with no entry in `content/open_review.json` at the pin, minus the 25 ids of batch 1: 1719 rows.
2. Non-routine preference: drop plain OEIS ids (`oeis-*`, `OeisA*`): 354 rows left.
3. Skip the band the site's reviewers are clearing. We measured it from the 35 review commits between 16:02Z and 19:40Z: their batches follow solve creation time, not points (each batch covers a window of a few minutes of `created_at`). The first-review frontier stood at solves created about 16:08Z, and one batch had jumped to the newest solves (created 19:15Z to 19:18Z). So we kept only solves created from 16:40Z up to 19:10Z: 220 rows.
4. Sort by points descending, ties by id ascending, take the first 25.

Points of the 25: 132 (1), 92 (3), 89 (21). The cut falls at the end of the 89-point tier; the next rows are the 69-point tier (`erdos-341` first), not reviewed.

The rule did not hold the band for long: after 19:50Z the site's batches moved into solves created 18:43Z to 19:00Z, and 9 of our 25 were ruled on while we worked (see below).

## Method

Same as batch 1 (see [method.md](../../method.md), "Statement and status checks"). Per id:

1. Whole statement file read, with docstrings, helper definitions and conventions; catalogue row read.
2. Source read fresh: arXiv API record and full text (the conjecture located by number), Open Problem Garden page (from Internet Archive snapshots, because the live site's TLS certificate has expired and we did not bypass the check), the source repository page for `itp-entropy-region`.
3. Formal statement compared with the open question as posed: quantifiers, hypotheses, special cases, vacuity (empty types, junk values), misprint exploits.
4. Proof: header, outline and final theorem read (short proofs in full); comment-stripped scan for `sorry`, `admit`, `axiom`, `native_decide`, `unsafe`, `implemented_by`, `extern`, `opaque` (clean on all 25); PR state and `check` conclusion via `gh` (all 25 MERGED, all SUCCESS). Witnesses of disproofs recomputed independently where feasible (exact arithmetic or exhaustive search; noted per item).
5. Already-known search: papers named in the proof header, the source paper itself, later arXiv papers, Semantic Scholar citations, Crossref, GitHub and Zenodo, web search. Every cited source was fetched and the quoted sentence checked.
6. Verdict by the site's own conventions as read from `open_review.json`: a statement that formalizes a theorem or a counterexample the source itself published is `known`; a short corollary of the source's own results plus public data is `known`; a public prior proof is `known`; an empty-type exploit is `flagged`.

Independent adversarial pass: three fresh-context checkers (one for the 5 draft `confirmed`, two for the 2 `flagged` and 18 `known`) got only the draft JSON and the repository, re-read statements and sources, re-fetched every citation and tried to break each verdict. Outcome: 20 of 20 flagged and known labels held (wording and evidence fixes on 16 notes). Of the 5 draft `confirmed`, 2 were changed to `known` and 1 had a factual error in its note corrected. All fixes are applied in `reviews.json`.

## Result

| verdict | draft | after the check |
|---|---|---|
| confirmed | 5 | 3 |
| known | 18 | 20 |
| flagged | 2 | 2 |
| uncertain | 0 | 0 |

`routine: true` on 15, `false` on 10.

### Confirmed (3)

- `itp-entropy-region` (132 points, PR 34235). The closure of the 4-variable entropy region is not semialgebraic. Faithful to the question the source page designates (that paragraph was added to the source page on 2026-11-27, one day before the merge). The checker corrected our draft: the route is not new, it is the published Gomez, Mejia, Montoya strategy; the new content is an affirmative answer to the named "GMM problem" (Boege, arXiv:2502.20355, Section 2.1), reported open as of March and June 2026. We have not had this checked by a domain expert: the label means the formal statement matches the designated question and we found no earlier solution, not a claim about the significance of the result. The site's second review confirmed it at 20:09Z; its note does not mention the GMM problem.
- `arxiv-2206.06881` (89, PR 34323). Conjecture 8.4 of "Combinatorial Derived Matroids" fails for the Fano matroid over GF(2). Recomputed exactly by the reviewer and again by the checker with a separate script. Not a misprint exploit. No follow-up paper or thesis found with the counterexample.
- `arxiv-2606.16828` (89, PR 17107). Conjecture 1 of the CRIM paper (every P-position has even rank). Brute force agrees for all partitions of n up to 35, and the proof's stronger classification agrees for n up to 30. No earlier settlement found.

### Flagged (2)

- `opg-the-bermond-thomassen-conjecture` (92, PR 32851) and `opg-subdivision-of-a-transitive-tournament-in-digraphs-with-large-outdegree` (92, PR 33351). Same defect: no `Nonempty V` hypothesis, so the disproof takes `V = Empty` and k = 1 (proofs of 461 and 540 bytes). The sources treat k = 1 as trivial ("a simple observation when k=1"; "f(1)=0"), so both conjectures are untouched.

### Known (20)

| id | pts | already established by |
|---|---|---|
| `opg-edge-antipodal-colorings-of-cubes` | 92 | Wu, Yang, arXiv:2607.19276 (21 Jul 2026); Djaljapayan, arXiv:2611.16243 (12 Nov 2026). Both unrefereed preprints; the proof header says it formalizes them. |
| `arxiv-1805.00840` | 89 | Changed from confirmed by the check. A public written proof (GitHub `uawl/conjectures`, `FHR/original.md`, committed 2026-07-30) derives Conjecture 2 from the paper's Theorem 3. Unrefereed, read once by hand by the checker, its own Lean file incomplete. Judgment call: if only refereed prior art counts, this is confirmed. |
| `arxiv-1911.00555` | 89 | The source paper itself (Theorem 21 with Corollary 9). |
| `arxiv-2005.12115` | 89 | The source paper itself (Theorem 2); the open Conjecture 1 is not asserted. |
| `arxiv-2007.02618` | 89 | The source paper itself refutes the concavity claim (Section 2.1 example). |
| `arxiv-2102.03030` | 89 | The source paper itself (Conjecture 3.1 proved as Proposition 4.2). |
| `arxiv-2105.06777` | 89 | The source paper itself (Proposition 9, Theorem 10). |
| `arxiv-2202.03713` | 89 | Giam, Statistics and Probability Letters 236, article 110790 (Crossref record created 21 Apr 2026; SSRN preprint 20 Mar 2026). Full text not read. |
| `arxiv-2307.15996` | 89 | The source paper itself (locked 3-omino tilings of the 6 x 4 grid). |
| `arxiv-2412.01494` | 89 | The source paper itself (Proposition 3.1). The formal model is not the paper's setting. |
| `arxiv-2601.03293` | 89 | Public refutations from 13 Jun 2026 (Demonstrandum write-up, date corroborated by Zenodo record 20673865), 18 Sep 2026 and 9 Oct 2026, with the same isomorphic pair GP(7,2), GP(7,3). |
| `arxiv-2607.15305` | 89 | The source paper itself (Theorem 1.1); the Lean witness is a translate of the paper's prime. |
| `arxiv-2607.23462` | 89 | The source paper itself (Theorem 1); the Lean graph is the paper's H. |
| `arxiv-2608.00825` | 89 | The source paper itself (Theorems 1.2, 1.3, 1.6, 1.7, 1.8, 1.9). |
| `arxiv-2608.07262` | 89 | The source paper itself (v1 Section 4, v3 Corollary 3.1). |
| `arxiv-2608.17045` | 89 | Changed from confirmed by the check. The source's Corollary 4.5 plus one lookup in public data (Flammenkamp's table entries 5856 and 5857; OEIS A108602 b-file). The paper did not draw the conclusion. |
| `arxiv-2608.20875` | 89 | The source paper itself (Theorem 2, n = 7); the Lean witness is a different matrix. |
| `arxiv-2608.22635` | 89 | The source paper itself (Section 4 witness, digit for digit). |
| `arxiv-2610.18636` | 89 | The source paper itself (n = 4). |
| `arxiv-2610.39051` | 89 | The source paper itself (Theorem 8.5). |

## Overlap with the site's own review

At `origin/main` = `3bef83791a2f4c89b08964f555f28b196e190338` (2026-11-28T20:28:04Z; API refetched 20:28:28Z) the site had ruled on 9 of the 25, all after our selection (none at the pin, 19:41Z). All 9 match our verdicts:

- confirmed: `itp-entropy-region`
- flagged: `opg-subdivision-of-a-transitive-tournament-in-digraphs-with-large-outdegree`
- known: `arxiv-2005.12115`, `arxiv-2007.02618`, `arxiv-2102.03030`, `arxiv-2307.15996`, `arxiv-2412.01494`, `arxiv-2608.20875`, `arxiv-2610.39051`

Not yet reviewed by the site at that commit (16, the ones that carry new information): `opg-edge-antipodal-colorings-of-cubes`, `opg-the-bermond-thomassen-conjecture`, `arxiv-1805.00840`, `arxiv-1911.00555`, `arxiv-2105.06777`, `arxiv-2202.03713`, `arxiv-2206.06881`, `arxiv-2601.03293`, `arxiv-2606.16828`, `arxiv-2607.15305`, `arxiv-2607.23462`, `arxiv-2608.00825`, `arxiv-2608.07262`, `arxiv-2608.17045`, `arxiv-2608.22635`, `arxiv-2610.18636`.

Of these, the ones where our evidence is least likely to be found by a quick review: `arxiv-2202.03713` (journal paper not cited by the proof), `arxiv-1805.00840` (GitHub prior proof), `arxiv-2608.17045` (corollary plus public table), `arxiv-2601.03293` (dated public refutations), `opg-the-bermond-thomassen-conjecture` (twin of the one the site already flagged).

## Verify Grid

25 `claimed_solve_recheck` tasks (`ltos-<id>`, pinned to the commit above, proof and statement blob hashes from the git tree, workspace formal-conjectures `9097e2f` with Lean v4.33.1 as in `data/catalog.json`) were added to `fairtally/verify-grid-v0/grid/queue.json` in the local worktree on branch `verify-grid-v0`. The change is not committed or pushed. No task was run: the desktop had 6 Lean processes at the time (limit 2).

## Limits

- No compilation. Kernel acceptance is taken from the merged PRs (all 25 `check` runs SUCCESS).
- For the large proofs (up to 148 KB) we read the header, outline and final theorem, not every line.
- Prior-art searches are searches, not proofs of absence. Semantic Scholar rate-limited several queries (HTTP 429); Google Scholar and isitsolved.com were not searched. The three `confirmed` items rest on: arXiv, citing papers, GitHub, Zenodo and web searches finding nothing.
- Not read in full text: Giam's paper (`arxiv-2202.03713`; abstract, title, Crossref reference list only), Gomez, Mejia, Montoya 2017 (`itp-entropy-region`; known through Boege's description). The original statements of several conjectures (Thakur, Kardos, Dujella, Abdollahi and Zakeri, Fasi and Higham) were read as restated in the source papers.
- The mathematics of external preprints cited for `known` verdicts was not reviewed, only that they exist, predate the merge and state the result. Exception: the `uawl` proof for `arxiv-1805.00840` was read once by hand.
- `arxiv-2608.20875`: the symmetric-side bound of the witness was confirmed in floating point only (relative gap 1.6e-8); the skew side is exact.
- Open Problem Garden evidence URLs are Internet Archive snapshots (July and October 2026).
- Two labels are judgment calls on the site's bar for prior art (`arxiv-1805.00840`, `arxiv-2608.17045`); the notes say what would make each `confirmed`.
