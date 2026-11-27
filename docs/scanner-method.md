# Runtime-bug scanner for Lean libraries (prototype, local only)

Goal: find executable definitions in Lean libraries whose *run time* is accidentally exponential,
like cslib-frontier #8970 (`programGateLit` recomputed earlier gates on every lookup; a 17-gate
refuter run took 345 s, 31 ms after a one-pass table). Lean checks proofs, not run time; these bugs
are invisible until someone executes the code.

## Method

1. **Static pass (`scan.py`).** Walk every `.lean` file, take each computable `def`, and flag:
   - *captured recursion*: a recursive call inside `fun … =>`, `Fin.lastCases`, `Fin.cons`,
     `Fin.snoc`, `Wire.elim` (the recursion result becomes a function that may re-run it);
   - *multi-call lines*: two recursive calls on one line;
   - *`fn_shape`* (the #8970 shape): the definition returns a function and binds its recursive
     result with `let x := f …`, then uses `x` at least twice.
   Definitions with a `@[csimp]` replacement are skipped. `--dag` keeps only definitions over shared
   structures (`Program`, `Wire`, `Line`, branching programs, `Fin.lastCases`/`Fin.snoc` prefix
   tables); tree recursion (formulas, syntax trees) is linear and is not the #8970 shape.
   Validation: on the pre-fix `OfCircuit.lean` (base df0a98a7) the scanner's top hit is
   `programGateLit` (`fn_shape`, score 11).
2. **Manual read** of the top hits: is the result really re-evaluated (Lean's compiler can float a
   `let` into a lambda, so a value that looks shared may be recomputed on every application), is
   the blowup inherent to the specification (e.g. unfolding a circuit into a formula, listing all
   paths), and is the definition executed by anyone (`Decidable` instances, `#eval`/`#guard` tests,
   definitions documented as "computable"/"explicit")?
3. **Dynamic probes (`probes/*.lean`).** Build a family of inputs of growing size with a known
   polynomial-size answer (ladders, chains), time evaluation with `IO.monoMsNow`, and look at the
   ratio of successive times. A ratio that stays roughly constant per added unit means exponential.
4. **Triage.** Deliberate naive spec / noncomputable / genuine performance bug in executed code.
   Only genuine bugs with a measured one-pass fix would be worth an upstream PR (each a separate,
   small PR with a benchmark, after maintainer approval).

## Files

- `scan.py` (here: `runner/scan.py`): static pass (`python -I scan.py <repo-root> [--dag]`).
- `candidates-all.tsv`, `candidates-dag.tsv` : static output on cslib-frontier.
- `candidates.md` : the triaged shortlist.
- `probes/*.lean` (here: `tasks/probes/`): timing probes (run with `lake env lean` from the cslib-frontier root).
- `results.md` : timing tables and verdicts.
