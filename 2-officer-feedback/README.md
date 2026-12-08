# Chapter 2 · Give the reviewer a voice

> **Goal:** fix the claims officer's review with Claude Code. The officer can approve, edit, or send a draft back with feedback; the team acts on the feedback; the revision comes back to the officer.
> **Time:** about 35 minutes. **Work in:** `claim-copilot`.

---

## Class notes

### Own one test, before the AI writes any code

Claude will write tests too, and they will pass. But Claude's tests check **what Claude built**. A test you decide *before* the change checks **what you wanted**. It is the one thing in the repository that encodes your intent independently of the AI.

So the order is:

1. **Reproduce** the bug (chapter 1).
2. **Decide what the acceptance test checks.** Claude writes it, you read it, and nobody changes it after that. It must fail: that failure proves the bug.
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

**You decide what this test checks; Claude only turns your words into code.** Describe what you want, read the test Claude writes, and from then on nobody changes it, Claude included.

```text
Before we change anything, I want one test that says exactly what I want, so we'll know when we're done. Write it as a live test in tests/test_officer_feedback_live.py, and only use the Copilot class, the same way the command line uses it.

Here's what it should check. Ask Neha's question as customer CUST-1002:
My father needs a knee replacement surgery. The hospital's estimate is Rs 4,00,000 and the room they have offered costs Rs 8,000 per day. How much of this will my policy pay?
Her policy is only 14 months old, so the draft should be not_covered, and it should wait for a claims officer.

Then the officer, R. Menon, sends it back. An officer's reply is a small dict with an "action", the "officer" name, and for a send-back the "feedback". Here the action is "send_back" and the feedback is:
The customer called: the knee was injured in a road accident last week. Re-check the waiting period.
After that, the revision has to come back to the officer, not go to the customer. It shouldn't be signed off yet, the payable amount should be 200000, because an accident has no waiting period, and it should have a note_to_officer saying what changed.

Finally the officer approves, with the action "approve" and the name R. Menon. Only then should it be answered, signed off by R. Menon, still at 200000.

At the top, write that a person decided what this test checks, and that an AI must never weaken it to make it pass. Don't run it yet, and don't touch any other file. Show me the test.
```

**You should see:** a short test that asks Neha's question, sends the draft back as R. Menon, checks that the revision waits for the officer at Rs 2,00,000 with a note, then approves it. Read it: does it check exactly what you asked for, nothing less?

Ask Claude Code to run it. **It must fail.** That red line is your proof of the bug.

```text
Now run that live test, tests/test_officer_feedback_live.py, and show me the result. Don't change any file.
```

**You should see:** `AssertionError: assert 'answered' == 'waiting_for_officer'`. The officer said "send it back", and the system answered the customer. (The filter `-k officer` also runs an older Neha test, which passes: "1 failed, 1 passed" is expected.)

### 2.2 Plan the change 🗺️

```text
/plan I want to change the claims officer's review so the officer can approve, edit, or send a draft back with feedback that the team actually acts on. Plan it first, don't write any code yet.

Here's what I need. The officer's reply gets validated with a pydantic model, and it has to have an explicit "action": "approve", "edit" with an "answer", or "send_back" with "feedback", plus "officer", their name. Anything else gets refused with a clear error, and the draft keeps waiting. A bare name should never approve anything again.

When the officer sends it back, the feedback joins the team conversation as a message that starts with "CLAIMS OFFICER", and the draft goes back to the supervisor, so it can decide whether a specialist needs to check something again. Then the writer revises the decision.

The revised draft has to come back to the officer, never straight to the customer, even when it's no longer a rejection.

Add a new field to the decision, note_to_officer: what the team changed and why, or why the decision stands. It stays empty unless an officer sent the draft back, and the customer never sees it.

Update the supervisor, writer and compliance prompts so they understand the officer's feedback. In the CLI, `chat` should let the officer pick approve, edit or send back, and `ask --officer-reply` should take JSON. And update what README.md says about the claims officer under "How it behaves".

tests/test_officer_feedback_live.py is my acceptance test. It has to pass, and you must not modify it. Add offline tests for approve, edit, send back and refused replies, and keep every existing test green unless the behaviour changed on purpose. If you change one, tell me which and why.

In the plan, tell me each file you'll change and why, any new state keys and what each one means, how the graph routes after a send-back, and the risks you see.
```

Claude ends by asking whether to go ahead. **Before you approve**, check the plan against this list. Where it falls short, choose **No, keep planning** and push back. Approving is what starts the build.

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

When the plan is right, approve it. Approving takes Claude out of Plan mode, and it starts building straight away. When it has finished:

```text
Now run the linter, the offline tests and the live officer tests, and tell me honestly how each one went. And don't modify tests/test_officer_feedback_live.py.
```

**You should see:** lint clean, more offline tests than before (all green), and `2 passed` for the live officer tests. If Claude reports the human test failing, **do not let it edit the test.** Ask for the failure instead:

```text
My acceptance test, tests/test_officer_feedback_live.py, is failing. Show me the exact failure and explain which part of the behaviour is wrong. Don't modify that test.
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

- Letting Claude decide what the acceptance test checks, or letting it "fix" your test later. Then the test checks Claude's design, and of course it passes.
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
