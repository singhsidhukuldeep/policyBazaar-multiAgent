# CLAUDE.md

Guidance for Claude Code in this repository. Read README.md for the full picture.

## What this is

`claim-copilot`: a LangGraph multi-agent system that estimates health-insurance claims for the fictional Chhatri Health Insurance. Python 3.12, managed with **uv**. Source in `src/claim_copilot/`, tests in `tests/`. How it behaves, with the expected answers: README.md.

## Commands

- Install: `uv sync` (every library, including the dependency groups that are installed by default)
- Offline tests (no key, ~1 s, must stay green): `uv run pytest`
- Live tests (real model, a few cents, ~4 min): `uv run pytest -m live` (one: `-k neha`)
- Lint and format: `uv run ruff check .`, then `uv run ruff format .` (two commands: Windows PowerShell 5 has no `&&`)
- Run: `uv run copilot ask "QUESTION" --customer CUST-1001` (add `--json` for machine-readable output)
- When the copilot pauses, answer it with flags, used in order (each repeatable): `--customer-reply "TEXT"` for the customer, `--officer-reply "REPLY"` for the claims officer. `uv run copilot customers` lists the demo customers; `uv run copilot graph` prints the graph.
- Measure the policy agent on its own (LangSmith experiment, real model, a few cents): `uv run python evals/policy_expert.py NAME`. It uploads `evals/policy_questions.json` once as the dataset `claim-copilot-policy-agent` and only ever adds new questions. The judge model is `JUDGE_MODEL`, separate from `MODEL`
- Add a dependency: `uv add NAME` (never pip install)

## Map

`config.py` (settings from .env) → `data.py` (customers, clause index) → `tools.py` → `specialists.py`, `supervisor.py`, `writer.py`, `compliance.py`, `humans.py` (the nodes) → `graph.py` (wiring and routing) → `guards.py` (input and output guardrails) → `app.py` (service layer: `Copilot`, which applies the guards) → `cli.py`.

## Rules

- Amounts come only from `tools.compute_claim_payable`. Never let a model do arithmetic.
- Use code for any rule that can be written down; models only for judgement.
- Data our code relies on (clause IDs, calculator output) travels as tool artifacts, never parsed from model text.
- Agents read the team conversation through `get_buffer_string`, which drops message names: each agent marks its report with a heading (CUSTOMER RECORD, POLICY FINDINGS, ESTIMATE, COMPLIANCE REVIEW).
- Prompts are behaviour: after changing one, run the relevant live test.
- When behaviour changes, update *How it behaves* in README.md in the same change.
- Never read, print or commit `.env`. Configuration is read in `config.py` only.
- `evals/policy_questions.json` was written by people from the policy wordings: never change its questions or reference answers.
- Keep modules small with one job; prefer plain functions; comments explain why, not what.
- Do not weaken or delete an existing test to make a change pass. If a test must change because the behaviour changed on purpose, say so explicitly.
- `.claude/` holds team tooling. Changes to it need review like code.
