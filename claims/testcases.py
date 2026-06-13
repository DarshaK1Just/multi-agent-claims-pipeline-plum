"""Load the 12 assignment test cases and map them onto ClaimSubmission."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from claims.config import get_settings
from claims.models import ClaimSubmission, DocumentInput


@lru_cache
def load_test_cases() -> list[dict]:
    path = Path(get_settings().test_cases_path)
    return json.loads(path.read_text()).get("test_cases", [])


def submission_from_case(case: dict) -> ClaimSubmission:
    inp = dict(case["input"])
    docs = [DocumentInput(**d) for d in inp.pop("documents", [])]
    return ClaimSubmission(documents=docs, **{
        k: v for k, v in inp.items() if k in ClaimSubmission.model_fields
    })


def get_case(case_id: str) -> dict | None:
    return next((c for c in load_test_cases() if c["case_id"] == case_id), None)
