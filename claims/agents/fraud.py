"""FraudAgent — emit signals, never decide (TC009).

Signals are raised here; the DecisionAgent maps them to MANUAL_REVIEW. Fraud is
never an auto-rejection — suspicious patterns route to a human.
"""
from __future__ import annotations

from collections import Counter

from claims.agents._util import attach_reasoning
from claims.graph.state import ClaimState
from claims.llm.prompts import fraud_reasoning_prompt
from claims.models import CheckResult, Signal, SignalSeverity, StepRecord, StepStatus
from claims.resilience import StepResult, resilient_step

STEP = "fraud"


def _month(d: str | None) -> str | None:
    return d[:7] if d and len(d) >= 7 else None


def _core(state: ClaimState) -> StepResult:
    sub = state.submission
    pol = state.policy
    ft = pol.fraud_thresholds
    checks: list[CheckResult] = []
    signals: list[Signal] = []

    hist = sub.claims_history or []
    same_day_limit = int(ft.get("same_day_claims_limit", 10_000))
    monthly_limit = int(ft.get("monthly_claims_limit", 10_000))
    high_value = float(ft.get("high_value_claim_threshold", 1e12))
    auto_mr_above = float(ft.get("auto_manual_review_above", 1e12))

    # same-day pattern (history + this claim)
    same_day = sum(1 for c in hist if c.get("date") == sub.treatment_date) + 1
    if same_day > same_day_limit:
        providers = [c.get("provider") for c in hist if c.get("date") == sub.treatment_date]
        signals.append(Signal(
            code="SAME_DAY_CLAIMS", severity=SignalSeverity.CRITICAL,
            message=(f"{same_day} claims on {sub.treatment_date} (limit {same_day_limit}); "
                     f"providers: {', '.join(p for p in providers if p)} + current."),
            data={"count": same_day, "limit": same_day_limit, "providers": providers}))
    checks.append(CheckResult(name="same_day_claims", passed=same_day <= same_day_limit,
                              detail=f"{same_day} same-day claim(s) vs limit {same_day_limit}"))

    # monthly pattern
    this_month = _month(sub.treatment_date)
    monthly = sum(1 for c in hist if _month(c.get("date")) == this_month) + 1
    if this_month and monthly > monthly_limit:
        signals.append(Signal(
            code="MONTHLY_CLAIMS", severity=SignalSeverity.WARNING,
            message=f"{monthly} claims in {this_month} (limit {monthly_limit}).",
            data={"count": monthly, "limit": monthly_limit}))
    checks.append(CheckResult(name="monthly_claims", passed=monthly <= monthly_limit,
                              detail=f"{monthly} claim(s) this month vs limit {monthly_limit}"))

    # high value
    if sub.claimed_amount > high_value:
        sev = SignalSeverity.CRITICAL if sub.claimed_amount > auto_mr_above else SignalSeverity.WARNING
        signals.append(Signal(
            code="HIGH_VALUE_CLAIM", severity=sev,
            message=f"Claimed ₹{sub.claimed_amount:,.0f} exceeds high-value threshold ₹{high_value:,.0f}.",
            data={"claimed": sub.claimed_amount, "threshold": high_value,
                  "auto_manual_review_above": auto_mr_above}))
    checks.append(CheckResult(name="high_value", passed=sub.claimed_amount <= high_value,
                              detail=f"Claimed ₹{sub.claimed_amount:,.0f} vs threshold ₹{high_value:,.0f}"))

    # document alteration flags surfaced from extraction
    altered = [d.file_id for d in state.extracted if "DOCUMENT_ALTERATION" in d.flags]
    if altered:
        signals.append(Signal(
            code="DOCUMENT_ALTERATION", severity=SignalSeverity.WARNING,
            message=f"Possible alteration flagged on document(s): {', '.join(altered)}.",
            data={"files": altered}))

    # crude fraud score for the threshold rule
    weight = {SignalSeverity.CRITICAL: 0.5, SignalSeverity.WARNING: 0.25, SignalSeverity.INFO: 0.05}
    score = min(1.0, sum(weight[s.severity] for s in signals))

    for s in signals:
        state.trace.add_signal(s)

    sev_counts = Counter(s.severity.value for s in signals)
    rec = StepRecord(
        step=STEP, status=StepStatus.PASS,
        summary=(f"{len(signals)} fraud signal(s) raised ({dict(sev_counts)}); score {score:.2f}."
                 if signals else "No fraud signals."),
        checks=checks,
        outputs={"signals": [s.model_dump() for s in signals], "fraud_score": round(score, 3)})
    return StepResult(record=rec, updates={}, halt=False)


def fraud_node(state: ClaimState) -> dict:
    sim = (sub := state.submission).simulate_component_failure and sub.simulate_failure_stage == STEP
    res = resilient_step(STEP, sim, lambda: _core(state))
    attach_reasoning(res.record, fraud_reasoning_prompt,
                     {"signals": res.record.outputs.get("signals", []),
                      "fraud_score": res.record.outputs.get("fraud_score", 0.0)},
                     "fraud_reasoning")
    state.trace.add_step(res.record)
    if res.degraded:
        state.degraded_steps.append(STEP)
    return {"trace": state.trace, "degraded_steps": state.degraded_steps}
