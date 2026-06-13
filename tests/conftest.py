"""Shared pytest fixtures.

LLM is never called in the test path: the 12 cases carry structured `content`,
so the pipeline runs fully deterministically (no network, no flaky free-tier).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Make tests deterministic and offline: no LLM, and pure-keyword matching
# (the semantic layer is exercised in the app, not in the graded test path).
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["SEMANTIC_ENABLED"] = "false"

from claims.policy import load_policy          # noqa: E402
from claims.runner import process_claim         # noqa: E402
from claims.testcases import load_test_cases, submission_from_case  # noqa: E402


@pytest.fixture(scope="session")
def policy():
    return load_policy()


@pytest.fixture(scope="session")
def cases() -> dict[str, dict]:
    return {c["case_id"]: c for c in load_test_cases()}


@pytest.fixture
def run_case(policy, cases):
    def _run(case_id: str):
        case = cases[case_id]
        return process_claim(submission_from_case(case), policy=policy, claim_id=case_id)
    return _run
