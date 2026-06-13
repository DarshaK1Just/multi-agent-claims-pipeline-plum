"""Shared enumerations for the claims pipeline."""
from __future__ import annotations

from enum import Enum


class DecisionType(str, Enum):
    APPROVED = "APPROVED"
    PARTIAL = "PARTIAL"
    REJECTED = "REJECTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class StepStatus(str, Enum):
    PASS = "PASS"          # step completed, checks passed
    FAIL = "FAIL"          # step completed, a hard check failed (e.g. rejection)
    STOP = "STOP"          # step halted the pipeline (early exit / gate)
    SKIPPED = "SKIPPED"    # step did not run
    DEGRADED = "DEGRADED"  # step hit an error but pipeline continued (TC011)


class StopReason(str, Enum):
    WRONG_DOCUMENT = "WRONG_DOCUMENT"
    UNREADABLE_DOCUMENT = "UNREADABLE_DOCUMENT"
    PATIENT_MISMATCH = "PATIENT_MISMATCH"
    MEMBER_NOT_FOUND = "MEMBER_NOT_FOUND"
    POLICY_INACTIVE = "POLICY_INACTIVE"
    SUBMISSION_WINDOW = "SUBMISSION_WINDOW"
    BELOW_MINIMUM = "BELOW_MINIMUM"


class RejectionReason(str, Enum):
    WAITING_PERIOD = "WAITING_PERIOD"
    PRE_AUTH_MISSING = "PRE_AUTH_MISSING"
    PER_CLAIM_EXCEEDED = "PER_CLAIM_EXCEEDED"
    ANNUAL_LIMIT_EXCEEDED = "ANNUAL_LIMIT_EXCEEDED"
    SUB_LIMIT_EXCEEDED = "SUB_LIMIT_EXCEEDED"
    EXCLUDED_CONDITION = "EXCLUDED_CONDITION"
    EXCLUDED_PROCEDURE = "EXCLUDED_PROCEDURE"
    CATEGORY_NOT_COVERED = "CATEGORY_NOT_COVERED"
    NO_COVERED_LINE_ITEMS = "NO_COVERED_LINE_ITEMS"


class SignalSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"
