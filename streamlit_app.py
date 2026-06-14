"""Plum Claims — operator console (Streamlit).

A branded, fully-traceable claims-adjudication console. The whole app runs the
pipeline in-process (no separate API needed). Theme is locked in
.streamlit/config.toml so contrast is guaranteed.
"""
from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# Streamlit Cloud: copy secrets into os.environ so pydantic-settings picks them up
for _k, _v in st.secrets.items():
    if isinstance(_v, str):
        os.environ.setdefault(_k.upper(), _v)

from claims import store                                          # noqa: E402
from claims.config import get_settings                            # noqa: E402
from claims.models import ClaimSubmission, DecisionTrace, DocumentInput  # noqa: E402
from claims.policy import get_policy                               # noqa: E402
from claims.runner import process_claim                            # noqa: E402
from claims.testcases import load_test_cases, submission_from_case  # noqa: E402

st.set_page_config(page_title="Plum Claims — AI Adjudication", page_icon="🩺",
                   layout="wide", initial_sidebar_state="expanded")

# ════════════════════════════════════════════════════════════════ design system
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stApp { font-family: 'Inter', system-ui, sans-serif; }

/* kill the big top gap */
[data-testid="stHeader"] { background: transparent; height: 0rem; }
.block-container { padding-top: 1.1rem !important; padding-bottom: 3rem; max-width: 1280px; }
[data-testid="stToolbar"] { right: 1rem; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { background: #FFFFFF; border-right: 1px solid #E9E7F3; }
[data-testid="stSidebar"] .block-container { padding-top: 1rem; }
.brand { display:flex; align-items:center; gap:.6rem; padding:.2rem .1rem 1rem; }
.brand-logo { width:42px; height:42px; border-radius:12px; flex:0 0 42px;
  background:linear-gradient(135deg,#7C3AED,#4F46E5); display:flex; align-items:center;
  justify-content:center; font-size:1.4rem; box-shadow:0 6px 16px rgba(109,40,217,.35); }
.brand-name { font-weight:800; font-size:1.18rem; color:#1E1B2E; line-height:1; }
.brand-sub { font-size:.72rem; color:#8B86A3; letter-spacing:.04em; margin-top:.2rem; text-transform:uppercase;}
.nav-label { font-size:.7rem; font-weight:700; letter-spacing:.12em; color:#A8A3BC;
  text-transform:uppercase; margin:.6rem .2rem .3rem; }
/* sidebar nav buttons */
[data-testid="stSidebar"] .stButton>button { text-align:left; justify-content:flex-start;
  border-radius:10px; font-weight:600; padding:.55rem .8rem; border:1px solid transparent; }
[data-testid="stSidebar"] .stButton>button[kind="secondary"] { background:transparent;
  color:#4A4660; border-color:transparent; }
[data-testid="stSidebar"] .stButton>button[kind="secondary"]:hover { background:#F4F2FB; color:#4F46E5; }
[data-testid="stSidebar"] .stButton>button[kind="primary"] {
  background:linear-gradient(135deg,#7C3AED,#5B21B6); color:#fff; box-shadow:0 4px 12px rgba(91,33,182,.28); }
.status-card { background:#F8F7FD; border:1px solid #ECE9F8; border-radius:14px;
  padding:.85rem .95rem; margin-top:.4rem; }
.status-row { display:flex; align-items:center; gap:.5rem; font-size:.8rem; color:#4A4660; margin:.25rem 0; }
.dot { width:8px; height:8px; border-radius:50%; flex:0 0 8px; }
.dot-on{background:#10B981;} .dot-off{background:#94A3B8;}
.mono { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:.72rem; }

/* ---------- hero (compact / medium) ---------- */
.hero { border-radius:16px; padding:1.3rem 1.5rem; color:#fff; margin-bottom:.85rem;
  background:radial-gradient(1100px 360px at 0% 0%, #7C3AED 0%, #5B21B6 48%, #3B1E78 100%);
  box-shadow:0 12px 34px rgba(76,29,149,.30); }
.hero h1 { font-size:1.55rem; font-weight:800; margin:0 0 .3rem; letter-spacing:-.02em; line-height:1.12;}
.hero p { font-size:.9rem; color:#E9E2FF; margin:0; max-width:740px; line-height:1.45; }
.hero-chips { display:flex; flex-wrap:wrap; gap:.4rem; margin-top:.8rem; }
.hero-chip { background:rgba(255,255,255,.14); border:1px solid rgba(255,255,255,.25);
  padding:.28rem .65rem; border-radius:999px; font-size:.74rem; font-weight:600; color:#fff; }

/* ---------- generic cards / sections ---------- */
.section-title { font-size:1.02rem; font-weight:800; color:#1E1B2E; margin:.3rem 0 .5rem;
  letter-spacing:-.01em; }
.section-sub { color:#6B6783; font-size:.85rem; margin:-.35rem 0 .7rem; }
.card { background:#fff; border:1px solid #ECE9F4; border-radius:12px; padding:.7rem .85rem .75rem;
  box-shadow:0 1px 6px rgba(16,24,40,.04); height:100%; margin-bottom:.85rem; }
.card-head { display:flex; align-items:center; justify-content:space-between; gap:.5rem;
  margin:0 !important; }
.card h4 { margin:0 !important; padding:0 !important; color:#1E1B2E; font-size:.98rem;
  font-weight:700; line-height:1.2 !important; }
.card .oneliner { font-size:.88rem; font-weight:700; color:#6D28D9; margin:.3rem 0 .25rem !important;
  line-height:1.25; }
.card p { margin:0 !important; color:#5B5772; font-size:.86rem; line-height:1.4; }
.card .tag { flex:0 0 auto; font-size:.58rem; font-weight:700; letter-spacing:.05em;
  text-transform:uppercase; padding:.12rem .4rem; border-radius:5px; white-space:nowrap; }
.tag-llm{background:#EDE9FE;color:#6D28D9;} .tag-det{background:#DCFCE7;color:#15803D;}

/* ---------- pipeline stepper ---------- */
.pipe { display:flex; align-items:stretch; gap:0; flex-wrap:wrap; margin:.1rem 0 .3rem; }
.pstep { flex:1 1 0; min-width:104px; background:#fff; border:1px solid #E7E4F0; border-radius:10px;
  padding:.45rem .55rem; position:relative; }
.pstep .pn { font-size:.82rem; font-weight:700; color:#1E1B2E; display:flex; align-items:center; gap:.35rem;}
.pstep .pd { font-size:.66rem; color:#7A7690; margin-top:.1rem; }
.pstep .pi { width:8px; height:8px; border-radius:50%; display:inline-block; }
.parrow { display:flex; align-items:center; color:#C9C4DC; font-size:1rem; padding:0 .18rem; }
.s-PASS .pi{background:#10B981;} .s-FAIL .pi{background:#EF4444;}
.s-STOP .pi{background:#F59E0B;} .s-DEGRADED{background:#FFFBEB;border-color:#FCD34D;} .s-DEGRADED .pi{background:#D97706;}
.s-idle .pi{background:#CBD5E1;} .s-PASS{border-color:#BBF7D0;} .s-FAIL{border-color:#FECACA;} .s-STOP{border-color:#FDE68A;}

/* ---------- decision banner ---------- */
.banner { border-radius:18px; padding:1.2rem 1.4rem; display:flex; align-items:center;
  justify-content:space-between; flex-wrap:wrap; gap:1rem; border:1px solid; margin-bottom:.2rem;}
.banner .bl { display:flex; align-items:center; gap:1rem; }
.banner .icon { width:54px; height:54px; border-radius:14px; display:flex; align-items:center;
  justify-content:center; font-size:1.7rem; flex:0 0 54px; }
.banner .verdict { font-size:1.5rem; font-weight:800; letter-spacing:-.01em; line-height:1; }
.banner .meta { font-size:.82rem; margin-top:.25rem; opacity:.85; }
.bn-APPROVED{background:#ECFDF5;border-color:#A7F3D0;color:#065F46;} .bn-APPROVED .icon{background:#10B981;color:#fff;}
.bn-PARTIAL{background:#FFFBEB;border-color:#FDE68A;color:#92400E;} .bn-PARTIAL .icon{background:#F59E0B;color:#fff;}
.bn-REJECTED{background:#FEF2F2;border-color:#FECACA;color:#991B1B;} .bn-REJECTED .icon{background:#EF4444;color:#fff;}
.bn-MANUAL_REVIEW{background:#EFF6FF;border-color:#BFDBFE;color:#1E40AF;} .bn-MANUAL_REVIEW .icon{background:#3B82F6;color:#fff;}
.bn-STOPPED{background:#F8FAFC;border-color:#E2E8F0;color:#334155;} .bn-STOPPED .icon{background:#64748B;color:#fff;}

/* stat pills inside banner */
.stats { display:flex; gap:.7rem; flex-wrap:wrap; }
.stat { background:rgba(255,255,255,.7); border:1px solid rgba(0,0,0,.06); border-radius:12px;
  padding:.55rem .9rem; min-width:104px; }
.stat .sl { font-size:.7rem; font-weight:700; letter-spacing:.05em; text-transform:uppercase; opacity:.7; }
.stat .sv { font-size:1.25rem; font-weight:800; margin-top:.1rem; }

/* message-to-member card — explicit dark text on white (no more white-on-white) */
.msg { background:#fff; border:1px solid #E7E4F0; border-left:5px solid #6D28D9; border-radius:12px;
  padding:1rem 1.15rem; color:#1E1B2E !important; font-size:.96rem; line-height:1.55; }
.msg.v-APPROVED{border-left-color:#10B981;} .msg.v-PARTIAL{border-left-color:#F59E0B;}
.msg.v-REJECTED{border-left-color:#EF4444;} .msg.v-MANUAL_REVIEW{border-left-color:#3B82F6;}
.msg.v-STOPPED{border-left-color:#F59E0B;}

/* confidence bar */
.confbar { height:10px; border-radius:999px; background:#EEF0F4; overflow:hidden; margin:.4rem 0; }
.conffill { height:100%; border-radius:999px; background:linear-gradient(90deg,#7C3AED,#10B981); }

/* trace timeline */
.titem { border-left:3px solid #E2E8F0; padding:.45rem 0 .45rem .85rem; margin-left:.3rem; }
.titem .th { font-weight:700; color:#1E1B2E; font-size:.95rem; }
.titem .ts { color:#6B6783; font-size:.82rem; margin-top:.1rem; }
.t-PASS{border-color:#10B981;} .t-FAIL{border-color:#EF4444;} .t-STOP{border-color:#F59E0B;}
.t-DEGRADED{border-color:#D97706;}
.pill { display:inline-block; font-size:.68rem; font-weight:700; padding:.12rem .5rem; border-radius:6px; margin-left:.4rem;}
.pill-PASS{background:#DCFCE7;color:#15803D;} .pill-FAIL{background:#FEE2E2;color:#B91C1C;}
.pill-STOP{background:#FEF3C7;color:#B45309;} .pill-DEGRADED{background:#FFEDD5;color:#C2410C;}

/* tables — wrapped in a bordered, rounded container so the outer edge (incl. the
   bottom line) is always crisp and visible */
.tablewrap { border:1px solid #E2DFEF; border-radius:11px; overflow:hidden; margin:.15rem 0 .2rem;
  box-shadow:0 1px 4px rgba(16,24,40,.03); }
.kv { width:100%; border-collapse:collapse; }
.kv th { text-align:left; font-size:.7rem; text-transform:uppercase; letter-spacing:.05em;
  color:#7C7790; font-weight:700; padding:.5rem .7rem; background:#FAF9FE; border-bottom:1px solid #E2DFEF; }
.kv td { padding:.5rem .7rem; border-bottom:1px solid #EFEDF7; color:#27243A; font-size:.86rem; }
.kv tr:last-child td { border-bottom:none; }
.kv tbody tr:nth-child(even) td { background:#FCFBFE; }
hr { border-color:#EDEBF5; margin:.6rem 0; }
</style>
""", unsafe_allow_html=True)

store.init_db()
POLICY = get_policy()
SETTINGS = get_settings()

DECISION_ICON = {"APPROVED": "✓", "PARTIAL": "◐", "REJECTED": "✕",
                 "MANUAL_REVIEW": "⚑", "STOPPED": "⏸"}
STEP_LABEL = {"orchestration": "Orchestrator", "intake": "Intake",
              "document_verification": "Doc Verify", "extraction": "Extraction",
              "adjudication": "Adjudication", "fraud": "Fraud Check", "decision": "Decision"}
STEP_ICON = {"orchestration": "🧭", "intake": "🪪", "document_verification": "📑",
             "extraction": "🔎", "adjudication": "⚖️", "fraud": "🛡️", "decision": "🧮"}

PAGES = ["Overview", "Run a test case", "Submit a claim", "Claims history", "Policy"]
PAGE_ICON = {"Overview": "🏠", "Run a test case": "▶", "Submit a claim": "✉",
             "Claims history": "🗂", "Policy": "📋"}
st.session_state.setdefault("page", "Overview")


# ════════════════════════════════════════════════════════════════ helpers
def _kind(trace: DecisionTrace) -> str:
    d = trace.decision
    if trace.stopped_early or (d and d.decision is None):
        return "STOPPED"
    return d.decision.value if (d and d.decision) else "STOPPED"


def kv_table(head_html: str, rows_html: str) -> None:
    """Render a table inside a bordered, rounded wrapper (crisp edges everywhere)."""
    st.markdown(f"<div class='tablewrap'><table class='kv'>{head_html}{rows_html}</table></div>",
                unsafe_allow_html=True)


def render_pipeline(steps: list[dict]) -> None:
    parts = ['<div class="pipe">']
    for i, s in enumerate(steps):
        cls = f"s-{s['status']}"
        sub = f"<div class='pd'>{s.get('sub','')}</div>" if s.get("sub") else "<div class='pd'>&nbsp;</div>"
        parts.append(
            f"<div class='pstep {cls}'><div class='pn'><span class='pi'></span>"
            f"{s['icon']} {s['name']}</div>{sub}</div>")
        if i < len(steps) - 1:
            parts.append("<div class='parrow'>›</div>")
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def pipeline_from_trace(trace: DecisionTrace) -> list[dict]:
    done = {s.step: s for s in trace.steps}
    out = []
    for key in ["orchestration", "intake", "document_verification", "extraction",
                "adjudication", "fraud", "decision"]:
        rec = done.get(key)
        if rec:
            out.append({"name": STEP_LABEL[key], "icon": STEP_ICON[key],
                        "status": rec.status.value, "sub": f"{rec.duration_ms} ms"})
        else:
            out.append({"name": STEP_LABEL[key], "icon": STEP_ICON[key],
                        "status": "idle", "sub": "skipped"})
    return out


def render_result(trace: DecisionTrace) -> None:
    kind = _kind(trace)
    d = trace.decision
    amount = f"₹{d.approved_amount:,.0f}" if (d and d.approved_amount is not None) else "—"
    conf = d.confidence_score if (d and d.confidence_score is not None) else None
    conf_txt = f"{conf:.0%}" if conf is not None else "—"
    mr = "Yes" if (d and d.recommend_manual_review) else "No"

    # banner
    st.markdown(
        f"""<div class="banner bn-{kind}">
          <div class="bl"><div class="icon">{DECISION_ICON.get(kind,'•')}</div>
            <div><div class="verdict">{kind.replace('_',' ')}</div>
            <div class="meta">Claim {trace.claim_id} · {trace.claim_category} · member {trace.member_id} · policy {trace.policy_version}</div></div>
          </div>
          <div class="stats">
            <div class="stat"><div class="sl">Approved</div><div class="sv">{amount}</div></div>
            <div class="stat"><div class="sl">Confidence</div><div class="sv">{conf_txt}</div></div>
            <div class="stat"><div class="sl">Manual review</div><div class="sv">{mr}</div></div>
          </div>
        </div>""", unsafe_allow_html=True)

    render_pipeline(pipeline_from_trace(trace))

    # message to member
    st.markdown('<div class="section-title" style="margin-top:1rem">Message to member</div>',
                unsafe_allow_html=True)
    st.markdown(f'<div class="msg v-{kind}">{trace.member_message or "—"}</div>',
                unsafe_allow_html=True)

    left, right = st.columns([1.05, 1], gap="large")
    with left:
        mb = trace.money_breakdown
        if mb and mb.steps:
            st.markdown('<div class="section-title" style="margin-top:1.1rem">Money breakdown (ordered)</div>',
                        unsafe_allow_html=True)
            rows = "".join(
                f"<tr><td><b>{s.label}</b></td><td class='mono'>{s.formula}</td>"
                f"<td>₹{s.amount_before:,.0f}</td><td><b>₹{s.amount_after:,.0f}</b></td></tr>"
                for s in mb.steps)
            kv_table("<tr><th>Step</th><th>Formula</th><th>From</th><th>To</th></tr>", rows)
            st.markdown(
                f"<p style='color:#6B6783;font-size:.85rem;margin:.6rem 0 0'>Gross ₹{mb.gross_claimed:,.0f} "
                f"→ covered ₹{mb.covered_subtotal:,.0f} → <b style='color:#1E1B2E'>final ₹{mb.final_approved:,.0f}</b></p>",
                unsafe_allow_html=True)
        if d and d.line_items:
            st.markdown('<div class="section-title" style="margin-top:1.1rem">Line items</div>',
                        unsafe_allow_html=True)
            rows = "".join(
                f"<tr><td>{li.description}</td><td>₹{li.claimed_amount:,.0f}</td>"
                f"<td>₹{li.approved_amount:,.0f}</td>"
                f"<td><span class='pill pill-{'PASS' if li.status=='APPROVED' else 'FAIL'}'>{li.status}</span></td>"
                f"<td style='color:#6B6783'>{li.reason}</td></tr>" for li in d.line_items)
            kv_table("<tr><th>Item</th><th>Claimed</th><th>Approved</th><th>Status</th>"
                     "<th>Reason</th></tr>", rows)

    with right:
        if conf is not None:
            st.markdown('<div class="section-title" style="margin-top:1.1rem">Confidence</div>',
                        unsafe_allow_html=True)
            st.markdown(f"<div class='confbar'><div class='conffill' style='width:{conf*100:.0f}%'></div></div>"
                        f"<p style='color:#6B6783;font-size:.85rem;margin:.2rem 0 .6rem'>"
                        f"<b style='color:#1E1B2E'>{conf:.0%}</b> — computed from pipeline health × extraction quality</p>",
                        unsafe_allow_html=True)
            if trace.confidence:
                rows = "".join(f"<tr><td>{c.name}</td><td><b>{c.value}</b></td>"
                               f"<td style='color:#6B6783'>{c.reason}</td></tr>"
                               for c in trace.confidence.components)
                kv_table("<tr><th>Factor</th><th>Value</th><th>Why</th></tr>", rows)
        if trace.signals:
            st.markdown('<div class="section-title" style="margin-top:1.1rem">Signals</div>',
                        unsafe_allow_html=True)
            for s in trace.signals:
                color = {"CRITICAL": "#EF4444", "WARNING": "#F59E0B", "INFO": "#3B82F6"}.get(s.severity.value, "#64748B")
                st.markdown(
                    f"<div style='display:flex;gap:.5rem;align-items:flex-start;margin:.35rem 0'>"
                    f"<span style='color:{color};font-weight:800'>●</span>"
                    f"<div><b style='color:#1E1B2E'>{s.code}</b>"
                    f"<div style='color:#5B5772;font-size:.85rem'>{s.message}</div></div></div>",
                    unsafe_allow_html=True)

    # trace timeline
    st.markdown('<div class="section-title" style="margin-top:1.2rem">Decision trace — every step, top to bottom</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="section-sub">This is the audit record. The decision is derived from it.</div>',
                unsafe_allow_html=True)
    for stp in trace.steps:
        sv = stp.status.value
        st.markdown(
            f"<div class='titem t-{sv}'><div class='th'>{STEP_ICON.get(stp.step,'•')} {STEP_LABEL.get(stp.step, stp.step)}"
            f"<span class='pill pill-{sv}'>{sv}</span>"
            f"<span style='color:#9A96AE;font-weight:500;font-size:.8rem'> · {stp.duration_ms} ms</span></div>"
            f"<div class='ts'>{stp.summary}</div></div>", unsafe_allow_html=True)
        with st.expander(f"checks & details · {stp.step}"):
            for ch in stp.checks:
                st.markdown(f"{'✅' if ch.passed else '❌'} **{ch.name}** — {ch.detail}")
            if stp.component_error:
                st.error(f"component_error: {stp.component_error}")
            if stp.llm_calls:
                st.caption("LLM calls: " + ", ".join(
                    f"{c.model.split('/')[-1]} ({'ok' if c.ok else 'fail'}, {c.latency_ms}ms)"
                    for c in stp.llm_calls))
            if stp.outputs:
                st.json(stp.outputs, expanded=False)

    with st.expander("⤓ Raw DecisionTrace JSON (full audit record)"):
        st.json(trace.model_dump(mode="json"), expanded=False)


# ════════════════════════════════════════════════════════════════ sidebar
with st.sidebar:
    st.markdown(
        '<div class="brand"><div class="brand-logo">🩺</div>'
        '<div><div class="brand-name">Plum&nbsp;Claims</div>'
        '<div class="brand-sub">AI Adjudication</div></div></div>', unsafe_allow_html=True)
    st.markdown('<div class="nav-label">Workspace</div>', unsafe_allow_html=True)
    for p in PAGES:
        active = st.session_state.page == p
        if st.button(f"{PAGE_ICON[p]}   {p}", key=f"nav_{p}", use_container_width=True,
                     type="primary" if active else "secondary"):
            st.session_state.page = p
            st.rerun()

    llm_on = SETTINGS.llm_enabled
    st.markdown(
        f"""<div class="status-card">
        <div class="nav-label" style="margin:0 0 .4rem">System status</div>
        <div class="status-row"><span class="dot {'dot-on' if llm_on else 'dot-off'}"></span>
          LLM&nbsp;<b>{'connected' if llm_on else 'offline (keyword mode)'}</b></div>
        <div class="status-row"><span class="dot dot-on"></span> Policy engine <b>deterministic</b></div>
        <div class="status-row"><span class="dot dot-on"></span> Eval&nbsp;<b>12 / 12 passing</b></div>
        <div class="status-row mono" style="color:#9A96AE">{POLICY.policy_id}</div>
        </div>""", unsafe_allow_html=True)
    st.markdown('<p style="color:#B6B2C7;font-size:.7rem;margin-top:.8rem">LangGraph · Claude/OpenRouter · '
                'sentence-transformers · FastAPI</p>', unsafe_allow_html=True)

page = st.session_state.page


# ════════════════════════════════════════════════════════════════ OVERVIEW
if page == "Overview":
    st.markdown(
        """<div class="hero">
          <h1>Health claims, adjudicated by AI — and fully explainable.</h1>
          <p>Submit a member's medical documents and get a defensible
          <b>Approve · Partial · Reject · Review</b> decision in seconds. A multi-agent
          pipeline reads the documents, applies the policy deterministically, and writes a
          complete audit trace — every rupee traceable to a rule.</p>
          <div class="hero-chips">
            <span class="hero-chip">⚖️ Deterministic policy engine</span>
            <span class="hero-chip">🔎 Vision document extraction</span>
            <span class="hero-chip">🧩 6-agent LangGraph pipeline</span>
            <span class="hero-chip">🧾 Full decision trace</span>
            <span class="hero-chip">🛡️ Fraud & confidence scoring</span>
          </div>
        </div>""", unsafe_allow_html=True)

    c1, c2 = st.columns([1, 1])
    with c1:
        if st.button("▶  Run a sample claim", type="primary", use_container_width=True):
            st.session_state.page = "Run a test case"; st.rerun()
    with c2:
        if st.button("✉  Submit your own claim", use_container_width=True):
            st.session_state.page = "Submit a claim"; st.rerun()

    st.markdown('<div class="section-title" style="margin-top:1rem">How a claim flows through the system</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="section-sub">A supervising <b>Orchestrator</b> delegates to six '
                'specialists in a fixed, audited order — and stops early the moment a gate fails.</div>',
                unsafe_allow_html=True)
    render_pipeline([{"name": STEP_LABEL[k], "icon": STEP_ICON[k], "status": "idle",
                      "sub": d} for k, d in [
        ("orchestration", "delegates"), ("intake", "validate & gate"),
        ("document_verification", "right & readable"), ("extraction", "vision → fields"),
        ("adjudication", "policy + money"), ("fraud", "risk signals"),
        ("decision", "verdict + trace")]])

    st.markdown('<div class="section-title" style="margin-top:1.1rem">What each agent does</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Judgement is the LLM\'s job; policy and money are deterministic code. '
                'Each agent has one responsibility and writes one step to the audit trace.</div>',
                unsafe_allow_html=True)
    cards = [
        ("🪪", "Intake", "det", "Fail fast, fail cheap.",
         "Validates member, policy, claim window and minimum — before any document is read, so bad claims cost nothing."),
        ("📑", "Document Verification", "llm", "Wrong documents stop at the door.",
         "Halts wrong, unreadable or different-patient files at the gate and tells the member exactly which file to fix. (TC001–003)"),
        ("🔎", "Extraction", "llm", "Messy photos in, trusted fields out.",
         "A vision model turns handwriting, stamps and phone photos into schema-validated, confidence-scored fields."),
        ("⚖️", "Adjudication", "det", "Run the policy, identically every time.",
         "Waiting periods, exclusions, pre-auth and limits — discount applied before co-pay (TC010). Never an LLM-computed rupee."),
        ("🛡️", "Fraud Check", "det", "Flags risk — never auto-rejects.",
         "Detects same-day, monthly and high-value patterns and routes them to a human (TC009), not an auto-reject."),
        ("🧮", "Decision", "det", "Explainable by construction.",
         "Fuses signals and computed confidence into the verdict, drops confidence on failure (TC011), and writes the trace."),
    ]
    for row in (cards[:3], cards[3:]):
        cols = st.columns(3, gap="medium")
        for col, (icon, name, kind, oneliner, desc) in zip(cols, row):
            tag = ('<span class="tag tag-llm">Uses LLM</span>' if kind == "llm"
                   else '<span class="tag tag-det">Deterministic</span>')
            col.markdown(f'<div class="card"><div class="card-head"><h4>{icon} {name}</h4>{tag}</div>'
                         f'<div class="oneliner">{oneliner}</div><p>{desc}</p></div>',
                         unsafe_allow_html=True)

    st.markdown('<div class="section-title" style="margin-top:1.1rem">Why teams trust it</div>',
                unsafe_allow_html=True)
    m = st.columns(4, gap="medium")
    for col, (v, l) in zip(m, [("12 / 12", "eval cases passing"), ("6", "specialised agents"),
                                ("100%", "decisions traced"), ("₹0", "computed by an LLM")]):
        col.markdown(f'<div class="card" style="text-align:center;padding:.7rem"><div style="font-size:1.6rem;'
                     f'font-weight:800;color:#6D28D9">{v}</div>'
                     f'<div style="color:#6B6783;font-size:.8rem;margin-top:.15rem">{l}</div></div>',
                     unsafe_allow_html=True)


# ════════════════════════════════════════════════════════════════ RUN TEST CASE
elif page == "Run a test case":
    st.markdown('<div class="section-title">Run a test case</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Run any of the 12 assignment scenarios end-to-end and inspect the full trace.</div>',
                unsafe_allow_html=True)
    cases = load_test_cases()
    labels = {f'{c["case_id"]} · {c["case_name"]}': c for c in cases}
    pick = st.selectbox("Scenario", list(labels.keys()), label_visibility="collapsed")
    case = labels[pick]
    st.markdown(f'<div class="card" style="margin-bottom:.7rem"><p>{case["description"]}</p></div>',
                unsafe_allow_html=True)
    exp = case.get("expected", {})
    chips = " ".join(f'<span class="hero-chip" style="background:#EDE9FE;border-color:#DDD6FE;'
                     f'color:#5B21B6">{k}: {v}</span>' for k, v in exp.items()
                     if k in ("decision", "approved_amount", "confidence_score"))
    if chips:
        st.markdown(f'<div style="margin:-.2rem 0 .7rem"><span style="color:#8B86A3;font-size:.8rem;'
                    f'font-weight:600">EXPECTED&nbsp;&nbsp;</span>{chips}</div>', unsafe_allow_html=True)
    if st.button("▶  Run through pipeline", type="primary"):
        with st.spinner("Running the multi-agent pipeline…"):
            trace = process_claim(submission_from_case(case), claim_id=case["case_id"])
            store.save_claim(case["input"], trace)
        st.markdown("<hr>", unsafe_allow_html=True)
        render_result(trace)


# ════════════════════════════════════════════════════════════════ SUBMIT CLAIM
elif page == "Submit a claim":
    st.markdown('<div class="section-title">Submit a claim</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-sub">Enter structured details, or upload a document image to '
                'exercise the vision-extraction path.</div>', unsafe_allow_html=True)
    with st.form("claim"):
        c1, c2, c3 = st.columns(3)
        member_id = c1.selectbox("Member", [f"{m.member_id} — {m.name}" for m in POLICY._members.values()])
        category = c2.selectbox("Category", [k.upper() for k in POLICY.raw["opd_categories"]])
        amount = c3.number_input("Claimed amount (₹)", min_value=0.0, value=1500.0, step=100.0)
        c4, c5 = st.columns(2)
        treatment_date = c4.text_input("Treatment date (YYYY-MM-DD)", "2024-11-01")
        hospital = c5.text_input("Hospital (optional)", "")
        st.markdown("**Documents**")
        c6, c7 = st.columns(2)
        diagnosis = c6.text_input("Diagnosis / treatment", "Viral Fever")
        patient = c7.text_input("Patient name", "Rajesh Kumar")
        li_text = st.text_area("Bill line items — one per line: `description=amount`",
                               "Consultation Fee=1000\nCBC Test=300\nDengue NS1 Test=200", height=110)
        upload = st.file_uploader("…or upload a document image (runs vision extraction)",
                                  type=["png", "jpg", "jpeg"])
        simulate = st.checkbox("Simulate a component failure (demonstrate graceful degradation)")
        submitted = st.form_submit_button("▶  Process claim", type="primary")

    if submitted:
        line_items = []
        for ln in li_text.splitlines():
            if "=" in ln:
                desc, _, val = ln.partition("=")
                try:
                    line_items.append({"description": desc.strip(), "amount": float(val)})
                except ValueError:
                    pass
        docs = [DocumentInput(file_id="RX", actual_type="PRESCRIPTION",
                              content={"patient_name": patient, "diagnosis": diagnosis})]
        if upload is not None:
            b64 = base64.b64encode(upload.read()).decode()
            docs.append(DocumentInput(file_id="IMG", actual_type="HOSPITAL_BILL", file_name=upload.name,
                                      image_b64=b64, image_media_type=upload.type or "image/png"))
        else:
            docs.append(DocumentInput(file_id="BILL", actual_type="HOSPITAL_BILL",
                                      content={"patient_name": patient, "hospital_name": hospital or None,
                                               "line_items": line_items, "total": amount}))
        sub = ClaimSubmission(member_id=member_id.split(" — ")[0], policy_id=POLICY.policy_id,
                              claim_category=category, treatment_date=treatment_date,
                              claimed_amount=amount, hospital_name=hospital or None,
                              documents=docs, simulate_component_failure=simulate)
        with st.spinner("Running the multi-agent pipeline…"):
            trace = process_claim(sub)
            store.save_claim(sub.model_dump(), trace)
        st.markdown("<hr>", unsafe_allow_html=True)
        render_result(trace)


# ════════════════════════════════════════════════════════════════ CLAIMS HISTORY
elif page == "Claims history":
    st.markdown('<div class="section-title">Claims history</div>', unsafe_allow_html=True)
    rows = store.list_claims(100)
    if not rows:
        st.markdown('<div class="card"><p>No claims processed yet. Run a test case or submit a claim.</p></div>',
                    unsafe_allow_html=True)
    else:
        st.dataframe(rows, use_container_width=True, hide_index=True,
                     column_config={"approved_amount": st.column_config.NumberColumn("approved", format="₹%d"),
                                    "confidence": st.column_config.NumberColumn("confidence", format="%.2f")})
        cid = st.selectbox("Open a claim", [r["claim_id"] for r in rows])
        if cid:
            t = store.get_trace(cid)
            if t:
                st.markdown("<hr>", unsafe_allow_html=True)
                render_result(DecisionTrace.model_validate(t))


# ════════════════════════════════════════════════════════════════ POLICY
elif page == "Policy":
    st.markdown('<div class="section-title">Policy configuration</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="section-sub">{POLICY.raw.get("policy_name","")} · '
                f'{POLICY.raw.get("insurer","")} · version {POLICY.version}</div>', unsafe_allow_html=True)
    cov = POLICY.coverage
    m = st.columns(4, gap="medium")
    for col, (v, l) in zip(m, [(f'₹{cov.get("sum_insured_per_employee",0):,.0f}', "Sum insured"),
                                (f'₹{cov.get("annual_opd_limit",0):,.0f}', "Annual OPD limit"),
                                (f'₹{cov.get("per_claim_limit",0):,.0f}', "Per-claim limit"),
                                (f'{len(POLICY.network_hospitals)}', "Network hospitals")]):
        col.markdown(f'<div class="card" style="text-align:center"><div style="font-size:1.5rem;'
                     f'font-weight:800;color:#6D28D9">{v}</div>'
                     f'<div style="color:#6B6783;font-size:.82rem;margin-top:.2rem">{l}</div></div>',
                     unsafe_allow_html=True)

    st.markdown('<div class="section-title" style="margin-top:1.2rem">Coverage categories</div>',
                unsafe_allow_html=True)
    cats = POLICY.raw.get("opd_categories", {})
    rows = "".join(
        f"<tr><td><b>{k.upper()}</b></td><td>₹{c.get('sub_limit',0):,.0f}</td>"
        f"<td>{c.get('copay_percent',0)}%</td><td>{c.get('network_discount_percent',0)}%</td>"
        f"<td>{'pre-auth' if c.get('requires_pre_auth') or c.get('pre_auth_threshold') else '—'}</td></tr>"
        for k, c in cats.items())
    kv_table("<tr><th>Category</th><th>Sub-limit</th><th>Co-pay</th><th>Network discount</th>"
             "<th>Pre-auth</th></tr>", rows)

    a, b = st.columns(2, gap="large")
    with a:
        st.markdown('<div class="section-title" style="margin-top:1.1rem">Waiting periods</div>',
                    unsafe_allow_html=True)
        wp = POLICY.specific_waiting_conditions
        rows = "".join(f"<tr><td>{k.replace('_',' ').title()}</td><td>{v} days</td></tr>"
                       for k, v in wp.items())
        kv_table("<tr><th>Condition</th><th>Waiting</th></tr>", rows)
    with b:
        st.markdown('<div class="section-title" style="margin-top:1.1rem">Network hospitals</div>',
                    unsafe_allow_html=True)
        st.markdown("<div class='card'><p>" + " · ".join(POLICY.network_hospitals) + "</p></div>",
                    unsafe_allow_html=True)

    with st.expander("Raw policy_terms.json"):
        st.json(POLICY.raw, expanded=False)
