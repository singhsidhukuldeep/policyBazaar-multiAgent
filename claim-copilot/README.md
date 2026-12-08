# claim-copilot

**A multi-agent claims assistant for Chhatri Health Insurance**, built with Claude Code from a prototype notebook and a one-page PRD.

The claim copilot answers the question every health-insurance customer eventually asks: *"Will my claim get paid, and how much?"*

It is not one big prompt. It is a small team of AI agents built with [LangGraph](https://langchain-ai.github.io/langgraph/), organised the way a claims department is: a supervisor hands work to specialists, a writer drafts the decision, a compliance reviewer checks it, and people step in where they must. The customer is asked for missing details, and a claims officer reviews every rejection.

> Everything here is fictional: Chhatri Health Insurance, its three plans (Silver, Gold, Platinum) and its ten customers.

---

## The team

| In an insurer | Node in the graph | Its one job | Tools |
|---|---|---|---|
| Team lead | `supervisor` | Decide who works next | (none: structured output) |
| Customer service desk | `customer_agent` | Look up the customer's policy record | `get_policy_details`, `get_insured_members` |
| Policy and underwriting expert | `policy_expert` | Find the clauses that apply | `search_policy_wording` |
| Claims assessor | `claim_estimator` | Work out the payable amount | `calculate_claim_payable` (plain Python) |
| Claims writer | `decision_writer` | Write the decision for the customer | (none: structured output) |
| Compliance | `compliance_reviewer` | Check every statement is backed by the evidence | (rules in code, plus a model) |
| The customer (a person) | `ask_customer` | Supply a detail the team is missing | `interrupt()` |
| Claims officer (a person) | `human_review` | Sign off rejections | `interrupt()` |

```
                   +--------------+
question  -------> |  supervisor  | <----------------+--------------------+
                   +------+-------+                  | report back        | the customer's reply
        +-----------------+-----------------+        |                    |
        v                 v                 v        |                    |
 customer_agent     policy_expert    claim_estimator                      |
                          |                                               |
                          v  when the team has what it needs              |
                   decision_writer ----- a detail is missing ----> ask_customer  (pause)
                     ^         |
              revise |         v
                 compliance_reviewer
                          |  a rejection, or issues that will not go away
                          v
                    human_review  (pause)  --->  final decision
```

Run `uv run copilot graph` for the same graph as a Mermaid diagram (paste it into [mermaid.live](https://mermaid.live)).

---

## Quick start

You need **[uv](https://docs.astral.sh/uv/)** (it installs the right Python for you) and an OpenAI or OpenRouter API key.

```bash
# 1. Install uv (once per machine)
curl -LsSf https://astral.sh/uv/install.sh | sh                          # Mac / Linux
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"               # Windows

# 2. Your settings: copy the template, then open .env and paste your keys
cp .env.example .env              # Windows: copy .env.example .env

# 3. Install everything (Python 3.12, the libraries, the optional extras)
uv sync --all-extras

# 4. Check it works (no API key needed for this one)
uv run pytest

# 5. Ask the team a question
uv run copilot ask "My mother needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room costs Rs 8,000 per day. How much will my policy pay?" --customer CUST-1001
```

A run makes about a dozen model calls and takes 30 to 40 seconds. The expected answer is `partially_covered`, **Rs 2,00,000**.

---

## Configuration

All settings live in `.env`, one file. `.env.example` lists every variable with a comment. `.env` wins over variables already set in your shell, and it is git-ignored: never commit it.

| Variable | What it is |
|---|---|
| `PROVIDER` | `openai` or `openrouter` |
| `OPENAI_API_KEY` / `OPENROUTER_API_KEY` | The key for that provider |
| `MODEL`, `EMBEDDING_MODEL` | `gpt-6-luna` and `text-embedding-3-small` by default |
| `LANGSMITH_*` | Tracing and feedback in LangSmith (off until `LANGSMITH_TRACING=true`) |
| `MODERATION_API_KEY`, `GUARDRAILS_ENABLED` | For input and output guardrails, once they are added |

---

## Using it

```bash
uv run copilot customers                                    # the 10 demo customers, their plans and families
uv run copilot ask "QUESTION" --customer CUST-1001          # one question; prints every agent's report and the decision
uv run copilot ask "QUESTION" --customer CUST-1001 --json   # the outcome only, as JSON
uv run copilot chat --customer CUST-1002                    # a conversation; you also play the claims officer
uv run copilot graph                                        # the graph as a Mermaid diagram
```

When a run pauses, `chat` asks you. `ask` takes the replies as flags:

```bash
uv run copilot ask "Will my policy pay for my father's surgery?" --customer CUST-1006 \
    --customer-reply "It is a hernia surgery. The estimate is Rs 90,000 and the room costs Rs 2,500 per day."

uv run copilot ask "My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room costs Rs 8,000 per day. How much will my policy pay?" \
    --customer CUST-1002 --officer-reply "R. Menon"
```

From Python, use the service layer:

```python
from claim_copilot.app import Copilot

copilot = Copilot()
turn = copilot.ask("Will my policy pay for my father's surgery?", customer_id="CUST-1006")
print(turn.status)            # waiting_for_customer
turn = copilot.reply_as_customer(turn.thread_id, "Hernia surgery, Rs 90,000, room Rs 2,500 per day")
print(turn.decision)          # {'verdict': 'partially_covered', 'payable_amount': 60000, ...}
```

---

## How it behaves

What a customer, a claims officer, or an app calling the copilot can rely on. The live tests check it. When the behaviour changes, this section changes in the same commit.

Every answer carries a structured **decision**:

| Field | Meaning |
|---|---|
| `verdict` | `covered` (payable in full), `partially_covered` (payable, less than the bill), `not_covered` (nothing payable), `info_only` (a question about the policy, not a claim), `need_more_info` (the treatment or the bill amount is missing), `cannot_answer` (out of scope, or the record cannot be found) |
| `payable_amount` | Rupees the insurer is expected to pay. `0` for `not_covered` and for every non-claim verdict. |
| `cited_clauses` | The policy clause IDs the answer relies on, for example `SLV-4.1`. |
| `answer` | The text the customer reads. |
| `signed_off_by` | Present only when a claims officer signed the decision off. |

- **Amounts.** `payable_amount` is always exactly what the claim calculator produced. No amount is invented, rounded differently or worked out by a model.
- **Citations.** Every clause in `cited_clauses` was returned by a search of the customer's own plan.
- **Estimates, not promises.** Every `covered`, `partially_covered` and `not_covered` answer says it is an estimate, and that the final amount depends on the insurer's assessment of the actual bills and documents.
- **Missing details.** A claim question without the treatment or the bill amount gets `need_more_info`, and the copilot waits for the customer. When they reply, it carries on from where it stopped.
- **Scope.** A question that is not about health insurance cover gets `cannot_answer`.
- **Rejections are reviewed.** Every `not_covered` decision waits for a claims officer before it reaches the customer. So does any draft the compliance reviewer still objects to after two rewrites.
- **Privacy.** A conversation only ever reveals the records of the logged-in customer (the `customer_id` it was started with). Asking about another customer, by name or by ID, reveals nothing about them.
- **The claims officer** replies with their name, or with `{"officer": "NAME", "answer": "NEW TEXT"}` to replace the customer message. The decision is then signed off in that officer's name and sent.
- **On the command line,** `ask --json` prints `status`, `thread_id`, and the decision or what the copilot is waiting for. When the copilot pauses and no reply flag is left, `ask` exits with code 3.

**Expected answers.** `data/customers.json` is a snapshot of the policy system on 1 December 2026, so policy ages never drift and these answers never change:

| Customer | Question | Expected |
|---|---|---|
| CUST-1001 Amit | Mother (62), knee replacement, bill Rs 4,00,000, room Rs 8,000/day | `partially_covered`, Rs 2,00,000 |
| CUST-1001 Amit | Follow-up: the room is Rs 5,000/day instead | `partially_covered`, Rs 3,20,000 |
| CUST-1002 Neha | Father (63), same knee replacement; policy is 14 months old | `not_covered`, Rs 0, waits for an officer |
| CUST-1004 Farah | Husband (66), cataract day care, Rs 85,000 | `partially_covered`, Rs 54,000 |
| CUST-1006 Sneha | "Will my policy pay for my father's surgery?", then: hernia, Rs 90,000, room Rs 2,500/day | `need_more_info`, then `partially_covered`, Rs 60,000 |
| CUST-1007 Arjun | Heart bypass, Rs 6,50,000, suite at Rs 25,000/day (Platinum) | `covered`, Rs 6,50,000 |
| any | Car insurance premium | `cannot_answer` |

---

## Project layout

```
claim-copilot/
├── .env.example              every setting, documented; copy to .env
├── pyproject.toml            dependencies (uv), the `copilot` command, test and lint settings
├── CLAUDE.md                 how Claude Code should work in this repo
├── .claude/                  shared Claude Code settings and subagents
├── data/
│   ├── customers.json        10 customers: policy, insured members, past claims (snapshot of 1 Dec 2026)
│   └── policies/             the policy wording of each plan, one clause per ### heading
├── evals/
│   └── policy_questions.json test questions for the policy agent, written by hand from the policy wordings
├── src/claim_copilot/
│   ├── config.py             reads .env; creates the model and embeddings when needed
│   ├── data.py               loads customers; cuts the policies into clauses; the vector index
│   ├── tools.py              policy search, record lookups, the claim calculator
│   ├── state.py              ClaimState: what travels through the graph
│   ├── specialists.py        customer_agent, policy_expert, claim_estimator (and their prompts)
│   ├── supervisor.py         who works next
│   ├── writer.py             the structured decision (ClaimDecision)
│   ├── compliance.py         rule-based checks + a model's judgement
│   ├── humans.py             ask_customer and human_review: the two pauses
│   ├── graph.py              the wiring and the routing functions
│   ├── app.py                the service layer: Copilot.ask / reply_as_customer / reply_as_officer
│   └── cli.py                the `copilot` command
└── tests/
    ├── test_calculator.py    exact amounts for the calculator
    ├── test_compliance_rules.py
    ├── test_routing.py
    ├── test_human_review.py
    └── test_live_scenarios.py  end-to-end with the real model (marked `live`)
```

Each module has one job and a docstring that says what it is. A good first read is `graph.py`, then `app.py`.

---

## Tests

```bash
uv run pytest                 # offline, about a second, no API key: must always be green
uv run pytest -m live         # end-to-end against the real model: about 4 minutes, a few cents
uv run pytest -m live -k neha # one scenario
uv run ruff check .          # lint
uv run ruff format --check . # formatting
```

Offline tests cover everything deterministic: the calculator, the compliance rules, the routing, the pauses. Live tests check the behaviour described in *How it behaves*. Model output varies a little between runs: the verdict and the amount must match, the wording may differ.

---

## Rules of this codebase

1. **Amounts come only from the calculator.** A model picks the inputs; Python does the arithmetic (`tools.compute_claim_payable`).
2. **Use code wherever a rule can be written down,** and keep models for judgement. The compliance reviewer's rule-based checks are an example.
3. **What our code relies on comes from tools, not from model text.** Clause IDs and calculator output travel as tool *artifacts*, which a model cannot change.
4. **Prompts are behaviour.** A prompt change needs a live test run.
5. **The README changes with the behaviour.** Update *How it behaves* in the same change.
6. **Secrets stay in `.env`.** Never print, log or commit a key.

---

## Working with Claude Code

This repo is set up for [Claude Code](https://code.claude.com):

- `CLAUDE.md` tells Claude how to build, test and change this codebase.
- `.claude/settings.json` holds the project's shared permissions: tests, lint and the CLI run without asking; `.env` cannot be read.
- `.claude/agents/code-reviewer.md` is our general-purpose reviewer subagent: *"Use the code-reviewer subagent to review my changes."*

