"""A customer can only ever reach their own records: the model never chooses whose records to read."""

from types import SimpleNamespace

from claim_copilot.tools import get_insured_members, get_policy_details


def runtime_for(customer_id):
    """The smallest stand-in for LangChain's ToolRuntime: only .context is read by these tools."""
    return SimpleNamespace(context=SimpleNamespace(customer_id=customer_id))


def test_the_model_cannot_pass_a_customer_id():
    # .args is the schema the model sees. Nothing in it can name a customer.
    assert get_policy_details.args == {}
    assert get_insured_members.args == {}


def test_tools_read_the_logged_in_customer_from_the_context():
    policy = get_policy_details.func(runtime_for("CUST-1001"))
    members = get_insured_members.func(runtime_for("CUST-1001"))
    assert policy["customer_name"] == "Amit Sharma"
    assert {m["name"] for m in members} == {"Amit Sharma", "Priya Sharma", "Sunita Sharma"}


def test_an_unknown_login_finds_nothing():
    assert "error" in get_policy_details.func(runtime_for("CUST-9999"))
    assert get_insured_members.func(runtime_for("CUST-9999")) == []
