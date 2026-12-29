"""Standalone zero-trust tests for forge-verify v2.0.0 (zero proprietary dependencies).

Covers:
- All 5 passport formats (golden v2 corpus + legacy v1.5 fraud benchmark bundles)
- RFC 8785 (JCS) cross-language canonical JSON parity
- >= 20 fail-closed negative vectors (missing files, tampered artifacts/SBOM/signatures/Merkle/checkpoints,
  human-approval bypass attempts, path traversal, domain invariant failures, and untrusted issuer roots).
"""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
from forge_verify import (
    CANONICAL_FORMAT_VERSION,
    canonical_json_bytes,
    compute_ed25519_key_id,
    compute_mldsa65_key_id,
    verify_any_passport,
    verify_ed25519_pem,
    verify_model_passport,
    verify_suite_passport,
)
from forge_verify.cli import main as cli_main

GOLDEN_ROOT = Path(__file__).resolve().parents[1] / "samples" / "golden_v2"


def _copy_golden(tmp_path: Path, name: str) -> Path:
    dst = tmp_path / name
    shutil.copytree(GOLDEN_ROOT / name, dst)
    return dst


def _build_custom_signed_suite(
    tmp_path: Path,
    kind: str,
    extra_fields: dict[str, Any] | None = None,
    *,
    drop_fields: tuple[str, ...] = (),
    include_human_sig_file: bool = True,
    human_sig_override: dict[str, Any] | None = None,
    artifact_bytes: bytes = b"577i-verified-artifact-payload",
    artifact_filename: str = "artifact.bin",
    write_artifact: bool = True,
) -> Path:
    pdir = tmp_path / f"custom_{kind}"
    pdir.mkdir(parents=True, exist_ok=True)

    art_hash = hashlib.sha256(artifact_bytes).hexdigest()
    if write_artifact and "/" not in artifact_filename and ".." not in artifact_filename:
        (pdir / artifact_filename).write_bytes(artifact_bytes)

    ed_priv = Ed25519PrivateKey.generate()
    ed_pub_pem = ed_priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    ed_kid = compute_ed25519_key_id(ed_pub_pem)

    ml_priv = MLDSA65PrivateKey.generate()
    ml_pub_b64 = base64.b64encode(
        ml_priv.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
    ).decode("ascii")
    ml_kid = compute_mldsa65_key_id(ml_pub_b64)
    assert ml_kid is not None

    (pdir / "authority_public_key.pem").write_text(ed_pub_pem, encoding="utf-8")
    (pdir / "authority_mldsa65.pub.b64").write_text(ml_pub_b64 + "\n", encoding="utf-8")

    leaf_payload = canonical_json_bytes({"kind": kind, "artifact_sha256": art_hash}).decode("utf-8")
    leaf_hash = hashlib.sha256(b"\x00" + leaf_payload.encode("utf-8")).hexdigest()

    cp_unsigned = {"tree_size": 1, "merkle_root": leaf_hash, "signer_key_id": ed_kid}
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

    unsigned: dict[str, Any] = {
        "passport_version": "2.0.0",
        "passport_id": f"test_{kind}_001",
        "passport_kind": kind,
        "artifact_filename": artifact_filename,
        "artifact_sha256": art_hash,
        "merkle_root": leaf_hash,
        "ed25519_key_id": ed_kid,
        "mldsa65_key_id": ml_kid,
    }
    if kind == "forge_evolve_modernization":
        unsigned.update({"slice_id": "s1", "cases_compared": 60, "unexpected_violation_count": 0})
    elif kind == "forge_qubit_pqc":
        unsigned.update({"scan_id": "q1", "pqc_lab_all_verified": True, "cnsa2_readiness_pct": 85.0})
    elif kind == "forge_kinetic_mission":
        unsigned.update(
            {
                "mission_id": "m1",
                "shield_policy_id": "cbf-iso-10218-v1",
                "shield_total_checks": 2000,
                "shield_interventions": 42,
                "min_observed_human_m": 0.9,
            }
        )
    elif kind == "forge_os_graduation":
        approver_priv = Ed25519PrivateKey.generate()
        approver_pub_pem = approver_priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")
        approver_kid = compute_ed25519_key_id(approver_pub_pem)
        h_payload = canonical_json_bytes(
            {
                "approver_id": "usr_approver",
                "approver_name": "Demo Approver",
                "approver_role": "approver",
                "challenge_nonce": "nonce-123",
                "signed_digest_sha256": art_hash,
            }
        )
        hsig = {
            "approver_id": "usr_approver",
            "approver_name": "Demo Approver",
            "approver_role": "approver",
            "approver_key_id": approver_kid,
            "approver_public_pem": approver_pub_pem,
            "auth_method": "ed25519_keypair",
            "challenge_nonce": "nonce-123",
            "signed_digest_sha256": art_hash,
            "signature_ed25519": base64.b64encode(approver_priv.sign(h_payload)).decode("ascii"),
        }
        if human_sig_override:
            hsig.update(human_sig_override)
        if include_human_sig_file:
            (pdir / "human_approval_signature.json").write_text(json.dumps(hsig), encoding="utf-8")
        unsigned.update(
            {
                "workflow_id": "wf_demo",
                "student_artifact_sha256": art_hash,
                "sample_count": 30,
                "mean_parity_score": 0.97,
                "student_verifier_pass_rate": 0.96,
                "min_graduation_parity": 0.95,
                "min_student_verifier_pass_rate": 0.90,
                "human_approver": "Demo Approver",
                "human_signature_verified": True,
                "signer_ed25519_key_id": ed_kid,
                "signer_mldsa65_key_id": ml_kid,
            }
        )

    if extra_fields:
        unsigned.update(extra_fields)
    for k in drop_fields:
        unsigned.pop(k, None)

    p_bytes = canonical_json_bytes(unsigned)
    signed_obj = {
        **unsigned,
        "created_at": "2026-12-29T00:00:00Z",
        "signature_ed25519": base64.b64encode(ed_priv.sign(p_bytes)).decode("ascii"),
        "signature_mldsa65": base64.b64encode(ml_priv.sign(p_bytes)).decode("ascii"),
    }
    (pdir / "forge_passport.json").write_text(json.dumps(signed_obj, indent=2), encoding="utf-8")
    return pdir


