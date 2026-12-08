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
Before we fix this, I want one test that proves it's fixed. Write a live test in tests/test_officer_feedback_live.py for this story: Neha, CUST-1002, asks about her father's knee replacement, gets rejected, and it waits for the claims officer. R. Menon sends it back, with the action send_back and the feedback "The customer called: the knee was injured in a road accident last week. Re-check the waiting period." The new draft should come back to him, not go to the customer, at Rs 2,00,000, with a note_to_officer in the decision for him, whatever it says. Only when he approves, with the action approve, should it reach the customer. Don't run it yet, and never weaken this test to make it pass.
```

**You should see:** a short test that asks Neha's question, sends the draft back as R. Menon, checks that the revision waits for the officer at Rs 2,00,000 with a note, then approves it. Read it: does it check exactly what you asked for, nothing less?

Ask Claude Code to run it. **It must fail.** That red line is your proof of the bug.

```text
Run that test and show me what happens. Don't change anything.
```

**You should see:** `AssertionError: assert 'answered' == 'waiting_for_officer'`. The officer said "send it back", and the system answered the customer. (The filter `-k officer` also runs an older Neha test, which passes: "1 failed, 1 passed" is expected.)

### 2.2 Plan the change 🗺️

```text
/plan Now let's fix the officer's review. The officer should be able to approve, edit the answer, or send the draft back with feedback, with a reply that has an action (approve, edit or send_back), their name as officer, and an answer or feedback. Anything unclear, including a bare name, gets refused and the draft keeps waiting. A send-back goes to the supervisor, so the right agents redo their work, and the revision always comes back to the officer, never straight to the customer. Add a note_to_officer to the decision so the team can say what changed; the customer never sees it. Update the prompts, the CLI (chat gets approve, edit or send back, and ask --officer-reply takes JSON) and the README. My test in tests/test_officer_feedback_live.py has to pass, and you can't touch it. Add offline tests too. In the plan, tell me which files change, any new state, how the routing works after a send-back, and the risks.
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
If the officer says it was an accident, the estimator has to run again, so send it back to the supervisor, not just the writer.
```

```text
Even when the revision isn't a rejection any more, it still has to come back to the officer. Make that a routing rule in code, not a prompt.
```

```text
Don't put the officer's feedback in review_issues. That's for compliance, and it drives the rewrite counter. Give it its own key.
```

### 2.3 Build it

When the plan is right, approve it. Approving takes Claude out of Plan mode, and it starts building straight away. When it has finished:

```text
Now run the linter, the offline tests and the live officer tests, and tell me honestly how it went. Don't touch my test.
```

**You should see:** lint clean, more offline tests than before (all green), and `2 passed` for the live officer tests. If Claude reports the human test failing, **do not let it edit the test.** Ask for the failure instead:

```text
My test is failing. Show me the exact failure and what's wrong in the code. Don't change the test.
```

Usually the revision went straight to the customer, or `note_to_officer` is missing.

### 2.4 See it work

```text
Let's watch it work. Ask Neha's knee question as CUST-1002 and play the officer, R. Menon: send it back saying "The customer called: the knee was injured in a road accident last week. Re-check the waiting period.", then approve the revision. Walk me through what happened after the feedback, then show me the final decision.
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
