from __future__ import annotations

import json
from pathlib import Path

from deterministic_verifier_gate import (
    NormalizationResult,
    Normalizer,
    ToleranceNormalizer,
    ToleranceVerifier,
    VerificationGate,
    VerificationResult,
    Verifier,
    score_suite,
)
from deterministic_verifier_gate.cli import main as cli_main


def test_plugin_interface_subclassing() -> None:
    class UpperNormalizer(Normalizer):
        def normalize(self, prompt: str) -> NormalizationResult:
            return NormalizationResult(normalized_prompt=prompt.upper(), context={"nominal": "10", "minus": "1", "plus": "1"})

    class EchoVerifier(Verifier):
        def verify(self, extracted, *, context=None) -> VerificationResult:
            return VerificationResult(status="OK", payload={"extracted": extracted, "context": context})

    gate = VerificationGate(UpperNormalizer(), EchoVerifier())
    res = gate.run("hello", {"status": "OK"})
    assert res.status == "OK"
    assert res.payload is not None
    assert res.payload["context"]["nominal"] == "10"


def test_tolerance_normalizer_and_verifier_decimal_precision() -> None:
    prompt = (
        "PRINT TEXT\n"
        "DIA 10.00 +/- 0.05 HOLE\n"
        "INSPECTED SIZE: 10.02\n"
        "POS 0.10 (M) |`A|~B(M)|C|\n"
        "MODIFIER NOTE: MMC\n"
        "CONVERT 2.0 in TO mm"
    )
    gate = VerificationGate(ToleranceNormalizer(), ToleranceVerifier())
    res = gate.run(prompt, {"status": "OK", "datums": ["M", "A", "B(M)", "C"]})
    assert res.status == "OK"
    assert res.payload is not None
    assert res.payload["low"] == 9.95
    assert res.payload["high"] == 10.05
    assert res.payload["bonus"] == 0.07
    assert res.payload["total"] == 0.17
    assert res.payload["converted"] == 50.8
    assert res.payload["datums"] == ["A", "B(M)", "C"]


def test_refusal_status_is_preserved_without_overlay() -> None:
    prompt = "PRINT TEXT\nDIA 10.00 +/- 0.05 HOLE\nINSPECTED SIZE: 10.02\nPOS 0.10 (M) |A|\nMODIFIER NOTE: MMC"
    gate = VerificationGate(ToleranceNormalizer(), ToleranceVerifier())
    res = gate.run(prompt, {"status": "CONFLICT", "error_reason": "bad datum"})
    assert res.status == "ERROR"
    assert res.payload is not None
    assert res.payload["low"] is None


def test_synthetic_benchmark_demo(capsys) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    suite = json.loads((repo_root / "examples" / "synthetic_tolerance_suite.json").read_text(encoding="utf-8"))
    report = score_suite(suite)
    assert report["raw_passed"] < report["gate_passed"]
    assert report["gate_accuracy"] == 1.0

    rc = cli_main(["demo", "--suite", str(repo_root / "examples" / "synthetic_tolerance_suite.json")])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["gate_passed"] == 3
