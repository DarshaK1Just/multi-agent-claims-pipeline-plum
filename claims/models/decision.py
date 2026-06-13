"""Decision, money-breakdown, signal and confidence models."""
from __future__ import annotations

from pydantic import BaseModel, Field

from .enums import DecisionType, SignalSeverity


class LineItemDecision(BaseModel):
    description: str
    claimed_amount: float
    approved_amount: float
    status: str                      # APPROVED | REJECTED
    reason: str


class MoneyStep(BaseModel):
    """One ordered arithmetic step, fully auditable (TC010 needs the *order* visible)."""
    label: str
    formula: str
    amount_before: float
    amount_after: float


class MoneyBreakdown(BaseModel):
    currency: str = "INR"
    gross_claimed: float = 0.0
    covered_subtotal: float = 0.0    # after line-item exclusions
    steps: list[MoneyStep] = Field(default_factory=list)
    final_approved: float = 0.0

    def add(self, label: str, formula: str, before: float, after: float) -> float:
        self.steps.append(MoneyStep(label=label, formula=formula,
                                    amount_before=round(before, 2),
                                    amount_after=round(after, 2)))
        return after


class Signal(BaseModel):
    code: str
    severity: SignalSeverity = SignalSeverity.INFO
    message: str
    data: dict = Field(default_factory=dict)


class ConfidenceComponent(BaseModel):
    name: str
    value: float                     # multiplicative factor in [0..1] (or penalty if negative)
    reason: str


class ConfidenceReport(BaseModel):
    components: list[ConfidenceComponent] = Field(default_factory=list)
    final_score: float = 1.0
    recommend_manual_review: bool = False
    rationale: str = ""


class Decision(BaseModel):
    decision: DecisionType | None = None          # None == stopped before adjudication
    approved_amount: float | None = None
    currency: str = "INR"
    reasons: list[str] = Field(default_factory=list)
    rejection_reasons: list[str] = Field(default_factory=list)
    confidence_score: float | None = None
    member_message: str = ""
    line_items: list[LineItemDecision] = Field(default_factory=list)
    money_breakdown: MoneyBreakdown | None = None
    recommend_manual_review: bool = False
