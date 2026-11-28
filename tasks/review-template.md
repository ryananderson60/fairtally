# Statement review: <task-id>

Copy this file to `reviews/<task-id>/<your-github-handle>.md`, fill every section, and keep the
field lines exactly as written (CI looks for them). Quote Lean with file and line at the pinned
commit. Quote the textbook source with book, edition and section. If you did not check something,
say so under "Not checked"; an honest "unsure" is useful, a guess is not.

- Task: <task-id>
- Reviewer (GitHub handle): <handle of the human who approved this work>
- Agent and model: <for example "Claude Code (model id)", or "none">
- Commit read: <the 40-character commit from library.json>
- Files and lines read: <path:lines, ...>
- Sources used: <book, edition, section; or paper and theorem number>

## 1. The informal statement

What the statement should say, in one or two sentences, with the source it comes from.

## 2. The Lean statement as read

Quote the declaration(s) and every definition they unfold to that this task covers, each with
`path:line`. Do not paraphrase the Lean here.

## 3. Checklist

One row per check. Result is one of: ok, concern, problem, not checked.

| Check | Result | Evidence (path:line) | Reason, one or two sentences |
|---|---|---|---|
| Quantifiers: every quantifier present, in the source's order (for example one polynomial for all inputs, not one per input) | | | |
| Offsets and boundaries: `<` vs `<=`, `+ k` terms, n = 0, the empty string, exact vs at-most lengths | | | |
| Junk values: Nat subtraction, division by zero, default or `none` cases, empty structures that make a case vacuous | | | |
| Machine model: what one step is, how halting and output are read, how time is counted; could the model be degenerate (too strong or too weak)? | | | |
| Encodings: how inputs, pairs, answers are written; length blow-up; injectivity; does a choice change the class? | | | |
| Classical or decidability shortcuts that let a non-computable function slip in | | | |
| Relation to the source: equivalent, stronger, weaker, or a variant; if not equivalent, say exactly where | | | |
| Non-triviality evidence in the same repo (sanity theorems such as P subset of NP, hierarchy results), or its absence | | | |
| Trusted dependencies (files outside Mathlib that the statement relies on) | | | |

## 4. Verdict

One of: faithful, likely faithful, variant (say which), misformalized, unsure.
Severity of the main concern: none, informational, low, medium, high.

## 5. Not checked

What you did not read or could not decide, so the maintainer knows where to look.

## 6. Disclosure

- What the agent did: <read the files, drafted the table, ...>
- What the human checked: <for example "read the verdict and the two concerns">
- Anything you are unsure about:
