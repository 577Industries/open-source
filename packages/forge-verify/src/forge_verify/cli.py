"""Standalone zero-trust CLI (`forge-verify`) for all five 577i Forge Passport formats."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from forge_verify.verifier import verify_any_passport


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="forge-verify",
        description=(
            "Independently verify any 577i Forge Cryptographic Passport "
            "(OS Model, OS Graduation, Kinetic, Evolve, Qubit) offline."
        ),
    )
    parser.add_argument("passport_dir", type=Path, help="Path to exported Passport directory")
    parser.add_argument("--weights", type=Path, default=None, help="Optional model weights file to verify bit-for-bit")
    parser.add_argument(
        "--trace", type=Path, default=None, help="Optional agent action trace JSON to verify end-to-end"
    )
    parser.add_argument(
        "--trusted-ed25519-key-id",
        action="append",
        default=None,
        help="Optional out-of-band trusted Ed25519 authority key fingerprint (repeatable)",
    )
    parser.add_argument(
        "--trusted-mldsa65-key-id",
        action="append",
        default=None,
        help="Optional out-of-band trusted ML-DSA-65 authority key fingerprint (repeatable)",
    )
    parser.add_argument(
        "--allow-classical-only",
        action="store_true",
        help="Allow v0.1 bundles signed only with Ed25519 (without ML-DSA-65)",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args(argv)

    report = verify_any_passport(
        passport_dir=args.passport_dir,
        weights_path=args.weights,
        agent_trace_path=args.trace,
        require_post_quantum=not args.allow_classical_only,
        trusted_ed25519_key_ids=args.trusted_ed25519_key_id,
        trusted_mldsa65_key_ids=args.trusted_mldsa65_key_id,
    )
    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        status = "VERIFIED" if report.verified else "FAILED"
        pqc = "Ed25519 + NIST FIPS 204 ML-DSA-65" if report.post_quantum_verified else "Ed25519 only"
        print(
            f"[{status}] {report.passport_kind} ({pqc}) — id={report.passport_id} subject={report.model_id}"
        )
        print(
            f"  Issuer keys: ed25519={report.issuer_ed25519_key_id} "
            f"mldsa65={report.issuer_mldsa65_key_id} trust_pinned={report.issuer_trust_verified}"
        )
        for chk in report.checks:
            mark = "PASS" if chk.passed else "FAIL"
            print(f"  [{mark}] {chk.name}: {chk.detail}")
    return 0 if report.verified else 1


if __name__ == "__main__":
    sys.exit(main())
