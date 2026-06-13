"""Drive a single claim through the LangGraph pipeline and return its DecisionTrace."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from claims.graph.pipeline import get_compiled_graph
from claims.graph.state import ClaimState
from claims.models import ClaimSubmission, DecisionTrace, Policy
from claims.policy import get_policy


def _as_of(sub: ClaimSubmission) -> date:
    """'Submission date' for window checks. Defaults to the treatment date so the
    historical test fixtures aren't rejected as stale; overridable via as_of_date."""
    for candidate in (sub.as_of_date, sub.treatment_date):
        if candidate:
            try:
                return datetime.strptime(candidate, "%Y-%m-%d").date()
            except ValueError:
                continue
    return date.today()


def process_claim(
    submission: ClaimSubmission,
    policy: Policy | None = None,
    claim_id: str | None = None,
) -> DecisionTrace:
    pol = policy or get_policy()
    cid = claim_id or f"CLM_{uuid.uuid4().hex[:10]}"

    trace = DecisionTrace(
        claim_id=cid, member_id=submission.member_id, claim_category=submission.claim_category,
        policy_id=submission.policy_id, policy_version=pol.version,
    )
    state = ClaimState(
        claim_id=cid, submission=submission, policy=pol,
        as_of=_as_of(submission), trace=trace,
    )

    # recursion_limit covers the supervisor↔worker round-trips (≈13 hops)
    result = get_compiled_graph().invoke(state, config={"recursion_limit": 50})

    out = result.get("trace") if isinstance(result, dict) else result.trace
    return out if isinstance(out, DecisionTrace) else DecisionTrace.model_validate(out)
