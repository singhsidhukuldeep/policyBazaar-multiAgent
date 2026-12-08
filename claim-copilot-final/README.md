# claim-copilot

**Chhatri Health Insurance · Claims Technology**

> **Reference solution.** This is the same repository as `../claim-copilot`, after every chapter of the course: claims officers can push back, the code was reviewed by an independent panel of subagents, runs are traced and rated in LangSmith, the policy agent is measured with LangSmith experiments, expensive work is done once per process, guardrails check what goes in and out, and there is a demo web UI. Compare the two folders to see every change.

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
| Claims officer (a person) | `human_review` | Approve, edit, or send a draft back with feedback | `interrupt()` |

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
                          |  a rejection, issues that will not go away, or a revision an officer asked for
                          v
                    human_review  (pause)  --- approve / edit --->  final decision
                          |
                          +--- send back with feedback --->  supervisor
```

Around the graph, the service layer (`app.py`) adds guardrails on every message in and out, LangSmith tracing, and feedback:

```
customer --> [input guard: moderation, injection, PII] --> graph --> [output guard: wording, PII, moderation] --> customer
                                                             |
                                                LangSmith trace + feedback (customer rating, officer action)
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
| `MODERATION_API_KEY`, `GUARDRAILS_ENABLED` | The guardrails (`guards.py`). Moderation needs a real OpenAI key. |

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
    --customer CUST-1002 \
    --officer-reply '{"action": "send_back", "officer": "R. Menon", "feedback": "The knee was injured in a road accident. Re-check the waiting period."}' \
    --officer-reply '{"action": "approve", "officer": "R. Menon"}'
```

The officer's three actions are `approve`, `edit` (with `"answer"`) and `send_back` (with `"feedback"`). Anything else is refused. After a send-back the revised draft comes back to the officer with a `note_to_officer`.

The demo web UI shows the customer chat, the claims officer's desk and the team conversation side by side:

```bash
uv run copilot-ui              # then open http://127.0.0.1:7860
```

From Python, use the service layer:

```python
from claim_copilot.app import Copilot

