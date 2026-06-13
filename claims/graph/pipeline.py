"""The LangGraph state machine — supervisor / multi-agent architecture.

A central **supervisor** (orchestrator) owns routing. Every worker returns to the
supervisor, which inspects the shared state and delegates to the next specialist
or finishes. Routing follows a fixed, audited delegation policy (correctness), and
the supervisor records the plan and every hand-off in the trace.

        ┌──────────────────────────────────────────────┐
        │                 supervisor                    │◀───────────┐
        └───┬───────────────────────────────────────────┘            │
   delegates│ (intake → doc_verify → extraction →                    │ returns
            ▼  adjudication → fraud → decision, or DONE)              │
   intake · document_verification · extraction · adjudication ········┘
            · fraud · decision                              → (DONE) → END
"""
from __future__ import annotations

from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from claims.agents import (
    adjudication_node,
    decision_node,
    document_verification_node,
    extraction_node,
    fraud_node,
    intake_node,
)
from claims.agents.supervisor import DONE, WORKERS, route, supervisor_node
from claims.graph.state import ClaimState

_NODES = {
    "intake": intake_node,
    "document_verification": document_verification_node,
    "extraction": extraction_node,
    "adjudication": adjudication_node,
    "fraud": fraud_node,
    "decision": decision_node,
}


def build_graph():
    g = StateGraph(ClaimState)

    g.add_node("supervisor", supervisor_node)
    for name, fn in _NODES.items():
        g.add_node(name, fn)

    g.add_edge(START, "supervisor")
    # supervisor delegates to a worker, or finishes
    g.add_conditional_edges("supervisor", route,
                            {**{w: w for w in WORKERS}, DONE: END})
    # every worker reports back to the supervisor
    for name in _NODES:
        g.add_edge(name, "supervisor")

    return g.compile()


@lru_cache
def get_compiled_graph():
    return build_graph()
