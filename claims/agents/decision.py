"""DecisionAgent — finalise the verdict from accumulated signals + confidence.

Mapping rules:
  * policy REJECTED              -> stays REJECTED.
  * APPROVED/PARTIAL + a CRITICAL fraud signal, or fraud_score >= threshold, or
    amount > auto_manual_review_above  -> MANUAL_REVIEW (never auto-reject fraud).
  * any degraded component       -> keep the decision, but recommend manual review
    and lower confidence (TC011 -> APPROVED + note, not flipped to MANUAL_REVIEW).
"""
from __future__ import annotations

from claims.agents._util import attach_reasoning
from claims.agents.confidence import compute_confidence
from claims.graph.state import ClaimState
from claims.llm.prompts import decision_message_prompt
from claims.models import (
    CheckResult,
    Decision,
    DecisionType,
    SignalSeverity,
    StepRecord,
    StepStatus,
)
from claims.resilience import StepResult, resilient_step

STEP = "decision"


def _core(state: ClaimState) -> StepResult:
    pol = state.policy
    sub = state.submission
    checks: list[CheckResult] = []

    report = compute_confidence(state)
    state.trace.confidence = report

    decision: Decision = state.trace.decision or Decision(
        decision=DecisionType.MANUAL_REVIEW,
        reasons=["No adjudication result available; routing to manual review."],
        recommend_manual_review=True)

    signals = state.trace.signals
    critical = [s for s in signals if s.severity == SignalSeverity.CRITICAL]
    ft = pol.fraud_thresholds
    score_threshold = float(ft.get("fraud_score_manual_review_threshold", 1.0))
    auto_mr_above = float(ft.get("auto_manual_review_above", 1e12))
    fraud_score = next((st.outputs.get("fraud_score", 0.0)
                        for st in state.trace.steps if st.step == "fraud"), 0.0)

    fraud_trigger = bool(critical) or fraud_score >= score_threshold
    high_value_trigger = sub.claimed_amount > auto_mr_above

    overridden = False
    if decision.decision in (DecisionType.APPROVED, DecisionType.PARTIAL) and (
        fraud_trigger or high_value_trigger
    ):
        triggers = [s.code for s in critical]
        if fraud_score >= score_threshold:
            triggers.append(f"fraud_score>={score_threshold}")
        if high_value_trigger:
            triggers.append("amount>auto_manual_review_above")
        provisional = decision.approved_amount
        decision = Decision(
            decision=DecisionType.MANUAL_REVIEW, approved_amount=None,
            currency=decision.currency,
            reasons=[f"Routed to manual review due to: {', '.join(triggers)}."]
                    + [s.message for s in critical],
            line_items=decision.line_items, money_breakdown=decision.money_breakdown,
            recommend_manual_review=True)
        overridden = True
    checks.append(CheckResult(
        name="fraud_override", passed=True,
        detail=(f"Overridden to MANUAL_REVIEW (triggers: {[s.code for s in critical]})"
                if overridden else "No manual-review override triggered.")))

    # degradation note (does NOT flip the decision unless it was already manual)
    if state.degraded_steps and decision.decision != DecisionType.MANUAL_REVIEW:
        decision.recommend_manual_review = True
        note = (f"Manual review recommended: processing was incomplete — component(s) "
                f"{sorted(set(state.degraded_steps))} failed and were skipped. "
                f"Confidence reduced accordingly.")
        decision.reasons.append(note)
    checks.append(CheckResult(
        name="degradation_handling",
        passed=True,
        detail=(f"Degraded components: {sorted(set(state.degraded_steps))}; recommend_manual_review="
                f"{decision.recommend_manual_review}" if state.degraded_steps
                else "No degradation.")))

    decision.confidence_score = report.final_score
    if report.recommend_manual_review:
        decision.recommend_manual_review = True

    decision.member_message = _member_message(state, decision)
    state.trace.decision = decision
    state.trace.member_message = decision.member_message

    rec = StepRecord(
        step=STEP, status=StepStatus.PASS,
        summary=f"Final decision {decision.decision.value if decision.decision else 'NONE'} "
                f"@ confidence {report.final_score}.",
        checks=checks, confidence_delta=report.final_score,
        outputs={"decision": decision.decision.value if decision.decision else None,
                 "approved_amount": decision.approved_amount,
                 "confidence": report.final_score,
                 "recommend_manual_review": decision.recommend_manual_review})
    return StepResult(record=rec, halt=False)


def _money_line(state: ClaimState) -> str:
    mb = state.trace.money_breakdown
    if not mb or not mb.steps:
        return ""
    return " Breakdown: " + " → ".join(
        f"{s.label} ({s.formula}) = ₹{s.amount_after:,.0f}" for s in mb.steps) + "."


def _member_message(state: ClaimState, d: Decision) -> str:
    sub = state.submission
    if d.decision == DecisionType.APPROVED:
        msg = f"Your claim has been APPROVED for ₹{d.approved_amount:,.0f}."
        if d.reasons:
            msg += " " + " ".join(d.reasons)
        return msg + _money_line(state)
    if d.decision == DecisionType.PARTIAL:
        approved = [li for li in d.line_items if li.status == "APPROVED"]
        rejected = [li for li in d.line_items if li.status == "REJECTED"]
        parts = [f"Your claim has been PARTIALLY APPROVED for ₹{d.approved_amount:,.0f} "
                 f"of ₹{sub.claimed_amount:,.0f} claimed."]
        if approved:
            parts.append("Approved: " + "; ".join(f"{li.description} ₹{li.approved_amount:,.0f}"
                                                   for li in approved) + ".")
        if rejected:
            parts.append("Rejected: " + "; ".join(f"{li.description} ₹{li.claimed_amount:,.0f} — {li.reason}"
                                                   for li in rejected) + ".")
        return " ".join(parts) + _money_line(state)
    if d.decision == DecisionType.MANUAL_REVIEW:
        return ("Your claim has been routed to MANUAL REVIEW by our team. "
                + " ".join(d.reasons))
    if d.decision == DecisionType.REJECTED:
        return state.trace.member_message or " ".join(d.reasons)
    return state.trace.member_message or "Claim processed."


def decision_node(state: ClaimState) -> dict:
    sim = (sub := state.submission).simulate_component_failure and sub.simulate_failure_stage == STEP
    res = resilient_step(STEP, sim, lambda: _core(state))
    # Optional empathetic NLG of the member message (advisory; the deterministic
    # member_message remains the audited source of truth and is unchanged).
    d = state.trace.decision
    attach_reasoning(res.record, decision_message_prompt,
                     {"decision": (d.decision.value if d and d.decision else None),
                      "approved_amount": (d.approved_amount if d else None),
                      "member_message": state.trace.member_message}, "decision_message")
    state.trace.add_step(res.record)
    if res.degraded:
        state.degraded_steps.append(STEP)
        # ensure we still emit *something* coherent
        if state.trace.confidence is None:
            state.trace.confidence = compute_confidence(state)
    return {"trace": state.trace, "degraded_steps": state.degraded_steps}
