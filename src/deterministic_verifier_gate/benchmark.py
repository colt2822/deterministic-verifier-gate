"""Before/after synthetic benchmark scorer for VerificationGate."""
from __future__ import annotations

from typing import Any

from .base import VerificationGate
from .tolerance import ToleranceNormalizer, ToleranceVerifier

_NUMERIC_FIELDS = ("low", "high", "bonus", "total", "pitch_mm", "drill_mm", "converted")


def _matches_expected(actual: dict[str, Any] | None, expected: dict[str, Any]) -> bool:
    if not isinstance(actual, dict):
        return False
    if actual.get("status") != expected.get("status"):
        return False
    for k in _NUMERIC_FIELDS:
        if k in expected and expected[k] is not None:
            val = actual.get(k)
            if val is None or abs(float(val) - float(expected[k])) > 1e-5:
                return False
    if "datums" in expected and expected["datums"] is not None:
        if actual.get("datums") != expected["datums"]:
            return False
    return True


def score_suite(cases: list[dict[str, Any]], gate: VerificationGate | None = None) -> dict[str, Any]:
    """Compare raw model outputs vs. gate-verified outputs on a synthetic suite."""
    active_gate = gate or VerificationGate(ToleranceNormalizer(), ToleranceVerifier())
    raw_pass = 0
    gate_pass = 0
    details = []

    for case in cases:
        raw_ok = _matches_expected(case.get("raw_output"), case["expected"])
        res = active_gate.run(case["prompt"], case.get("raw_output"))
        gate_ok = _matches_expected(res.payload, case["expected"])
        raw_pass += int(raw_ok)
        gate_pass += int(gate_ok)
        details.append({
            "id": case["id"],
            "raw_pass": raw_ok,
            "gate_pass": gate_ok,
            "gate_status": res.status,
        })

    total = len(cases)
    return {
        "total": total,
        "raw_passed": raw_pass,
        "gate_passed": gate_pass,
        "raw_accuracy": round(raw_pass / total, 4) if total else 0.0,
        "gate_accuracy": round(gate_pass / total, 4) if total else 0.0,
        "details": details,
    }
