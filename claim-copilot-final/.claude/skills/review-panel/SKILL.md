---
name: review-panel
description: Run three independent review hats (security, design, black-box) on the current change in parallel, compare them with the all-in-one code-reviewer, and write a triage file. Only when the user asks for the review panel.
disable-model-invocation: true
argument-hint: "[what the change is, for example: officer review change]"
---

Review the current uncommitted change: $ARGUMENTS

1. **Launch four subagents in ONE message, in parallel:** `security-hat`, `design-hat`, `blackbox-hat` and `code-reviewer`. Each starts with a fresh context, so none can see another's output. Give each the same short brief: *"Review the current uncommitted change in this repository: $ARGUMENTS."* Do not pass on your own opinion of the change, or any other reviewer's findings: independence is the point.

2. **When all four have returned,** write `docs/reviews/review-<YYYY-MM-DD>.md` containing:
   - each reviewer's findings, verbatim, under its own heading;
   - a comparison table: finding | security | design | black-box | all-in-one, marking who found what;
   - **what the hats caught that the all-in-one reviewer missed**, and every place where two hats disagree (state both sides; the disagreement is a decision to make, not noise);
   - a **triage table**: finding | verdict (REAL / FALSE POSITIVE / NEEDS DISCUSSION) | evidence (`file:line`, and the input that leads to the effect) | action (fix now / fix later / dismissed, because ...). Every dismissal needs a written reason: a false positive dismissed without one is indistinguishable from a real bug ignored.

3. **Do not fix anything.** Reply with the path of the file and the three most important REAL findings.
