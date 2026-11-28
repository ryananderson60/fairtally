# How we verify our Lean work (method, for outside critique)

Sentria Inc. (one founder plus Claude Code agents). Last updated 2026-11-28. We are asking for criticism of this method, including anything that makes our results less trustworthy than they look.

## What we produce

1. Upstream Lean PRs (mainly cslib-community/cslib-frontier, toward the Milestone 4 running-time work in issue #4322).
2. Runtime findings in other people's Lean code (for example Verified-zkEVM/CompPoly#425, leanprover/cslib#1294).
3. Statement and status checks (for example the FrontierMath Erdős check).

## Checks we run

**Proofs (PRs)**
- `lake build --wfail --iofail` of the changed modules and their tests, plus `lake test`.
- `#print axioms` on every public theorem we add: only `propext`, `Classical.choice`, `Quot.sound` accepted. No `sorry`, `native_decide`, `implemented_by` in our code.
- For PRs we review but did not write: a clean-machine build on GitHub Actions plus `leanchecker --fresh` on the changed module.
- A fresh-context AI reviewer (no access to the author agent's reasoning) gets the diff, the acceptance criteria and raw build output, and lists findings; we fix and repeat until it reports none. Upstream maintainers' reviewers then review as usual.

**Runtime findings**
- Each probe compares the current definition with a reference (old vs new, or code vs a slow obviously-correct version) and checks the results are equal before timing.
- At least 4 input sizes; we report growth per doubling, not single timings. Most timings are interpreter (`#eval`) timings and say so.
- Confirmed on a second machine (GitHub Actions plus a Mac or a second PC) before we report.
- We check the project's issues and docs for "known or intended" before filing, and say "polynomial" or "exponential" exactly.

**Statement and status checks**
- Read the whole file (variants and tests too) and the catalog's conventions before calling anything unfaithful.
- Status claims cite the exact commit and line.

## Where this method failed this week (all caught, some only after publishing)

- An AI-written "sparse case" fix that was quadratic on some inputs; caught by our reviewer before upstream saw it.
- Two "faithfulness findings" that were wrong (we had not read the variants or the catalog's `answer := sorry` convention); caught before filing.
- A public sentence saying a repository "proves" a statement whose body there is `sorry` (it only links an external proof); caught by an outside-style audit after sending, corrected publicly.
- An email that overstated our role on Milestone 4; corrected by follow-up.
- A change to our own safety tooling that tests passed but had 13 bypasses; caught by an adversarial reviewer and reverted.

## What we would most like criticized

1. Is "fresh-context AI reviewer plus upstream review" a sound gate, or does it create false confidence? What would you add?
2. Are interpreter timings plus growth ratios acceptable evidence for a runtime finding, or should we always report compiled timings?
3. For running-time theorems in an explicit Word-RAM cost model, what are the usual ways such a theorem fails to mean what it claims?
4. Anything in our public reports that reads as stronger than the evidence.

Public record: https://github.com/ryananderson60/fairtally (reports, corrections), our PRs: https://github.com/cslib-community/cslib-frontier/pulls?q=author%3Aryananderson60
