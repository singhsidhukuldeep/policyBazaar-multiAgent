# Chapter 1 · The reviewer who can only say yes

> **Goal:** understand the codebase without reading code, then see with your own eyes that its human reviewer is a rubber stamp.
> **Time:** about 30 minutes. **Work in:** `claim-copilot`.

---

## Class notes

### Your codebase

You built the claim copilot as a prototype in a notebook, wrote a one-page PRD, and had Claude Code turn the two into this codebase (chapter 0 shows how). From now on you improve that codebase.


The claim copilot is a **team of agents** organised like a claims department. A supervisor decides who works next; specialists do one job each; a writer drafts the decision; a compliance reviewer checks it; and two people can step in: the **customer**, when a detail is missing, and a **claims officer**, who reviews every rejection.

```
question ─► supervisor ─┬─► customer_agent    (the customer's policy record)
                        ├─► policy_expert     (the clauses that apply)
                        ├─► claim_estimator   (the amount: plain Python does the arithmetic)
                        └─► decision_writer ─► compliance_reviewer ─► human_review (claims officer, rejections only) ─► customer
```

Each notebook part became a small module with one job: `config.py`, `data.py`, `tools.py`, `specialists.py`, `supervisor.py`, `writer.py`, `compliance.py`, `humans.py`, `graph.py`, then `app.py` (the service layer) and `cli.py` (the `copilot` command). `README.md` describes it: what it does, how to run it, and a section **How it behaves**: what a customer or a claims officer can rely on, such as "a customer only ever sees their own records", with the expected answers. The live tests check that section, and in chapter 3 a reviewer that never reads the code will test the copilot against it alone.

### A human in the loop who cannot say no

LangGraph pauses a graph with `interrupt()`: the run stops, its state is saved, and it continues when someone answers with `Command(resume=…)`. That is how the copilot asks a customer for a missing detail, and how it hands a rejection to a claims officer.

Putting a person in the loop is only half the design. The other half is **what that person can change**. If the only possible outcome is "approved", the reviewer is a signature, not a reviewer. That is worse than no reviewer at all, because now a real person's name is on a decision they objected to.

### Plan mode: exploring safely

In Plan mode 🗺️ Claude Code can read files and think, but it cannot edit or run anything that changes your project. It is the safest way to explore code you do not know yet.

---

## Do it

### 1.0 Check your setup

```text
Hey, before we start, can you check this codebase is ready? Run the offline tests and then show me the demo customers.
```

**You should see:** `19 passed, 5 deselected`, then a table of 10 customers.

### 1.1 Tour the codebase 🗺️

```text
/plan So, Claude Code built this codebase from my prototype notebook and a one-page PRD, and before I change anything I want to understand it. Read README.md and CLAUDE.md, then skim through src/claim_copilot/.

Then explain it to me in plain words, no code. First, what happens step by step when a customer asks a question: which agent runs when, and who decides. Second, where does a person step in, and what can each person do at that point. Third, which parts are plain Python, so certain, and which are model calls, so judgement.

Point me to the file:line for each step, keep it under 300 words, and don't change any file.
```

**You should see:** supervisor → customer_agent → policy_expert → claim_estimator → decision_writer → compliance_reviewer, then `human_review` if the claim is rejected. The calculator and the compliance rules are plain Python.

This prompt starts with `/plan`, so Claude answers in Plan mode and can't change any file. If it then asks whether to go ahead with a plan, choose **No, keep planning** (or press `Esc`). Before the next step, switch the mode back, with the mode selector under the prompt box.

### 1.2 Run one claim

```text
Ask the copilot this question as customer CUST-1001, and show me each agent's report as it comes in, then the final decision:
My mother needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?
```

**You should see:** every agent's report as it arrives, then `partially_covered` and **Rs 2,00,000**. Read the reports: which clause caused each deduction?

### 1.3 Neha's claim, and an officer who objects

Neha's policy is only 14 months old, so the same surgery is rejected and goes to a claims officer. You are the officer, and you disagree:

