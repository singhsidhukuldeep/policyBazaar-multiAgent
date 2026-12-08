"""Small helpers that turn a decision into text, shared by the CLI and the web UI."""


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


def describe_decision(decision: dict) -> str:
    """One line: verdict | Rs amount | clauses."""
    clauses = ", ".join(decision.get("cited_clauses") or []) or "none"
    return f"{decision['verdict']} | Rs {format_inr(decision['payable_amount'])} | clauses: {clauses}"
