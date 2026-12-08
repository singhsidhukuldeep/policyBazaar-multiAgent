"""A small web UI for demos: `uv run copilot-ui`, then open http://127.0.0.1:7860

Left:  the customer's chat. Rate any answer with thumbs up or down; the rating goes to LangSmith.
Right: the claims officer's desk. A draft that needs review appears here: approve, edit or send back.
Below: the team conversation, so you can see which agent did what.

It is a thin layer over app.Copilot, the same service layer the CLI uses.

Demo only: one browser plays both the customer and the claims officer, and the officer's name is typed in.
A real deployment needs separate, authenticated customer and officer apps.
"""

import gradio as gr
from pydantic import ValidationError

from claim_copilot.app import Copilot, Turn, officer_reply
from claim_copilot.config import tracing_enabled
from claim_copilot.data import load_customers
from claim_copilot.formatting import format_inr

COPILOT = Copilot()  # one copilot for the app; every browser session gets its own conversation thread
CUSTOMERS = load_customers()
CUSTOMER_CHOICES = [(f"{cid} - {c['policy']['customer_name']} - {c['policy']['plan_name']}", cid) for cid, c in CUSTOMERS.items()]
OFFICER_ACTIONS = {"Approve and send": "approve", "Edit the answer, then send": "edit", "Send back to the team": "send_back"}


def new_session(customer_id: str = "CUST-1001") -> dict:
    return {"customer_id": customer_id, "thread_id": None, "run_ids": {}}  # run_ids: chat message index -> LangSmith run


def officer_desk(turn: Turn):
    """The officer's view of a paused draft; hidden while nothing waits for them."""
    if turn.status != "waiting_for_officer":
        return gr.update(visible=False), ""
    pause, decision = turn.pause, turn.pause["decision"]
    lines = [f"**Why it is here:** {pause['reason']}", ""]
    for note in pause.get("send_backs") or []:
        lines.append(f"**You said ({note['officer']}):** {note['feedback']}  ")
    if decision.get("note_to_officer"):
        lines.append(f"**The team replies:** {decision['note_to_officer']}")
    clauses = ", ".join(decision.get("cited_clauses") or []) or "none"
    lines += ["", f"**Draft:** `{decision['verdict']}` | Rs {format_inr(decision['payable_amount'])} | clauses {clauses}", ""]
    lines += ["**The customer will read:**", "", f"> {decision['answer']}"]
    lines += [f"- guardrails: {note}" for note in pause.get("preview_notes") or []]
    lines += [f"- open issue: {issue}" for issue in pause.get("open_issues") or []]
    return gr.update(visible=True), "\n".join(lines)


def show(turn: Turn, history: list, session: dict, log: str):
    """Add what the customer should see to the chat, and refresh the officer's desk."""
    if turn.status in ("answered", "blocked"):
        text = turn.decision["answer"]
        if turn.decision.get("signed_off_by"):
            text += f"\n\n*Reviewed by {turn.decision['signed_off_by']}, claims officer.*"
    elif turn.status == "waiting_for_customer":
        text = turn.pause["question"]
    else:
        text = "A claims officer is reviewing this answer. It will appear here once they are done."
    if not (history and history[-1]["role"] == "assistant" and history[-1]["content"] == text):  # no repeats
        history = history + [{"role": "assistant", "content": text}]
    if turn.status == "answered":
        session["run_ids"][len(history) - 1] = turn.run_id  # so a thumbs up or down can find its run
    log += "".join(f"\n[guardrails] {note}\n" for note in turn.guard_notes)
    visible, desk = officer_desk(turn)
    return history, session, log, visible, desk


def log_collector(lines: list):
    return lambda node, message: lines.append(f"\n[{node}]\n{message.text.strip()}\n")


