"""Focused unit tests for the deterministic rule engine."""
from __future__ import annotations

import pytest

from claims.models import ClaimSubmission, DecisionType, DocumentInput
from claims.runner import process_claim


def _consultation(amount, line_items, hospital=None, patient="Rajesh Kumar", member="EMP001"):
    return ClaimSubmission(
        member_id=member, policy_id="PLUM_GHI_2024", claim_category="CONSULTATION",
        treatment_date="2024-11-01", claimed_amount=amount, hospital_name=hospital,
        documents=[
            DocumentInput(file_id="P", actual_type="PRESCRIPTION",
                          content={"patient_name": patient, "diagnosis": "Viral Fever"}),
            DocumentInput(file_id="B", actual_type="HOSPITAL_BILL",
                          content={"patient_name": patient, "hospital_name": hospital,
                                   "line_items": line_items, "total": amount}),
        ],
    )


def test_copay_only(policy):
    t = process_claim(_consultation(1500, [{"description": "Consultation Fee", "amount": 1500}]),
                      policy=policy)
    assert t.decision.decision == DecisionType.APPROVED
    assert t.decision.approved_amount == pytest.approx(1350.0)   # 10% copay


def test_network_discount_then_copay_order(policy):
    t = process_claim(
        _consultation(4500, [{"description": "Consultation Fee", "amount": 4500}],
                      hospital="Apollo Hospitals", patient="Deepak Shah", member="EMP010"),
        policy=policy)
    assert t.decision.approved_amount == pytest.approx(3240.0)   # 4500*0.8=3600, *0.9=3240
    steps = t.money_breakdown.steps
    # the discount must reduce to 3600 before co-pay reduces to 3240
    assert any(abs(s.amount_after - 3600.0) < 1 for s in steps)
    assert any(abs(s.amount_after - 3240.0) < 1 for s in steps)


def test_copay_first_would_be_wrong(policy):
    """Guard: applying co-pay first then discount yields the same final number here
    (3240) only by coincidence — the trace must still show discount FIRST."""
    t = process_claim(
        _consultation(4500, [{"description": "Consultation Fee", "amount": 4500}],
                      hospital="Apollo Hospitals", patient="Deepak Shah", member="EMP010"),
        policy=policy)
    labels = [s.label for s in t.money_breakdown.steps]
    assert labels.index(next(l for l in labels if "network_discount" in l)) < \
           labels.index(next(l for l in labels if "copay" in l))


def test_per_claim_limit_rejects(policy):
    t = process_claim(_consultation(7500, [{"description": "Medicines", "amount": 7500}],
                                    member="EMP003"), policy=policy)
    assert t.decision.decision == DecisionType.REJECTED
    assert "PER_CLAIM_EXCEEDED" in t.decision.rejection_reasons


def test_non_network_no_discount(policy):
    t = process_claim(_consultation(2000, [{"description": "Consultation Fee", "amount": 2000}],
                                    hospital="Random Clinic"), policy=policy)
    # only co-pay applies: 2000 * 0.9 = 1800
    assert t.decision.approved_amount == pytest.approx(1800.0)
