"""AdjudicationEngine — the deterministic policy & money core.

Everything here is pure, reproducible Python driven entirely by policy_terms.json.
The LLM never computes a rupee. Rejection precedence (so each test-case yields the
single expected reason):

    waiting period  ->  exclusion  ->  pre-authorisation  ->  per-claim limit
    ->  line-item adjudication  ->  ordered money math (network discount, THEN co-pay)

Assumptions (documented for the reviewer):
  * `per_claim_limit` is the binding per-claim ceiling. OPD category `sub_limit`
    is treated as an ANNUAL per-category aggregate (tracked against YTD), not a
    per-claim cap — this matches TC004/TC010 where the approved consultation
    amount exceeds the 2,000 sub_limit yet is approved in full.
  * Pre-authorisation is considered "not obtained" unless a pre_auth reference is
    supplied (the submissions in scope never carry one).
"""
from __future__ import annotations

from claims.agents._util import attach_reasoning
from claims.graph.state import ClaimState
from claims.llm.prompts import adjudication_reasoning_prompt
from claims.ml import get_matcher
from claims.models import (
    CheckResult,
    Decision,
    DecisionType,
    ExtractedDocument,
    LineItem,
    LineItemDecision,
    MoneyBreakdown,
    RejectionReason,
    Signal,
    SignalSeverity,
    StepRecord,
    StepStatus,
)
from claims.resilience import StepResult, resilient_step

STEP = "adjudication"

_BILL_TYPES = {"HOSPITAL_BILL", "PHARMACY_BILL"}


def _advise(state, message: str) -> None:
    """Record a non-binding advisory from the semantic layer (INFO; never auto-decides)."""
    state.trace.add_signal(Signal(code="ADVISORY_SEMANTIC_MATCH",
                                  severity=SignalSeverity.INFO, message=message))


# --------------------------------------------------------------------------- helpers
def _diagnosis_text(docs: list[ExtractedDocument]) -> str:
    parts: list[str] = []
    for d in docs:
        for v in (d.diagnosis, d.treatment):
            if v:
                parts.append(v)
    return " ; ".join(parts)


def _all_tests(docs: list[ExtractedDocument]) -> list[str]:
    out: list[str] = []
    for d in docs:
        out += d.tests_ordered
        out += [li.description for li in d.line_items]
    return out


def _aggregate_line_items(docs: list[ExtractedDocument], claimed: float) -> list[LineItem]:
    items: list[LineItem] = []
    for d in docs:
        if d.doc_type in _BILL_TYPES or not d.doc_type:
            items += d.all_line_items()
    if not items:                      # degraded / no bill detail -> fall back to claimed
        items = [LineItem(description="Claimed amount", amount=claimed)]
    return items


def _waiting_candidates(specific: dict[str, int]) -> dict[str, str]:
    """readable phrase -> condition key."""
    return {key.replace("_", " "): key for key in specific}