```text
Now ask this question as customer CUST-1002. When it stops and waits for the claims officer, reply as the officer with exactly this text:
NO, do not send this. It was a road accident, recheck the waiting period.
Then show me the final decision.

Here's the question:
My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?
```

Look at **Signed off by** in the final decision.

Now object the "proper" way, with a structured reply:

```text
Let's try that again, same question, same customer, CUST-1002. This time reply as the officer with exactly this JSON:
{"officer": "R. Menon", "approved": false, "feedback": "It was a road accident."}
And show me the final decision.

Here's the question again:
My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?
```

**You should see:** the rejection goes to the customer, *signed off by R. Menon*. The objection vanished.

### 1.4 Find out why 🗺️

```text
/plan Something's wrong with the claims officer's review. I reproduced it: the officer replied "NO, do not send this. It was a road accident, recheck the waiting period." and the customer still got the rejection, "signed off by NO, do not send this...". And when the officer replied with {"officer": "R. Menon", "approved": false}, it got signed off by R. Menon.

Don't change anything yet, just investigate. Trace the officer's reply from the CLI all the way to the graph state: every function it goes through, with file:line. Tell me exactly why every reply turns into a sign-off, and what happens to keys like "approved": false. After a sign-off, can the draft ever go back to the team? Show me the graph edge that decides that. And list every place that would have to change so an officer can approve, edit, or send the draft back with feedback the team actually acts on.
```

**You should see:** in `humans.py`, a plain-text reply becomes `{"officer": reply}`, and only the `officer` key is ever read. In `graph.py`, the only edge out of `human_review` goes to the end. There is no road back to the team.

This prompt starts with `/plan`, so Claude answers in Plan mode and can't change any file. If it then asks whether to go ahead with a plan, choose **No, keep planning** (or press `Esc`). Before the next step, switch the mode back, with the mode selector under the prompt box.

---

## Check yourself

- [ ] You can name the agents in the order they usually run, and say which parts are plain Python.
- [ ] You saw "Signed off by NO, do not send this…" with your own eyes.
- [ ] You can explain why no prompt could fix this bug. (Hint: look at the graph's edges.)

---

## After class

**Remember**

- A human in the loop is only as good as **what they can change**. Ask that question of every approval step you build, or buy.
- This bug was not in a model. It was in about ten lines of plain Python glue and one missing graph edge. In agent systems, the glue is often where the dangerous bugs are.
- It was in the prototype notebook too (chapter 0): resuming the review with `"all_good": "false"` printed *Signed off by R. Menon*. Nobody noticed, because the happy path looked right.
- Reproduce a bug before you fix it. A bug you have not seen is a rumour.

**Common mistakes**

- Working in the outer folder instead of `claim-copilot`: Claude then sees the finished solution, and the project settings do not load.
- Letting Claude "just fix it" during the investigation. Plan mode keeps the investigation separate from the change.

**Try at home**

- Ask Claude in Plan mode: *"Draw the graph as a Mermaid diagram and mark every place where a person can change the outcome."* Paste the result into https://mermaid.live.
- Find another approval step at work (a workflow tool, a sign-off form). What can the approver actually change?

---

## Learn more

- [LangGraph: interrupts (human in the loop)](https://docs.langchain.com/oss/python/langgraph/interrupts): `interrupt()` and `Command(resume=…)`.
- [LangGraph: persistence](https://docs.langchain.com/oss/python/langgraph/persistence): checkpointers and threads, which make pausing possible.
- [LangChain: multi-agent systems](https://docs.langchain.com/oss/python/langchain/multi-agent): supervisor and other patterns.
- [Anthropic: Building effective agents](https://www.anthropic.com/engineering/building-effective-agents): when to use workflows and agents, and why simple wins.
- [Claude Code: common workflows](https://code.claude.com/docs/en/common-workflows): understanding a new codebase, and Plan mode.
- [LangChain Academy: Introduction to LangGraph](https://academy.langchain.com/courses/intro-to-langgraph): a free course, with a module on human in the loop.
