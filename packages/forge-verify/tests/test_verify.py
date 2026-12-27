"""Standalone zero-trust tests for forge-verify (no proprietary dependencies)."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

from forge_verify import (
    canonical_json_bytes,
    verify_any_passport,
    verify_model_passport,
    verify_suite_passport,
)


def _build_signed_suite_passport(tmp_path: Path, kind: str) -> Path:
    pdir = tmp_path / f"passport_{kind}"
    pdir.mkdir(parents=True, exist_ok=True)

    artifact = pdir / "artifact.bin"
    artifact.write_bytes(b"577i-verified-artifact-payload")
    art_hash = hashlib.sha256(artifact.read_bytes()).hexdigest()

    ed_priv = Ed25519PrivateKey.generate()
    ed_pub_pem = ed_priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    ml_priv = MLDSA65PrivateKey.generate()
    ml_pub_b64 = base64.b64encode(
        ml_priv.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
    ).decode("ascii")

    (pdir / "authority_public_key.pem").write_bytes(ed_pub_pem)
    (pdir / "authority_mldsa65.pub.b64").write_text(ml_pub_b64, encoding="utf-8")

    leaf_payload = json.dumps({"kind": kind, "artifact_sha256": art_hash}, sort_keys=True)
    leaf_hash = hashlib.sha256(b"\x00" + leaf_payload.encode("utf-8")).hexdigest()

    cp_unsigned = {
        "tree_size": 1,
        "merkle_root": leaf_hash,
        "signer_key_id": "test-authority-1",
    }
    cp_bytes = canonical_json_bytes(cp_unsigned)
    merkle_proof = {
        "leaf_index": 0,
        "tree_size": 1,
        "payload_json": leaf_payload,
        "proof": [],
        "merkle_root": leaf_hash,
        "checkpoint": {
            **cp_unsigned,
            "signature_ed25519": base64.b64encode(ed_priv.sign(cp_bytes)).decode("ascii"),
            "signature_mldsa65": base64.b64encode(ml_priv.sign(cp_bytes)).decode("ascii"),
        },
    }
    (pdir / "merkle_proof.json").write_text(json.dumps(merkle_proof), encoding="utf-8")

    unsigned: dict[str, object] = {
        "passport_id": f"test_{kind}_001",
        "passport_kind": kind,
        "artifact_filename": "artifact.bin",
        "artifact_sha256": art_hash,
        "merkle_root": leaf_hash,
    }
    if kind == "forge_evolve_modernization":
        unsigned.update({"slice_id": "s1", "cases_compared": 60, "unexpected_violation_count": 0})
    elif kind == "forge_qubit_pqc":
        unsigned.update({"scan_id": "q1", "pqc_lab_all_verified": True, "cnsa2_readiness_pct": 85.0})
    else:
        unsigned.update(
            {
                "mission_id": "m1",
                "shield_policy_id": "cbf-iso-10218-v1",
                "shield_total_checks": 2000,
                "shield_interventions": 42,
            }
        )

    p_bytes = canonical_json_bytes(unsigned)
    signed_obj = {
        **unsigned,
        "created_at": "2026-12-27T00:00:00Z",
        "signature_ed25519": base64.b64encode(ed_priv.sign(p_bytes)).decode("ascii"),
        "signature_mldsa65": base64.b64encode(ml_priv.sign(p_bytes)).decode("ascii"),
    }
    (pdir / "forge_passport.json").write_text(json.dumps(signed_obj, indent=2), encoding="utf-8")
    return pdir


def test_suite_passports_verify_and_fail_closed_on_tamper(tmp_path: Path) -> None:
    for kind in ("forge_kinetic_mission", "forge_evolve_modernization", "forge_qubit_pqc"):
        pdir = _build_signed_suite_passport(tmp_path, kind)
        res = verify_suite_passport(pdir)
        assert res.verified and res.post_quantum_verified, res.to_dict()
        any_res = verify_any_passport(pdir)
        assert any_res.verified and any_res.post_quantum_verified, any_res.to_dict()

        # Flip 1 byte in artifact and confirm fail-closed rejection
        art = pdir / "artifact.bin"
        raw = bytearray(art.read_bytes())
        raw[0] ^= 0x01
        art.write_bytes(bytes(raw))
        tampered = verify_suite_passport(pdir)
        assert not tampered.verified


def test_bundled_public_fraud_model_passports_verify() -> None:
    bench_passports = Path(__file__).resolve().parents[2] / "forge-bench-fraud-public" / "passports"
    if not bench_passports.exists():
        return
    for sub in ("champion_fraud_model", "llm_explainer"):
        res = verify_model_passport(bench_passports / sub)
        assert res.verified and res.post_quantum_verified, res.to_dict()