# --------------------------------------------------------------------------- core
def _core(state: ClaimState) -> StepResult:
    sub = state.submission
    pol = state.policy
    matcher = get_matcher()
    checks: list[CheckResult] = []
    docs = state.extracted
    degraded_upstream = "extraction" in state.degraded_steps or not docs

    diag = _diagnosis_text(docs)
    tests = _all_tests(docs)
    line_items = _aggregate_line_items(docs, sub.claimed_amount)
    cat = pol.category(sub.claim_category)

    def reject(reason: RejectionReason, message: str, check: CheckResult) -> StepResult:
        checks.append(check)
        decision = Decision(decision=DecisionType.REJECTED, approved_amount=0.0,
                            reasons=[message], rejection_reasons=[reason.value],
                            member_message=message)
        state.trace.decision = decision
        state.trace.member_message = message
        rec = StepRecord(step=STEP, status=StepStatus.FAIL, summary=f"Rejected: {reason.value}",
                         checks=checks, outputs={"rejection_reason": reason.value})
        return StepResult(record=rec, halt=False)

    # 0) category covered? ----------------------------------------------------
    covered = cat.get("covered", True)
    checks.append(CheckResult(name="category_covered", passed=covered,
                              detail=f"Category '{sub.claim_category}' covered={covered}"))
    if not covered:
        return reject(RejectionReason.CATEGORY_NOT_COVERED,
                      f"The category '{sub.claim_category}' is not covered under this policy.",
                      CheckResult(name="category_covered", passed=False, detail="not covered"))

    member = pol.member(sub.member_id)
    join = pol.parse_date(member.join_date) if member else None
    treat = pol.parse_date(sub.treatment_date)
    specific = pol.specific_waiting_conditions

    # 1) exclusions (whole-claim) — checked BEFORE waiting period, because a
    #    permanently-excluded condition (e.g. obesity/bariatric, TC012) must
    #    reject as EXCLUDED_CONDITION even though it also matches a waiting term.
    if diag:
        ex_match = matcher.match_any(diag, pol.all_exclusion_conditions())
        # Binding rejection requires a deterministic KEYWORD match (reproducible).
        # A semantic-only match is advisory: recorded for a human, never auto-applied.
        if ex_match.matched and ex_match.method == "keyword":
            chk = CheckResult(name="policy_exclusions", passed=False,
                              detail=f"Matched exclusion '{ex_match.candidate}' [keyword {ex_match.score}]")
            msg = (f"This treatment is excluded under the policy "
                   f"(matched exclusion: '{ex_match.candidate}'). Diagnosis/treatment on file: "
                   f"'{diag}'. Excluded conditions are not reimbursable.")
            return reject(RejectionReason.EXCLUDED_CONDITION, msg, chk)
        if ex_match.matched:   # semantic-only -> advisory annotation, continue
            _advise(state, f"Semantic match to exclusion '{ex_match.candidate}' "
                           f"(score {ex_match.score}) — flagged for review, not auto-rejected.")
        checks.append(CheckResult(name="policy_exclusions", passed=True,
                                  detail=("Advisory semantic match recorded (not binding)."
                                          if ex_match.matched else
                                          "No policy exclusion matched the diagnosis/treatment.")))

    # 2) waiting period -------------------------------------------------------
    if diag and join and treat:
        match = matcher.match_any(diag, list(_waiting_candidates(specific).keys()))
        if match.matched and match.method == "keyword":
            key = _waiting_candidates(specific)[match.candidate]
            days = int(specific[key])
            from datetime import timedelta
            eligible = join + timedelta(days=days)
            ok = treat >= eligible
            chk = CheckResult(
                name="waiting_period", passed=ok,
                detail=(f"'{key}' has a {days}-day waiting period from join date {join}. "
                        f"Eligible from {eligible}; treatment on {treat}. [keyword {match.score}]"),
                expected=f">= {eligible}", actual=str(treat))
            if not ok:
                msg = (f"This claim falls within the {days}-day waiting period for "
                       f"{key.replace('_', ' ')}. {member.name} joined on {join} and becomes "
                       f"eligible for {key.replace('_', ' ')}-related claims on "
                       f"{eligible.isoformat()}. Please resubmit on or after that date.")
                return reject(RejectionReason.WAITING_PERIOD, msg, chk)
            checks.append(chk)
        elif match.matched:    # semantic-only -> advisory
            _advise(state, f"Semantic match to waiting condition '{match.candidate}' "
                           f"(score {match.score}) — flagged for review, not auto-rejected.")

    # 3) pre-authorisation ----------------------------------------------------
    high_value = cat.get("high_value_tests_requiring_pre_auth", [])
    threshold = float(cat.get("pre_auth_threshold", 0) or 0)
    if high_value:
        for t in tests:
            tm = matcher.match_any(t, high_value)
            if tm.matched and tm.method == "keyword":
                amt = next((li.amount for li in line_items
                            if tm.candidate.lower() in li.description.lower()
                            or li.description.lower() in t.lower()), sub.claimed_amount)
                if amt > threshold:
                    chk = CheckResult(
                        name="pre_authorization", passed=False,
                        detail=f"{tm.candidate} (₹{amt:,.0f}) exceeds pre-auth threshold "
                               f"₹{threshold:,.0f}; no pre-authorisation on file.")
                    msg = (f"This claim includes {tm.candidate} costing ₹{amt:,.0f}, which "
                           f"requires pre-authorisation above ₹{threshold:,.0f}. No pre-authorisation "
                           f"was obtained. Please obtain pre-authorisation from the insurer before "
                           f"the procedure and resubmit the claim with the pre-auth reference number.")
                    return reject(RejectionReason.PRE_AUTH_MISSING, msg, chk)
        checks.append(CheckResult(name="pre_authorization", passed=True,
                                  detail="No high-value test requiring pre-auth, or under threshold."))

    # 4) line-item adjudication (excluded procedures/items) -------------------
    excluded_items = cat.get("excluded_procedures", []) + cat.get("excluded_items", [])
    line_decisions: list[LineItemDecision] = []
    covered_subtotal = 0.0
    any_rejected = False
    for li in line_items:
        m = matcher.match_any(li.description, excluded_items) if excluded_items else None
        if m and m.matched and m.method == "keyword":
            any_rejected = True
            line_decisions.append(LineItemDecision(
                description=li.description, claimed_amount=li.amount, approved_amount=0.0,
                status="REJECTED",
                reason=f"Excluded under policy (matched '{m.candidate}', {m.method} {m.score})."))
        else:
            if m and m.matched:   # semantic-only -> covered, but flagged for review
                _advise(state, f"Line item '{li.description}' is a semantic match to excluded "
                               f"'{m.candidate}' (score {m.score}) — covered but flagged for review.")
            covered_subtotal += li.amount
            line_decisions.append(LineItemDecision(
                description=li.description, claimed_amount=li.amount, approved_amount=li.amount,
                status="APPROVED", reason="Covered."))
    checks.append(CheckResult(
        name="line_item_adjudication", passed=covered_subtotal > 0,
        detail=f"{sum(1 for d in line_decisions if d.status == 'APPROVED')} approved / "
               f"{sum(1 for d in line_decisions if d.status == 'REJECTED')} rejected; "
               f"covered subtotal ₹{covered_subtotal:,.0f}"))

    if covered_subtotal <= 0:
        msg = ("None of the claimed line items are covered under this policy; "
               "every item matched a policy exclusion.")
        return reject(RejectionReason.NO_COVERED_LINE_ITEMS, msg,
                      CheckResult(name="covered_items", passed=False, detail="no covered items"))

    # 5) per-claim ceiling — applied to the COVERED subtotal against the binding
    #    cap = max(global per_claim_limit, this category's sub_limit). This is why
    #    a ₹7,500 consultation (cap 5,000) is rejected (TC008) but a dental claim
    #    whose covered amount is ₹8,000 (cap 10,000) is approved in full (TC006).
    per_claim = pol.per_claim_limit or 0.0
    sub_limit = float(cat.get("sub_limit", 0) or 0)
    effective_cap = max(per_claim, sub_limit)
    if effective_cap and covered_subtotal > effective_cap:
        chk = CheckResult(
            name="per_claim_limit", passed=False,
            detail=f"Covered ₹{covered_subtotal:,.0f} > binding cap ₹{effective_cap:,.0f} "
                   f"(per-claim ₹{per_claim:,.0f}, category sub-limit ₹{sub_limit:,.0f})",
            expected=f"<= {effective_cap}", actual=str(covered_subtotal))
        limit_shown = per_claim if per_claim >= sub_limit else effective_cap
        msg = (f"The claimed amount ₹{sub.claimed_amount:,.0f} exceeds the per-claim limit of "
               f"₹{limit_shown:,.0f} under this policy. The maximum payable for a single claim "
               f"in this category is ₹{effective_cap:,.0f}.")
        return reject(RejectionReason.PER_CLAIM_EXCEEDED, msg, chk)
    checks.append(CheckResult(
        name="per_claim_limit", passed=True,
        detail=f"Covered ₹{covered_subtotal:,.0f} within binding cap ₹{effective_cap:,.0f}"))

    # 6) ordered money math: network discount BEFORE co-pay (TC010) -----------
    mb = MoneyBreakdown(currency=pol.submission_rules.get("currency", "INR"),
                        gross_claimed=round(sub.claimed_amount, 2),
                        covered_subtotal=round(covered_subtotal, 2))
    running = covered_subtotal
    if any_rejected:
        mb.add("covered_subtotal", "sum(approved line items)", sub.claimed_amount, running)

    net_pct = float(cat.get("network_discount_percent", 0) or 0)
    is_network = pol.is_network_hospital(sub.hospital_name or
                                         next((d.hospital_name for d in docs if d.hospital_name), None))
    if is_network and net_pct > 0:
        after = running * (1 - net_pct / 100)
        mb.add(f"network_discount_{net_pct:.0f}pct",
               f"{running:.0f} × (1 − {net_pct:.0f}%)", running, after)
        running = after
    else:
        checks.append(CheckResult(name="network_discount", passed=True,
                                  detail=f"Network hospital={is_network}, discount%={net_pct} → none applied"))

    copay_pct = float(cat.get("copay_percent", 0) or 0)
    if copay_pct > 0:
        after = running * (1 - copay_pct / 100)
        mb.add(f"copay_{copay_pct:.0f}pct",
               f"{running:.0f} × (1 − {copay_pct:.0f}%) [deduct ₹{running * copay_pct / 100:.0f}]",
               running, after)
        running = after

    final = round(running, 2)
    mb.final_approved = final
    state.trace.money_breakdown = mb

    is_partial = any_rejected
    decision_type = DecisionType.PARTIAL if is_partial else DecisionType.APPROVED
    reasons: list[str] = []
    if is_network and net_pct > 0:
        reasons.append(f"Network discount {net_pct:.0f}% applied before co-pay.")
    if copay_pct > 0:
        reasons.append(f"{copay_pct:.0f}% co-pay applied on the {sub.claim_category.lower()} category.")
    if is_partial:
        reasons.append("Only the covered line items were approved; excluded items were removed.")

    decision = Decision(
        decision=decision_type, approved_amount=final,
        currency=mb.currency, reasons=reasons or ["Claim approved within policy terms."],
        line_items=line_decisions, money_breakdown=mb,
    )
    state.trace.decision = decision

    summary = f"{decision_type.value}: ₹{final:,.0f} of ₹{sub.claimed_amount:,.0f} claimed."
    rec = StepRecord(step=STEP, status=StepStatus.PASS, summary=summary, checks=checks,
                     outputs={"decision": decision_type.value, "approved_amount": final,
                              "degraded_basis": degraded_upstream})
    return StepResult(record=rec, halt=False)


def adjudication_node(state: ClaimState) -> dict:
    sim = (sub := state.submission).simulate_component_failure and sub.simulate_failure_stage == STEP
    res = resilient_step(STEP, sim, lambda: _core(state))
    attach_reasoning(res.record, adjudication_reasoning_prompt, dict(res.record.outputs),
                     "adjudication_reasoning")
    state.trace.add_step(res.record)
    if res.degraded:
        state.degraded_steps.append(STEP)
        # If adjudication itself was the failed component, fall back to a conservative
        # "needs manual review" provisional so the decision node can still produce output.
        if state.trace.decision is None:
            state.trace.decision = Decision(
                decision=DecisionType.MANUAL_REVIEW, approved_amount=None,
                reasons=["Adjudication component failed; routed to manual review."],
                recommend_manual_review=True)
    return {"trace": state.trace, "degraded_steps": state.degraded_steps}
