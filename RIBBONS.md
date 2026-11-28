# Ribbons

Ribbons are public credit on the board ([data/board.json](data/board.json), shown on the Fairtally page). Every ribbon links to evidence. Effort alone, open pull requests and unreproduced timings earn no ribbon.

| Ribbon | Earned when | Evidence it links to |
|---|---|---|
| **Bug Hunter** | A slowdown you reported or measured first is reproduced by a maintainer on a second machine and is either fixed upstream or acknowledged by the library's maintainers (issue or pull request). | Your result file or report here, and the upstream issue or pull request |
| **Speed Fixer** | A fix you wrote that makes executed library code asymptotically faster merges upstream, with a before/after benchmark. | The merged upstream pull request |
| **Proof Contributor** | A proof you wrote merges upstream. Proof tasks are not open to outside contributors at present. | The merged upstream pull request |
| **Reviewer** | A review you wrote here changed the outcome: it caught a wrong statement, a missing reuse, a false timing, or it was the second review that cleared a merge. A track C statement review earns it when its verdict is confirmed by a second reviewer and changes what we record (a confirmed misformalization, or a correction to an earlier review). | The review file or comment and the change it led to |

## Rules

- **One ribbon per tier per outcome.** Five results for the same find earn one Bug Hunter ribbon, shared by everyone whose runs the reproduction used.
- **Shared credit is shared.** When several people's work goes into one upstream pull request, each gets the ribbon for it.
- **Ribbons can be withdrawn** if the evidence turns out to be wrong (for example, a fix is reverted for being incorrect). Withdrawals are noted on the board, not hidden.
- **Maintainers earn ribbons by the same rules**, and their entries are labeled as maintainer work.
- **CPU results, accepted scans and accepted reviews count on the board** (as numbers) even before they lead to a ribbon, so the work is visible.
- **Bug Hunter for library scans (track B)** follows the same rule as for CPU results: your scan reported the slowdown first, a second run reproduced it, and it was fixed or acknowledged upstream. A maintainer, not the scanner, contacts the library.

## Monthly thanks

Once a month the board lists every handle that contributed a result, a submission or a review that month, whether or not it led to a ribbon.
