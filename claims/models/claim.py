"""Input models: what a claim submission looks like."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DocumentInput(BaseModel):
    """A single uploaded document.

    Three ways the content can arrive (in priority order):
      1. `content`        -> already-structured fields (the test-case fast-path)
      2. `image_b64`      -> a real image/PDF page to run vision extraction on
      3. metadata only    -> `actual_type` / `quality` / `patient_name_on_doc`
                             labels (used by the verification gate test-cases)
    """

    file_id: str
    file_name: str | None = None
    actual_type: str | None = None          # e.g. PRESCRIPTION, HOSPITAL_BILL
    quality: str | None = None              # GOOD | UNREADABLE | ...
    patient_name_on_doc: str | None = None
    content: dict[str, Any] | None = None   # structured fast-path
    image_b64: str | None = None            # base64 image for real vision extraction
    image_media_type: str = "image/png"


class ClaimSubmission(BaseModel):
    member_id: str
    policy_id: str
    claim_category: str                     # CONSULTATION | DIAGNOSTIC | PHARMACY | ...
    treatment_date: str | None = None       # ISO date
    claimed_amount: float
    ytd_claims_amount: float = 0.0
    hospital_name: str | None = None
    claims_history: list[dict[str, Any]] = Field(default_factory=list)
    documents: list[DocumentInput] = Field(default_factory=list)

    # Test hook (TC011): force a component to fail to exercise graceful degradation.
    simulate_component_failure: bool = False
    simulate_failure_stage: str = "extraction"

    # Optional override of "today" for deterministic date math in tests/eval.
    as_of_date: str | None = None
