"""The command line: `uv run copilot --help`.

uv run copilot chat --customer CUST-1001        talk to the copilot; a claims officer reviews in the same window
uv run copilot ask "question" --customer ID     one question, scriptable (replies can be given as flags)
uv run copilot customers                        the customers in the demo data
uv run copilot graph                            the graph as a Mermaid diagram
"""

import argparse
import json
import logging
import sys
import textwrap

from pydantic import ValidationError

from claim_copilot.app import Copilot, Turn, officer_reply
from claim_copilot.config import tracing_enabled
from claim_copilot.data import load_customers
from claim_copilot.formatting import describe_decision, format_inr
from claim_copilot.humans import OfficerReply

LINE = "-" * 72
EXIT_STILL_PAUSED = 3  # `ask` ran out of scripted replies while the copilot waits for someone
EXIT_REFUSED_REPLY = 2  # an officer reply was refused as incomplete or ambiguous


# ---------------------------------------------------------------------------
# Printing
# ---------------------------------------------------------------------------


def indent(text: str, prefix: str = "    ") -> str:
    return textwrap.indent(str(text).strip(), prefix)


def print_message(node: str, message) -> None:
    """One message of the team conversation, signed with the node that wrote it."""
    print(f"\n[{node}]")
    print(indent(message.text))  # .text keeps only the text blocks, never reasoning blocks


def print_guard_notes(turn: Turn) -> None:
    for note in turn.guard_notes:
        print(f"[guardrails] {note}")


def print_pause(turn: Turn) -> None:
    pause = turn.pause or {}
    print("\n" + LINE)
    if pause.get("waiting_for") == "customer":
        print("PAUSED: the team needs a detail from the customer")
        print(indent(pause.get("question", "")))
    else:
        decision = pause["decision"]
        print("PAUSED: waiting for a claims officer")
        print(f"  Reason      : {pause.get('reason')}")
        for note in pause.get("send_backs") or []:
            print(f"  You said    : {note['feedback']}  ({note['officer']})")
        if decision.get("note_to_officer"):
            print("  Team replies:")
            print(indent(decision["note_to_officer"], "      "))
        print(f"  Draft       : {describe_decision(decision)}")
        print("  The customer will read:")
        print(indent(decision["answer"], "      "))
        for note in pause.get("preview_notes") or []:
            print(f"      [guardrails] {note}")
        issues = pause.get("open_issues") or []
        print(f"  Open issues : {'none' if not issues else ''}")
        for issue in issues:
            print(f"      - {issue}")
    print(LINE)


def print_final(turn: Turn) -> None:
    decision = turn.decision or {}
    print("\n" + "=" * 72)
    print("BLOCKED BY GUARDRAILS" if turn.status == "blocked" else "FINAL DECISION")
    if decision:
        print(f"  Verdict       : {decision['verdict']}")
        print(f"  Payable       : Rs {format_inr(decision['payable_amount'])}")
        print(f"  Clauses       : {', '.join(decision.get('cited_clauses') or []) or 'none'}")
        if decision.get("signed_off_by"):
            print(f"  Signed off by : {decision['signed_off_by']}")
        print("  Answer to the customer:")
        print(indent(decision["answer"], "      "))
    print(f"  Thread        : {turn.thread_id}")
    print("=" * 72)


def as_json(turn: Turn) -> str:
    """The outcome of `ask --json`: the same fields as the service layer's Turn."""
    return json.dumps(
        {
            "status": turn.status,
            "thread_id": turn.thread_id,
            "run_id": turn.run_id,
            "decision": turn.decision,
            "pause": turn.pause,
            "guard_notes": turn.guard_notes,
        },
        indent=2,
    )


# ---------------------------------------------------------------------------
# Asking people
# ---------------------------------------------------------------------------


