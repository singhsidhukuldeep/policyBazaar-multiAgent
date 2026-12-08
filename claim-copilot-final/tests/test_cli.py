"""The command line, with a stand-in copilot: no model calls."""

from claim_copilot import cli
from claim_copilot.app import Turn

ANSWERED = Turn(
    thread_id="t-1",
    status="answered",
    decision={"verdict": "partially_covered", "payable_amount": 200000, "cited_clauses": ["SLV-4.4"], "answer": "An estimate."},
    run_id="run-1",
)


class StandInCopilot:
    ratings = []

    def ask(self, question, customer_id, thread_id=None, on_message=None):
        return ANSWERED

    def give_feedback(self, run_id, helpful, comment=None):
        self.ratings.append((run_id, helpful, comment))
        return True


def test_ask_can_rate_the_final_answer(monkeypatch, capsys):
    StandInCopilot.ratings = []
    monkeypatch.setattr(cli, "Copilot", StandInCopilot)
    code = cli.main(
        ["ask", "My mother needs a knee replacement.", "--customer", "CUST-1001", "--helpful", "no", "--comment", "Too vague"]
    )
    assert code == 0
    assert StandInCopilot.ratings == [("run-1", False, "Too vague")]
    assert "feedback is recorded" in capsys.readouterr().out


def test_ask_without_a_rating_records_nothing(monkeypatch):
    StandInCopilot.ratings = []
    monkeypatch.setattr(cli, "Copilot", StandInCopilot)
    assert cli.main(["ask", "My mother needs a knee replacement.", "--customer", "CUST-1001", "--json"]) == 0
    assert StandInCopilot.ratings == []
