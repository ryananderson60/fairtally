# Library scan: <task-id>

Copy this file to `scans/<task-id>/<your-github-handle>-<YYYY-MM-DD>.md`, fill every section, and
keep the field lines exactly as written (CI looks for them). Report measurements as measured;
never round a timeout into a number. A scan with no candidates is a valid result: say what you
probed and that nothing grew.

- Task: <task-id>
- Scanner (GitHub handle): <handle of the human who approved this work>
- Agent and model: <for example "Claude Code (model id)">
- Library commit: <the 40-character commit from library.json>
- Machine: <OS, CPU model and core count, RAM; no hostnames>
- Scanner command: <for example "python3 -I runner/scan.py ~/fairtally-scan/cslib --src Cslib">
- Rows flagged by the scanner: <number>

## 1. What I probed

For each definition you probed: name, `path:line`, why the scanner flagged it, and what input
family you used (pick one whose answer you know, such as a chain or a ladder, so growth is easy
to read).

## 2. Measurements

One table per probed definition: sizes, the value printed, evaluation time in ms from the probe's
own timer (or "timeout at 120 s", "memory stop"), and the growth ratio between sizes.

| Size | Value | Eval ms | Note |
|---|---|---|---|

## 3. Probe code

Paste each probe file in full, in a fenced `lean` block. Maintainers read it before anyone reruns
it. It must only build inputs, evaluate, and print: no IO beyond printing, no file or network
access.

## 4. Candidates

For each definition whose time grows faster than its expected cost: one line on the expected cost,
one line on the measured growth, and your best reading of the cause, labeled as a reading unless a
fix shows it. Write "none" if nothing grew.

## 5. Not checked, and anything that failed

## 6. Disclosure

- What the agent did:
- What the human checked:
