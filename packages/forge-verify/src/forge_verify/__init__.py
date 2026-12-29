"""Standalone zero-trust offline verifier for 577i Post-Quantum Cryptographic Passports."""

from forge_verify.verifier import (
    CANONICAL_FORMAT_VERSION,
    SUPPORTED_SUITE_KINDS,
    VerificationCheck,
    VerificationReport,
    canonical_json_bytes,
    compute_ed25519_key_id,
    compute_mldsa65_key_id,
    sha256_file,
    sha256_json,
    verify_any_passport,
    verify_ed25519_pem,
    verify_merkle_inclusion_proof,
    verify_mldsa65_b64,
    verify_model_passport,
    verify_suite_passport,
)

__version__ = "2.0.0"

__all__ = [
    "CANONICAL_FORMAT_VERSION",
    "SUPPORTED_SUITE_KINDS",
    "VerificationCheck",
    "VerificationReport",
    "canonical_json_bytes",
    "compute_ed25519_key_id",
    "compute_mldsa65_key_id",
    "sha256_file",
    "sha256_json",
    "verify_any_passport",
    "verify_ed25519_pem",
    "verify_merkle_inclusion_proof",
    "verify_mldsa65_b64",
    "verify_model_passport",
    "verify_suite_passport",
]
