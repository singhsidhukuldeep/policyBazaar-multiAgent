# PRD: turn the claim copilot prototype into a team codebase

**Team:** Claims Technology · **Status:** approved · **Inputs:** `claim-copilot-prototype.ipynb` and the `data/` folder

## Why

The prototype notebook proves that a small team of agents can answer *"Will my claim get paid, and how much?"* But a notebook cannot be tested, reviewed, configured or run outside Jupyter, and only one person can work in it at a time. We need a codebase the team can change safely.

## Goal

A repository with the **same behaviour as the prototype**, which anyone can install with one command, test in seconds, run from the command line, and change through reviewed diffs.

## Non-goals

- **No behaviour changes.** Prompts are copied word for word. Problems found in the prototype are written down, not fixed in the port.
- No new features: no web UI, no API, no authentication, no database.

## Users

- **Customers** ask coverage and claim questions.
- **Claims officers** review every rejection before a customer sees it.
- **Engineers**, and their coding agents, maintain the code.

## Requirements

1. Small modules with one job each, a service layer that other code can call, and a `copilot` command line: one question (`ask`) or a conversation (`chat`).
2. Python 3.12, managed with uv.
3. Settings and keys only in `.env`, each one documented in `.env.example`.
4. Offline tests that need no key and run in seconds; live tests, run on demand, for the scenarios below.
5. Works on Windows, macOS and Linux.
6. A README that says how to run it and how it behaves, and a `CLAUDE.md` for coding agents.

## Done when

- `uv sync`, `uv run pytest` and `uv run ruff check .` pass on a clean machine, without keys.
- The live scenarios give the prototype's answers:

| Customer | Question | Expected |
|---|---|---|
| Amit (CUST-1001) | Mother, knee replacement, Rs 4,00,000, room Rs 8,000/day | `partially_covered`, Rs 2,00,000 |
| Neha (CUST-1002) | Father, the same surgery; policy 14 months old | `not_covered`, waits for a claims officer |
| Sneha (CUST-1006) | "Will my policy pay for my father's surgery?", then: hernia, Rs 90,000, room Rs 2,500/day | asks for details, then `partially_covered`, Rs 60,000 |
| Farah (CUST-1004) | Husband, cataract day care, Rs 85,000 | `partially_covered`, Rs 54,000 |
| any | A car insurance question | `cannot_answer` |

- Every prompt in the code is identical to the prototype's.

## Open questions

- Where will conversations be stored in production?
- How will customers and officers be authenticated?
