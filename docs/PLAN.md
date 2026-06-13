# Plum AI Engineer Assignment — Elite Execution Plan

**Health Insurance Claims Processing System**
Author plan • Target: top-decile submission across all five rubric dimensions + the multi-agent bonus.

---

## 0. TL;DR — The Decision in One Page

Build a **deterministic state-machine pipeline whose nodes are specialized "agents,"** where every node writes a structured step into a single first-class **DecisionTrace** object. LLMs do *only* the judgment work (document classification, vision extraction, cross-document identity checks). All money math, policy rules, waiting periods, exclusions, and fraud thresholds are **pure deterministic Python driven by `policy_terms.json`**. Confidence is a **computed function of pipeline health and extraction quality**, never an LLM vibe.

**Recommended stack:**

| Layer | Choice | Why (rubric-driven) |
|---|---|---|
| Orchestration | **LangGraph 1.0** (primary) *or* plain-Python state machine (equally valid) | Multi-agent bonus (System Design) + durable checkpoints = graceful degradation for free |
| LLM | **Claude `claude-opus-4-8`** (vision + adjudication-judgment), **`claude-haiku-4-5`** (cheap classification / verifier sub-calls) | High-res vision for phone photos; structured outputs; thoughtful tiering (AI Integration 15%) |
| Structured output | Anthropic **structured outputs** (`output_config.format`) + **Pydantic v2** validation | "Structured + validated" criterion, literally |
| Rule engine | **Pure Python**, data-loaded from `policy_terms.json` | Determinism + explainability; never let the LLM do arithmetic |
| Backend | **FastAPI** | Async, Pydantic-native, auto-OpenAPI = free component contracts, `TestClient` testability |
| UI | **Streamlit** (timeline-optimal) | Fastest path to claim-submission + decision-review + visible trace |
| Trace / observability | **Custom `DecisionTrace` (source of truth)** + **Langfuse** (LLM-span layer) | Observability is 20% — the domain trace satisfies "reconstruct any decision"; Langfuse adds LLM-call depth |
| Storage | **SQLite** | Zero-ops; holds claims, traces, claims-history (fraud needs counts) |
| Tests | **pytest** + the 12 cases as eval suite, LLM mocked for determinism | "Every significant component must have tests" |
| Deploy | **Docker Compose** → Render/Railway/Fly | One-command setup; deployed URL |

**The single most important architectural idea:** the trace is not logging — it is the **primary output domain object**. The decision is derived *from* the trace. This wins Observability (20%), powers the Eval Report deliverable, and makes the demo trivial.

---

## 1. What the Assignment Is *Really* Testing (Decoded)

Read the rubric as a weighting function and reverse-engineer what to over-invest in:

| Criterion | Weight | What it actually rewards | Where I win it |
|---|---|---|---|
| **System Design** | 30% | Clean component boundaries, failure resilience, scale story, **multi-agent bonus** | State machine of agent-nodes + contracts + 10x section |
| **Engineering Quality** | 25% | Code clarity, error handling, data modeling, async, **test coverage** | Pydantic domain models, pure-function rule engine, pytest on every component |
| **Observability** | 20% | "Reconstruct exactly why any claim got any decision *from the trace*" | First-class `DecisionTrace`, per-step records, decision derived from trace |
| **AI Integration** | 15% | LLMs used *thoughtfully*; output **structured + validated**; failure handled | Claude structured outputs + Pydantic; model tiering; vision confidence |
| **Document Verification** | 10% | Early detection works; messages **specific + actionable** | Dedicated gate stage, templated specific errors |

**Half the grade (System Design + Observability = 50%) is architecture and traceability, not model accuracy.** That is the strategic core. Do not over-rotate on squeezing extraction accuracy; over-rotate on making every decision legible and the pipeline resilient.

### The test cases encode hidden requirements (read them as a spec)

