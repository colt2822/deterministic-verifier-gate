# deterministic-verifier-gate

[![CI](https://github.com/colt2822/deterministic-verifier-gate/actions/workflows/ci.yml/badge.svg)](https://github.com/colt2822/deterministic-verifier-gate/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)

Deterministic pre-extraction normalizer and `Decimal` post-extraction verification gate for LLM outputs.

## Why This Exists

LLM extractors frequently make floating-point arithmetic errors on tolerance limits, GD&T bonus calculations, thread pitch/tap-drill math, and unit conversions, or get tripped up by OCR speckle inside datum frames. `deterministic-verifier-gate` normalizes prompts before extraction and recomputes authoritative numeric fields with `Decimal` (`ROUND_HALF_UP`) after extraction. When the upstream extractor reports a refusal status (`ERROR`, `CONFLICT`, `INVALID`, `UNREADABLE`, `NEEDS_REVIEW`), the gate preserves the refusal without overlaying values.

## Architecture

```
  Prompt Text ──▶ [ Normalizer ] ──▶ Normalized Prompt + Authoritative Context
                                                   │
  LLM Output  ─────────────────────────────────────▼
                                            [ Verifier Gate ]
                                                   │
                       ┌───────────────────────────┴───────────────────────────┐
                       ▼                                                       ▼
               status == "OK"                                        Refusal Statuses
       Overlay Decimal-verified values                     Preserve ERROR/CONFLICT/INVALID/
       (reject NaN/Inf, strip OCR speckle)                 UNREADABLE/NEEDS_REVIEW untouched
```

- **Plugin Interfaces (`base.py`)**: `Normalizer` and `Verifier` abstract base classes composed by `VerificationGate`.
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
  "raw_passed": 0,
  "gate_passed": 3,
  "raw_accuracy": 0.0,
  "gate_accuracy": 1.0,
  "details": [
    {
      "id": "synth-hole-mmc-01",
      "raw_pass": false,
      "gate_pass": true,
      "gate_status": "OK"
    },
    {
      "id": "synth-metric-thread-02",
      "raw_pass": false,
      "gate_pass": true,
      "gate_status": "OK"
    },
    {
      "id": "synth-refusal-03",
      "raw_pass": false,
      "gate_pass": true,
      "gate_status": "ERROR"
    }
  ]
}
```

Licensed under Apache-2.0.
