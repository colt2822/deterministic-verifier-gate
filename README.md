# deterministic-verifier-gate

Deterministic pre-extraction normalization and `Decimal` post-extraction verification gate. Python 3.10+, zero runtime dependencies.

## Problem

LLM extractors frequently make floating-point arithmetic errors on tolerance limits, GD&T bonus calculations, thread pitch/tap-drill math, and unit conversions, or get tripped up by OCR speckle inside datum frames.

## Architecture

- **Plugin Interfaces (`base.py`)**: `Normalizer` and `Verifier` abstract base classes composed by `VerificationGate`. Authoritative single-value context is overlaid only when `status == "OK"`, preserving refusal statuses (`ERROR`, `CONFLICT`, `INVALID`, `UNREADABLE`, `NEEDS_REVIEW`).
- **Tolerance Implementation (`tolerance.py`)**: `ToleranceNormalizer` and `ToleranceVerifier` using `Decimal` (`ROUND_HALF_UP` to 6 decimal places), imperial/metric thread parsing, title-block tolerance matching, OCR datum-frame speckle stripping, and NaN/Inf rejection.
- **Benchmark (`benchmark.py`)**: Before/after scorer comparing raw model outputs against gate-verified outputs.

## 60-Second Quickstart

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
verifier-gate demo --suite examples/synthetic_tolerance_suite.json
```

Sample output:

```json
{
  "total": 3,
  "raw_passed": 1,
  "gate_passed": 3,
  "raw_accuracy": 0.3333,
  "gate_accuracy": 1.0
}
```

Licensed under Apache-2.0.
