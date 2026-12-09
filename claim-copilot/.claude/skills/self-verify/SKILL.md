---
name: self-verify
description: Verify and self-review the uncommitted change before it is called done. Runs the formatter, linter and offline tests (plus live tests when asked), fixes what is red, then reviews the diff line by line as if someone else wrote it. Run it after every change. Pass "live" to include the live tests the change touches.
argument-hint: "[live]"
---

# self-verify

Treat the uncommitted change as **untrusted code written by someone else**, even if you wrote it a minute ago. Your job is to find what is wrong with it, not to confirm that it is fine. "It looked right when I wrote it" is not evidence.

Run from the repository root (`claim-copilot/`). Use `uv run` for everything, never `pip`. Do not read, print or commit `.env`.

## Hard rules

- **Never weaken or delete a test to get to green.** That includes loosening an assertion, widening a tolerance, adding `skip`, `xfail` or `-k` exclusions, removing a parametrized case, deleting a test, changing an expected value to match new output, or catching an exception the test used to expect. If a test is red, the code is wrong until proven otherwise.
- A test may change only because the behaviour changed **on purpose** (the user asked for it). Then keep its intent and its assertions, and say so explicitly in the report: which test, what changed, why.
- Never change `evals/policy_questions.json`.
- Do not commit, push, or stash. Do not edit `.claude/` unless the change under review is about it.
- Fix only what the verification finds. Do not add features, refactors or tidy-ups while fixing.

## Step 0: Scope the change

1. `git status --short` and `git diff HEAD --stat`. Untracked files (`git ls-files --others --exclude-standard`) are part of the change: read them in full.
2. If there is no change, say so and stop.
3. Read the whole diff once before judging any line: `git diff HEAD`. For a file with a large diff, also read the surrounding code, not only the hunks.
4. Note the stated goal of the change (from the conversation). Everything in the diff should serve it.

## Step 1: Mechanical checks (fix anything red, then re-run until green)

In this order. CLAUDE.md says run them as separate commands, never chained with `&&`.

1. `uv run ruff format .`
2. `uv run ruff check .`
3. `uv run pytest` (offline: no key, about a second, must stay green)

Fixing red:
- Format and lint: fix the code. Do not add `# noqa` or per-file ignores to silence a rule.
- A failing test: read the failure, find the cause in the **code under test**, fix that. Re-run.
- After any fix, re-run all three, because a fix can break another step.
- If you cannot make it green without touching a test's meaning, stop and report it as unresolved. Do not force it.

### Live tests (only if the user passed `live`)

Live tests call the real model and cost a few cents. Run them only when the argument contains `live`.

1. Work out which live tests the change touches: the scenarios in `tests/test_live_scenarios.py` and any `tests/*_live.py` that exercise the changed nodes, prompts, graph routing, or decision fields. A changed prompt means the live test for its behaviour (CLAUDE.md: prompts are behaviour).
2. Run those first, narrowly: `uv run pytest -m live tests/<file>.py -k <name>`. Run the whole `uv run pytest -m live` (about 4 minutes) when the change touches the graph, the supervisor, shared state, or several prompts.
3. Model output varies a little. A red live test is a finding to investigate, not noise: re-run it once to see whether it is flaky, and report both results. A test that passes only some of the time is "unsure", never "green".
4. If `live` was not passed and the change touches prompts or routing, do not run live tests; list them under "Not verified" so the user knows what is unchecked.

## Step 2: Line-by-line review of the diff

Go through every added and changed line. For each file, ask the questions below and write down concrete findings with `file:line`. Do not skim; do not summarise a hunk as "looks fine".

**Wrong logic**
- Off-by-one, inverted conditions, wrong operator, wrong default, wrong key name, wrong variable (especially near-identical names).
- Every branch of every new `if`/`match`: what happens on the empty, `None`, missing-key and unexpected-value cases?
- State and routing: who sets each field, who clears it, can it go stale, does every path out of a node lead somewhere valid?
- Anything that can loop, hang, or leave a paused run in a wrong state.
- Money: amounts come only from `tools.compute_claim_payable`. No model-written arithmetic, no recomputation elsewhere.