| Case | Hidden requirement it enforces |
|---|---|
| TC001 | Stop *before* adjudication; name the uploaded type AND required type. Generic error = fail. |
| TC002 | Quality gate distinct from type gate; "re-upload this specific file," not reject. |
| TC003 | **Cross-document identity check** — extract patient name per doc, compare, surface both names. |
| TC004 | Co-pay math; confidence > 0.85; the clean happy path. |
| TC005 | Waiting period uses **join_date + specific-condition days**; must state the eligibility date. |
| TC006 | **Line-item-level** adjudication; itemize approved vs rejected with per-line reasons. |
| TC007 | Pre-auth required for MRI > ₹10k; tell them how to resubmit. |
| TC008 | Per-claim limit; state both the limit and the claimed amount in the message. |
| TC009 | Fraud → **MANUAL_REVIEW, never auto-reject**; list the exact signals. |
| TC010 | **Calculation ORDER: network discount BEFORE co-pay.** Show the breakdown. |
| TC011 | `simulate_component_failure` → don't crash; mark skipped component; lower confidence; recommend manual review. |
| TC012 | Excluded condition (obesity/bariatric); confidence > 0.90. |

**Design consequences forced by the cases:**
1. The pipeline has an **early-exit gate** (TC001–003) that returns `decision: null` with an actionable message and never enters adjudication.
2. Money is computed by **ordered deterministic steps** (TC010) at **line-item granularity** (TC006). An LLM cannot be trusted with this.
3. **Confidence must be computed**, because TC011 requires it to *drop* when a component is skipped — an LLM can't introspect your pipeline's health.
4. **Decisions and signals are separated**: fraud/rules emit *signals*; a final decision stage maps signals → `{APPROVED, PARTIAL, REJECTED, MANUAL_REVIEW}` (TC009 routes to review, not reject).
5. Error messages are **templated and specific** (every doc-problem case explicitly says "not a generic error").

---

## 2. Research Findings That Shape the Design (mid-2026, sourced)

> Synthesized from a multi-source research sweep: Microsoft Learn, the MIRAGE arXiv paper, Cleanlab's CONSTRUCT benchmark, Langfuse docs, Anthropic's *Building Effective Agents*, the LangChain/LangGraph 1.0 release, and the 12-Factor Agents guide. Claims are from named primary sources; treat vendor self-comparisons (Cleanlab/Braintrust/Langfuse marketing numbers) as directional.

### 2.1 Vision extraction on messy Indian medical docs is *hard* — design for it
- **Zero-shot frontier multimodal LLMs score near-zero on handwritten Indian prescriptions**: MIRAGE reports F1 of **7.57% (GPT-4o), 5.53% (Gemini 1.5 Pro), 2.0% (LLaVA)** for medication name/dosage extraction. Fine-tuned Idefics2 reached **82%** — and the authors still call it **not production-deployable**.
- On an **insurance-claims extraction benchmark**, even GPT-5 / Gemini-3-Pro hit only **~0.75–0.78 field accuracy** and **≤0.40 document accuracy** (every field correct) — i.e., most extracted documents contain at least one field error.
- Traditional OCR: ~95–99% on clean print, **~60–70% on handwriting** → vision LLM is the right tool, but **raw extraction cannot be trusted**.
- **Consequence:** the system *must* have per-field confidence + human-in-the-loop routing + graceful degradation. This is not gold-plating; it's the documented reality. It also justifies `MANUAL_REVIEW` as a first-class decision.
- **Take-home nuance:** the test cases hand you pre-structured `content` for TC004+ and pre-labeled `actual_type`/`quality`/`patient_name_on_doc` for TC001–003. So build a **real vision-extraction path** (for the demo and "production" credibility) but also a **fast-path that consumes provided structured content** — and document this assumption explicitly. The reviewer rewards conscious trade-offs.

### 2.2 Confidence scoring: do NOT use logprobs
- Logprobs are **unreliable** (miss epistemic uncertainty, inconsistent across models) and **Anthropic does not expose them** anyway.
- Better: **multi-call aggregated verification** (CONSTRUCT / Cleanlab-TLM pattern) gives per-field and per-document trust scores from any black-box API, no labeled data — beats single LLM-as-judge and logprobs on AUROC.
- **Threshold routing pattern:** > 0.90 auto-accept • 0.50–0.90 human review • < 0.50 reject/clarify.
- **For this build:** make confidence a **deterministic composite** — `f(component_health, extraction_field_confidence, cross_doc_consistency, quality_flags)`. Optionally add a lightweight Haiku "verifier" second-call for extraction trust if time allows.

