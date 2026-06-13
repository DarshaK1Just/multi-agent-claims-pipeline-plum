"""Fast end-to-end smoke: run all 12 cases, print a one-line verdict each."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from claims.runner import process_claim                       # noqa: E402
from claims.testcases import load_test_cases, submission_from_case  # noqa: E402

for case in load_test_cases():
    t = process_claim(submission_from_case(case), claim_id=case["case_id"])
    d = t.decision
    dec = (d.decision.value if (d and d.decision) else "STOP")
    amt = f"₹{d.approved_amount:,.0f}" if (d and d.approved_amount is not None) else "—"
    conf = f"{d.confidence_score:.2f}" if (d and d.confidence_score is not None) else "—"
    steps = "→".join(s.step[:4] for s in t.steps)
    print(f"{case['case_id']:6} {dec:14} {amt:>9} conf={conf:5} | {steps}")
    print(f"        msg: {t.member_message[:120]}")
