"""DocumentVerificationAgent — the early gate (TC001, TC002, TC003).

Performs lightweight triage of each document (type, quality, patient name) and
runs three hard checks. Any failure halts the pipeline *before* adjudication and
returns a specific, actionable message (never a generic error).

Triage source priority:  provided labels / structured content  ->  vision LLM.
For the graded test-cases the labels/content are provided, so the gate is fully
deterministic and needs no LLM call.
"""
from __future__ import annotations

from collections import Counter

from pydantic import BaseModel

from claims.agents._util import halt_with_message, normalize_name
from claims.graph.state import ClaimState
from claims.llm import get_llm
from claims.llm.prompts import doc_triage_prompt
from claims.models import (
    CheckResult,
    DocumentInput,
    LLMCallRef,
    StepRecord,
    StepStatus,
    StopReason,
)
from claims.resilience import StepResult, resilient_step

STEP = "document_verification"

KNOWN_TYPES = [
    "PRESCRIPTION", "HOSPITAL_BILL", "PHARMACY_BILL", "LAB_REPORT",
    "DIAGNOSTIC_REPORT", "DENTAL_REPORT", "DISCHARGE_SUMMARY",
]


class _Triage(BaseModel):
    doc_type: str
    quality: str = "GOOD"           # GOOD | UNREADABLE | PARTIAL
    patient_name: str | None = None


def _triage_doc(doc: DocumentInput, llm_calls: list[LLMCallRef]) -> _Triage:
    # 1. explicit labels (test fast-path / gate cases)
    doc_type = doc.actual_type
    quality = (doc.quality or "GOOD").upper()
    patient = doc.patient_name_on_doc

    # 2. structured content fast-path
    if doc.content:
        patient = patient or doc.content.get("patient_name")

    # 3. real image -> vision triage (only when type/quality unknown)
    if doc.image_b64 and (doc_type is None or doc.quality is None):
        triage, refs = get_llm().vision_structured(
            doc_triage_prompt(), doc.image_b64, doc.image_media_type, _Triage, purpose="doc_triage")
        llm_calls.extend(refs)
        if triage:
            doc_type = doc_type or triage.doc_type
            if doc.quality is None:
                quality = (triage.quality or "GOOD").upper()
            patient = patient or triage.patient_name

    return _Triage(doc_type=(doc_type or "UNKNOWN").upper(), quality=quality, patient_name=patient)


def _core(state: ClaimState) -> StepResult:
    sub = state.submission
    pol = state.policy
    checks: list[CheckResult] = []
    llm_calls: list[LLMCallRef] = []

    triaged = [(d, _triage_doc(d, llm_calls)) for d in sub.documents]
    present_types = Counter(t.doc_type for _, t in triaged)
    reqs = pol.document_requirements(sub.claim_category)
    required = reqs.get("required", [])

    # ---- CHECK 1: required document types present (TC001) --------------------
    missing = [r for r in required if present_types.get(r, 0) == 0]
    type_ok = not missing
    uploaded_summary = ", ".join(f"{n}× {t}" for t, n in present_types.items()) or "no documents"
    checks.append(CheckResult(
        name="required_documents_present", passed=type_ok,
        detail=f"Required for {sub.claim_category}: {required}. Uploaded: {uploaded_summary}.",
        expected=str(required), actual=str(dict(present_types)),
    ))
    if not type_ok:
        wrong = [t for t in present_types if t not in required and t not in reqs.get("optional", [])]
        sub_note = ""
        if wrong:
            sub_note = (f" A {wrong[0]} cannot substitute for "
                        f"{'a ' + missing[0] if len(missing) == 1 else 'the required documents'}.")
        msg = (
            f"Your {sub.claim_category} claim is missing the required document "
            f"{'type' if len(missing) == 1 else 'types'}: {', '.join(missing)}. "
            f"You uploaded: {uploaded_summary}.{sub_note} "
            f"Please upload {('a ' + missing[0]) if len(missing) == 1 else 'these documents'} and resubmit."
        )
        rec = StepRecord(step=STEP, status=StepStatus.STOP, summary="Wrong/missing document type.",
                         checks=checks, llm_calls=llm_calls,
                         outputs={"missing": missing, "uploaded": dict(present_types)})
        halt_with_message(state, STEP, msg, rejection_reasons=[StopReason.WRONG_DOCUMENT.value])
        return StepResult(record=rec, halt=True)

    # ---- CHECK 2: required documents are readable (TC002) --------------------
    unreadable = [(d, t) for d, t in triaged
                  if t.quality == "UNREADABLE" and t.doc_type in required]
    quality_ok = not unreadable
    checks.append(CheckResult(
        name="required_documents_readable", passed=quality_ok,
        detail="All required documents are legible." if quality_ok
        else f"{len(unreadable)} required document(s) unreadable.",
    ))
    if not quality_ok:
        d, t = unreadable[0]
        fname = d.file_name or d.file_id
        good = [tt.doc_type for _, tt in triaged if tt.quality != "UNREADABLE"]
        msg = (
            f"The {t.doc_type} you uploaded ('{fname}') is too blurry/unreadable to process. "
            f"Please re-upload a clear photo or scan of that specific document. "
            + (f"Your other document(s) ({', '.join(good)}) were fine — you only need to "
               f"replace this one." if good else "")
        )
        rec = StepRecord(step=STEP, status=StepStatus.STOP, summary="Unreadable required document.",
                         checks=checks, llm_calls=llm_calls,
                         outputs={"unreadable_file": fname, "doc_type": t.doc_type})
        halt_with_message(state, STEP, msg, rejection_reasons=[StopReason.UNREADABLE_DOCUMENT.value])
        return StepResult(record=rec, halt=True)

    # ---- CHECK 3: all documents belong to the same patient (TC003) -----------
    names = {}
    for d, t in triaged:
        if t.patient_name:
            names.setdefault(normalize_name(t.patient_name), (t.patient_name, d.file_name or d.file_id))
    identity_ok = len(names) <= 1
    checks.append(CheckResult(
        name="single_patient_identity", passed=identity_ok,
        detail="All documents share one patient name." if identity_ok
        else f"Documents reference {len(names)} different patients.",
        actual=", ".join(orig for orig, _ in names.values()) or "n/a",
    ))
    if not identity_ok:
        pairs = "; ".join(f"'{orig}' on {fn}" for orig, fn in names.values())
        msg = (
            "The uploaded documents appear to belong to different people: "
            f"{pairs}. All documents in a claim must be for the same patient. "
            "Please upload documents that all belong to the same patient and resubmit."
        )
        rec = StepRecord(step=STEP, status=StepStatus.STOP, summary="Patient identity mismatch.",
                         checks=checks, llm_calls=llm_calls,
                         outputs={"names_found": {fn: orig for orig, fn in names.values()}})
        halt_with_message(state, STEP, msg, rejection_reasons=[StopReason.PATIENT_MISMATCH.value])
        return StepResult(record=rec, halt=True)

    rec = StepRecord(step=STEP, status=StepStatus.PASS,
                     summary=f"All document checks passed ({len(triaged)} document(s)).",
                     checks=checks, llm_calls=llm_calls,
                     outputs={"present_types": dict(present_types)})
    return StepResult(record=rec, halt=False)


def document_verification_node(state: ClaimState) -> dict:
    sim = (state.submission.simulate_component_failure
           and state.submission.simulate_failure_stage == STEP)
    res = resilient_step(STEP, sim, lambda: _core(state))
    state.trace.add_step(res.record)
    if res.degraded:
        state.degraded_steps.append(STEP)
    return {"trace": state.trace, "halted": state.halted, "degraded_steps": state.degraded_steps}
