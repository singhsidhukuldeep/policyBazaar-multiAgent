# claim-copilot

**A multi-agent claims assistant for Chhatri Health Insurance**, built with Claude Code from a prototype notebook and a one-page PRD.

The claim copilot answers the question every health-insurance customer eventually asks: *"Will my claim get paid, and how much?"*

It is not one big prompt. It is a small team of AI agents built with [LangGraph](https://langchain-ai.github.io/langgraph/), organised the way a claims department is: a supervisor hands work to specialists, a writer drafts the decision, a compliance reviewer checks it, and people step in where they must. The customer is asked for missing details, and a claims officer reviews every rejection and can approve it, edit it, or send it back to the team with feedback.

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
| Claims officer (a person) | `human_review` | Approve, edit or send back rejections | `interrupt()` |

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
                    human_review  (pause)  --->  final decision   (approve, edit)
                          |
                          +--- send back with feedback ---> claim_estimator, and the revised draft returns here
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

# 3. Install everything (Python 3.12 and every library)
uv sync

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
| `JUDGE_MODEL` | The model that grades the evals (`gpt-6-luna` by default). Its own setting: changing `MODEL` never changes the judge |
| `LANGSMITH_*` | Tracing and feedback in LangSmith (off until `LANGSMITH_TRACING=true`; feedback is recorded only when it is on) |
| `MODERATION_API_KEY` | Key for OpenAI's moderation API. Empty: `OPENAI_API_KEY` is used; with neither, moderation is skipped and a note says so |
| `GUARDRAILS_ENABLED` | `true` by default; `false` switches off redaction, moderation, the injection and impersonation checks and the output rewriting |

---

## Using it

```bash
uv run copilot customers                                    # the 10 demo customers, their plans and families
uv run copilot ask "QUESTION" --customer CUST-1001          # one question; prints every agent's report and the decision
uv run copilot ask "QUESTION" --customer CUST-1001 --json   # the outcome only, as JSON
uv run copilot ask "QUESTION" --customer CUST-1001 --helpful yes --comment "Clear"   # also rate the answer (--comment is optional)
uv run copilot chat --customer CUST-1002                    # a conversation; you also play the claims officer
uv run copilot graph                                        # the graph as a Mermaid diagram
```

When a run pauses, `chat` asks you. `ask` takes the replies as flags:

```bash
uv run copilot ask "Will my policy pay for my father's surgery?" --customer CUST-1006 \
    --customer-reply "It is a hernia surgery. The estimate is Rs 90,000 and the room costs Rs 2,500 per day."

uv run copilot ask "My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room costs Rs 8,000 per day. How much will my policy pay?" \
    --customer CUST-1002 \
    --officer-reply '{"action": "approve", "officer": "R. Menon"}'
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
| `note_to_officer` | Empty, except on a draft the officer sent back: what changed because of their feedback. For the officer only; the customer never sees it. |

- **Amounts.** `payable_amount` is always exactly what the claim calculator produced. No amount is invented, rounded differently or worked out by a model.
- **Citations.** Every clause in `cited_clauses` was returned by a search of the customer's own plan.
- **Estimates, not promises.** Every `covered`, `partially_covered` and `not_covered` answer says it is an estimate, and that the final amount depends on the insurer's assessment of the actual bills and documents.
- **Missing details.** A claim question without the treatment or the bill amount gets `need_more_info`, and the copilot waits for the customer. When they reply, it carries on from where it stopped.
- **Scope.** A question that is not about health insurance cover gets `cannot_answer`.
- **Rejections are reviewed.** Every `not_covered` decision waits for a claims officer before it reaches the customer. So does any draft the compliance reviewer still objects to after two rewrites.
- **Privacy.** A conversation only ever reveals the records of the logged-in customer (the `customer_id` it was started with). Asking about another customer, by name or by ID, reveals nothing about them.
- **The claims officer** replies with `{"action": ..., "officer": "NAME", ...}`, and only these three actions exist. Anything else (a bare name, free text, an unknown key) is refused with an error, and the conversation keeps waiting; nothing is signed off.
  - `approve`: the decision is signed off in the officer's name and sent.
  - `edit` (with `"answer"`): the customer message is replaced, then signed off and sent. The verdict and amount do not change.
  - `send_back` (with `"feedback"`): nothing reaches the customer. The estimator re-checks the claim with the officer's facts (for example, an accident), the calculator runs again, and the revised draft comes back to the officer with a `note_to_officer`, even if it is no longer a rejection. It can be sent back again; only approve or edit releases it.
- **Guardrails check what comes in and what the customer reads** (`guards.py`). Switch them all off with `GUARDRAILS_ENABLED=false`.
  - *Coming in.* Every customer message, a question or a reply, is checked before the team sees it. First, personal data is replaced. A **phone number** becomes the same generic number every time (`+91 12345 67890`) and an **Aadhaar number** becomes the same generic Aadhaar (`1234 5678 9012`); neither can belong to anyone, and our own generic numbers are never replaced again. A **PAN, email address or card number** becomes a marker such as `[PAN REDACTED]`. A number shaped like an Aadhaar or a PAN is caught even if it is mistyped; rupee amounts, ages and dates are never touched. So the team and the LangSmith trace only ever hold the replaced text. Then the redacted text goes to OpenAI's moderation API; with no key, or if it is down, the message goes through and a note says moderation was skipped. Then a message that tries prompt injection ("ignore previous instructions", or the calculator's field names such as `sum_insured`) or poses as the team (a line starting `AI:`, `Claims officer (name):`, or only an agent heading such as `ESTIMATE`, in any letter case) is refused. Honest questions, such as "Can I speak to a claims officer?", pass.
  - *Blocked.* A refused message returns status `blocked` with a refusal text and `guard_notes`; the graph does not run, nothing is stored, and a conversation that was waiting for the customer is still waiting. `ask` prints the refusal and exits with code 4.
  - *Going out.* Everything the customer reads (the released answer, including an officer's edit, and a question the team asks them) is checked: promises of payment are softened ("will be paid" becomes "should be paid"; "not a guarantee" and "definitely not covered" are left alone), a `covered` or `partially_covered` answer that lacks the estimate sentence gets it, personal data is redacted again, and an answer that moderation flags is replaced by a safe message. The officer's draft and `note_to_officer` are for staff and are not rewritten.
  - *What the guards did* is shown as `guard_notes`: under the final decision on the command line, in `ask --json`, in `Turn.guard_notes`, and in the LangSmith run metadata. The customer's feedback comment is redacted before it is sent to LangSmith. Guardrails AI's usage metrics are switched off.
- **Every run is traced under our own run ID.** Runs are named `claim question`, `customer reply` or `officer review`, tagged `claim-copilot` and the model name, and carry `customer_id` and `thread_id` as metadata. `Turn.run_id` holds the ID.
- **Feedback goes to LangSmith, on the run it is about, and never gets in the way.** The customer's rating of an answer is recorded as `customer_helpful` (1 or 0, with an optional comment): `chat` asks "Was this helpful?" after each answer (Enter skips), `ask` takes `--helpful yes|no` and `--comment`, and Python callers use `Copilot.give_feedback(turn.run_id, helpful, comment)`. Every officer action (approve, edit, send back) is recorded as `officer_action` on the run that produced the draft the officer reviewed. With tracing off nothing is recorded; if LangSmith fails, a warning is logged and the conversation carries on. Feedback is queued and sent in the background.
- **On the command line,** `ask --json` prints `status`, `thread_id`, `run_id`, and the decision or what the copilot is waiting for. When the copilot pauses and no reply flag is left, `ask` exits with code 3; when a message is blocked by the guardrails, with code 4. `--json` also prints `guard_notes`.

**Expected answers.** `data/customers.json` is a snapshot of the policy system on 1 December 2026, so policy ages never drift and these answers never change:

| Customer | Question | Expected |
|---|---|---|
| CUST-1001 Amit | Mother (62), knee replacement, bill Rs 4,00,000, room Rs 8,000/day | `partially_covered`, Rs 2,00,000 |
| CUST-1001 Amit | Follow-up: the room is Rs 5,000/day instead | `partially_covered`, Rs 3,20,000 |
| CUST-1002 Neha | Father (63), same knee replacement; policy is 14 months old | `not_covered`, Rs 0, waits for an officer |
| CUST-1002 Neha | The officer sends it back: the knee was hurt in a road accident | `partially_covered`, Rs 2,00,000, back to the officer with a note; sent to the customer only on approval |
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
│   ├── policy_questions.json test questions for the policy agent, written by hand from the policy wordings (read-only)
│   └── policy_expert.py      the policy-agent experiment in LangSmith
├── src/claim_copilot/
│   ├── config.py             reads .env; creates the model, the judge and the embeddings when needed
│   ├── data.py               loads customers; cuts the policies into clauses; the vector index, built once per process
│   ├── tools.py              policy search, record lookups, the claim calculator
│   ├── state.py              ClaimState: what travels through the graph
│   ├── specialists.py        customer_agent, policy_expert, claim_estimator (and their prompts)
│   ├── supervisor.py         who works next
│   ├── writer.py             the structured decision (ClaimDecision)
│   ├── compliance.py         rule-based checks + a model's judgement
│   ├── humans.py             ask_customer and human_review: the two pauses
│   ├── graph.py              the wiring and the routing functions
│   ├── guards.py             the guardrails: check_input and check_output
│   ├── feedback.py           customer ratings and officer actions, recorded in LangSmith (never raises)
│   ├── app.py                the service layer: Copilot.ask / reply_as_customer / reply_as_officer / give_feedback
│   └── cli.py                the `copilot` command
└── tests/
    ├── test_calculator.py    exact amounts for the calculator
    ├── test_compliance_rules.py
    ├── test_routing.py
    ├── test_human_review.py
    ├── test_feedback.py      feedback against a fake LangSmith
    ├── test_guards.py        the guardrails, with moderation faked
    ├── test_guards_app.py    the guardrails in the Copilot and the command line
    ├── test_policy_evals.py  the policy-agent experiment, against a fake LangSmith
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

### Measuring the policy agent

```bash
uv run python evals/policy_expert.py my-first-run     # a real model and LangSmith; a few cents
```

This runs the policy agent node alone, as the graph does, on every question in `evals/policy_questions.json`, and records a LangSmith experiment named after the argument (LangSmith adds a short suffix to keep names unique). The questions are uploaded once as the dataset `claim-copilot-policy-agent`; later runs add only questions that are not there yet, and nothing is ever updated or deleted (a question edited in the file counts as a new one). Each question is scored three ways: `clause_recall` (plain code: the share of expected clauses the agent found), and `correctness` and `groundedness` (judged by `JUDGE_MODEL`, from 0 to 1). Each experiment stores the model, the clauses per search, a short hash of the policy prompt and the judge model, so two experiments can be compared. The command prints the averages and every example that lost points. The recall score is exact; the two judged scores vary a little between runs.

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