def ask_officer() -> dict:
    """Ask the claims officer what to do with the draft, until they give one complete, unambiguous answer."""
    actions = {"a": "approve", "e": "edit", "s": "send_back"}
    while True:
        print("Claims officer: [a] approve and send   [e] edit the answer, then send   [s] send back to the team")
        choice = input("Your choice: ").strip().lower()[:1]
        if choice not in actions:
            print("Please type a, e or s.")
            continue
        officer = input("Your name: ").strip()
        text = None
        if actions[choice] == "edit":
            text = input("The new answer for the customer: ").strip()
        elif actions[choice] == "send_back":
            text = input("Your feedback or question for the team: ").strip()
        try:
            return OfficerReply.model_validate(officer_reply(actions[choice], officer, text)).model_dump()
        except ValidationError as error:
            print(f"That review is incomplete: {error.errors()[0]['msg']}. Let's try again.")


def rate_answer(copilot: Copilot, turn: Turn, helpful: bool, comment: str | None) -> str:
    """Store the customer's rating of an answer in LangSmith, on the run that produced it."""
    if copilot.give_feedback(turn.run_id, helpful=helpful, comment=comment or None):
        return "Thank you. Your feedback is recorded."
    if not tracing_enabled():
        return "(Feedback not recorded: set LANGSMITH_TRACING=true and LANGSMITH_API_KEY in .env.)"
    return "(Feedback not recorded: see the warning above.)"


def ask_customer_feedback(copilot: Copilot, turn: Turn) -> None:
    """Thumbs up or down on an answer, in `chat`."""
    if turn.status != "answered":
        return
    rating = input("Was this answer helpful? [y/n, Enter to skip]: ").strip().lower()[:1]
    if rating not in ("y", "n"):
        return
    comment = input("Anything to add? [Enter to skip]: ").strip()
    print(rate_answer(copilot, turn, helpful=rating == "y", comment=comment))


