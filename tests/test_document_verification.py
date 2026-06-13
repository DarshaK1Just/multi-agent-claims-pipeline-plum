"""Unit tests for the early document-verification gate."""
from __future__ import annotations

from claims.models import ClaimSubmission, DocumentInput
from claims.runner import process_claim


def test_missing_required_type_names_both(policy):
    sub = ClaimSubmission(
        member_id="EMP001", policy_id="PLUM_GHI_2024", claim_category="CONSULTATION",
        treatment_date="2024-11-01", claimed_amount=1500,
        documents=[DocumentInput(file_id="F1", actual_type="PRESCRIPTION"),
                   DocumentInput(file_id="F2", actual_type="PRESCRIPTION")],
    )
    t = process_claim(sub, policy=policy)
    assert t.stopped_early and t.decision.decision is None
    m = t.member_message
    assert "HOSPITAL_BILL" in m and "PRESCRIPTION" in m   # names uploaded + required


def test_unreadable_required_doc_asks_reupload(policy):
    sub = ClaimSubmission(
        member_id="EMP004", policy_id="PLUM_GHI_2024", claim_category="PHARMACY",
        treatment_date="2024-10-25", claimed_amount=800,
        documents=[DocumentInput(file_id="F3", actual_type="PRESCRIPTION", quality="GOOD"),
                   DocumentInput(file_id="F4", file_name="blurry_bill.jpg",
                                 actual_type="PHARMACY_BILL", quality="UNREADABLE")],
    )
    t = process_claim(sub, policy=policy)
    assert t.stopped_early and t.decision.decision is None
    assert "re-upload" in t.member_message.lower()
    assert "blurry_bill.jpg" in t.member_message


def test_patient_mismatch_surfaces_names(policy):
    sub = ClaimSubmission(
        member_id="EMP001", policy_id="PLUM_GHI_2024", claim_category="CONSULTATION",
        treatment_date="2024-11-01", claimed_amount=1500,
        documents=[
            DocumentInput(file_id="F5", actual_type="PRESCRIPTION", patient_name_on_doc="Rajesh Kumar"),
            DocumentInput(file_id="F6", actual_type="HOSPITAL_BILL", patient_name_on_doc="Arjun Mehta"),
        ],
    )
    t = process_claim(sub, policy=policy)
    assert t.stopped_early and t.decision.decision is None
    assert "Rajesh Kumar" in t.member_message and "Arjun Mehta" in t.member_message


def test_valid_documents_pass_gate(policy):
    sub = ClaimSubmission(
        member_id="EMP001", policy_id="PLUM_GHI_2024", claim_category="CONSULTATION",
        treatment_date="2024-11-01", claimed_amount=1500,
        documents=[
            DocumentInput(file_id="F7", actual_type="PRESCRIPTION",
                          content={"patient_name": "Rajesh Kumar", "diagnosis": "Viral Fever"}),
            DocumentInput(file_id="F8", actual_type="HOSPITAL_BILL",
                          content={"patient_name": "Rajesh Kumar",
                                   "line_items": [{"description": "Consultation Fee", "amount": 1500}],
                                   "total": 1500}),
        ],
    )
    t = process_claim(sub, policy=policy)
    assert not t.stopped_early
    assert t.decision.decision is not None