def on_customer_message(message: str, history: list, session: dict, log: str):
    message = (message or "").strip()
    if not message:
        raise gr.Error("Type a question first.")
    history = history + [{"role": "user", "content": message}]
    lines: list[str] = []
    thread_id = session["thread_id"]
    if thread_id and COPILOT.current_turn(thread_id).status == "waiting_for_officer":
        raise gr.Error("A claims officer is still reviewing the last answer. Use the officer's desk first.")
    if thread_id and COPILOT.current_turn(thread_id).status == "waiting_for_customer":
        turn = COPILOT.reply_as_customer(thread_id, message, on_message=log_collector(lines))
    else:
        turn = COPILOT.ask(message, customer_id=session["customer_id"], thread_id=thread_id, on_message=log_collector(lines))
    session["thread_id"] = turn.thread_id
    return ("", *show(turn, history, session, log + f"\n--- customer: {message}\n" + "".join(lines)))


def on_officer_review(action: str, officer: str, text: str, history: list, session: dict, log: str):
    if not session["thread_id"]:
        raise gr.Error("Nothing is waiting for review.")
    if action not in OFFICER_ACTIONS:
        raise gr.Error("Choose a decision first: approve, edit, or send back.")
    reply = officer_reply(OFFICER_ACTIONS[action], (officer or "").strip(), (text or "").strip() or None)
    lines: list[str] = []
    try:
        turn = COPILOT.reply_as_officer(session["thread_id"], reply, on_message=log_collector(lines))
    except ValidationError as error:
        raise gr.Error(f"That review is incomplete: {error.errors()[0]['msg']}") from None
    return ("", *show(turn, history, session, log + f"\n--- officer: {action}\n" + "".join(lines)))


def on_rating(data: gr.LikeData, session: dict):
    run_id = session["run_ids"].get(data.index if isinstance(data.index, int) else data.index[0])
    if not run_id:
        gr.Info("Only the team's answers can be rated.")
        return
    helpful = data.liked is True or data.liked == "Like"
    if COPILOT.give_feedback(run_id, helpful):
        gr.Info("Thank you. Your rating is recorded in LangSmith.")
    elif not tracing_enabled():
        gr.Warning("Not recorded: set LANGSMITH_TRACING=true and LANGSMITH_API_KEY in .env.")
    else:
        gr.Warning("Not recorded: LangSmith did not accept it (see the terminal).")


def on_customer_change(customer_id: str):
    return [], new_session(customer_id), "", gr.update(visible=False), ""


def build_ui() -> gr.Blocks:
    with gr.Blocks(title="Chhatri Health claim copilot", analytics_enabled=False) as demo:
        session = gr.State(new_session())
        gr.Markdown(
            "## Chhatri Health claim copilot\nAsk as a customer on the left. Review drafts as a claims officer on the right."
        )
        with gr.Row():
            with gr.Column(scale=3):
                customer = gr.Dropdown(CUSTOMER_CHOICES, value="CUST-1001", label="Logged-in customer")
                chat = gr.Chatbot(label="Customer chat", height=460, feedback_options=("Like", "Dislike"))
                question = gr.Textbox(
                    placeholder="My mother needs a knee replacement. The estimate is Rs 4,00,000 and the room is Rs 8,000 per day...",
                    label="Your message",
                )
            with gr.Column(scale=2, visible=False) as desk:
                gr.Markdown("### Claims officer's desk")
                draft = gr.Markdown()
                action = gr.Radio(list(OFFICER_ACTIONS), value=None, label="Decision")  # no default: choose on purpose
                officer = gr.Textbox(label="Your name")
                officer_text = gr.Textbox(label="New answer (edit) or feedback for the team (send back)", lines=3)
                submit = gr.Button("Submit review", variant="primary")
        with gr.Accordion("Team conversation", open=False):
            log = gr.Textbox(lines=18, max_lines=40, show_label=False)

        question.submit(on_customer_message, [question, chat, session, log], [question, chat, session, log, desk, draft])
        submit.click(
            on_officer_review,
            [action, officer, officer_text, chat, session, log],
            [officer_text, chat, session, log, desk, draft],
        )
        chat.like(on_rating, [session], None)
        customer.change(on_customer_change, [customer], [chat, session, log, desk, draft])
    return demo


def main() -> None:
    build_ui().launch(server_name="127.0.0.1")


if __name__ == "__main__":
    main()