### 2.3 LLM-as-judge vs deterministic rule engine → rule engine for adjudication
- LLM decisions are **non-deterministic** (same input, different output across runs); a policy engine **executes identically every time**.
- Best-practice architecture (12-Factor Agents, "Building Effective Agents"): **separate deterministic operations (DAG of code) from judgment calls (structured LLM)**, with typed schema validation between them. "Tools are just structured outputs."
- **Consequence:** LLM extracts and classifies; deterministic code adjudicates. This is also the cleanest possible explainability story.

### 2.4 Frameworks — the honest landscape
| Framework | Status mid-2026 | Verdict for this assignment |
|---|---|---|
| **LangGraph 1.0** | Released Oct 22 2025, stable (no breaking changes until 2.0), MIT. Durable execution + checkpoints at every node, time-travel debug, state machine, structured-output support. LangSmith zero-config tracing (5k traces/mo free). | **Top pick for the orchestration backbone.** Maps 1:1 onto "deterministic state machine with agent nodes"; checkpoints give graceful degradation/resume; the graph *is* the multi-agent bonus, legibly. |
| **Pydantic AI v1.0** | Sept 2025, API-stable, built on OpenTelemetry, strong DX, type-safe. Ecosystem ~15x smaller than LangChain. | **Excellent for the LLM-node layer** (typed agents + validation). Viable as the whole stack if you prefer minimalism. |
| **Plain Python + direct Anthropic API** | N/A | **Anthropic's own guidance:** the most successful agent implementations *avoid* frameworks; frameworks "obscure prompts and responses and make systems harder to debug" — directly relevant to the 20% observability criterion. Maximum control + testability + best live-review story. |
| **Microsoft Agent Framework (MAF)** | Successor to AutoGen + Semantic Kernel; RC in Feb 2026, .NET still prerelease as of June 2026. Graph workflows, checkpointing, multi-provider (incl. Claude). | Promising but **not fully GA**; .NET-leaning; overkill here. Skip for a 3-day build. |
| **AutoGen** | **Maintenance-only since Oct 2 2025** (bug/security fixes, no features). Community fork **AG2** also churning toward a v1.0 rewrite (deprecating current API). | **Do not use** for a new build. (This is the answer to "what happened to AutoGen.") |
| **CrewAI** | Big enterprise adoption, HIPAA/SOC2; but **weak per-agent unit-testing**, and a documented **runaway-cost failure mode ($414 in one uncapped run)**. | Wrong fit — opaque, hard to test deterministically, role-play abstraction adds nothing to a fixed pipeline. |
| **OpenAI Agents SDK** | v0.10.x, MIT, lowest setup (~4 lines), tracing on by default. | OpenAI-model-centric; positioned for simple tool loops, not stateful audited pipelines. Off-strategy if using Claude. |

**Framework decision rule (from research):** use an orchestrator only if you need ≥3 of {persistent state, branching, parallelism, multiple tools/LLMs, strict observability}. This system has **branching + multiple LLMs + strict observability + degradation-state = 4** → a thin orchestrator is justified. Whether that orchestrator is **LangGraph or hand-rolled is a coin flip weighted by your familiarity.**

### 2.5 Observability tooling
- **Langfuse**: MIT, self-host via Docker (good for PHI/data-residency), free cloud 100k traces/mo, OpenTelemetry support. **Best free, framework-agnostic option.**
- **LangSmith**: zero-config for LangChain/LangGraph, 5k/mo free, but **usage pricing can spike** (a cited $1,200/mo surge) and is per-seat.
- **Arize Phoenix**: free, self-host, OpenInference/OTel, integrates with all frameworks.
- **OpenTelemetry GenAI semconv** still not finalized (May 2026) → manual instrumentation.
- **Regulatory backing for the trace:** EU AI Act **Article 12** requires high-risk AI to auto-log enough to **reconstruct each decision** — cite this in the architecture doc as the rationale for the trace design.
- **"Why-trail" blueprint:** every decision links to (1) **policy version applied**, (2) **source data with page/document pointers**, (3) **timestamps per step**. Bake these three anchors into the trace schema.

---

## 3. Recommended Architecture

### 3.1 The pipeline as a state machine of agent-nodes

