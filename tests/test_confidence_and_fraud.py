"""Confidence-degradation and fraud-signal unit tests."""
from __future__ import annotations

from claims.agents.confidence import compute_confidence
from claims.graph.state import ClaimState
from claims.models import ClaimSubmission, DecisionTrace, DocumentInput
from claims.policy import load_policy
from claims.runner import process_claim


def _state(degraded=None, extracted=None):
    pol = load_policy()
    sub = ClaimSubmission(member_id="EMP001", policy_id="PLUM_GHI_2024",
                          claim_category="CONSULTATION", treatment_date="2024-11-01",
                          claimed_amount=1500)
    from datetime import date
    return ClaimState(claim_id="X", submission=sub, policy=pol, as_of=date(2024, 11, 1),
                      trace=DecisionTrace(claim_id="X", member_id="EMP001",
                                          claim_category="CONSULTATION", policy_id="PLUM_GHI_2024",
                                          policy_version=pol.version),
                      extracted=extracted or [], degraded_steps=degraded or [])


def test_clean_confidence_high(policy):
    from claims.models import ExtractedDocument
    st = _state(degraded=[], extracted=[ExtractedDocument(file_id="a", field_confidence=1.0)])
    rep = compute_confidence(st)
    assert rep.final_score > 0.85
    assert not rep.recommend_manual_review


def test_degraded_confidence_drops_and_recommends_review():
    st = _state(degraded=["extraction"], extracted=[])
    rep = compute_confidence(st)
    assert rep.final_score < 0.85
    assert rep.recommend_manual_review is True


def test_fraud_same_day_routes_to_signal(policy):
    sub = ClaimSubmission(
        member_id="EMP008", policy_id="PLUM_GHI_2024", claim_category="CONSULTATION",
        treatment_date="2024-10-30", claimed_amount=4800,
        claims_history=[{"date": "2024-10-30"}, {"date": "2024-10-30"}, {"date": "2024-10-30"}],
        documents=[DocumentInput(file_id="P", actual_type="PRESCRIPTION",
                                 content={"diagnosis": "Migraine"}),
                   DocumentInput(file_id="B", actual_type="HOSPITAL_BILL",
                                 content={"total": 4800})],
    )
    t = process_claim(sub, policy=policy)
    assert any(s.code == "SAME_DAY_CLAIMS" for s in t.signals)


def test_simulated_failure_does_not_crash(policy):
    sub = ClaimSubmission(
        member_id="EMP006", policy_id="PLUM_GHI_2024", claim_category="ALTERNATIVE_MEDICINE",
        treatment_date="2024-10-28", claimed_amount=4000, simulate_component_failure=True,
        documents=[DocumentInput(file_id="P", actual_type="PRESCRIPTION",
                                 content={"diagnosis": "Chronic Joint Pain",
                                          "treatment": "Panchakarma Therapy"}),
                   DocumentInput(file_id="B", actual_type="HOSPITAL_BILL",
                                 content={"total": 4000})],
    )
    t = process_claim(sub, policy=policy)  # must not raise
    assert t.decision is not None
    assert t.degraded_components
