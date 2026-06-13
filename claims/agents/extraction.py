"""ExtractionAgent — turn each document into a validated ExtractedDocument.

Runs only after the gate passes. Two paths:
  * structured `content` present  -> map directly (source=provided, confidence 1.0)
  * real image present            -> vision LLM into a Pydantic schema, with a
                                      heuristic per-document confidence (Claude/OpenAI
                                      do not expose logprobs, and logprobs are an
                                      unreliable confidence signal anyway).
The LLM never produces a money figure that the rule engine trusts blindly — it
produces structured facts; the AdjudicationEngine does all arithmetic.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from claims.graph.state import ClaimState
from claims.llm import get_llm
from claims.llm.prompts import extraction_prompt
from claims.models import (
    CheckResult,
    DocumentInput,
    ExtractedDocument,
    LineItem,
    LLMCallRef,
    StepRecord,
    StepStatus,
)
from claims.resilience import StepResult, resilient_step

STEP = "extraction"


class _VisionLineItem(BaseModel):
    description: str
    amount: float = 0.0


class _VisionExtract(BaseModel):
    patient_name: str | None = None
    doctor_name: str | None = None
    doctor_registration: str | None = None
    hospital_name: str | None = None
    date: str | None = None
    diagnosis: str | None = None
    treatment: str | None = None
    medicines: list[str] = Field(default_factory=list)
    tests_ordered: list[str] = Field(default_factory=list)
    line_items: list[_VisionLineItem] = Field(default_factory=list)
    total: float | None = None


def _from_content(doc: DocumentInput) -> ExtractedDocument:
    c = doc.content or {}
    items = [LineItem(description=str(li.get("description", "item")),
                      amount=float(li.get("amount", 0)))
             for li in c.get("line_items", []) if isinstance(li, dict)]
    tests = list(c.get("tests_ordered", []))
    if c.get("test_name"):
        tests.append(c["test_name"])
    return ExtractedDocument(
        file_id=doc.file_id, doc_type=doc.actual_type, source="provided",
        patient_name=c.get("patient_name"), doctor_name=c.get("doctor_name"),
        doctor_registration=c.get("doctor_registration"), hospital_name=c.get("hospital_name"),
        date=c.get("date"), diagnosis=c.get("diagnosis"), treatment=c.get("treatment"),
        medicines=list(c.get("medicines", [])), tests_ordered=tests,
        line_items=items, total=(float(c["total"]) if c.get("total") is not None else None),
        quality=(doc.quality or "GOOD").upper(), field_confidence=1.0, raw=c,
    )


def _from_vision(doc: DocumentInput, llm_calls: list[LLMCallRef]) -> ExtractedDocument:
    ext, refs = get_llm().vision_structured(
        extraction_prompt(), doc.image_b64, doc.image_media_type, _VisionExtract, purpose="extraction")
    llm_calls.extend(refs)
    if ext is None:
        return ExtractedDocument(file_id=doc.file_id, doc_type=doc.actual_type, source="vision",
                                 quality="UNREADABLE", field_confidence=0.0,
                                 flags=["EXTRACTION_FAILED"])
    items = [LineItem(description=li.description, amount=li.amount) for li in ext.line_items]
    # heuristic confidence: completeness of the key fields we got back
    key_fields = [ext.patient_name, ext.diagnosis or ext.treatment, ext.total or items]
    filled = sum(1 for f in key_fields if f)
    conf = round(0.5 + 0.5 * (filled / len(key_fields)), 3)
    return ExtractedDocument(
        file_id=doc.file_id, doc_type=doc.actual_type, source="vision",
        patient_name=ext.patient_name, doctor_name=ext.doctor_name,
        doctor_registration=ext.doctor_registration, hospital_name=ext.hospital_name,
        date=ext.date, diagnosis=ext.diagnosis, treatment=ext.treatment,
        medicines=ext.medicines, tests_ordered=ext.tests_ordered, line_items=items,
        total=ext.total, quality=(doc.quality or "GOOD").upper(), field_confidence=conf,
        flags=[] if conf >= 0.6 else ["LOW_CONFIDENCE_EXTRACTION"], raw=ext.model_dump(),
    )


def _core(state: ClaimState) -> StepResult:
    sub = state.submission
    extracted: list[ExtractedDocument] = []
    llm_calls: list[LLMCallRef] = []
    checks: list[CheckResult] = []

    for doc in sub.documents:
        if doc.content:
            ex = _from_content(doc)
        elif doc.image_b64:
            ex = _from_vision(doc, llm_calls)
        else:
            ex = ExtractedDocument(file_id=doc.file_id, doc_type=doc.actual_type,
                                   source="metadata", quality=(doc.quality or "GOOD").upper(),
                                   field_confidence=0.5, flags=["NO_CONTENT"])
        extracted.append(ex)
        checks.append(CheckResult(
            name=f"extracted:{doc.file_id}", passed=ex.field_confidence >= 0.6,
            detail=f"{ex.doc_type or '?'} via {ex.source}; confidence {ex.field_confidence:.2f}"
                   + (f"; flags {ex.flags}" if ex.flags else ""),
        ))

    mean_conf = round(sum(e.field_confidence for e in extracted) / len(extracted), 3) if extracted else 0.0
    rec = StepRecord(
        step=STEP, status=StepStatus.PASS,
        summary=f"Extracted {len(extracted)} document(s); mean field confidence {mean_conf:.2f}.",
        checks=checks, llm_calls=llm_calls,
        outputs={"documents": [e.model_dump(exclude={"raw"}) for e in extracted],
                 "mean_confidence": mean_conf},
    )
    return StepResult(record=rec, updates={"extracted": extracted}, halt=False)


def extraction_node(state: ClaimState) -> dict:
    sim = (sub := state.submission).simulate_component_failure and sub.simulate_failure_stage == STEP
    res = resilient_step(STEP, sim, lambda: _core(state))
    state.trace.add_step(res.record)
    if "extracted" in res.updates:
        state.extracted = res.updates["extracted"]
    if res.degraded:
        state.degraded_steps.append(STEP)
        # leave whatever (possibly empty) extraction we have; downstream copes
    return {"trace": state.trace, "extracted": state.extracted,
            "halted": state.halted, "degraded_steps": state.degraded_steps}
