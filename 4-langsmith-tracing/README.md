# Chapter 4 · See inside every run with LangSmith

> **Goal:** trace every run with no code change, then make each run easy to find and to rate later.
> **Time:** about 20 minutes. **Work in:** `claim-copilot`.

---

## Class notes

### Observability before evaluation

When an answer goes wrong at 2 am, the terminal is not there. You need a record of what each agent was sent, what it returned, which tools it called, how long each step took and what it cost. That record is a **trace**.

> Observability shows **what happened**. Evaluation (chapter 6) says **whether it was good**. You need the first before you can do the second.

### What LangSmith records

LangChain and LangGraph report to LangSmith on their own once tracing is switched on. One run of the graph is one trace, and the trace is a **tree** that mirrors the graph:

```
claim question                         ← the run (one customer question)
├── supervisor
│   └── ChatOpenAI                     ← the exact prompt, the reply, tokens, cost, time
├── customer_agent
│   ├── model / tools loop             ← the specialist's private notebook
│   └── get_policy_details
├── policy_expert
│   ├── search_policy_wording          ← the query, the plan, the clauses returned
│   └── …
└── decision_writer → compliance_reviewer → human_review
```

Four settings in `.env` switch it on. No code is needed:

| Setting | What it does |
|---|---|
| `LANGSMITH_TRACING=true` | Record every run |
| `LANGSMITH_API_KEY` | Whose account the records go to |
| `LANGSMITH_AGENT_ID` | The application the records belong to (`claim-copilot`) |
| `LANGSMITH_AGENT_ENVIRONMENT` | `local`, `development`, `staging` or `production`, so test runs and real traffic stay apart |

If you have used LangSmith before, you know `LANGSMITH_PROJECT`. It is the older way to say where records go; do not set it together with the agent settings.

### Make runs findable

A run gets three labels that make it easy to find again, plus one ID that makes it possible to rate it later (chapter 5):

- `run_name`: a readable title, such as *claim question* or *officer review*.
- `tags`: labels to filter by.
- `metadata`: facts about the run, such as the customer ID and the thread ID.
- `run_id`: an ID **we** generate, so our code can later attach a score to exactly this run without searching for it.

Runs that share a `thread_id` appear together as one **thread**: the question, the officer's review and any follow-up, as one conversation.

---

## Do it

### 4.1 Switch tracing on: no code

Open `.env` yourself (Claude Code is not allowed to read it) and set:

```ini
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...                 # your key, already there from the setup
LANGSMITH_AGENT_ID=claim-copilot
LANGSMITH_AGENT_ENVIRONMENT=local
```

Run Amit's claim again:

```text
Ask the copilot this question again as customer CUST-1001, and show me the final decision:
My mother needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?
```

Open https://smith.langchain.com, choose the agent **claim-copilot**, environment **local**, and open the newest trace. Walk it:

1. **The tree mirrors the graph.** Find `supervisor`, `customer_agent`, `policy_expert`, and so on, in the order they ran.
2. **A search.** Open `policy_expert`, then a `search_policy_wording` step: its input is the query the agent wrote and the plan it searched; its output is the clauses that came back. **Note how long one search takes.** We come back to that in chapter 7.
3. **A model call.** Click any `ChatOpenAI` step: the exact messages, the reply, tokens and cost.
4. **Time and money.** Which agent is the slowest? Which costs the most?

### 4.2 Make every run easy to find

```text
Now I want every run to be easy to find in LangSmith, and easy to rate later. Tracing is already on through .env. In src/claim_copilot/app.py, give each graph run a config with a run_name, so "claim question" for ask, "customer reply" and "officer review"; tags, "claim-copilot" and the model name from config.py; metadata with the "customer_id" and the "thread_id"; and a run_id we generate ourselves with uuid4. Also give Turn a new field, run_id: the run that produced it.

Don't add any LangSmith API calls yet, and keep everything working when tracing is off. Then run the offline tests, ask Amit's knee question once as customer CUST-1001, and tell me its run_id.
```

**You should see:** the newest trace is now titled **claim question**, carries the tags `claim-copilot` and `gpt-6-luna`, and has `customer_id: CUST-1001` in its metadata.

### 4.3 Find the officer's loop in a trace

```text
Ask this question as customer CUST-1002, and you play the claims officer, R. Menon. When the draft waits for you, send it back with the feedback below, and when the revision comes back, approve it. Show me the final decision.

Here's the question:
My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?

And here's the officer's feedback:
The customer called: the knee was injured in a road accident last week. Re-check the waiting period.
```

In LangSmith, open the trace named **officer review** and follow the feedback: `human_review` → `supervisor` → `claim_estimator` → `decision_writer` → `compliance_reviewer` → `human_review`. Then open the **Threads** view: the question and the review appear as one conversation.

---

## Check yourself

- [ ] You found your own trace, and inside it a search, a model call, and the cost of the run.
- [ ] Your traces carry a name, two tags and the customer ID.
- [ ] You followed an officer's send-back through the officer review trace.

---

## After class

**Remember**

- Tracing LangChain and LangGraph is **configuration, not code**: four settings in `.env`.
- A trace shows each agent's **private notebook**: every model call and tool call the rest of the team never saw. That is where you find out which agent went wrong.
- Name, tag and add metadata to runs on the day you create them. Finding one run among thousands later depends on it.
- Generate the `run_id` yourself. Then your code can attach feedback (chapter 5) to exactly the run that produced an answer.
- Keep environments apart: `local` for your experiments, `production` for real traffic.

**Common mistakes**

- Editing `.env.example` instead of `.env`.
- Looking under the wrong agent or environment in LangSmith. Traces also arrive a few seconds late: refresh.
- Setting `LANGSMITH_PROJECT` as well as the agent settings.

**Try at home**

- In LangSmith, filter the runs by the tag `claim-copilot` and by `customer_id`. How many runs did Neha's conversation produce?
- Compare the cost of Amit's question with Neha's. Which agent makes the difference?

---

## Learn more

- [LangSmith observability quickstart](https://docs.langchain.com/langsmith/observability-quickstart).
- [Trace with LangGraph](https://docs.langchain.com/langsmith/trace-with-langgraph): what is recorded automatically.
- [Add metadata and tags to traces](https://docs.langchain.com/langsmith/add-metadata-tags).
- [Threads](https://docs.langchain.com/langsmith/threads): grouping the runs of one conversation.
- [LangChain Academy: Introduction to LangSmith](https://academy.langchain.com/courses/intro-to-langsmith): a free course on tracing and evaluation.
