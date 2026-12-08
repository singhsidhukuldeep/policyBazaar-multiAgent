# Chapter 9 (optional) · A web UI with Gradio

> **Goal:** a small demo web page for the copilot: a customer chat with thumbs up and down, and a claims officer's desk, using the same service layer as the CLI.
> **Time:** about 10 minutes. **Work in:** `claim-copilot`.

---

## Class notes

### One behaviour, two front ends

Since chapter 1, everything has gone through one **service layer**: the `Copilot` class in `app.py`, with three calls (`ask`, `reply_as_customer`, `reply_as_officer`) plus `give_feedback`. The CLI is one front end on it. A web page is a second one. If the UI contains **no business logic**, every rule, guardrail, trace and piece of feedback you built still applies, unchanged.

### Gradio in three ideas

- **Blocks**: you lay out components (a chat window, a text box, buttons) in rows and columns.
- **Events**: a function runs when something happens, such as a message submitted or a button clicked, and returns new values for the components.
- **`Chatbot` feedback**: the chat window can show 👍 / 👎 on each answer. Its `.like()` event tells you which answer was rated, which we turn into `customer_helpful` feedback on that answer's run.

### Demo-only, on purpose

This page has no login: anyone who can open it can pick any customer and act as any officer. So it binds to `127.0.0.1` (your machine only) and switches off Gradio's analytics. A real deployment needs real authentication for customers and officers.

---

## Do it

### 9.1 Build it

```text
Add a demo web UI in src/claim_copilot/ui.py with Gradio 6 (already installed, in the "ui" extra), started with `uv run copilot-ui` (add the script to pyproject.toml).
- Left: the customer chat. A dropdown of the 10 customers; a Chatbot with like/dislike buttons that record customer_helpful feedback on the run that produced that answer; a message box that asks a new question, or answers the team's question when the team is waiting for the customer.
- Right: the claims officer's desk, visible only when a draft waits for review: the reason, the draft, the team's note_to_officer, the open issues, and controls to approve, edit, or send back with feedback. No action and no officer name are pre-filled: the officer must choose.
- Below: a collapsible panel with the team conversation.
Use only the Copilot service layer, with no business logic in the UI. Set analytics_enabled=False on gr.Blocks, and bind to 127.0.0.1.
```

### 9.2 Try it

```text
Start the web UI in the background with this command, and tell me the address to open. Leave it running until I ask you to stop it:
uv run copilot-ui
```

Open http://127.0.0.1:7860 in your browser. Choose Neha (CUST-1002), ask her knee replacement question, and watch the officer's desk appear. Send the draft back with the road-accident feedback, approve the revision, and rate the answer with a thumb. Find the rating in LangSmith. When you are done, ask Claude Code: *Stop the web UI.*

---

## Check yourself

- [ ] The officer's desk appears only when a draft waits for review, and nothing is pre-selected.
- [ ] A thumbs-down in the browser appears as `customer_helpful: 0` on the right trace.
- [ ] `ui.py` contains no claim rules: every button calls a `Copilot` method.

---

## After class

**Remember**

- Build a **service layer** first, and front ends are cheap: the UI is about 150 lines because it decides nothing.
- A UI is also a security boundary. Defaults matter: an officer's desk that pre-selects "Approve" brings back chapter 1's bug in a new form.
- Demo pages bind to `127.0.0.1` and say they are demos.

**Common mistakes**

- Copying logic from the CLI into the UI ("just this one check"), so the two front ends drift apart.
- Pre-filling the officer's action or name "for convenience".

**Try at home**

- Add a *New conversation* button that starts a new thread for the same customer.
- Show the guardrails' notes under each answer.

---

## Learn more

- [Gradio quickstart](https://www.gradio.app/guides/quickstart).
- [Blocks and event listeners](https://www.gradio.app/guides/blocks-and-event-listeners).
- [Creating a custom chatbot with Blocks](https://www.gradio.app/guides/creating-a-custom-chatbot-with-blocks).
- [Chatbot-specific events](https://www.gradio.app/guides/chatbot-specific-events), including like and dislike.
- [The `Chatbot` component reference](https://www.gradio.app/docs/gradio/chatbot).
