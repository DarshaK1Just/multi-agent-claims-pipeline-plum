"""Confidence is COMPUTED, not an LLM guess.

It is a multiplicative function of pipeline health and extraction quality, so it
mechanically drops when a component is skipped (TC011) and stays high on a clean
full-pipeline run (TC004 > 0.85, TC012 > 0.90). Every factor is recorded so the
score is auditable.
"""
from __future__ import annotations

from claims.graph.state import ClaimState
from claims.models import ConfidenceComponent, ConfidenceReport

_CEILING = 0.97          # we never claim 1.00 confidence
_DEGRADED_FACTOR = 0.6   # each skipped component multiplies confidence down


def compute_confidence(state: ClaimState) -> ConfidenceReport:
    comps: list[ConfidenceComponent] = []

    comps.append(ConfidenceComponent(name="base_ceiling", value=_CEILING,
                                     reason="Maximum confidence the system will assert."))

    # extraction quality
    if state.extracted:
        ext_q = round(sum(d.field_confidence for d in state.extracted) / len(state.extracted), 3)
        reason = f"Mean field confidence across {len(state.extracted)} document(s)."
    else:
        ext_q = 0.5
        reason = "No documents successfully extracted; using a low default."
    comps.append(ConfidenceComponent(name="extraction_quality", value=ext_q, reason=reason))

    # pipeline health
    n_degraded = len(set(state.degraded_steps))
    health = _DEGRADED_FACTOR ** n_degraded
    comps.append(ConfidenceComponent(
        name="component_health", value=round(health, 3),
        reason=(f"{n_degraded} component(s) degraded/skipped: {sorted(set(state.degraded_steps))}"
                if n_degraded else "All components healthy.")))

    # quality-flag penalty
    flagged = [d.file_id for d in state.extracted if d.flags]
    consistency = 0.9 if flagged else 1.0
    comps.append(ConfidenceComponent(
        name="document_flags", value=consistency,
        reason=(f"Quality flags on {flagged}" if flagged else "No document quality flags.")))

    score = _CEILING * ext_q * health * consistency
    score = round(max(0.0, min(1.0, score)), 3)

    recommend = n_degraded > 0 or score < 0.5
    rationale = " × ".join(f"{c.name}={c.value}" for c in comps) + f" = {score}"
    return ConfidenceReport(components=comps, final_score=score,
                            recommend_manual_review=recommend, rationale=rationale)