```
                         ┌─────────────────────────────────────────────┐
                         │           ClaimState (typed, shared)         │
                         │  inputs • per-step records • signals •       │
                         │  confidence components • final decision      │
                         └─────────────────────────────────────────────┘
                                          ▲  every node reads/writes
   ┌────────┐   ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
   │ Intake │──▶│  Document    │──▶│  Extraction  │──▶│  Adjudication│──▶ ...
   │ Agent  │   │ Verification │   │   Agent      │   │   Engine     │
   └────────┘   │   Agent      │   │ (vision LLM) │   │(deterministic)│
                └──────┬───────┘   └──────────────┘   └──────────────┘
                       │ doc problem?                          │
                       ▼ YES                                   ▼
                ┌──────────────┐                       ┌──────────────┐
                │  EARLY EXIT  │                       │   Fraud      │
                │ decision=null│                       │   Agent      │
                │ actionable   │                       │ (signals)    │
                │ message      │                       └──────┬───────┘
                └──────────────┘                              ▼
                                                       ┌──────────────┐
                                                       │  Decision    │
                                                       │  Agent       │
                                                       │ signals→verdict│
                                                       │ + confidence │
                                                       └──────────────┘
```

**Nodes (each = an "agent" with a strict contract):**

1. **IntakeAgent** — validate member exists, policy active, submission window, claim ≥ minimum. Loads member + policy from `policy_terms.json`. *(deterministic)*
2. **DocumentVerificationAgent** — the gate. Three sub-checks, each a hard stop with a specific message:
   - **Type check** (TC001): required docs present for `claim_category`? Names the uploaded type and the required type.
   - **Quality check** (TC002): any required doc `UNREADABLE`? Asks for re-upload of *that file*.
   - **Identity check** (TC003): patient names across docs match? Surfaces both names found.
   *(LLM for real classification/quality/name-extraction in production; consumes provided labels in fast-path)*
3. **ExtractionAgent** — vision LLM → structured Pydantic per document; per-field confidence; quality flags. *(LLM)*
4. **AdjudicationEngine** — the deterministic heart. Coverage category, sub-limits, **line-item** approve/reject (TC006), waiting periods (TC005), exclusions (TC012), pre-auth (TC007), per-claim/annual limits (TC008), **network-discount-then-co-pay math (TC010)**. *(pure Python, data-driven)*
5. **FraudAgent** — emit signals: same-day count, monthly count, high-value threshold, document-alteration flags. Never decides. *(deterministic + optional LLM heuristic)*
6. **DecisionAgent** — maps accumulated signals → verdict + approved amount + reasons + **computed confidence**; routes to `MANUAL_REVIEW` when fraud/high-value/low-confidence (TC009). *(deterministic)*

**Conditional edges:** Intake fail → early exit; Doc gate fail → early exit (`decision: null`); else linear through adjudication → fraud → decision.

### 3.2 Why this is multi-agent *and* deterministic (the bonus, earned honestly)

The narrative for the technical review: *"I decomposed the problem into specialized agents, each with a typed input/output contract and a single responsibility. Agents that require **judgment over unstructured data** (classification, vision extraction, identity matching) use the LLM. Agents that require **policy correctness** (adjudication, fraud, decision) are deterministic code. A shared typed state and a deterministic state-machine orchestrator coordinate them, and every agent appends a structured record to one DecisionTrace. This gives me the multi-agent decomposition the bonus rewards, while keeping the system fully explainable and testable — which Anthropic's own agent guidance argues is what production systems actually need."*

That sentence is worth real points: it shows you know the multi-agent literature *and* its critique, and chose deliberately.

### 3.3 The DecisionTrace — the centerpiece (Observability, 20%)

The trace is a **first-class persisted domain object**, not log output. The decision is *derived from it*.

