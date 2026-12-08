---
name: self-verify
description: Treat your own draft as untrusted. Run the deterministic gates (format, lint, offline tests), then a structured self-critique of the diff, then present results honestly. Use after making a change, before presenting it.
argument-hint: "[live]"
---

Verify the current uncommitted change before anyone else reviews it. Work in this order, and do not skip a step.

## 1. Deterministic gates

Run each one. If one is red, fix the cause and run it again. Never present work over a failing gate.

1. `uv run ruff format .` then `uv run ruff check .`
2. `uv run pytest`
3. If the arguments say `live` ($ARGUMENTS), also run the live scenarios the change affects: `uv run pytest -m live -k <name>`.

## 2. Structured self-critique

Read `git diff` line by line, as if someone else wrote it:

- **Correctness:** re-derive each condition, counter and reset by hand.
- **Copy-paste drift:** the right identifier, key, message and node name in every copied block?
- **Error handling:** anything swallowed, or silently defaulted?
- **Tests:** for each new test, name the bug it would catch. A green test that asserts nothing is red: strengthen it and run it again.
- **Scope creep:** anything changed that the task did not ask for?
- **Docs:** does *How it behaves* in README.md still match the behaviour?

## 3. Present

Show, in this order: the gate results (each command, with its pass and fail counts), what the self-critique found and what you fixed, anything you are unsure about, then a short summary of the diff. Flag doubts; do not smooth them over.

Never weaken or delete an existing test to get to green.
