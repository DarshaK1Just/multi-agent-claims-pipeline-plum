"""The 12 assignment test cases as the executable eval suite."""
from __future__ import annotations

import pytest

from claims.models import DecisionType


def _msg(trace) -> str:
    return (trace.member_message or "").lower()


def test_tc001_wrong_document(run_case):
    t = run_case("TC001")
    assert t.stopped_early and t.stop_stage == "document_verification"
    assert t.decision.decision is None
    assert "prescription" in _msg(t) and "hospital_bill" in _msg(t)


def test_tc002_unreadable_document(run_case):
    t = run_case("TC002")
    assert t.stopped_early and t.decision.decision is None
    m = _msg(t)
    assert ("unreadable" in m or "blurry" in m) and "re-upload" in m
    assert "pharmacy_bill" in m or "blurry_bill" in m


def test_tc003_patient_mismatch(run_case):
    t = run_case("TC003")
    assert t.stopped_early and t.decision.decision is None
    m = _msg(t)
    assert "rajesh kumar" in m and "arjun mehta" in m


def test_tc004_clean_approval(run_case):
    t = run_case("TC004")
    assert t.decision.decision == DecisionType.APPROVED
    assert t.decision.approved_amount == pytest.approx(1350.0)
    assert t.decision.confidence_score > 0.85


def test_tc005_waiting_period(run_case):
    t = run_case("TC005")
    assert t.decision.decision == DecisionType.REJECTED
    assert "WAITING_PERIOD" in t.decision.rejection_reasons
    assert "2024-11-30" in t.member_message       # join 2024-09-01 + 90 days


def test_tc006_dental_partial(run_case):
    t = run_case("TC006")
    assert t.decision.decision == DecisionType.PARTIAL
    assert t.decision.approved_amount == pytest.approx(8000.0)
    statuses = {li.description: li.status for li in t.decision.line_items}
    assert statuses.get("Root Canal Treatment") == "APPROVED"
    assert statuses.get("Teeth Whitening") == "REJECTED"


def test_tc007_mri_no_preauth(run_case):
    t = run_case("TC007")
    assert t.decision.decision == DecisionType.REJECTED
    assert "PRE_AUTH_MISSING" in t.decision.rejection_reasons
    assert "pre-auth" in _msg(t) and "resubmit" in _msg(t)


def test_tc008_per_claim_limit(run_case):
    t = run_case("TC008")
    assert t.decision.decision == DecisionType.REJECTED
    assert "PER_CLAIM_EXCEEDED" in t.decision.rejection_reasons
    assert "5,000" in t.member_message and "7,500" in t.member_message


def test_tc009_fraud_manual_review(run_case):
    t = run_case("TC009")
    assert t.decision.decision == DecisionType.MANUAL_REVIEW
    codes = {s.code for s in t.signals}
    assert "SAME_DAY_CLAIMS" in codes


def test_tc010_network_discount_before_copay(run_case):
    t = run_case("TC010")
    assert t.decision.decision == DecisionType.APPROVED
    assert t.decision.approved_amount == pytest.approx(3240.0)
    labels = [s.label for s in t.money_breakdown.steps]
    # network discount step must come BEFORE the co-pay step
    disc = next(i for i, l in enumerate(labels) if "network_discount" in l)
    copay = next(i for i, l in enumerate(labels) if "copay" in l)
    assert disc < copay


def test_tc011_graceful_degradation(run_case):
    t = run_case("TC011")
    assert t.decision.decision == DecisionType.APPROVED      # did not crash, produced a decision
    assert t.degraded_components                             # a component was skipped
    assert t.decision.recommend_manual_review is True
    assert t.decision.confidence_score < 0.85               # lower than a clean run
    assert any(s.status.value == "DEGRADED" for s in t.steps)


def test_tc012_excluded_condition(run_case):
    t = run_case("TC012")
    assert t.decision.decision == DecisionType.REJECTED
    assert "EXCLUDED_CONDITION" in t.decision.rejection_reasons
    assert t.decision.confidence_score > 0.90
