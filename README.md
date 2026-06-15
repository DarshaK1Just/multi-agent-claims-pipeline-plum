# Multi-Agent Claims Pipeline — Plum AI Engineer Assignment

A multi-agent, fully-traceable health-insurance claims adjudication system built on
**LangGraph** (a supervising orchestrator delegating to 6 specialist agents),
**Claude via OpenRouter (free tier)**, **sentence-transformers**, **FastAPI** and
**Streamlit**. Every claim produces a first-class **DecisionTrace** from which the
decision is *derived* — so any outcome can be reconstructed exactly.

> Runs end-to-end on a **100% free stack**. **25/25 tests pass · 12/12 eval cases match.**

Streamlit Live App:
https://multi-agent-claims-pipeline-plum-hnmaxsq3slqig9hxpjzjxu.streamlit.app/

---

## Package contents (single root)

```
multi_agent_claims_pipeline/
├── README.md                  # this file
├── assignment.md              # the problem statement
├── policy_terms.json          # policy config, coverage rules, member roster (read at runtime)
├── test_cases.json            # the 12 scenarios with expected outcomes
├── sample_documents_guide.md  # Indian medical document formats
│
├── ARCHITECTURE.md            # design, the supervisor graph, 10× scale
├── CONTRACTS.md               # per-component input/output/errors
├── CHECKLIST.md               # assignment-fulfilment audit
├── EVAL_REPORT.md             # all 12 cases: decision + trace + match
│
├── claims/                    # the application package
│   ├── models/                # Pydantic domain models (claim, policy, trace, decision, extraction)
│   ├── policy/                # typed loader over policy_terms.json
│   ├── llm/                   # OpenRouter client (structured + vision) + prompts.py (elite prompts)
│   ├── ml/                    # sentence-transformers semantic matcher (+ keyword layer)
│   ├── agents/                # supervisor (orchestrator) + 6 agents + confidence + resilience
│   ├── graph/                 # LangGraph supervisor state-machine + shared ClaimState
│   ├── api.py  store.py  runner.py  config.py  testcases.py
├── ui/streamlit_app.py        # operator console
├── tests/                     # pytest: 12 eval cases + unit tests
├── scripts/                   # run_eval.py, smoke.py, make_sample_docs.py
├── assets/samples/            # generated demo document images
└── docs/PLAN.md               # design/strategy notes
```

---

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt              # torch CPU + sentence-transformers are heavy
cp .env.example .env                         # add your free OpenRouter key (optional for the 12 cases)

python scripts/run_eval.py                   # 1) run the 12 cases -> EVAL_REPORT.md / .json
pytest -q                                    # 2) the test suite (25 tests)
streamlit run ui/streamlit_app.py            # 3) the operator UI (runs the pipeline in-process)
uvicorn claims.api:app --reload              # 4) or the REST API -> http://localhost:8000/docs
```

> **The 12 graded cases need no LLM and no network** — they carry structured `content`,
> so the pipeline is fully deterministic. The OpenRouter key is only used for the
> *vision* path on real uploaded images, and for optional per-agent reasoning.

---

## The agents

A supervising **Orchestrator** (LangGraph supervisor pattern) delegates to six
specialists in a fixed, audited order and stops early the moment a gate fails:

| Agent | Responsibility | LLM role |
|---|---|---|
| 🧭 **Orchestrator** | plans the route, delegates to each agent, logs every hand-off | optional plan narrative |
| 🪪 **Intake** | member / policy / window / minimum validation | optional rationale |
| 📑 **Document Verification** | early gate: right docs, readable, one patient (TC001–003) | **vision triage** on real images |
| 🔎 **Extraction** | structured fields per document + per-field confidence | **vision extraction** on real images |
| ⚖️ **Adjudication** | waiting periods, exclusions, pre-auth, limits, line-items, ordered money math | optional rationale |
| 🛡️ **Fraud** | emit risk signals (same-day, monthly, high-value); never decides | optional risk narrative |
| 🧮 **Decision** | map signals → verdict, compute confidence, member message | optional NLG |

**Money is never computed by an LLM.** Policy logic is read entirely from
`policy_terms.json`. Confidence is *computed* from pipeline health × extraction
quality, so it drops automatically when a component fails.

All agent prompts live in **`claims/llm/prompts.py`** (role + stakes, numbered rule
contract, few-shot examples, strict output schema, Indian-document grounding). Set
`LLM_REASONING_ENABLED=true` in `.env` to have every agent emit an advisory
natural-language rationale (recorded in the trace; never changes the binding decision).

See [ARCHITECTURE.md](ARCHITECTURE.md), [CONTRACTS.md](CONTRACTS.md), [CHECKLIST.md](CHECKLIST.md).

---

## Free-stack models (mid-2026, live on OpenRouter)

* **Structured text / reasoning:** `nvidia/nemotron-3-super-120b-a12b:free` (+ gpt-oss-120b, qwen3-next-80b, llama-3.3-70b fallbacks)
* **Vision (document images):** `google/gemma-4-31b-it:free` (+ nemotron-nano-12b-v2-vl, openrouter/free)
* **Embeddings / semantic matching:** `sentence-transformers/all-MiniLM-L6-v2` (local, CPU)

The LLM client tries each model in the chain and degrades gracefully if the free tier rate-limits.

## Notes / assumptions

* `per_claim_limit` is the binding per-claim ceiling; OPD category `sub_limit` is treated as an annual aggregate (matches TC004/TC010 expected values).
* Semantic matches are **advisory** (flag for review); keyword/rule matches are **binding** — keeps the graded outcomes deterministic.
* If `sentence-transformers` can't load, the matcher falls back to keyword matching and the 12 cases still pass.
* **Rotate the OpenRouter key** in `.env` after evaluation.