```python
class StepRecord(BaseModel):
    step: str                      # "intake" | "doc_verification" | ...
    status: Literal["PASS","FAIL","SKIPPED","DEGRADED"]
    started_at: datetime
    duration_ms: int
    inputs_digest: dict            # what this step saw
    outputs: dict                  # what it produced
    checks: list[CheckResult]      # named checks: passed/failed + human reason
    confidence_delta: float        # how this step moved confidence
    component_error: str | None    # populated on degradation (TC011)
    llm_calls: list[LLMCallRef]    # model, prompt hash, tokens, latency, Langfuse span id

class DecisionTrace(BaseModel):
    claim_id: str
    policy_version: str            # "why-trail" anchor #1
    created_at: datetime
    steps: list[StepRecord]        # full ordered audit
    signals: list[Signal]          # every fraud/policy signal raised
    money_breakdown: MoneyBreakdown # ordered: gross → discount → co-pay → final, per line item
    confidence: ConfidenceReport   # components + final score + why
    decision: Decision | None      # null when stopped early
    member_message: str            # the actionable user-facing string
```

- **Reconstruct any decision:** replay `steps` top to bottom; every check has a human-readable reason; every money line shows the ordered arithmetic.
- **Eval report deliverable** = dump `DecisionTrace` JSON per case (the assignment literally asks for "the full trace" per case).
- **Langfuse** captures the LLM-call spans referenced by `LLMCallRef.span_id`, giving prompt/response/token depth on top of the domain trace.

### 3.4 Confidence model (computed, defensible)

```
confidence = base(1.0)
  × Π component_health        # 1.0 healthy, e.g. 0.6 if a component was SKIPPED (TC011)
  × extraction_quality        # mean per-field extraction confidence
  × consistency_factor        # 1.0 if cross-doc identity/amounts agree, else penalized
  − quality_penalties         # unreadable/partial/altered flags
```
- TC004 clean path → > 0.85. ✓
- TC012 textbook exclusion (clear policy match, no ambiguity) → > 0.90. ✓
- TC011 component skipped → multiply by component_health < 1 → drops below normal + flips `recommend_manual_review = true`. ✓
Every factor is recorded in `ConfidenceReport` so the score is auditable, not magic.

### 3.5 Money math — the deterministic core (must be exactly right)

`policy_terms.json`-driven, ordered, line-item aware. **TC010 is the canary** — network discount **before** co-pay:

```
TC010: gross 4500
  → network discount 20%  : 4500 × 0.80 = 3600
  → co-pay 10% on 3600    : 3600 − 360   = 3240   ✓ (matches expected)
```
Wrong order (co-pay first) gives 3240 too *by coincidence* here — so the **breakdown in the trace** must show the order explicitly; the reviewer checks the *steps*, not just the number. TC006 (line-item): approve Root Canal 8000, reject Teeth Whitening 4000 (cosmetic exclusion), each with its own reason → PARTIAL 8000. ✓

**Rule: the LLM never produces a rupee figure.** It produces structured facts (line items, diagnosis, dates); deterministic code does all arithmetic from `policy_terms.json`.

---

## 4. Component Contracts (Deliverable #3)

Define each as input / output / errors. Example for the gate (the 10% criterion):

```
DocumentVerificationAgent
  input:  ClaimSubmission { member_id, claim_category, documents[] }, PolicyConfig
  output: VerificationResult {
            ok: bool,
            stop_reason: "WRONG_DOCUMENT" | "UNREADABLE" | "PATIENT_MISMATCH" | null,
            member_message: str,           # specific + actionable, never generic
            missing_types: [str], extra_types: [str],
            unreadable_files: [file_id], names_found: {file_id: name}
          }
  raises: never throws to caller — failures are returned as ok=false with a message
```

Repeat for Intake, Extraction (declares which fields can be `low_confidence`/`unextracted`), AdjudicationEngine (declares every rejection reason code), FraudAgent (declares each signal type), DecisionAgent (declares the signal→verdict mapping). **FastAPI auto-OpenAPI** documents the HTTP surface for free; the internal contracts go in `CONTRACTS.md`.

---

## 5. Graceful Degradation (TC011) — concrete mechanism

- Each node runs inside a `@resilient_step` wrapper: catches exceptions / timeouts, records `status="DEGRADED"` + `component_error`, sets `component_health < 1`, and **continues** with whatever state exists.
- `simulate_component_failure: true` injects a forced failure into one node (e.g., ExtractionAgent) to exercise the path deterministically.
- Result: pipeline produces a decision, trace shows the skipped component, confidence is lower, `member_message`/decision note says "manual review recommended due to incomplete processing." **No 500s.** ✓

---

