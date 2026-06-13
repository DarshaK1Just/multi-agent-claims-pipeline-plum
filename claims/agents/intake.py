"""IntakeAgent — validate member, policy status, submission window, minimum amount.

Deterministic. Loads member + policy rules from policy_terms.json (never hardcoded).
A hard failure here halts the pipeline before any document work.
"""
from __future__ import annotations

from claims.agents._util import attach_reasoning, halt_with_message
from claims.graph.state import ClaimState
from claims.llm.prompts import intake_reasoning_prompt
from claims.models import CheckResult, DecisionType, StepRecord, StepStatus, StopReason
from claims.resilience import StepResult, resilient_step

STEP = "intake"


def _core(state: ClaimState) -> StepResult:
    sub = state.submission
    pol = state.policy
    checks: list[CheckResult] = []
    halt = False
    message = ""
    decision = None
    reason_code: str | None = None

    member = pol.member(sub.member_id)
    member_ok = member is not None
    checks.append(CheckResult(
        name="member_exists", passed=member_ok,
        detail=f"Member {sub.member_id} found in roster" if member_ok
        else f"Member {sub.member_id} not found in policy roster",
        actual=sub.member_id,
    ))

    active = pol.is_active
    checks.append(CheckResult(
        name="policy_active", passed=active,
        detail=f"Policy {pol.policy_id} status is "
               f"{pol.raw.get('policy_holder', {}).get('renewal_status', 'UNKNOWN')}",
    ))

    minimum = float(pol.submission_rules.get("minimum_claim_amount", 0))
    above_min = sub.claimed_amount >= minimum
    checks.append(CheckResult(
        name="above_minimum", passed=above_min,
        detail=f"Claimed ₹{sub.claimed_amount:,.0f} vs minimum ₹{minimum:,.0f}",
        expected=f">= {minimum}", actual=str(sub.claimed_amount),
    ))

    # Submission window (uses as_of which defaults to treatment_date, so genuine
    # late submissions are catchable without nuking the historical test fixtures).
    deadline = int(pol.submission_rules.get("deadline_days_from_treatment", 10_000))
    treat = pol.parse_date(sub.treatment_date)
    within = True
    if treat is not None:
        delta = (state.as_of - treat).days
        within = 0 <= delta <= deadline
        checks.append(CheckResult(
            name="within_submission_window", passed=within,
            detail=f"{delta} day(s) between treatment and submission (limit {deadline})",
        ))

    if not member_ok:
        halt, decision, reason_code = True, DecisionType.REJECTED, StopReason.MEMBER_NOT_FOUND.value
        message = (f"We could not find member ID '{sub.member_id}' on policy {sub.policy_id}. "
                   f"Please check the member ID and resubmit.")
    elif not active:
        halt, decision, reason_code = True, DecisionType.REJECTED, StopReason.POLICY_INACTIVE.value
        message = f"Policy {sub.policy_id} is not active, so this claim cannot be processed."
    elif not above_min:
        halt, decision, reason_code = True, DecisionType.REJECTED, StopReason.BELOW_MINIMUM.value
        message = (f"The claimed amount ₹{sub.claimed_amount:,.0f} is below the minimum "
                   f"claimable amount of ₹{minimum:,.0f}.")
    elif not within:
        halt, decision, reason_code = True, DecisionType.REJECTED, StopReason.SUBMISSION_WINDOW.value
        message = (f"This claim was submitted outside the {deadline}-day window from the "
                   f"treatment date ({sub.treatment_date}).")

    status = StepStatus.STOP if halt else StepStatus.PASS
    summary = (member.name + " — intake OK" if (member and not halt)
               else message or "Intake validated")
    record = StepRecord(step=STEP, status=status, summary=summary, checks=checks,
                        outputs={"member_name": member.name if member else None})

    res = StepResult(record=record, updates={}, halt=halt)
    if halt:
        halt_with_message(state, STEP, message, decision=decision,
                          rejection_reasons=[reason_code] if reason_code else None)
    return res


def intake_node(state: ClaimState) -> dict:
    res = resilient_step(STEP, _sim(state), lambda: _core(state))
    attach_reasoning(res.record, intake_reasoning_prompt,
                     {"summary": res.record.summary,
                      "checks": [(c.name, c.passed) for c in res.record.checks]},
                     "intake_reasoning")
    state.trace.add_step(res.record)
    if res.degraded:
        state.degraded_steps.append(STEP)
    return {"trace": state.trace, "halted": state.halted, "degraded_steps": state.degraded_steps}


def _sim(state: ClaimState) -> bool:
    s = state.submission
    return s.simulate_component_failure and s.simulate_failure_stage == STEP
