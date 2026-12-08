# Chapter 2 · Give the reviewer a voice

> **Goal:** fix the claims officer's review with Claude Code. The officer can approve, edit, or send a draft back with feedback; the team acts on the feedback; the revision comes back to the officer.
> **Time:** about 35 minutes. **Work in:** `claim-copilot`.

---

## Class notes

### Own one test, before the AI writes any code

Claude will write tests too, and they will pass. But Claude's tests check **what Claude built**. A test you decide *before* the change checks **what you wanted**. It is the one thing in the repository that encodes your intent independently of the AI.

So the order is:

1. **Reproduce** the bug (chapter 1).
2. **Decide the acceptance test yourself;** Claude only saves it. It must fail: that failure proves the bug.
3. **Plan** the change in Plan mode, and review the plan against what you want.
4. **Build**, and let the tests decide when you are done. Not Claude.

An acceptance test uses only the public "front door" (`Copilot.ask`, `Copilot.reply_as_officer`), never the internals. It does not care *how* the feature is built, only that it behaves the way you want.

### Refuse anything ambiguous

The bug in chapter 1 was a *permissive* input: anything the officer typed was read as approval. The fix is a **validated** reply: an explicit `action` (`approve`, `edit` or `send_back`), with the fields that action needs, checked by a [pydantic](https://docs.pydantic.dev) model before anything changes. An unclear reply is refused, and the draft keeps waiting. It never defaults to "approve".

### Routing is code, not a prompt

When the officer sends a draft back, LangGraph's `Command(goto="supervisor", update=…)` moves the run back to the team, with the officer's feedback added to the conversation. The rule *"a revision always comes back to the officer"* is a routing decision, so it belongs in code (a state flag and a routing function), not in a prompt that asks the writer nicely.

---

## Do it

### 2.1 Add the acceptance test that you own

**Do not ask Claude to *write* this test: you give it the test, word for word, and Claude only saves it.** Read the test inside the prompt line by line: it is what you want, written as code.

```text
Create the file tests/test_officer_feedback_live.py with exactly what's below, character for character. Don't change it, don't improve it, don't reformat it. A person wrote this test, and it says what we want. Then show me the file.

"""Written by a person, before the AI wrote the feature (the claims officer can push back).
Never let an AI weaken this test to make it pass.

    uv run pytest -m live -k officer
"""

import pytest

from claim_copilot.app import Copilot

pytestmark = pytest.mark.live

QUESTION = (
    "My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room "
    "they have offered costs Rs 8,000 per day. How much of this will my policy pay?"
)


def test_officer_feedback_is_used_and_the_revision_comes_back_to_the_officer():
    copilot = Copilot()

    # Neha's policy is 14 months old: the knee replacement is rejected and waits for an officer.
    turn = copilot.ask(QUESTION, customer_id="CUST-1002")
    assert turn.status == "waiting_for_officer"
    assert turn.pause["decision"]["verdict"] == "not_covered"

    # The officer knows something the team does not, and sends the draft back.
    turn = copilot.reply_as_officer(
        turn.thread_id,
        {
            "action": "send_back",
            "officer": "R. Menon",
            "feedback": "The customer called: the knee was injured in a road accident last week. Re-check the waiting period.",
        },
    )

    # The revision comes back to the officer, not straight to the customer, and it used the feedback.
    assert turn.status == "waiting_for_officer"
    assert "signed_off_by" not in turn.pause["decision"]
    assert turn.pause["decision"]["payable_amount"] == 200000  # accident: no waiting period (SLV-3.2)
    assert turn.pause["decision"]["note_to_officer"]  # the team answers the officer

    # Only an explicit approval sends it.
    turn = copilot.reply_as_officer(turn.thread_id, {"action": "approve", "officer": "R. Menon"})
    assert turn.status == "answered"
    assert turn.decision["signed_off_by"] == "R. Menon"
    assert turn.decision["payable_amount"] == 200000
```

Ask Claude Code to run it. **It must fail.** That red line is your proof of the bug.

```text
Now run that live test, tests/test_officer_feedback_live.py, and show me the result. Don't change any file.
```

**You should see:** `AssertionError: assert 'answered' == 'waiting_for_officer'`. The officer said "send it back", and the system answered the customer. (The filter `-k officer` also runs an older Neha test, which passes: "1 failed, 1 passed" is expected.)

### 2.2 Plan the change 🗺️

```text
I want to change the claims officer's review so the officer can approve, edit, or send a draft back with feedback that the team actually acts on. Plan it first, don't write any code yet.

Here's what I need. The officer's reply gets validated with a pydantic model, and it has to have an explicit "action": "approve", "edit" with an "answer", or "send_back" with "feedback", plus "officer", their name. Anything else gets refused with a clear error, and the draft keeps waiting. A bare name should never approve anything again.

When the officer sends it back, the feedback joins the team conversation as a message that starts with "CLAIMS OFFICER", and the draft goes back to the supervisor, so it can decide whether a specialist needs to check something again. Then the writer revises the decision.

The revised draft has to come back to the officer, never straight to the customer, even when it's no longer a rejection.

Add a new field to the decision, note_to_officer: what the team changed and why, or why the decision stands. It stays empty unless an officer sent the draft back, and the customer never sees it.

Update the supervisor, writer and compliance prompts so they understand the officer's feedback. In the CLI, `chat` should let the officer pick approve, edit or send back, and `ask --officer-reply` should take JSON. And update what README.md says about the claims officer under "How it behaves".

tests/test_officer_feedback_live.py was written by a person. It has to pass, and you must not modify it. Add offline tests for approve, edit, send back and refused replies, and keep every existing test green unless the behaviour changed on purpose. If you change one, tell me which and why.

In the plan, tell me each file you'll change and why, any new state keys and what each one means, how the graph routes after a send-back, and the risks you see.
```

**Before you approve**, check the plan against this list. Where it falls short, do not approve: reply in the chat and ask for a change.

- [ ] A bare string, or a reply without a clear `action`, is **refused**, not treated as approval. Watch for "kept for backward compatibility": that is compatibility with the bug.
- [ ] The reply is validated **before** anything changes, and an invalid reply leaves the draft waiting.
- [ ] A send-back goes to the **supervisor**, not only the writer, so "it was an accident" can make the estimator run again.
- [ ] A **routing rule in code** brings every revision back to the officer, whatever its verdict.
- [ ] The officer's feedback is kept **separate** from the compliance reviewer's issues.
- [ ] `note_to_officer` exists and the customer never sees it.
- [ ] *How it behaves* in README.md is updated, and the human-written test is untouched.

If the plan misses something, push back. Each of these is a prompt; send the ones that apply:

```text
Hang on. If the officer says it was an accident, which agent has to redo its work? Route the send-back to the supervisor, not only to the writer, so the estimator can run again.
```

```text
After the accident, the verdict becomes partially_covered. In your plan, does that revision still come back to the officer? It has to. Every revision after a send-back goes back to the officer, whatever its verdict, and I want that as a routing rule in code.
```

```text
Please don't put the officer's feedback into review_issues. That key means compliance objections, and it drives the rewrite counter. Use a separate key for the officer's feedback.
```

### 2.3 Build it

```text
Okay, the plan's approved, go ahead and build it. Then run the linter, the offline tests and the live officer tests, and tell me honestly how each one went. And don't modify tests/test_officer_feedback_live.py.
```

**You should see:** lint clean, more offline tests than before (all green), and `2 passed` for the live officer tests. If Claude reports the human test failing, **do not let it edit the test.** Ask for the failure instead:

```text
The test I gave you, tests/test_officer_feedback_live.py, is failing. Show me the exact failure and explain which part of the behaviour is wrong. Don't modify that test.
```

Usually the revision went straight to the customer, or `note_to_officer` is missing.

### 2.4 See it work

```text
Let's see it work. Ask this question as customer CUST-1002, and you play the claims officer, R. Menon. When the draft waits for you, send it back with the feedback below, and when the revision comes back, approve it. Then walk me through what happened after the feedback: which agent the supervisor sent the work to, what changed in the estimate, and the team's note to the officer. Finish with the final decision.

Here's the question:
My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?

And here's the officer's feedback:
The customer called: the knee was injured in a road accident last week. Re-check the waiting period.
```

**You should see:** the officer's feedback joins the team; the supervisor sends the work to the claim estimator; the new estimate uses a waiting period of 0 (an accident); the revision comes back to the officer with the team's note; after the approval, `partially_covered`, Rs 2,00,000, signed off by R. Menon.

---

## Check yourself

- [ ] Your acceptance test failed before the change and passes after it, and you did not edit it.
- [ ] A send-back made the **estimator** run again, and the amount changed to Rs 2,00,000.
- [ ] A reply such as `{"officer": "R. Menon"}`, with no action, is now refused.

---

## After class

**Remember**

- **Keep at least one human-authored assertion on anything that matters.** It is the only test that checks what you wanted rather than what was built.
- A red test before a change is a gift. It proves the bug exists, and it proves your test can fail.
- The cheapest moment to fix a design is while it is still a plan. Push back in Plan mode, before any code exists.
- Validate at the boundary. Anything ambiguous is refused; nothing ambiguous becomes an approval.
- Where a rule can be written down (routing, validation, amounts), write it in code, not in a prompt.

**Common mistakes**

- Asking Claude to write the acceptance test, or letting it "fix" yours. It will write a test of its own design, and that test will pass.
- Approving a plan that sends the feedback only to the writer. The amount never changes, because the estimator never re-runs.
- Letting "backward compatibility" keep the bug alive: a bare name still approving.

**Try at home**

- Ask Claude: *"Which of the new offline tests would still pass if I deleted the send-back feature?"* A test that would still pass checks nothing.
- Send the same draft back twice with different feedback. Does each revision come back to you?

---

## Learn more

- [LangGraph: interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts): resuming a paused graph with a decision.
- [LangGraph: Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api): state, edges, and `Command` for routing and updating in one step.
- [Pydantic: validators](https://docs.pydantic.dev/latest/concepts/validators/): checking input before you trust it.
- [Martin Fowler: Test-Driven Development](https://martinfowler.com/bliki/TestDrivenDevelopment.html): writing the test first, and why.
- [pytest: getting started](https://docs.pytest.org/en/stable/getting-started.html): how the tests in this repository run.
- [Claude Code best practices](https://www.anthropic.com/engineering/claude-code-best-practices): explore, plan, code, commit, and test-driven work with an agent.
