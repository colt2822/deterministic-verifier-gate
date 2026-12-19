"""CLI entrypoint for deterministic-verifier-gate."""
from __future__ import annotations

import argparse
import json
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .base import VerificationGate
from .benchmark import score_suite
from .tolerance import ToleranceNormalizer, ToleranceVerifier


def _get_version() -> str:
    try:
        return version("deterministic-verifier-gate")
    except PackageNotFoundError:
        return "0.1.0"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ValueError(f"File not found: {path}")
    except IsADirectoryError:
        raise ValueError(f"Expected a file, got a directory: {path}")
    except OSError as exc:
        raise ValueError(f"Cannot read file {path}: {exc}")


def _read_json(path: Path) -> object:
    text = _read_text(path)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc.msg} (line {exc.lineno}, col {exc.colno})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verifier-gate",
        description="Deterministic normalization and Decimal verification gate.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {_get_version()}",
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

    try:
        if args.cmd == "normalize":
            res = normalizer.normalize(_read_text(args.prompt_file))
            print(json.dumps({"normalized_prompt": res.normalized_prompt, "notes": res.notes}, indent=2))
            return 0

        if args.cmd == "verify":
            extracted = _read_json(args.json_file)
            if not isinstance(extracted, dict):
                raise ValueError(f"Expected a JSON object in {args.json_file}, got {type(extracted).__name__}")
            if args.prompt_file:
                gate = VerificationGate(normalizer, verifier)
                vr = gate.run(_read_text(args.prompt_file), extracted)
            else:
                vr = verifier.verify(extracted)
            print(json.dumps({"status": vr.status, "error_reason": vr.error_reason, "payload": vr.payload}, indent=2))
            return 0

        suite = _read_json(args.suite)
        if not isinstance(suite, list):
            raise ValueError(f"Expected a JSON array in {args.suite}, got {type(suite).__name__}")
        report = score_suite(suite)
        print(json.dumps(report, indent=2))
        return 0
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
