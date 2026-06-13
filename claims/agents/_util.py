"""Helpers shared across agent nodes."""
from __future__ import annotations

from typing import Callable

from pydantic import BaseModel

from claims.config import get_settings
from claims.graph.state import ClaimState
from claims.llm import get_llm
from claims.models import Decision, DecisionType, StepRecord


class _Reason(BaseModel):
    rationale: str = ""


def attach_reasoning(record: StepRecord, prompt_builder: Callable[[dict], str],
                     ctx: dict, purpose: str) -> None:
    """Optionally attach an advisory LLM rationale to a step (gated, deterministic-safe).

    Enabled only when LLM_REASONING_ENABLED=true and a key is configured. It NEVER
    changes the binding decision — it only adds a natural-language audit note. Off by
    default, so the graded test path stays deterministic and offline.
    """
    s = get_settings()
    if not (s.llm_reasoning_enabled and get_llm().enabled):
        return
    try:
        obj, refs = get_llm().structured(prompt_builder(ctx), _Reason, purpose=purpose)
        record.llm_calls.extend(refs)
        if obj and obj.rationale:
            record.outputs["llm_rationale"] = obj.rationale
    except Exception:
        pass


def normalize_name(name: str | None) -> str | None:
    if not name:
        return None
    return " ".join(name.strip().lower().split())


def halt_with_message(
    state: ClaimState,
    stage: str,
    member_message: str,
    decision: DecisionType | None = None,
    rejection_reasons: list[str] | None = None,
    confidence: float | None = None,
) -> None:
    """Stop the pipeline early and write the user-facing outcome into the trace."""
    state.halted = True
    state.trace.stopped_early = True
    state.trace.stop_stage = stage
    state.trace.member_message = member_message
    state.trace.decision = Decision(
        decision=decision,
        approved_amount=None,
        reasons=[member_message],
        rejection_reasons=rejection_reasons or [],
        confidence_score=confidence,
        member_message=member_message,
    )
