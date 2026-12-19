"""CLI entrypoint for deterministic-verifier-gate."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .base import VerificationGate
from .benchmark import score_suite
from .tolerance import ToleranceNormalizer, ToleranceVerifier


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verifier-gate",
        description="Deterministic normalization and Decimal verification gate.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_norm = sub.add_parser("normalize", help="Normalize a prompt text file.")
    p_norm.add_argument("prompt_file", type=Path)

    p_ver = sub.add_parser("verify", help="Verify an extracted JSON file.")
    p_ver.add_argument("json_file", type=Path)
    p_ver.add_argument("--prompt-file", type=Path, default=None)

    p_demo = sub.add_parser("demo", help="Run before/after benchmark on a synthetic suite.")
    p_demo.add_argument("--suite", type=Path, required=True)

    args = parser.parse_args(argv)
    normalizer = ToleranceNormalizer()
    verifier = ToleranceVerifier()

    if args.cmd == "normalize":
        res = normalizer.normalize(args.prompt_file.read_text(encoding="utf-8"))
        print(json.dumps({"normalized_prompt": res.normalized_prompt, "notes": res.notes}, indent=2))
        return 0

    if args.cmd == "verify":
        extracted = json.loads(args.json_file.read_text(encoding="utf-8"))
        if args.prompt_file:
            gate = VerificationGate(normalizer, verifier)
            vr = gate.run(args.prompt_file.read_text(encoding="utf-8"), extracted)
        else:
            vr = verifier.verify(extracted)
        print(json.dumps({"status": vr.status, "error_reason": vr.error_reason, "payload": vr.payload}, indent=2))
        return 0

    suite = json.loads(args.suite.read_text(encoding="utf-8"))
    report = score_suite(suite)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
