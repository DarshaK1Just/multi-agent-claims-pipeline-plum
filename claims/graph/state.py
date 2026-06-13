"""Shared, typed state passed between LangGraph nodes."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from claims.models import ClaimSubmission, DecisionTrace, ExtractedDocument, Policy


class ClaimState(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    claim_id: str
    submission: ClaimSubmission
    policy: Policy
    as_of: date

    trace: DecisionTrace
    extracted: list[ExtractedDocument] = Field(default_factory=list)

    # routing flags
    halted: bool = False          # set by a gate/early-exit step -> graph jumps to END
    next_step: str | None = None  # set by the supervisor; drives conditional routing
    degraded_steps: list[str] = Field(default_factory=list)