**Copy-paste mistakes**
- Pasted blocks whose names, strings, messages, docstrings or comments still describe the original.
- Duplicated code that has drifted: the same logic in two places with one fixed.
- Two parametrized cases that are in fact identical; a test body that asserts on the wrong variable.

**Swallowed errors**
- Bare `except`, `except Exception: pass`, errors turned into a default value, `return None` after a failure, `try` blocks wider than the line that can fail.
- A validation that raises but whose caller discards the error, or a check that logs and carries on.
- Failure paths that exit 0, or print nothing.

**Tests that do not really test anything**
For every new or changed test, mutate the code in your head, or for real: would this test fail if the behaviour were broken?
- No assertion, or only `assert result`, `is not None`, or a status that was already true before the change.
- Assertions that the code under test makes true by construction (testing the mock, the stub, or the fixture).
- Only the happy path: no invalid input, no boundary, no "must not happen" assertion for a rule that says something must not happen.
- A test that passes before the fix. If you can, prove the test is real: temporarily revert the production change (`git stash` is **not** allowed; copy the file aside or comment the line out, run the test, confirm it fails, restore exactly). Always restore, and check with `git diff` that the working tree is as it was.
- Live tests: assertions looser than the README's promise.

**Scope creep**
- Any line in the diff that does not serve the stated goal: unrelated refactors, renamed things, reformatting of untouched code, new dependencies, new files, new config, changes in `.claude/`, deleted comments or tests.
- New abstractions, options or fields nobody asked for.
- Say what you would drop. Do not drop it silently if the user may want it; flag it.

**README and docs drift**
- CLAUDE.md: "When behaviour changes, update *How it behaves* in README.md in the same change."
- For every behaviour change, find the README sentence, table row, example command and docstring that describe it, and check each one is still true. Check CLI help text, module docstrings and the diagram in `graph.py` too.
- Check the other direction: README promises that the code does not keep (for example, "the customer never sees X" while the data still carries X).
- Examples in the README must still run as written.

**Repository rules (CLAUDE.md)**
- Data our code relies on travels as tool artifacts, never parsed from model text.
- Code for rules that can be written down; models only for judgement.
- Agents mark their report with a heading, because `get_buffer_string` drops names.
- Prompts changed means the relevant live test was run (or listed as not run).
- Modules small with one job; comments explain why, not what.
- Nothing reads `.env` outside `config.py`.

## Step 3: Fix what you found

- Fix real defects the review found: minimal, targeted, in the code, with a test that would have caught it when the gap was a missing test (adding a test is fine; weakening one is not).
- After fixing, **go back to Step 1** and re-run format, lint and tests. Then re-read your own fix with the same suspicion. A fix is also untrusted code.
- Do not fix things that are matters of taste or that need a product decision. Report them.
- Repeat until a full pass finds nothing new to fix, or stop after three passes and report what remains.

## Step 4: Report

Always end with the report, in this shape. Be factual and plain; no hedging on things you verified, no claims about things you did not run.

```
SELF-VERIFY RESULT: <CLEAN | FIXED | NEEDS ATTENTION>

Ran
- ruff format: <result>
- ruff check: <result>
- offline tests: <N passed, M failed>
- live tests: <which ones and the result, or "not run (live not requested)">

Fixed
- <file:line, what was wrong, what you did> ... or "nothing needed fixing"

Tests changed on purpose
- <test, what changed, why> ... or "none"  (any weakening or deletion is a failure of this skill: there must be none)

Unsure about
- <finding, why you are not sure, what would settle it> ...

Not verified
- <what you could not or did not run, e.g. live tests the change touches> ...

Review findings left for you
- <file:line, issue, why you did not fix it> ... or "none"
```

Rules for the report:
- **CLEAN** only if every step was green on the final run and the review found nothing.
- **FIXED** if you changed things and everything is green on the final run.
- **NEEDS ATTENTION** if anything is red, unresolved, flaky, or if the review left findings.
- "Unsure about" is for real doubts, with the reason. Do not pad it, and do not leave it out to look confident. An empty list means you have none, so only write "none" when that is true.
- Quote command output for any failure. Never say a test passes unless you ran it in this pass.