## 6. Tech-Stack Choices With Trade-offs (for the Architecture Doc)

**Orchestration — LangGraph vs plain Python (the one real fork):**
- *Recommended: LangGraph 1.0* if you're comfortable with it or want the durability + graph visualization + legible multi-agent artifact for the bonus. Pin the version; do **not** let it hide prompts (log every prompt/response into your own trace).
- *Equally valid: plain-Python state machine* (a list of node callables + the `ClaimState` dataclass + your own checkpoint dict). Maximum control, best testability, strongest live-review confidence, and you can cite Anthropic's guidance as the rationale. Choose this if LangGraph is unfamiliar — a 3-day deadline is the wrong time to learn a framework.
- **Either way the architecture is identical** (nodes + typed state + trace). The framework is an implementation detail you can defend either direction.

**UI — Streamlit vs Next.js vs FastAPI+HTMX:**
- *Recommended: Streamlit.* Claim-submission form + decision-review panel + collapsible trace viewer in ~200 lines. Spends time budget on the pipeline, not CSS.
- *Next.js:* only if frontend is a genuine strength and you'll finish — higher risk on a 3-day clock.
- *FastAPI + HTMX:* middle ground; nice if you want one server, but Streamlit is faster to a polished trace viewer.

**Backend — FastAPI:** async (matters for parallel doc extraction), Pydantic-native (your domain models *are* your API schema), auto-OpenAPI (free contracts), `TestClient` (free integration tests). No real competitor for this profile.

**LLM — Claude tiering:** `claude-opus-4-8` for vision extraction + any judgment; `claude-haiku-4-5` for cheap document-type classification and optional verifier second-calls. Use **structured outputs** (`output_config={"format":{"type":"json_schema","schema":...}}`) or `messages.parse()` with Pydantic models so extraction is schema-valid by construction. Vision via base64 image blocks; high-res support handles phone photos. Handle `stop_reason` and validation failures → degrade, don't crash.

**Storage — SQLite:** claims, traces (as JSON columns), and **claims_history** (FraudAgent needs same-day/monthly counts — seed from the `claims_history` field in TC009 and persist real submissions). Mention Postgres + object storage for documents in the 10x section.

---

## 7. Testing Strategy (Engineering Quality, 25%)

- **Unit tests, pure functions:** the rule engine is the easiest thing in the world to test — feed line items + policy, assert money breakdown. Cover every reason code. Waiting-period date math (TC005 eligibility date), discount-before-co-pay (TC010), line-item split (TC006), limits (TC008), exclusions (TC012).
- **Component tests:** each agent against its contract; Extraction with a **mocked LLM** (record real responses as fixtures → deterministic tests, no API cost/flakiness in CI).
- **Eval tests:** the **12 test cases as parametrized integration tests** — run each through the pipeline, assert decision + key trace properties match `expected`. This *is* the Eval Report generator.
- **Resilience test:** TC011 asserts no exception, `DEGRADED` step present, lower confidence, manual-review note.
- Target: every agent + the rule engine has tests; LLM mocked for determinism; one live "smoke" test hits the real API.

---

## 8. Deliverables Mapping

1. **Working system + UI** → FastAPI + Streamlit, Docker Compose, deployed to Render/Railway (or crisp local `docker compose up`). Clean commit history (commit per component).
2. **Architecture Document** → components, the agent-node + state-machine design, the deterministic-vs-judgment split, **rejected alternatives** (CrewAI: untestable/opaque; AutoGen: maintenance-only; LLM-as-judge for money: non-deterministic; logprob confidence: unavailable on Claude + unreliable), limitations, and a **10x-scale section** (queue + workers, Postgres, object store for docs, batch the LLM calls, cache policy config, horizontal stateless workers, the trace store as the bottleneck to shard).
3. **Component Contracts** → `CONTRACTS.md` + FastAPI OpenAPI.
4. **Eval Report** → auto-generated: run all 12, dump each `DecisionTrace` + pass/fail vs expected + explanation of any mismatch.
5. **Demo Video (8–12 min)** → script in §10.

---

## 9. Day-by-Day Execution Plan (2–3 days)

