# CLAUDE.md

Guidance for Claude Code in this repository. Read README.md for the full picture.

## What this is

`claim-copilot`: a LangGraph multi-agent system that estimates health-insurance claims for the fictional Chhatri Health Insurance. Python 3.12, managed with **uv**. Source in `src/claim_copilot/`, tests in `tests/`, review reports in `docs/reviews/`. How it behaves, with the expected answers: README.md.

## Commands

- Install, or re-sync after any dependency change: `uv sync --all-extras`. Always with `--all-extras`: a plain `uv sync` removes the guardrails and UI libraries.
- Offline tests (no key, ~2 s, must stay green): `uv run pytest`
- Live tests (real model, a few cents, ~6 min): `uv run pytest -m live` (one: `-k neha`)
- Lint and format: `uv run ruff check .`, then `uv run ruff format .` (two commands: Windows PowerShell 5 has no `&&`)
- Run: `uv run copilot ask "QUESTION" --customer CUST-1001` (add `--json` for machine-readable output)
- When the copilot pauses, answer it with flags, used in order (each repeatable): `--customer-reply "TEXT"` for the customer, and `--officer-reply '{"action": "approve|edit|send_back", "officer": "NAME", "answer": "... (edit)", "feedback": "... (send_back)"}'` for the claims officer. `--helpful yes|no` with `--comment "TEXT"` records the customer's rating of the final answer. `uv run copilot customers` lists the demo customers.
- Web UI: `uv run copilot-ui`
- Evaluate the policy agent (a LangSmith experiment, about a minute): `uv run python -m evals.policy_expert NAME`
- Verify a change: `/self-verify` (add `live` for live tests). Independent review: `/review-panel <what changed>`.
- Add a dependency: `uv add NAME --no-sync`, then `uv sync --all-extras` (never pip install; a plain `uv add` also removes the extras)

## Map

`config.py` (settings from .env) → `data.py` (customers, clause index) → `tools.py` → `specialists.py`, `supervisor.py`, `writer.py`, `compliance.py`, `humans.py` (the nodes) → `graph.py` (wiring and routing) → `app.py` (service layer: `Copilot`, which wraps the graph in `guards.py` and `feedback.py`) → `cli.py` and `ui.py`.

## Rules

- Amounts come only from `tools.compute_claim_payable`. Never let a model do arithmetic.
- Use code for any rule that can be written down; models only for judgement.
- Data our code relies on (clause IDs, calculator output) travels as tool artifacts, never parsed from model text.
- Agents read the team conversation through `transcript.transcript()`: each message is tagged with its real sender and its text escaped, so no text can pose as a claims officer or an agent. Never go back to `get_buffer_string`, which drops senders.
- Prompts are behaviour: after changing one, run the relevant live test.
- When behaviour changes, update *How it behaves* in README.md in the same change.
- Never read, print or commit `.env`. Configuration is read in `config.py` only.
- Customer tools read the logged-in customer from the run context (`LoggedInCustomer`); never give a model a customer_id argument.
- Every officer reply goes through `OfficerReply` validation. Nothing ambiguous may become an approval.
- Build expensive, unchanging things once per process with `functools.lru_cache` (model clients, the clause index, agents, the PII engine). Never cache anything that depends on the customer, the conversation or a setting read at call time; `tests/test_caching.py` holds the line.
- Never change a reference answer in `evals/policy_questions.json`: people wrote it from the policy wordings. Keep `JUDGE_MODEL` fixed when comparing experiments.
- Guardrails (`guards.py`) never call the chat model. Every customer message in, and every customer-facing message out, goes through them in `app.py`.
- Keep modules small with one job; prefer plain functions; comments explain why, not what.
- Do not weaken or delete an existing test to make a change pass. If a test must change because the behaviour changed on purpose, say so explicitly.
- `.claude/` holds team tooling. Changes to it need review like code.
