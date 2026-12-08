"""The command line: `uv run copilot --help`.

uv run copilot chat --customer CUST-1001        talk to the copilot; a claims officer signs off in the same window
uv run copilot ask "question" --customer ID     one question, scriptable (replies can be given as flags)
uv run copilot customers                        the customers in the demo data
uv run copilot graph                            the graph as a Mermaid diagram
"""

import argparse
import json
import sys
import textwrap

from claim_copilot.app import Copilot, Turn
from claim_copilot.data import load_customers

LINE = "-" * 72


# ---------------------------------------------------------------------------
# Printing
# ---------------------------------------------------------------------------


def format_inr(amount) -> str:
    """200000 -> '2,00,000' (Indian digit grouping)."""
    digits = str(int(round(amount or 0)))
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail])


def indent(text: str, prefix: str = "    ") -> str:
    return textwrap.indent(str(text).strip(), prefix)


def print_message(node: str, message) -> None:
    """One message of the team conversation, signed with the node that wrote it."""
    print(f"\n[{node}]")
    print(indent(message.text))  # .text keeps only the text blocks, never reasoning blocks


def describe_decision(decision: dict) -> str:
    clauses = ", ".join(decision.get("cited_clauses") or []) or "none"
    return f"{decision['verdict']} | Rs {format_inr(decision['payable_amount'])} | clauses: {clauses}"


def print_pause(turn: Turn) -> None:
    pause = turn.pause or {}
    print("\n" + LINE)
    if turn.status == "waiting_for_customer":
        print("PAUSED: the team needs a detail from the customer")
        print(indent(pause.get("question", "")))
    else:
        print("PAUSED: waiting for a claims officer")
        print(f"  Reason      : {pause.get('reason')}")
        print(f"  Draft       : {describe_decision(pause['decision'])}")
        print("  Answer      :")
        print(indent(pause["decision"]["answer"], "      "))
        issues = pause.get("open_issues") or []
        print(f"  Open issues : {'none' if not issues else ''}")
        for issue in issues:
            print(f"      - {issue}")
    print(LINE)


def print_final(turn: Turn) -> None:
    decision = turn.decision or {}
    print("\n" + "=" * 72)
    print("FINAL DECISION")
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


def parse_officer_reply(text: str):
    """The officer types a name, or a JSON object such as {"officer": "R. Menon", "answer": "..."}."""
    text = text.strip()
    if text.startswith("{"):
        return json.loads(text)
    return text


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
    """One question. Pauses are answered from --customer-reply / --officer-reply, in order."""
    copilot = Copilot()
    on_message = None if args.json else print_message
    customer_replies, officer_replies = list(args.customer_reply), list(args.officer_reply)

    turn = copilot.ask(args.question, customer_id=args.customer, on_message=on_message)
    while turn.status != "answered":
        if not args.json:
            print_pause(turn)
        if turn.status == "waiting_for_customer" and customer_replies:
            reply = customer_replies.pop(0)
            if not args.json:
                print(f"Customer replies: {reply}")
            turn = copilot.reply_as_customer(turn.thread_id, reply, on_message=on_message)
        elif turn.status == "waiting_for_officer" and officer_replies:
            reply = officer_replies.pop(0)
            if not args.json:
                print(f"Officer replies: {reply}")
            turn = copilot.reply_as_officer(turn.thread_id, parse_officer_reply(reply), on_message=on_message)
        else:
            who = "--customer-reply" if turn.status == "waiting_for_customer" else "--officer-reply"
            if args.json:
                print(json.dumps({"status": turn.status, "thread_id": turn.thread_id, "pause": turn.pause}, indent=2))
            else:
                print(f"Still paused ({turn.status}). Give a {who} to continue, or use `copilot chat`.")
            return 3

    if args.json:
        print(json.dumps({"status": turn.status, "thread_id": turn.thread_id, "decision": turn.decision}, indent=2))
    else:
        print_final(turn)
    return 0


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
        while turn.status != "answered":
            print_pause(turn)
            if turn.status == "waiting_for_customer":
                reply = input("Customer, your reply: ").strip()
                turn = copilot.reply_as_customer(thread_id, reply, on_message=print_message)
            else:
                reply = input("Claims officer, type your name to sign off: ").strip()
                turn = copilot.reply_as_officer(thread_id, parse_officer_reply(reply), on_message=print_message)
        print_final(turn)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows terminals and pipes default to a narrower encoding

    parser = argparse.ArgumentParser(prog="copilot", description="Chhatri Health Insurance claim copilot")
    commands = parser.add_subparsers(dest="command", required=True)

    chat = commands.add_parser("chat", help="talk to the copilot; a claims officer signs off in the same window")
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
        help="the claims officer's reply to a sign-off request: a name or JSON (repeatable)",
    )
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