def parse_officer_reply(text: str):
    """An officer reply given as JSON, for example {"action": "approve", "officer": "R. Menon"}."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text  # not JSON: the service layer refuses it with a clear message


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_customers(_args) -> int:
    for customer_id, customer in load_customers().items():
        policy = customer["policy"]
        members = ", ".join(f"{m['name']} ({m['relation']}, {m['age']})" for m in customer["members"])
        print(
            f"{customer_id}  {policy['customer_name']:<13} {policy['plan_name']:<16} "
            f"SI Rs {format_inr(policy['sum_insured']):>9}  {policy['policy_age_months']:>3} months  |  {members}"
        )
    return 0


def cmd_graph(_args) -> int:
    from claim_copilot.graph import build_copilot

    print(build_copilot().get_graph().draw_mermaid())
    return 0


def cmd_ask(args) -> int:
    """One question. Pauses are answered from --customer-reply / --officer-reply, in order.

    Exit codes: 0 answered or blocked (see "status"), 2 an officer reply was refused, 3 still paused.
    """
    copilot = Copilot()
    on_message = None if args.json else print_message
    replies = {"customer": list(args.customer_reply), "claims officer": list(args.officer_reply)}

    turn = copilot.ask(args.question, customer_id=args.customer, on_message=on_message)
    while turn.pause:
        waiting_for = turn.pause["waiting_for"]
        if not args.json:
            print_guard_notes(turn)
            if turn.status == "blocked":
                print_final(turn)
            print_pause(turn)
        if not replies[waiting_for]:
            if args.json:
                print(as_json(turn))
            else:
                flag = "--customer-reply" if waiting_for == "customer" else "--officer-reply"
                print(f"Still waiting for the {waiting_for}. Give a {flag} to continue, or use `copilot chat`.")
            return EXIT_STILL_PAUSED
        reply = replies[waiting_for].pop(0)
        if not args.json:
            print(f"{waiting_for.capitalize()} replies: {reply}")
        if waiting_for == "customer":
            turn = copilot.reply_as_customer(turn.thread_id, reply, on_message=on_message)
            continue
        try:
            turn = copilot.reply_as_officer(turn.thread_id, parse_officer_reply(reply), on_message=on_message)
        except ValidationError as error:
            reason = error.errors()[0]["msg"]
            if args.json:
                print(json.dumps({"status": "refused", "error": reason, "still_waiting": as_json_dict(turn)}, indent=2))
            else:
                print(f"Error: that officer reply was refused: {reason}", file=sys.stderr)
                print('An officer reply looks like {"action": "approve", "officer": "R. Menon"}.', file=sys.stderr)
            return EXIT_REFUSED_REPLY

    rated = None
    if args.helpful and turn.status == "answered":
        rated = rate_answer(copilot, turn, helpful=args.helpful == "yes", comment=args.comment)
    if args.json:
        print(as_json(turn) if rated is None else json.dumps({**as_json_dict(turn), "feedback": rated}, indent=2))
    else:
        print_guard_notes(turn)
        print_final(turn)
        if rated:
            print(rated)
    return 0


def as_json_dict(turn: Turn) -> dict:
    return json.loads(as_json(turn))


def cmd_chat(args) -> int:
    """An interactive conversation. Follow-up questions stay on the same thread."""
    customers = load_customers()
    copilot = Copilot()
    customer_id, thread_id = args.customer, None

    def banner():
        customer = customers.get(customer_id)
        who = f"{customer['policy']['customer_name']}, {customer['policy']['plan_name']}" if customer else "unknown customer"
        print(f"\nTalking as {customer_id} ({who}). A new conversation has started.")

    print("Chhatri Health claim copilot")
    print("Commands: /customer CUST-1002 (switch customer), /new (new conversation), /quit")
    print(f"LangSmith tracing is {'ON' if tracing_enabled() else 'off'}.")
    banner()
    while True:
        try:
            text = input("\nYou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not text:
            continue
        if text in ("/quit", "/exit"):
            return 0
        if text == "/new":
            thread_id = None
            banner()
            continue
        if text.startswith("/customer"):
            parts = text.split()
            if len(parts) == 2:
                customer_id, thread_id = parts[1].upper(), None
                banner()
            else:
                print("Usage: /customer CUST-1002")
            continue

        turn = copilot.ask(text, customer_id=customer_id, thread_id=thread_id, on_message=print_message)
        thread_id = turn.thread_id
        print_guard_notes(turn)
        while turn.pause:  # someone has to answer before the conversation can go on
            if turn.status == "blocked":  # a blocked reply: the earlier question is still open
                print_final(turn)
            print_pause(turn)
            if turn.pause["waiting_for"] == "customer":
                reply = input("Customer, your reply: ").strip()
                turn = copilot.reply_as_customer(thread_id, reply, on_message=print_message)
            else:
                turn = copilot.reply_as_officer(thread_id, ask_officer(), on_message=print_message)
            print_guard_notes(turn)
        print_final(turn)
        ask_customer_feedback(copilot, turn)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows terminals and pipes default to a narrower encoding
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    parser = argparse.ArgumentParser(prog="copilot", description="Chhatri Health Insurance claim copilot")
    commands = parser.add_subparsers(dest="command", required=True)

    chat = commands.add_parser("chat", help="talk to the copilot; a claims officer reviews in the same window")
    chat.add_argument("--customer", default="CUST-1001", help="the logged-in customer (default CUST-1001)")
    chat.set_defaults(func=cmd_chat)

    ask = commands.add_parser("ask", help="ask one question and print the decision")
    ask.add_argument("question")
    ask.add_argument("--customer", required=True, help="the logged-in customer, for example CUST-1001")
    ask.add_argument(
        "--customer-reply", action="append", default=[], help="the customer's answer if the team asks for a detail (repeatable)"
    )
    ask.add_argument(
        "--officer-reply",
        action="append",
        default=[],
        help='the claims officer\'s review, as JSON: {"action": "approve|edit|send_back", "officer": "...", '
        '"answer": "... (edit only)", "feedback": "... (send_back only)"} (repeatable)',
    )
    ask.add_argument("--helpful", choices=["yes", "no"], help="the customer's rating of the final answer, stored in LangSmith")
    ask.add_argument("--comment", help="the customer's comment with --helpful")
    ask.add_argument("--json", action="store_true", help="print only the outcome, as JSON")
    ask.set_defaults(func=cmd_ask)

    commands.add_parser("customers", help="list the customers in the demo data").set_defaults(func=cmd_customers)
    commands.add_parser("graph", help="print the graph as a Mermaid diagram").set_defaults(func=cmd_graph)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except RuntimeError as error:  # configuration problems, such as a missing key
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