def test_canonical_json_rfc8785_cross_language_parity() -> None:
    assert CANONICAL_FORMAT_VERSION == "rfc8785-jcs-v2"
    # Integer-valued floats must match JS JSON.stringify (1.0 -> 1, -0.0 -> 0)
    assert canonical_json_bytes({"b": 1.0, "a": -0.0, "c": 85.0}) == b'{"a":0,"b":1,"c":85}'
    assert canonical_json_bytes({"x": 0.95, "y": 1}) == b'{"x":0.95,"y":1}'
    with pytest.raises(ValueError, match="Non-finite float"):
        canonical_json_bytes({"bad": float("nan")})
    with pytest.raises(ValueError, match="Non-finite float"):
        canonical_json_bytes({"bad": float("inf")})

    manifest = json.loads((GOLDEN_ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
    for vec in manifest["canonical_json_vectors"]:
        encoded = canonical_json_bytes(vec["input"])
        assert encoded.decode("utf-8") == vec["expected_canonical_utf8"]
        assert hashlib.sha256(encoded).hexdigest() == vec["expected_sha256"]


def test_golden_v2_all_five_formats_verify_with_pqc_and_trust_root() -> None:
    manifest = json.loads((GOLDEN_ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
    ed_kid = manifest["demo_ed25519_key_id"]
    pq_kid = manifest["demo_mldsa65_key_id"]
    assert len(manifest["valid_bundles"]) == 5

    for entry in manifest["valid_bundles"]:
        bdir = GOLDEN_ROOT / entry["dir"]
        weights = bdir / entry["weights_file"] if entry.get("weights_file") else None
        trace = bdir / entry["agent_trace_file"] if entry.get("agent_trace_file") else None
        rep = verify_any_passport(
            bdir,
            weights_path=weights,
            agent_trace_path=trace,
            require_post_quantum=True,
            trusted_ed25519_key_ids=[ed_kid],
            trusted_mldsa65_key_ids=[pq_kid],
        )
        assert rep.verified is True, f"{entry['kind']} failed: {rep.errors}"
        assert rep.post_quantum_verified is True
        assert rep.issuer_trust_verified is True
        assert rep.passport_kind == entry["kind"]
        assert rep.issuer_ed25519_key_id == ed_kid
        assert rep.issuer_mldsa65_key_id == pq_kid


def test_cli_golden_and_trust_root_pinning(capsys: pytest.CaptureFixture[str]) -> None:
    manifest = json.loads((GOLDEN_ROOT / "MANIFEST.json").read_text(encoding="utf-8"))
    rc_ok = cli_main(
        [
            str(GOLDEN_ROOT / "forge_os_graduation"),
            "--trusted-ed25519-key-id",
            manifest["demo_ed25519_key_id"],
            "--trusted-mldsa65-key-id",
            manifest["demo_mldsa65_key_id"],
            "--json",
        ]
    )
    assert rc_ok == 0
    out_ok = json.loads(capsys.readouterr().out)
    assert out_ok["verified"] is True
    assert out_ok["issuer_trust_verified"] is True

    rc_bad = cli_main(
        [
            str(GOLDEN_ROOT / "forge_os_graduation"),
            "--trusted-ed25519-key-id",
            "0000000000000000",
        ]
    )
    assert rc_bad == 1


def test_bundled_public_fraud_model_passports_verify() -> None:
    bench_passports = Path(__file__).resolve().parents[2] / "forge-bench-fraud-public" / "passports"
    if not bench_passports.exists():
        return
    for sub in ("champion_fraud_model", "llm_explainer"):
        res = verify_model_passport(bench_passports / sub)
        assert res.verified and res.post_quantum_verified, res.to_dict()


# ---------------------------------------------------------------------------
# Fail-closed negative test suite (>= 20 distinct attack / corruption vectors)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "missing_file",
    [
        "release_manifest.json",
        "model_passport.json",
        "merkle_proof.json",
        "sbom.json",
        "authority_mldsa65.pub.b64",
    ],
)
def test_neg_model_passport_missing_required_files_fail_closed(tmp_path: Path, missing_file: str) -> None:
    """Negative vectors 1-5: Deleting any required file MUST fail closed (never silently skip)."""
    bdir = _copy_golden(tmp_path, "forge_os_model")
    (bdir / missing_file).unlink()
    rep = verify_model_passport(bdir, require_post_quantum=True)
    assert rep.verified is False
    assert rep.errors


def test_neg_model_passport_tamper_and_crypto_vectors(tmp_path: Path) -> None:
    """Negative vectors 6-14: Tampered SBOM, weights, sigs, Merkle proof/checkpoint, human sig, issuer."""
    # 6. Tampered SBOM
    d = _copy_golden(tmp_path / "t6", "forge_os_model")
    (d / "sbom.json").write_text((d / "sbom.json").read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert verify_model_passport(d).verified is False

    # 7. Tampered weights file
    d = _copy_golden(tmp_path / "t7", "forge_os_model")
    w = d / "demo_model_weights.bin"
    raw = bytearray(w.read_bytes())
    raw[0] ^= 0xFF
    w.write_bytes(bytes(raw))
    rep7 = verify_model_passport(d, weights_path=w)
    assert rep7.verified is False and rep7.weight_binding_verified is False

    # 8. Stripped PQC signature on model_passport.json
    d = _copy_golden(tmp_path / "t8", "forge_os_model")
    mp = json.loads((d / "model_passport.json").read_text(encoding="utf-8"))
    mp.pop("signature_mldsa65")
    (d / "model_passport.json").write_text(json.dumps(mp), encoding="utf-8")
    assert verify_model_passport(d, require_post_quantum=True).verified is False

    # 9. Corrupted ML-DSA-65 signature byte
    d = _copy_golden(tmp_path / "t9", "forge_os_model")
    mp = json.loads((d / "model_passport.json").read_text(encoding="utf-8"))
    sig = bytearray(base64.b64decode(mp["signature_mldsa65"]))
    sig[10] ^= 0x01
    mp["signature_mldsa65"] = base64.b64encode(bytes(sig)).decode("ascii")
    (d / "model_passport.json").write_text(json.dumps(mp), encoding="utf-8")
    assert verify_model_passport(d, require_post_quantum=True).verified is False

    # 10. Corrupted Ed25519 signature on release_manifest.json
    d = _copy_golden(tmp_path / "t10", "forge_os_model")
    rm = json.loads((d / "release_manifest.json").read_text(encoding="utf-8"))
    esig = bytearray(base64.b64decode(rm["signature_ed25519"]))
    esig[0] ^= 0x01
    rm["signature_ed25519"] = base64.b64encode(bytes(esig)).decode("ascii")
    (d / "release_manifest.json").write_text(json.dumps(rm), encoding="utf-8")
    assert verify_model_passport(d).verified is False

    # 11. Broken Merkle proof sibling hash
    d = _copy_golden(tmp_path / "t11", "forge_os_model")
    pr = json.loads((d / "merkle_proof.json").read_text(encoding="utf-8"))
    pr["proof"][0]["hash"] = "0" * 64
    (d / "merkle_proof.json").write_text(json.dumps(pr), encoding="utf-8")
    assert verify_model_passport(d).verified is False

    # 12. Missing Merkle checkpoint
    d = _copy_golden(tmp_path / "t12", "forge_os_model")
    pr = json.loads((d / "merkle_proof.json").read_text(encoding="utf-8"))
    pr.pop("checkpoint")
    (d / "merkle_proof.json").write_text(json.dumps(pr), encoding="utf-8")
    assert verify_model_passport(d).verified is False

    # 13. Claimed human_signature_verified=true without human_signature object
    d = _copy_golden(tmp_path / "t13", "forge_os_model")
    rm = json.loads((d / "release_manifest.json").read_text(encoding="utf-8"))
    rm["human_signature"] = None
    (d / "release_manifest.json").write_text(json.dumps(rm), encoding="utf-8")
    rep13 = verify_model_passport(d)
    assert rep13.verified is False and rep13.human_approval_verified is False

    # 14. Untrusted issuer key root fails closed
    d = _copy_golden(tmp_path / "t14", "forge_os_model")
    rep14 = verify_model_passport(d, trusted_ed25519_key_ids=["deadbeef00000000"])
    assert rep14.verified is False and rep14.issuer_trust_verified is False


def test_neg_graduation_and_suite_fail_closed_vectors(tmp_path: Path) -> None:
    """Negative vectors 15-24: Graduation bypass, missing Merkle/artifact, traversal, domain invariants."""
    # 15. Graduation missing human_approval_signature.json (even though boolean=true!)
    d15 = _copy_golden(tmp_path / "t15", "forge_os_graduation")
    (d15 / "human_approval_signature.json").unlink()
    rep15 = verify_suite_passport(d15)
    assert rep15.verified is False and rep15.human_approval_verified is False

    # 16. Graduation tampered human_approval_signature.json
    d16 = _copy_golden(tmp_path / "t16", "forge_os_graduation")
    hs = json.loads((d16 / "human_approval_signature.json").read_text(encoding="utf-8"))
    hs["challenge_nonce"] = "tampered-nonce"
    (d16 / "human_approval_signature.json").write_text(json.dumps(hs), encoding="utf-8")
    rep16 = verify_suite_passport(d16)
    assert rep16.verified is False and rep16.human_approval_verified is False

    # 17. Graduation parity 0.92 < policy min_graduation_parity 0.95 (even with valid signatures!)
    d17 = _build_custom_signed_suite(
        tmp_path / "t17",
        "forge_os_graduation",
        extra_fields={"mean_parity_score": 0.92, "min_graduation_parity": 0.95},
    )
    assert verify_suite_passport(d17).verified is False

    # 18. Suite missing merkle_proof.json
    d18 = _copy_golden(tmp_path / "t18", "forge_evolve_modernization")
    (d18 / "merkle_proof.json").unlink()
    assert verify_suite_passport(d18).verified is False

    # 19. Suite missing artifact_filename / artifact_sha256 (validly signed)
    d19 = _build_custom_signed_suite(
        tmp_path / "t19",
        "forge_qubit_pqc",
        drop_fields=("artifact_filename",),
    )
    assert verify_suite_passport(d19).verified is False

    # 20. Suite artifact_filename path traversal attack (validly signed)
    d20 = _build_custom_signed_suite(
        tmp_path / "t20",
        "forge_qubit_pqc",
        artifact_filename="../outside.bin",
        write_artifact=False,
    )
    assert verify_suite_passport(d20).verified is False

    # 21. Suite tampered artifact 1-byte flip
    d21 = _copy_golden(tmp_path / "t21", "forge_evolve_modernization")
    art = d21 / "modernized_slice.py"
    art.write_text(art.read_text(encoding="utf-8") + "# tamper\n", encoding="utf-8")
    rep21 = verify_suite_passport(d21)
    assert rep21.verified is False and rep21.weight_binding_verified is False

    # 22. Kinetic human separation breach (min_observed_human_m = 0.0) or 0 checks
    d22a = _build_custom_signed_suite(
        tmp_path / "t22a",
        "forge_kinetic_mission",
        extra_fields={"min_observed_human_m": 0.0},
    )
    assert verify_suite_passport(d22a).verified is False
    d22b = _build_custom_signed_suite(
        tmp_path / "t22b",
        "forge_kinetic_mission",
        extra_fields={"shield_total_checks": 0, "shield_interventions": 0},
    )
    assert verify_suite_passport(d22b).verified is False

    # 23. Evolve non-zero unexpected oracle violations
    d23 = _build_custom_signed_suite(
        tmp_path / "t23",
        "forge_evolve_modernization",
        extra_fields={"unexpected_violation_count": 1},
    )
    assert verify_suite_passport(d23).verified is False

    # 24. Qubit PQC lab failed roundtrip
    d24 = _build_custom_signed_suite(
        tmp_path / "t24",
        "forge_qubit_pqc",
        extra_fields={"pqc_lab_all_verified": False},
    )
    assert verify_suite_passport(d24).verified is False


def test_neg_ed25519_small_order_keys_rejected() -> None:
    """Negative vector 25: All 8 Ed25519 small-order public keys MUST be rejected (RFC 8032 / torsion-free)."""
    spki_prefix = bytes.fromhex("302a300506032b6570032100")
    small_order_points = [
        bytes([1] + [0] * 31),
        bytes([0xEC] + [0xFF] * 30 + [0x7F]),
        bytes.fromhex("0000000000000000000000000000000000000000000000000000000000000000"),
        bytes.fromhex("0000000000000000000000000000000000000000000000000000000000000080"),
        bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"),
        bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa"),
        bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"),
        bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85"),
    ]
    identity = bytes([1] + [0] * 31)
    for pt in small_order_points:
        pem = (
            "-----BEGIN PUBLIC KEY-----\n"
            + base64.b64encode(spki_prefix + pt).decode("ascii")
            + "\n-----END PUBLIC KEY-----\n"
        )
        # Degenerate signatures (R = pt or R = identity, s = 0) that pass cofactored verification on any message
        for r_bytes in (pt, identity):
            sig_b64 = base64.b64encode(r_bytes + bytes(32)).decode("ascii")
            assert verify_ed25519_pem(pem, b"arbitrary message", sig_b64) is False


def test_neg_duplicate_keys_safe_distance_and_hostile_inputs_fail_closed(tmp_path: Path) -> None:
    """Negative vectors 26-36: Duplicate JSON keys, string safe-distance, and hostile inputs never crash."""
    # 26. Duplicate JSON keys in model_passport.json and forge_passport.json
    d26a = _copy_golden(tmp_path / "t26a", "forge_os_model")
    raw_mp = (d26a / "model_passport.json").read_text(encoding="utf-8")
    (d26a / "model_passport.json").write_text(raw_mp.replace("{", '{"model_id":"spoofed",', 1), encoding="utf-8")
    rep26a = verify_model_passport(d26a)
    assert rep26a.verified is False
    assert any(c.name == "bundle_json_parse" and not c.passed for c in rep26a.checks)

    d26b = _copy_golden(tmp_path / "t26b", "forge_evolve_modernization")
    raw_fp = (d26b / "forge_passport.json").read_text(encoding="utf-8")
    (d26b / "forge_passport.json").write_text(raw_fp.replace("{", '{"slice_id":"spoofed",', 1), encoding="utf-8")
    rep26b = verify_suite_passport(d26b)
    assert rep26b.verified is False
    assert any(c.name == "passport_json_parse" and not c.passed for c in rep26b.checks)

    # 27. Kinetic min_safe_human_distance_m passed as string ("0.5") must fail closed
    d27 = _build_custom_signed_suite(
        tmp_path / "t27",
        "forge_kinetic_mission",
        extra_fields={"min_safe_human_distance_m": "0.5"},
    )
    rep27 = verify_suite_passport(d27)
    assert rep27.verified is False
    assert any(c.name == "kinetic_cbf_safety_shield" and not c.passed for c in rep27.checks)

    # 28. Non-string human_approver (int 7) must fail closed without AttributeError
    d28a = _copy_golden(tmp_path / "t28a", "forge_os_model")
    rm28 = json.loads((d28a / "release_manifest.json").read_text(encoding="utf-8"))
    rm28["human_approver"] = 7
    (d28a / "release_manifest.json").write_text(json.dumps(rm28), encoding="utf-8")
    rep28a = verify_model_passport(d28a)
    assert rep28a.verified is False
    assert any(c.name == "human_approval_signature" and not c.passed for c in rep28a.checks)

    d28b = _build_custom_signed_suite(
        tmp_path / "t28b",
        "forge_os_graduation",
        extra_fields={"human_approver": 7},
    )
    rep28b = verify_suite_passport(d28b)
    assert rep28b.verified is False
    assert any(c.name == "human_approval_signature" and not c.passed for c in rep28b.checks)

    # 29. Corrupted non-UTF-8 authority public key files must fail closed without UnicodeDecodeError
    d29a = _copy_golden(tmp_path / "t29a", "forge_os_model")
    (d29a / "authority_public_key.pem").write_bytes(b"\xff\xfe\x00")
    rep29a = verify_model_passport(d29a)
    assert rep29a.verified is False
    assert any(c.name == "model_passport_ed25519" and not c.passed for c in rep29a.checks)

    d29b = _copy_golden(tmp_path / "t29b", "forge_qubit_pqc")
    (d29b / "authority_mldsa65.pub.b64").write_bytes(b"\xff\xfe\x00")
    rep29b = verify_suite_passport(d29b)
    assert rep29b.verified is False
    assert any(c.name == "suite_passport_mldsa65_pqc" and not c.passed for c in rep29b.checks)

    # 30. Deeply nested JSON (100,000 levels and 65 levels) must fail closed without RecursionError
    d30a = _copy_golden(tmp_path / "t30a", "forge_os_model")
    (d30a / "model_passport.json").write_text('{"a":' + "[" * 100_000 + "]" * 100_000 + "}", encoding="utf-8")
    rep30a = verify_model_passport(d30a)
    assert rep30a.verified is False
    assert any(c.name == "bundle_json_parse" and not c.passed for c in rep30a.checks)

    d30b = _copy_golden(tmp_path / "t30b", "forge_qubit_pqc")
    (d30b / "forge_passport.json").write_text('{"a":' + "[" * 65 + "]" * 65 + "}", encoding="utf-8")
    rep30b = verify_suite_passport(d30b)
    assert rep30b.verified is False
    assert any(c.name == "passport_json_parse" and not c.passed for c in rep30b.checks)

    # 31. Overlong integer (5,000 digits) must fail closed without ValueError crash
    d31 = _copy_golden(tmp_path / "t31", "forge_os_model")
    raw31 = (d31 / "model_passport.json").read_text(encoding="utf-8").rstrip()
    (d31 / "model_passport.json").write_text(raw31[:-1] + f',"rows":{"9" * 5_000}}}', encoding="utf-8")
    rep31 = verify_model_passport(d31)
    assert rep31.verified is False
    assert any(c.name == "bundle_json_parse" and not c.passed for c in rep31.checks)

    # 32. Overflow integer (10**400) in numeric invariant must fail closed without OverflowError
    d32 = _build_custom_signed_suite(
        tmp_path / "t32",
        "forge_qubit_pqc",
        extra_fields={"cnsa2_readiness_pct": 10**400},
    )
    rep32 = verify_suite_passport(d32)
    assert rep32.verified is False
    assert any(c.name == "qubit_pqc_lab_verified" and not c.passed for c in rep32.checks)

    # 33. NaN inside agent_trace.json must fail closed without ValueError crash
    d33 = _copy_golden(tmp_path / "t33", "forge_os_model")
    trace_file = d33 / "demo_agent_trace.json"
    raw_trace = trace_file.read_text(encoding="utf-8").rstrip()
    trace_file.write_text(raw_trace[:-1] + ',"score":NaN}', encoding="utf-8")
    rep33 = verify_model_passport(d33, agent_trace_path=trace_file)
    assert rep33.verified is False and rep33.agent_chain_verified is False

    # 34. Null byte and escape-then-reenter path traversal in artifact_filename
    d34a = _build_custom_signed_suite(
        tmp_path / "t34a",
        "forge_evolve_modernization",
        artifact_filename="artifact.bin\x00.txt",
        write_artifact=False,
    )
    rep34a = verify_suite_passport(d34a)
    assert rep34a.verified is False
    assert any(c.name == "artifact_digest_binding" and not c.passed for c in rep34a.checks)

    d34b = _build_custom_signed_suite(
        tmp_path / "t34b",
        "forge_evolve_modernization",
        artifact_filename="x/../../artifact.bin",
        write_artifact=False,
    )
    rep34b = verify_suite_passport(d34b)
    assert rep34b.verified is False
    assert any(c.name == "artifact_digest_binding" and not c.passed for c in rep34b.checks)

    # 35. Unhashable list in Merkle leaf digest field must fail closed without TypeError
    d35 = _copy_golden(tmp_path / "t35", "forge_evolve_modernization")
    mp35 = json.loads((d35 / "merkle_proof.json").read_text(encoding="utf-8"))
    mp35["payload_json"] = json.dumps({"modernized_sha256": []})
    (d35 / "merkle_proof.json").write_text(json.dumps(mp35), encoding="utf-8")
    rep35 = verify_suite_passport(d35)
    assert rep35.verified is False
    assert any(c.name == "merkle_inclusion_proof" and not c.passed for c in rep35.checks)

    # 36. Lone UTF-16 surrogate in passport JSON must fail closed without UnicodeEncodeError
    d36 = _copy_golden(tmp_path / "t36", "forge_os_model")
    raw36 = (d36 / "model_passport.json").read_text(encoding="utf-8").rstrip()
    (d36 / "model_passport.json").write_text(raw36[:-1] + ',"note":"\\ud83d"}', encoding="utf-8")
    rep36 = verify_model_passport(d36)
    assert rep36.verified is False
    assert any(c.name == "model_passport_ed25519" and not c.passed for c in rep36.checks)
