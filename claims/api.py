"""FastAPI surface. Auto-generated OpenAPI doubles as the component contract."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from claims import store
from claims.config import get_settings
from claims.llm import get_llm
from claims.models import ClaimSubmission, DecisionTrace
from claims.policy import get_policy
from claims.runner import process_claim
from claims.testcases import get_case, load_test_cases, submission_from_case

app = FastAPI(
    title="Plum Claims Processing API",
    version="1.0.0",
    description="Multi-agent, fully-traceable health-insurance claims adjudication.",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _startup() -> None:
    store.init_db()


@app.get("/health")
def health() -> dict:
    s = get_settings()
    return {
        "status": "ok",
        "llm_enabled": s.llm_enabled,
        "text_models": s.text_model_chain,
        "vision_models": s.vision_model_chain,
        "policy": get_policy().version,
    }


@app.post("/claims", response_model=DecisionTrace)
def submit_claim(submission: ClaimSubmission) -> DecisionTrace:
    trace = process_claim(submission)
    store.save_claim(submission.model_dump(), trace)
    return trace


@app.get("/claims")
def list_claims(limit: int = 100) -> list[dict]:
    return store.list_claims(limit)


@app.get("/claims/{claim_id}", response_model=DecisionTrace)
def get_claim(claim_id: str) -> DecisionTrace:
    t = store.get_trace(claim_id)
    if not t:
        raise HTTPException(404, f"Claim {claim_id} not found")
    return DecisionTrace.model_validate(t)


@app.get("/policy")
def policy_summary() -> dict:
    p = get_policy()
    return {
        "policy_id": p.policy_id, "version": p.version, "active": p.is_active,
        "coverage": p.coverage, "categories": list(p.raw.get("opd_categories", {}).keys()),
        "network_hospitals": p.network_hospitals,
        "document_requirements": p.raw.get("document_requirements", {}),
        "members": [m.model_dump() for m in p._members.values()],
    }


@app.get("/testcases")
def test_cases() -> list[dict]:
    return [{"case_id": c["case_id"], "case_name": c["case_name"],
             "description": c["description"], "expected": c.get("expected", {})}
            for c in load_test_cases()]


@app.post("/testcases/{case_id}/run", response_model=DecisionTrace)
def run_test_case(case_id: str) -> DecisionTrace:
    case = get_case(case_id)
    if not case:
        raise HTTPException(404, f"Test case {case_id} not found")
    trace = process_claim(submission_from_case(case), claim_id=case_id)
    store.save_claim(case["input"], trace)
    return trace
