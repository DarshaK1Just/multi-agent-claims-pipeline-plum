"""The DecisionTrace — the first-class audit object the whole system is built around.

The final decision is *derived from* this trace, not logged after it. Any claim's
outcome can be fully reconstructed by replaying `steps` top to bottom.
"""
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from .decision import ConfidenceReport, Decision, MoneyBreakdown, Signal
from .enums import StepStatus


def _now() -> datetime:
    return datetime.now(timezone.utc)


class CheckResult(BaseModel):
    name: str
    passed: bool
    detail: str
    expected: str | None = None
    actual: str | None = None


class LLMCallRef(BaseModel):
    purpose: str
    model: str
    ok: bool
    latency_ms: int = 0
    error: str | None = None


class StepRecord(BaseModel):
    step: str
    status: StepStatus
    started_at: datetime = Field(default_factory=_now)
    duration_ms: int = 0
    summary: str = ""
    checks: list[CheckResult] = Field(default_factory=list)
    outputs: dict = Field(default_factory=dict)
    confidence_delta: float = 0.0
    component_error: str | None = None
    llm_calls: list[LLMCallRef] = Field(default_factory=list)


class DecisionTrace(BaseModel):
    claim_id: str
    member_id: str
    claim_category: str
    policy_id: str
    policy_version: str                              # "why-trail" anchor: which policy applied
    created_at: datetime = Field(default_factory=_now)

    steps: list[StepRecord] = Field(default_factory=list)
    signals: list[Signal] = Field(default_factory=list)
    money_breakdown: MoneyBreakdown | None = None
    confidence: ConfidenceReport | None = None
    decision: Decision | None = None

    member_message: str = ""
    stopped_early: bool = False
    stop_stage: str | None = None
    degraded_components: list[str] = Field(default_factory=list)

    # ---- helpers used by the nodes -------------------------------------------------
    def add_step(self, record: StepRecord) -> None:
        self.steps.append(record)
        if record.status == StepStatus.DEGRADED:
            self.degraded_components.append(record.step)

    def add_signal(self, signal: Signal) -> None:
        self.signals.append(signal)