**Day 1 — Spine + deterministic core (the half-the-grade half):**
- Repo scaffold, FastAPI app, Pydantic domain models (`ClaimSubmission`, `ClaimState`, `DecisionTrace`, `StepRecord`, `Decision`, `ConfidenceReport`, `MoneyBreakdown`).
- `policy_terms.json` loader (typed). **AdjudicationEngine** end-to-end with the money math (discount→co-pay, line items, waiting periods, exclusions, pre-auth, limits) + **its full unit-test suite**.
- DocumentVerificationAgent gate with the three specific messages (TC001–003).
- Orchestrator (LangGraph or plain) wiring nodes + the `DecisionTrace`. By EOD: TC004–008, TC010, TC012 pass on provided structured content. **This alone is a strong submission.**

**Day 2 — LLM, resilience, UI, observability:**
- ExtractionAgent: Claude vision + structured outputs + per-field confidence; fast-path for provided content; mocked-LLM fixtures.
- FraudAgent + DecisionAgent signal→verdict mapping (TC009 → MANUAL_REVIEW).
- `@resilient_step` + `simulate_component_failure` (TC011). Confidence composite.
- Streamlit UI: submit form, decision panel, trace viewer. Langfuse via Docker Compose + `LLMCallRef` wiring.
- Full pytest green on all 12.

**Day 3 — Polish + deliverables:**
- Architecture doc, `CONTRACTS.md`, auto-generated Eval Report.
- Deploy (Docker Compose → Render/Railway). README with setup + deployed URL.
- A couple of generated mock document images (per `sample_documents_guide.md`) for a *real* vision demo.
- Record the demo video. Buffer for the "one thing I'd change" talking point.

**If time is short, cut in this order:** Next.js (use Streamlit) → Langfuse (custom trace already satisfies observability) → real vision (fast-path on provided content, document the assumption) → fraud LLM heuristic (keep deterministic counts). **Never cut:** the deterministic rule engine, the trace, the tests, the doc gate.

---

## 10. Demo Video Script (8–12 min)

1. **(0–3m) Doc problem early-stop:** submit TC001 (two prescriptions for a consultation). Show the specific message naming uploaded type + required type, `decision: null`, and the trace stopping at the gate before adjudication.
2. **(3–8m) Clean end-to-end approval with full trace:** submit TC010 (network hospital). Walk the trace top to bottom — intake pass, docs pass, extraction with confidence, **the money breakdown showing discount-before-co-pay = 3240**, fraud signals clear, final APPROVED + confidence. Emphasize: "every number here is traceable to a policy rule and a source field."
3. **(8–12m) One decision I'm proud of / one I'd change:**
   - *Proud:* "The trace is the primary domain object — the decision is derived from it, not logged after it. That's why any claim is fully reconstructable, and it's why my eval report and graceful-degradation path fell out for free."
   - *Would change:* "Confidence is a hand-tuned composite. With more time I'd replace the extraction-confidence term with a proper multi-call verifier (CONSTRUCT-style) and calibrate thresholds against a labeled set, because the research shows raw extraction on handwritten Indian prescriptions is far too unreliable to trust at face value."

---

## 11. Pitfalls That Sink Otherwise-Good Submissions

- Letting the **LLM compute money** → non-deterministic, unexplainable, will mismatch TC010/TC006. Don't.
- **Hardcoding policy logic** instead of reading `policy_terms.json` → the assignment explicitly forbids it.
- **Generic error messages** → fails the 10% criterion outright (cases say so three times).
- **Confidence as an LLM output** → can't drop on TC011; make it computed.
- **Crashing on component failure** → fails TC011; wrap every node.
- **Trace as an afterthought** → loses 20%; design it first, derive the decision from it.
- **Auto-rejecting fraud** (TC009) → must be MANUAL_REVIEW.
- **Framework lock-in / opacity** → if using LangGraph, still log every prompt/response into your own trace so observability doesn't depend on the framework.
- **No tests** → "a system with no tests is incomplete" (their words).

---

## 12. One-Sentence Defense of the Whole Design

> *A deterministic state machine of single-responsibility agents — LLMs for judgment over messy documents, pure code for policy and money — all writing into one first-class DecisionTrace from which the decision is derived, giving an explainable, testable, resilient, multi-agent pipeline that maps directly onto every line of the rubric.*