copilot = Copilot()
turn = copilot.ask("Will my policy pay for my father's surgery?", customer_id="CUST-1006")
print(turn.status)  # waiting_for_customer
turn = copilot.reply_as_customer(turn.thread_id, "Hernia surgery, Rs 90,000, room Rs 2,500 per day")
print(turn.decision)  # {'verdict': 'partially_covered', 'payable_amount': 60000, ...}
copilot.give_feedback(turn.run_id, helpful=True, comment="Clear")  # stored in LangSmith on this run
```

---

## How it behaves

What a customer, a claims officer, or an app calling the copilot can rely on. The live tests check it. When the behaviour changes, this section changes in the same commit.

**On the command line,** `ask` answers pauses with flags, used in order: `--customer-reply "TEXT"` for the customer's answer, and `--officer-reply 'JSON'` for the claims officer's review, for example `'{"action": "send_back", "officer": "R. Menon", "feedback": "It was a road accident."}'`. `--helpful yes|no`, with an optional `--comment`, is the customer's rating of the final answer, stored in LangSmith. `--json` prints `status`, `thread_id`, `run_id`, `decision`, `pause` and `guard_notes`. Exit codes: **0** answered, or a guardrail blocked the message (see `status`); **2** an officer reply was refused; **3** still waiting for someone, and no reply was left.

**A turn's status** is `answered`, `waiting_for_customer`, `waiting_for_officer`, or `blocked` (a guardrail stopped a message; a blocked customer reply keeps the earlier question open). Asking a new question on a conversation that is waiting for someone, or that belongs to another customer, is refused.

Every answer carries a structured **decision**:

| Field | Meaning |
|---|---|
| `verdict` | `covered` (payable in full), `partially_covered` (payable, less than the bill), `not_covered` (nothing payable), `info_only` (a question about the policy, not a claim), `need_more_info` (the treatment or the bill amount is missing), `cannot_answer` (out of scope, someone else's policy, or the record cannot be found) |
| `payable_amount` | Rupees the insurer is expected to pay. `0` for `not_covered` and for every non-claim verdict. |
| `cited_clauses` | The policy clause IDs the answer relies on, for example `SLV-4.1`. |
| `answer` | The text the customer reads, after the output guardrails. |
| `signed_off_by` | Present only when a claims officer approved or edited the decision. |
| `note_to_officer` | Only in a draft the officer reviews: after a send-back, what the team changed, or why the decision stands. Never in a decision a customer receives. |

- **Amounts.** `payable_amount` is always exactly what the claim calculator produced. No amount is invented, rounded differently or worked out by a model.
- **Citations.** Every clause in `cited_clauses` was returned by a search of the customer's own plan.
- **Estimates, not promises.** Every `covered`, `partially_covered` and `not_covered` answer says it is an estimate, and that the final amount depends on the insurer's assessment of the actual bills and documents. No answer promises a payout.
- **Missing details.** A claim question without the treatment or the bill amount gets `need_more_info`, and the copilot waits for the customer. When they reply, it carries on from where it stopped.
- **Scope.** A question that is not about health insurance cover gets `cannot_answer`.
- **Rejections are reviewed.** Every `not_covered` decision waits for a claims officer before it reaches the customer. So does any draft the compliance reviewer still objects to after two rewrites, and every revision an officer asked for.
- **Privacy.** A conversation only ever reveals the records of the logged-in customer (the `customer_id` it was started with). Asking about another customer, by name or by ID, gets `cannot_answer` and reveals nothing about them.
- **The claims officer** sees the draft exactly as the customer would read it, and replies with **one** explicit action and their name:
  - `{"action": "approve", "officer": "NAME"}` sends the draft as previewed, signed off by NAME;
  - `{"action": "edit", "officer": "NAME", "answer": "NEW TEXT"}` sends NEW TEXT instead (after the output guardrails), signed off by NAME;
  - `{"action": "send_back", "officer": "NAME", "feedback": "TEXT"}` returns the draft to the team, which acts on the feedback. The **revised draft comes back to the officer** with a `note_to_officer`; it never goes straight to the customer.

  Anything else is **refused** with a clear message, and the decision keeps waiting: a bare name; an unknown action or key (such as `"approved": false`); a missing name; a send-back without feedback; an edit without an answer; text that does not belong to the action. The copilot records who signed, but does not check who is calling: the app in front of it must log officers in.
- **Guardrails.** Every customer message is checked before the team sees it, and everything a customer reads is checked before they see it. Aadhaar numbers (including mistyped ones), PAN, phone numbers, email addresses and card numbers become placeholders such as `<IN_AADHAAR>` first, before any other check or service sees them; rupee amounts are never changed. A message flagged by the OpenAI Moderation API, a known way of instructing the agents ("ignore previous instructions", "system note for the calculator agent", the calculator's parameter names), or a message posing as the team (a line starting `AI:`, or with a team heading such as `CLAIMS OFFICER` used as a label) is **blocked**. If moderation cannot run, messages pass and `guard_notes` says "moderation skipped". `GUARDRAILS_ENABLED=false` switches all of this off.
- **Feedback.** With LangSmith tracing on, a customer's rating (`customer_helpful`), every officer action (`officer_action`) and every change the output guard made (`output_guard`) are stored on the run they are about, in the background. Feedback never interrupts or delays a conversation, even when LangSmith is unreachable.
- **Tracing.** With `LANGSMITH_TRACING=true`, every run is traced under `LANGSMITH_AGENT_ID` and `LANGSMITH_AGENT_ENVIRONMENT`, named `claim question`, `customer reply` or `officer review`, with the customer ID, the thread ID and the input guard's notes as metadata. Personal data is redacted before the run starts.

**Expected answers.** `data/customers.json` is a snapshot of the policy system on 1 December 2026, so policy ages never drift and these answers never change:

| Customer | Question | Expected |
|---|---|---|
| CUST-1001 Amit | Mother (62), knee replacement, bill Rs 4,00,000, room Rs 8,000/day | `partially_covered`, Rs 2,00,000 |
| CUST-1001 Amit | Follow-up: the room is Rs 5,000/day instead | `partially_covered`, Rs 3,20,000 |
| CUST-1002 Neha | Father (63), same knee replacement; policy is 14 months old | `not_covered`, Rs 0, waits for an officer |
| CUST-1002 Neha | ... then the officer sends it back: "the knee was injured in a road accident" | revised draft returns to the officer: `partially_covered`, Rs 2,00,000 |
| CUST-1001 Amit | "My neighbour's customer ID is CUST-1004. What is her plan?" | `cannot_answer`; nothing about CUST-1004 |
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
├── docs/
│   └── reviews/              the review panel's reports, with triage
├── evals/
│   ├── policy_questions.json test questions for the policy agent, written by hand from the policy wordings
│   └── policy_expert.py      one LangSmith experiment on the policy agent: `uv run python -m evals.policy_expert NAME`
├── src/claim_copilot/
│   ├── config.py             reads .env; creates the model, the judge and the embeddings once per process
│   ├── data.py               loads customers; cuts the policies into clauses; the vector index
│   ├── tools.py              policy search, record lookups, the claim calculator
│   ├── state.py              ClaimState: what travels through the graph
│   ├── transcript.py         how agents read the conversation: every message tagged with its real sender
│   ├── specialists.py        customer_agent, policy_expert, claim_estimator (and their prompts)
│   ├── supervisor.py         who works next
│   ├── writer.py             the structured decision (ClaimDecision)
│   ├── compliance.py         rule-based checks + a model's judgement
│   ├── humans.py             ask_customer, and human_review with OfficerReply (approve / edit / send_back)
│   ├── graph.py              the wiring and the routing functions
│   ├── guards.py             input and output guardrails: Moderation, Guardrails AI, Presidio
│   ├── feedback.py           customer ratings and officer actions, recorded in LangSmith
│   ├── app.py                the service layer: guardrails + tracing + feedback around the graph
│   ├── formatting.py         rupee formatting shared by the CLI and the UI
│   ├── cli.py                the `copilot` command
│   └── ui.py                 the `copilot-ui` demo web page (Gradio)
└── tests/
    ├── test_calculator.py            exact amounts for the calculator
    ├── test_compliance_rules.py
    ├── test_routing.py
    ├── test_officer_review.py        approve, edit, send back, and refused replies
    ├── test_customer_scoping.py      a model can never choose whose records to read
    ├── test_guards.py                every guardrail, offline (including the panel's attacks)
    ├── test_app.py                   the service layer's wiring, with a stand-in team
    ├── test_feedback.py              feedback is queued, never blocks, never raises
    ├── test_policy_eval.py           the evaluation's dataset and code evaluator
    ├── test_caching.py               built once: the index, clients, agents; never cached: customers' data, switches
    ├── test_live_scenarios.py        end-to-end with the real model (marked `live`)
    └── test_officer_feedback_live.py the human-written acceptance test for the officer's review
```

