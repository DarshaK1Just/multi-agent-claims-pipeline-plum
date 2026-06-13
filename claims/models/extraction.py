"""Models describing structured information extracted from documents."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str
    amount: float


class ExtractedDocument(BaseModel):
    """Normalised view of one document after extraction (vision or fast-path)."""

    file_id: str
    doc_type: str | None = None
    source: str = "provided"            # provided | vision | metadata
    patient_name: str | None = None
    doctor_name: str | None = None
    doctor_registration: str | None = None
    hospital_name: str | None = None
    date: str | None = None
    diagnosis: str | None = None
    treatment: str | None = None
    medicines: list[str] = Field(default_factory=list)
    tests_ordered: list[str] = Field(default_factory=list)
    line_items: list[LineItem] = Field(default_factory=list)
    total: float | None = None

    quality: str = "GOOD"               # GOOD | UNREADABLE | PARTIAL
    field_confidence: float = 1.0       # mean per-field extraction confidence [0..1]
    flags: list[str] = Field(default_factory=list)   # e.g. DOCUMENT_ALTERATION
    raw: dict[str, Any] = Field(default_factory=dict)

    def all_line_items(self) -> list[LineItem]:
        """Line items if present, else a single synthetic item from the total."""
        if self.line_items:
            return self.line_items
        if self.total is not None:
            return [LineItem(description=self.doc_type or "Claim amount", amount=self.total)]
        return []
