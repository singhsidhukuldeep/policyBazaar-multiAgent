"""The claim calculator is plain Python, so every expected amount here is exact."""

from claim_copilot.tools import compute_claim_payable

AMIT = dict(  # Silver, Rs 5 lakh, 36 months; mother aged 62; knee replacement; Rs 8,000 room
    bill_amount=400000,
    policy_age_months=36,
    waiting_period_months=24,  # joint replacement, SLV-3.2
    sum_insured=500000,
    available_sum_insured=500000,
    room_rent_per_day=8000,
    room_rent_cap_percent=1,  # SLV-4.1
    sub_limit=0,
    copay_percent=20,  # aged 60 or above, SLV-4.4
)


def test_amit_knee_replacement_is_halved_by_room_rent_and_copay():
    result = compute_claim_payable(**AMIT)
    assert result["eligible"] is True
    assert result["payable_amount"] == 200000
    assert result["customer_pays"] == 200000


def test_cheaper_room_means_no_proportionate_deduction():
    result = compute_claim_payable(**{**AMIT, "room_rent_per_day": 5000})
    assert result["payable_amount"] == 320000  # only the 20% co-payment


def test_waiting_period_not_served_pays_nothing():
    result = compute_claim_payable(**{**AMIT, "policy_age_months": 14})  # Neha's policy age
    assert result["eligible"] is False
    assert result["payable_amount"] == 0
    assert result["customer_pays"] == 400000


def test_accident_has_no_waiting_period():
    result = compute_claim_payable(**{**AMIT, "policy_age_months": 14, "waiting_period_months": 0})
    assert result["payable_amount"] == 200000


def test_sub_limit_then_copay():  # Farah's husband, Gold: cataract day care Rs 85,000, sub-limit Rs 60,000, 10% co-pay
    result = compute_claim_payable(
        bill_amount=85000,
        policy_age_months=57,
        waiting_period_months=24,
        sum_insured=500000,
        available_sum_insured=500000,
        room_rent_per_day=0,
        room_rent_cap_percent=2,
        sub_limit=60000,
        copay_percent=10,
    )
    assert result["payable_amount"] == 54000


def test_payment_is_capped_at_available_sum_insured():  # Deepa has only Rs 1,50,000 left this year
    result = compute_claim_payable(
        bill_amount=240000,
        policy_age_months=92,
        waiting_period_months=1,
        sum_insured=1000000,
        available_sum_insured=150000,
        room_rent_per_day=0,
        room_rent_cap_percent=1,
        sub_limit=0,
        copay_percent=0,
    )
    assert result["payable_amount"] == 150000
