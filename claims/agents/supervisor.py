"""SupervisorAgent — the orchestrator.

This is the LangGraph *supervisor* multi-agent pattern: a central agent that owns
routing. It sits at the hub of the graph — every worker returns to it, and it
decides which specialist to delegate to next, or to stop.

Why the routing is a deterministic policy (not a free-form LLM choice):
  * Correctness & auditability — an insurance pipeline must run its policy and
    money checks in a fixed, reproducible order; a stochastic router could skip
    adjudication or re-order discount/co-pay. The supervisor therefore enforces a
    fixed delegation policy and records every hand-off.
  * It still *reasons*: it emits a structured orchestration plan and a per-hand-off
    delegation log into the trace, and (when LLM reasoning is enabled) a
    natural-language plan rationale via the supervisor prompt.

Flow:  START → supervisor → {worker} → supervisor → … → END
"""
from __future__ import annotations

from pydantic import BaseModel

from claims.config import get_settings
from claims.graph.state import ClaimState
from claims.llm import get_llm
from claims.llm.prompts import supervisor_prompt
from claims.models import StepRecord, StepStatus

STEP = "orchestration"
WORKERS = ["intake", "document_verification", "extraction", "adjudication", "fraud", "decision"]
DONE = "DONE"


class _Plan(BaseModel):  # tiny schema for the optional LLM plan-narrative call
    next: str = ""
    rationale: str = ""


def _decide(state: ClaimState) -> str:
    """Deterministic delegation policy (the safety rail)."""
    if state.halted:
        return DONE
    done = {s.step for s in state.trace.steps if s.step in WORKERS}
    for w in WORKERS:
        if w not in done:
            return w
    return DONE


def supervisor_node(state: ClaimState) -> dict:
    # find (or create) the single orchestration step that logs the whole plan
    orch = next((s for s in state.trace.steps if s.step == STEP), None)
    first = orch is None
    if first:
        orch = StepRecord(step=STEP, status=StepStatus.PASS,
                          summary="Orchestrating the 6-agent pipeline.",
                          outputs={"planned_route": WORKERS,
                                   "policy": "fixed order; stop on gate/eligibility failure; "
                                             "never auto-reject fraud; never let an LLM compute money.",
                                   "delegations": []})
        state.trace.add_step(orch)

    nxt = _decide(state)

    # what just finished (for the delegation log)
    done_workers = [s for s in state.trace.steps if s.step in WORKERS]
    last = done_workers[-1] if done_workers else None
    frm = f"{last.step}[{last.status.value}]" if last else "start"
    rationale = (f"All agents complete — finalising." if nxt == DONE and not state.halted
                 else f"Pipeline halted at {state.trace.stop_stage}; routing to finish." if nxt == DONE
                 else f"{frm} done → delegating to {nxt}.")

    # optional: enrich the FIRST hand-off with an LLM plan narrative (advisory)
    s = get_settings()
    if first and s.llm_reasoning_enabled and get_llm().enabled:
        ctx = {"category": state.submission.claim_category, "member": state.submission.member_id,
               "documents": len(state.submission.documents), "next": nxt}
        plan, refs = get_llm().structured(supervisor_prompt(ctx), _Plan, purpose="supervisor_plan")
        orch.llm_calls.extend(refs)
        if plan and plan.rationale:
            orch.outputs["plan_rationale"] = plan.rationale

    orch.outputs["delegations"].append({"from": frm, "to": nxt, "why": rationale})
    orch.summary = f"Delegated across {len([d for d in orch.outputs['delegations']])} hand-off(s); " \
                   f"route: {' → '.join(d['to'] for d in orch.outputs['delegations'])}."
    return {"trace": state.trace, "next_step": nxt}


def route(state: ClaimState) -> str:
    """Conditional-edge selector consumed by the graph."""
    return state.next_step or DONE