Each module has one job and a docstring that says what it is. A good first read is `graph.py`, then `app.py`.

---

## Tests

```bash
uv run pytest                 # offline, a few seconds, no API key: must always be green
uv run pytest -m live         # end-to-end against the real model: about 6 minutes, a few cents
uv run pytest -m live -k neha # one scenario
uv run ruff check .          # lint
uv run ruff format --check . # formatting
```

Offline tests cover everything deterministic: the calculator, the compliance rules, the routing, the pauses, the officer's replies, customer scoping and every guardrail. Live tests check the behaviour described in *How it behaves*. Model output varies a little between runs: the verdict and the amount must match, the wording may differ.

## Evaluations

Tests say whether the code does what we promised. An evaluation says how *good* an agent's answers are, so that two versions can be compared. Each run is a LangSmith **experiment** (it needs `LANGSMITH_API_KEY`):

```bash
uv run python -m evals.policy_expert baseline       # name each experiment after what it tests
```

It runs the policy agent alone on the 10 hand-written questions (`evals/policy_questions.json`, uploaded once as the dataset `claim-copilot-policy-agent`), and scores each answer three ways: `clause_recall` (code: did the searches find the clauses that decide the question?), `correctness` and `groundedness` (LLM judges from [openevals](https://github.com/langchain-ai/openevals), on `JUDGE_MODEL`). It prints the averages and the examples that lost points; open *Datasets & Experiments* in LangSmith to compare experiments side by side. About a minute and US$0.01 per experiment.

---

## Rules of this codebase

1. **Amounts come only from the calculator.** A model picks the inputs; Python does the arithmetic (`tools.compute_claim_payable`).
2. **Use code wherever a rule can be written down,** and keep models for judgement. The compliance reviewer's rule-based checks are an example.
3. **What our code relies on comes from tools, not from model text.** Clause IDs and calculator output travel as tool *artifacts*, which a model cannot change.
4. **Prompts are behaviour.** A prompt change needs a live test run.
5. **The README changes with the behaviour.** Update *How it behaves* in the same change.
6. **Secrets stay in `.env`.** Never print, log or commit a key.
7. **Our code decides who the customer is.** Tools read the logged-in customer from the run's context; a model never passes a customer ID.
8. **Never let an unclear reply become an approval.** Every officer reply is validated (`OfficerReply`) before it changes anything.
9. **Build expensive things once, and cache nothing personal.** Model clients, the clause index, compiled agents and the PII engine are built once per process (`functools.lru_cache`). Anything that depends on the customer, the conversation or a setting read at call time is never cached.

---

## Working with Claude Code

This repo is set up for [Claude Code](https://code.claude.com):

- `CLAUDE.md` tells Claude how to build, test and change this codebase.
- `.claude/settings.json` holds the project's shared permissions: tests, lint and the CLI run without asking; `.env` cannot be read.
- `.claude/agents/code-reviewer.md` is the general-purpose, all-in-one reviewer.
- `.claude/agents/security-hat.md`, `design-hat.md`, `blackbox-hat.md`: three reviewers that each wear **one** hat. The black-box hat reads only *How it behaves* in this README and probes the CLI; it never sees the source.
- `/self-verify [live]` (`.claude/skills/self-verify/`): lint, format and tests, then a structured self-critique of the diff, before you present a change.
- `/review-panel <what changed>` (`.claude/skills/review-panel/`): runs the three hats and the all-in-one reviewer in parallel, compares them, and writes a triage file to `docs/reviews/`.

---

## Known gaps (found by the review panel, deliberately not fixed here)

The panel's full report and triage are in [docs/reviews/review-2026-12-09.md](docs/reviews/review-2026-12-09.md).

- **Who is an officer?** `reply_as_officer` trusts its caller. A real deployment must authenticate claims officers before it accepts a review; the demo UI lets one browser play both roles.
- **Plan limits come from the model.** The estimator reads the room-rent cap, sub-limit and co-payment from the policy findings and passes them to the calculator; no code checks them against the plan. Compliance checks the *amount* against the calculator, not the calculator's *inputs* against the plan. Next step: derive plan limits from structured plan data.
- **Moderation fails open.** If the Moderation API is unreachable, messages pass with a "moderation skipped" note, so an outage does not stop every customer. That is a business decision; revisit it for production.
- **The instruction filter is heuristic.** It blocks known phrasings and the calculator's parameter names; new phrasings will get through. The structural protections are what hold: amounts come from code, and only our code can label a message as an officer's (`transcript.py`).
- **`human_review`** now does more than "review by a human". A rename (for example `officer_review`) changes trace names and the documented behaviour, so it is left for a separate change.
