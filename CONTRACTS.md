# Component Contracts

Each agent is a graph node: `node(state: ClaimState) -> dict[state updates]`. It
appends exactly one `StepRecord` to the trace and never raises to the caller
(failures become `DEGRADED` steps via `resilient_step`). Contracts below are
precise enough to reimplement any component without reading its code.

The REST surface is additionally documented as live OpenAPI at `/docs`.

---

## SupervisorAgent (Orchestrator) — `claims/agents/supervisor.py`
- **Input:** full `ClaimState`
- **Output:** `{next_step, trace}` — the next worker to delegate to (or `DONE`); records one
  `orchestration` `StepRecord` holding the planned route + per-hand-off delegation log
- **Routing policy:** fixed order intake → document_verification → extraction → adjudication →
  fraud → decision; returns `DONE` when a gate set `halted` or all workers ran; never skips adjudication
- **LLM:** optional plan narrative when `LLM_REASONING_ENABLED=true` (advisory)
- **Errors raised:** none (routing is total)

## IntakeAgent — `claims/agents/intake.py`
- **Input:** `ClaimSubmission`, `Policy`, `as_of: date`
- **Output:** `StepRecord(step="intake")`; on failure sets `halted=True` + a
  `Decision(decision=REJECTED, rejection_reasons=[...])`
- **Checks:** `member_exists`, `policy_active`, `above_minimum`, `within_submission_window`
- **Halts on:** member not found, inactive policy, below minimum, outside window
- **Errors raised:** none (degrades)

## DocumentVerificationAgent — `claims/agents/document_verification.py`
- **Input:** `ClaimSubmission.documents`, `Policy.document_requirements(category)`
- **Output:** `StepRecord(step="document_verification")`; on gate failure
  `halted=True`, `Decision(decision=None)`, specific `member_message`
- **Checks (in order):**
  1. `required_documents_present` → STOP `WRONG_DOCUMENT` (names uploaded + required type)
  2. `required_documents_readable` → STOP `UNREADABLE_DOCUMENT` (names the file, asks re-upload)
  3. `single_patient_identity` → STOP `PATIENT_MISMATCH` (surfaces both names + files)
- **Triage source:** explicit labels → structured `content` → vision LLM (`_Triage` schema)
- **Errors raised:** none (degrades)

## ExtractionAgent — `claims/agents/extraction.py`
- **Input:** `ClaimSubmission.documents`
- **Output:** `extracted: list[ExtractedDocument]` (per-field confidence, quality, flags)
- **Paths:** `content` fast-path (confidence 1.0) | vision LLM (`_VisionExtract`, heuristic
  confidence) | metadata-only fallback
- **Errors raised:** none; a failed vision call yields an `EXTRACTION_FAILED` doc and
  the step continues (TC011 simulates a full failure → empty extraction)

## AdjudicationEngine — `claims/agents/adjudication.py`  *(pure, deterministic)*
- **Input:** `extracted`, `Policy`, `ClaimSubmission`
- **Output:** `Decision` (APPROVED|PARTIAL|REJECTED) + `MoneyBreakdown` +
  `line_items: LineItemDecision[]`; writes `trace.money_breakdown`
- **Rejection reason codes:** `CATEGORY_NOT_COVERED`, `WAITING_PERIOD`,
  `EXCLUDED_CONDITION`, `PRE_AUTH_MISSING`, `PER_CLAIM_EXCEEDED`, `NO_COVERED_LINE_ITEMS`
- **Money order (guaranteed):** covered subtotal → network discount → co-pay
- **Errors raised:** none; if it is the failed component, sets a `MANUAL_REVIEW` provisional

## FraudAgent — `claims/agents/fraud.py`  *(deterministic, emits only)*
- **Input:** `ClaimSubmission.claims_history`, `Policy.fraud_thresholds`, `extracted` flags
- **Output:** `Signal[]` appended to trace + `fraud_score` in step outputs
- **Signal codes:** `SAME_DAY_CLAIMS` (CRITICAL), `MONTHLY_CLAIMS`, `HIGH_VALUE_CLAIM`,
  `DOCUMENT_ALTERATION`
- **Never** decides or rejects.

## DecisionAgent — `claims/agents/decision.py`  *(deterministic)*
- **Input:** `trace.decision` (draft), `trace.signals`, `ConfidenceReport`
- **Output:** final `Decision` (sets `confidence_score`, `member_message`,
  `recommend_manual_review`); writes `trace.confidence`
- **Rules:** APPROVED/PARTIAL + CRITICAL signal (or score≥threshold, or amount>auto-MR)
  → `MANUAL_REVIEW`; policy `REJECTED` stays rejected; any degraded component →
  keep decision + recommend manual review + lower confidence (does **not** flip to MR)

## ConfidenceModel — `claims/agents/confidence.py`
- **Input:** `ClaimState` (extracted docs, degraded steps)
- **Output:** `ConfidenceReport(components, final_score, recommend_manual_review, rationale)`
- **Formula:** `0.97 × extraction_quality × 0.6^(#degraded) × flag_penalty`

---

## REST API — `claims/api.py`
| Method & path | Input | Output | Errors |
|---|---|---|---|
| `GET /health` | — | status, model chains, policy version | — |
| `POST /claims` | `ClaimSubmission` | `DecisionTrace` | 422 on bad body |
| `GET /claims` | `?limit` | list of claim summaries | — |
| `GET /claims/{id}` | — | `DecisionTrace` | 404 if unknown |
| `GET /policy` | — | policy summary + members | — |
| `GET /testcases` | — | the 12 cases + expected | — |
| `POST /testcases/{id}/run` | — | `DecisionTrace` | 404 if unknown |
