"""Typed wrapper around policy_terms.json.

Policy logic is *never* hardcoded in the agents — everything is read through this
wrapper from the JSON file (a hard requirement of the assignment).
"""
from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel


class Member(BaseModel):
    member_id: str
    name: str
    date_of_birth: str | None = None
    gender: str | None = None
    relationship: str | None = None
    join_date: str | None = None
    primary_member_id: str | None = None
    dependents: list[str] = []


class Policy:
    """Read-only typed accessors over the raw policy dict."""

    def __init__(self, raw: dict[str, Any]):
        self.raw = raw
        self._members: dict[str, Member] = {}
        for m in raw.get("members", []):
            try:
                self._members[m["member_id"]] = Member(**m)
            except Exception:
                pass

    # -- identity ---------------------------------------------------------------
    @property
    def policy_id(self) -> str:
        return self.raw.get("policy_id", "UNKNOWN")

    @property
    def version(self) -> str:
        h = self.raw.get("policy_holder", {})
        return f"{self.policy_id}@{h.get('policy_start_date', '?')}..{h.get('policy_end_date', '?')}"

    @property
    def is_active(self) -> bool:
        return self.raw.get("policy_holder", {}).get("renewal_status") == "ACTIVE"

    def member(self, member_id: str) -> Member | None:
        return self._members.get(member_id)

    # -- coverage ---------------------------------------------------------------
    @property
    def coverage(self) -> dict:
        return self.raw.get("coverage", {})

    @property
    def per_claim_limit(self) -> float | None:
        return self.coverage.get("per_claim_limit")

    @property
    def annual_opd_limit(self) -> float | None:
        return self.coverage.get("annual_opd_limit")

    def category(self, claim_category: str) -> dict:
        """opd_categories entry for a claim category (case-insensitive)."""
        return self.raw.get("opd_categories", {}).get(claim_category.lower(), {})

    # -- documents --------------------------------------------------------------
    def document_requirements(self, claim_category: str) -> dict:
        return self.raw.get("document_requirements", {}).get(claim_category.upper(),
                                                             {"required": [], "optional": []})

    # -- waiting periods --------------------------------------------------------
    @property
    def waiting_periods(self) -> dict:
        return self.raw.get("waiting_periods", {})

    @property
    def specific_waiting_conditions(self) -> dict[str, int]:
        return self.waiting_periods.get("specific_conditions", {})

    @property
    def initial_waiting_days(self) -> int:
        return int(self.waiting_periods.get("initial_waiting_period_days", 0))

    # -- exclusions -------------------------------------------------------------
    @property
    def exclusions(self) -> dict:
        return self.raw.get("exclusions", {})

    def all_exclusion_conditions(self) -> list[str]:
        ex = self.exclusions
        out = list(ex.get("conditions", []))
        out += ex.get("dental_exclusions", [])
        out += ex.get("vision_exclusions", [])
        return out

    # -- pre-authorisation ------------------------------------------------------
    @property
    def pre_authorization(self) -> dict:
        return self.raw.get("pre_authorization", {})

    # -- network ----------------------------------------------------------------
    @property
    def network_hospitals(self) -> list[str]:
        return self.raw.get("network_hospitals", [])

    def is_network_hospital(self, name: str | None) -> bool:
        if not name:
            return False
        n = name.strip().lower()
        return any(h.strip().lower() in n or n in h.strip().lower()
                   for h in self.network_hospitals)

    # -- submission / fraud -----------------------------------------------------
    @property
    def submission_rules(self) -> dict:
        return self.raw.get("submission_rules", {})

    @property
    def fraud_thresholds(self) -> dict:
        return self.raw.get("fraud_thresholds", {})

    # -- date helper ------------------------------------------------------------
    @staticmethod
    def parse_date(value: str | None) -> date | None:
        if not value:
            return None
        for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                from datetime import datetime
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
        return None
