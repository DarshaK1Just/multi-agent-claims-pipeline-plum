"""Load and cache the policy configuration from JSON."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from claims.config import get_settings
from claims.models import Policy


def load_policy(path: str | Path | None = None) -> Policy:
    p = Path(path) if path else Path(get_settings().policy_path)
    raw = json.loads(p.read_text())
    return Policy(raw)


@lru_cache
def get_policy() -> Policy:
    return load_policy()
