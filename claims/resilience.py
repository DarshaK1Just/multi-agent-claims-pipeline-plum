"""Graceful-degradation wrapper for pipeline steps (TC011).

Every agent node runs its core logic through `resilient_step`. If the core
raises — a real bug, an LLM timeout, or the `simulate_component_failure` test
hook — we record a DEGRADED step, attach the error, and let the pipeline
continue with whatever state exists. The pipeline never crashes; the failure is
visible in the trace and pulls confidence down.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from claims.models import StepRecord, StepStatus


@dataclass
class StepResult:
    record: StepRecord
    updates: dict = field(default_factory=dict)
    halt: bool = False          # stop the pipeline here (gate / early exit)
    degraded: bool = False


def resilient_step(step_name: str, simulate: bool, core: Callable[[], StepResult]) -> StepResult:
    t0 = time.time()
    try:
        if simulate:
            raise RuntimeError(
                f"Simulated failure injected into the '{step_name}' component (test hook)."
            )
        result = core()
        result.record.duration_ms = int((time.time() - t0) * 1000)
        return result
    except Exception as exc:  # noqa: BLE001 - we deliberately catch everything
        rec = StepRecord(
            step=step_name,
            status=StepStatus.DEGRADED,
            duration_ms=int((time.time() - t0) * 1000),
            summary=f"'{step_name}' failed and was skipped; pipeline continued in degraded mode.",
            component_error=str(exc),
            confidence_delta=0.0,
        )
        return StepResult(record=rec, updates={}, halt=False, degraded=True)
