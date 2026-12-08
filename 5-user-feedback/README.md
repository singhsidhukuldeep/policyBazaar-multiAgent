# Chapter 5 · Hear from customers and officers: feedback

> **Goal:** customer ratings and officer actions land, as LangSmith feedback, on the run that produced the answer, without ever slowing down or breaking a conversation.
> **Time:** about 15 minutes. **Work in:** `claim-copilot`, tracing on (chapter 4).

---

## Class notes

### Feedback is a score on a run

In LangSmith, any score attached to a run is **feedback**: a key (what is being scored), a score or a value, and an optional comment. It can come from three places:

| Source | Example here | What it tells us |
|---|---|---|
| A customer | 👍 / 👎 on an answer, with a comment | Was the answer useful *to the person who asked*? |
| An expert | A claims officer sends a draft back, with the reason | Was the answer *right*? This is the most valuable signal we have. |
| A program | An evaluator in chapter 6 | Scores many runs the same way, every time |

> An evaluation is feedback written by a program. Today's two kinds of feedback, from people, become tomorrow's test cases: *"show me every draft an officer sent back last week, with the reason"* is a dataset.

### Attach it to the right run

The run that produced an answer has an ID: the `run_id` we generated in chapter 4. Feedback goes on exactly that run, so in LangSmith the rating sits next to the trace that explains it.

### A side channel must never break the main channel

If LangSmith is slow or down, the customer must still get an answer. So recording feedback:

- happens in the background (LangSmith queues it when it knows the run's trace),
- does nothing when tracing is off,
- logs a warning and carries on when LangSmith fails.

Is that the right call? For feedback, yes: losing a rating is acceptable. For a guardrail (chapter 8), failing silently may not be. Make that decision consciously, and write it down.

---

## Do it

### 5.1 Build it

```text
Now let's record feedback from customers and claims officers in LangSmith, on the run that produced each answer.

Make a new module, src/claim_copilot/feedback.py, that records feedback on a run with langsmith.Client().create_feedback(run_id, key=..., ...). Pass address=langsmith.address.address_from_env(), because feedback without a project or address is deprecated, and pass trace_id=run_id: our runs are the roots of their traces, and with trace_id LangSmith queues the feedback in the background, so nobody waits for it. When tracing is off, do nothing. When LangSmith fails, log a warning and carry on. Feedback must never break or slow down a conversation.

Copilot.give_feedback(run_id, helpful: bool, comment=None) records the key "customer_helpful", with score 1 or 0 and the comment, on that run, meaning a turn's run_id. Every officer action gets recorded as the key "officer_action", with the value approve / edit / send_back and their feedback as the comment, on the run that produced the draft the officer reviewed.

In `copilot chat`, after each final answer, ask "Was this answer helpful? [y/n, Enter to skip]" and then an optional comment. And in `copilot ask`, add `--helpful yes|no` and an optional `--comment TEXT`, which rate the final answer the same way, so a rating can be given in one command.

Write offline tests with LangSmith replaced by a fake: nothing is sent when tracing is off, a LangSmith error doesn't raise, and the right key and run are used. Describe what's recorded, and when, under "How it behaves" in README.md. Then run /self-verify.
```

### 5.2 Rate an answer, and find your rating

```text
Ask this question as customer CUST-1001, then record the customer's rating of the answer: not helpful, with the comment below. Show me the final decision and whether the rating was recorded.

Here's the question:
My mother needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?

And the comment:
I wanted to know what I pay, not only what you pay.
```

In LangSmith, open the newest **claim question** trace and its **Feedback** tab: `customer_helpful: 0`, with your comment.

### 5.3 Find an officer's action

```text
Ask this question as customer CUST-1002, and you play the claims officer, R. Menon. When the draft waits for you, send it back with the feedback below, and when the revision comes back, approve it. Show me the final decision.

Here's the question:
My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?

And here's the officer's feedback:
The customer called: the knee was injured in a road accident last week. Re-check the waiting period.
```

In LangSmith, find `officer_action: send_back` on the **claim question** run: the run that produced the draft the officer rejected.

---

## Check yourself

- [ ] Your rating is visible on the right trace, with your comment.
- [ ] The officer's send-back is recorded on the run whose draft was sent back, not on a later one.
- [ ] With `LANGSMITH_TRACING=false`, the copilot still answers and nothing is sent.

---

## After class

**Remember**

- **Feedback = a score on a run**, from a person or a program. In LangSmith they are the same kind of object, which is why chapter 6 feels familiar.
- An expert who disagrees with the system, with a reason in their own words, is your most valuable data. Capture it in a form you can query.
- Attach feedback to **the run that produced the answer**. A rating you cannot connect to a trace tells you that something went wrong, not what.
- A side channel fails quietly; a safety check must not. Decide which kind each part of your system is.

**Common mistakes**

- Recording the officer's action on the officer's own run instead of the run whose draft they judged.
- Letting a LangSmith outage raise an error into the customer's conversation.
- Asking for a rating on every message, including the team's questions to the customer. Ask after a final answer.

**Try at home**

- In LangSmith, filter runs by feedback `customer_helpful = 0`. What do the unhelpful answers have in common?
- Add a second key, for example `officer_minutes`: how long the officer spent on the review.

---

## Learn more

- [LangSmith: log user feedback](https://docs.langchain.com/langsmith/attach-user-feedback): `create_feedback`, keys, scores and comments.
- [LangSmith: evaluation concepts](https://docs.langchain.com/langsmith/evaluation-concepts): how human feedback and automated evaluation fit together.
- [Hamel Husain: Your AI product needs evals](https://hamel.dev/blog/posts/evals/): why looking at real feedback and traces comes first.
- [Eugene Yan: task-specific LLM evals that do and don't work](https://eugeneyan.com/writing/evals/).
