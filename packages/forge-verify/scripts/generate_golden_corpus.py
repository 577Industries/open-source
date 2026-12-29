#!/usr/bin/env python3
"""Deterministic generator for the 5-format 577i Forge Passport v2.0.0 demo-key golden corpus.

Zero proprietary imports: uses only Python stdlib + cryptography + forge_verify.
IMPORTANT: Generates ephemeral demo-only keys (private keys are NEVER written to disk).
All bundles are explicitly marked as demo issuer vectors for CLI <-> browser (P0.2) parity tests.
"""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
from forge_verify import (
    CANONICAL_FORMAT_VERSION,
    canonical_json_bytes,
    compute_ed25519_key_id,
    compute_mldsa65_key_id,
    sha256_file,
    sha256_json,
    verify_any_passport,
)

DEMO_CREATED_AT = "2026-12-29T00:00:00+00:00"
DEMO_ISSUER_NOTICE = "DEMO-ONLY TEST VECTOR KEYPAIR — NOT A 577 INDUSTRIES PRODUCTION TRUST ROOT"


def _merkle_root_and_proof(leaves: list[bytes], target_index: int) -> tuple[str, list[dict[str, str]]]:
    if not leaves:
        raise ValueError("leaves must be non-empty")
    level = [hashlib.sha256(b"\x00" + leaf).digest() for leaf in leaves]
    idx = target_index
    proof: list[dict[str, str]] = []
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        if idx % 2 == 0:
            proof.append({"side": "right", "hash": level[idx + 1].hex()})
        else:
            proof.append({"side": "left", "hash": level[idx - 1].hex()})
        level = [
            hashlib.sha256(b"\x01" + level[i] + level[i + 1]).digest()
            for i in range(0, len(level), 2)
        ]
        idx //= 2
    return level[0].hex(), proof


def _make_demo_keys() -> tuple[
    Ed25519PrivateKey,
    str,
    str,
    MLDSA65PrivateKey,
    str,
    str,
    Ed25519PrivateKey,
    str,
    str,
]:
    ed_priv = Ed25519PrivateKey.generate()
    ed_pub_pem = (
        ed_priv.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    ed_kid = compute_ed25519_key_id(ed_pub_pem)

    pq_priv = MLDSA65PrivateKey.generate()
    pq_pub_raw = pq_priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    pq_pub_b64 = base64.b64encode(pq_pub_raw).decode("ascii")
    pq_kid = compute_mldsa65_key_id(pq_pub_b64)
    assert pq_kid is not None

    approver_priv = Ed25519PrivateKey.generate()
    approver_pub_pem = (
        approver_priv.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    approver_kid = compute_ed25519_key_id(approver_pub_pem)

    return (
        ed_priv,
        ed_pub_pem,
        ed_kid,
        pq_priv,
        pq_pub_b64,
        pq_kid,
        approver_priv,
        approver_pub_pem,
        approver_kid,
    )


def _dual_sign(ed_priv: Ed25519PrivateKey, pq_priv: MLDSA65PrivateKey, payload: bytes) -> tuple[str, str]:
    sig_ed = base64.b64encode(ed_priv.sign(payload)).decode("ascii")
    sig_pq = base64.b64encode(pq_priv.sign(payload)).decode("ascii")
    return sig_ed, sig_pq


def _make_human_approval(
    approver_priv: Ed25519PrivateKey,
    approver_pub_pem: str,
    approver_kid: str,
    *,
    approver_id: str,
    approver_name: str,
    approver_role: str,
    digest_sha256: str,
    nonce: str,
) -> dict[str, Any]:
    payload = canonical_json_bytes(
        {
            "approver_id": approver_id,
            "approver_name": approver_name,
            "approver_role": approver_role,
            "challenge_nonce": nonce,
            "signed_digest_sha256": digest_sha256,
        }
    )
    sig_ed = base64.b64encode(approver_priv.sign(payload)).decode("ascii")
    return {
        "approver_id": approver_id,
        "approver_name": approver_name,
        "approver_role": approver_role,
        "approver_key_id": approver_kid,
        "approver_public_pem": approver_pub_pem,
        "auth_method": "ed25519_keypair",
        "challenge_nonce": nonce,
        "signed_digest_sha256": digest_sha256,
        "signature_ed25519": sig_ed,
        "signed_at": DEMO_CREATED_AT,
    }


def _make_checkpoint(
    ed_priv: Ed25519PrivateKey,
    pq_priv: MLDSA65PrivateKey,
    ed_kid: str,
    *,
    tree_size: int,
    merkle_root: str,
) -> dict[str, Any]:
    cp_unsigned = {
        "tree_size": tree_size,
        "merkle_root": merkle_root,
        "signer_key_id": ed_kid,
    }
    sig_ed, sig_pq = _dual_sign(ed_priv, pq_priv, canonical_json_bytes(cp_unsigned))
    return {
        **cp_unsigned,
        "signature_ed25519": sig_ed,
        "signature_mldsa65": sig_pq,
    }


def _write_json(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def generate_golden_corpus(output_root: Path) -> dict[str, Any]:
    if output_root.exists():
        shutil.rmtree(output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    (
        ed_priv,
        ed_pub_pem,
        ed_kid,
        pq_priv,
        pq_pub_b64,
        pq_kid,
        approver_priv,
        approver_pub_pem,
        approver_kid,
    ) = _make_demo_keys()

    bundles_meta: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # 1. forge_os_model (Model Passport + Weights + Human Approval + Agent Trace)
    # ------------------------------------------------------------------
    m_dir = output_root / "forge_os_model"
    m_dir.mkdir(parents=True, exist_ok=True)
    weights_file = m_dir / "demo_model_weights.bin"
    weights_file.write_bytes(b"577i-demo-forge-os-model-weights-v2-golden-vector\n")
    weights_sha = sha256_file(weights_file)

    ds_fingerprint = hashlib.sha256(b"577i-demo-fraud-dataset-v2").hexdigest()
    base_model_sha = hashlib.sha256(b"577i-demo-base-model-v2").hexdigest()
    policy_dec_hash = hashlib.sha256(b"577i-demo-opa-allow-v2").hexdigest()

    sbom_obj = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "demo_issuer": True,
        "components": [
            {"name": "forge-contracts", "version": "2.0.0", "license": "Apache-2.0"},
            {"name": "forge-verify", "version": "2.0.0", "license": "Apache-2.0"},
        ],
    }
    sbom_file = m_dir / "sbom.json"
    _write_json(sbom_file, sbom_obj)
    sbom_sha = sha256_file(sbom_file)

    pipeline_spec = {
        "pipeline_id": "demo-fraud-v2",
        "name": "Demo Fraud Calibrated Ensemble v2",
        "track": "tabular_fraud",
        "dataset_id": "ds_demo_fraud_v2",
        "dataset_fingerprint": ds_fingerprint,
        "base_model": {
            "model_id": "forge-demo-ensemble",
            "family": "gbdt+mlp",
            "revision": "demo-v2",
            "weight_sha256": base_model_sha,
            "license": "Apache-2.0",
        },
        "compute_backend": "local",
        "seed": 42,
        "validation_policy": {
            "min_primary_metric": 0.85,
            "primary_metric_name": "pr_auc",
            "min_gain_over_baseline": 0.0,
            "max_p95_latency_ms": 150.0,
            "require_zero_leakage": True,
            "require_human_approval": True,
        },
    }
    pipeline_spec_sha = sha256_json(pipeline_spec)
    run_id = "run_demo_os_model_001"

    dataset_datasheet = {
        "dataset_id": "ds_demo_fraud_v2",
        "version": "2.0.0",
        "name": "Synthetic Demo Fraud Dataset",
        "fingerprint_sha256": ds_fingerprint,
        "row_count": 2000,
        "column_count": 12,
        "split_manifest": {
            "strategy": "temporal_entity",
            "seed": 42,
            "train_count": 1400,
            "val_count": 300,
            "test_count": 300,
            "leakage_checked": True,
            "leakage_passed": True,
        },
    }
    _write_json(m_dir / "dataset_datasheet.json", dataset_datasheet)

    human_sig_model = _make_human_approval(
        approver_priv,
        approver_pub_pem,
        approver_kid,
        approver_id="usr_demo_approver",
        approver_name="Demo Risk Approver",
        approver_role="approver",
        digest_sha256=weights_sha,
        nonce="demo-nonce-model-001",
    )

    unsigned_manifest = {
        "manifest_id": "rel_demo_os_model_001",
        "run_id": run_id,
        "model_id": "demo-fraud-calibrated-v2",
        "version": "2.0.0",
        "candidate_artifact_sha256": weights_sha,
        "dataset_fingerprint": ds_fingerprint,
        "base_model_sha256": base_model_sha,
        "pipeline_spec_sha256": pipeline_spec_sha,
        "sbom_sha256": sbom_sha,
        "validation_passed": True,
        "policy_decision_hash": policy_dec_hash,
        "human_approver": "Demo Risk Approver",
        "human_approved_at": DEMO_CREATED_AT,
    }
    man_ed, man_pq = _dual_sign(ed_priv, pq_priv, canonical_json_bytes(unsigned_manifest))
    leaf0_model = canonical_json_bytes({**unsigned_manifest, "signature_ed25519": man_ed, "signature_mldsa65": man_pq})
    leaf1_model = canonical_json_bytes({"event": "demo_anchor_pad", "seq": 1})
    m_root, m_steps = _merkle_root_and_proof([leaf0_model, leaf1_model], 0)
    m_cp = _make_checkpoint(ed_priv, pq_priv, ed_kid, tree_size=2, merkle_root=m_root)

    release_manifest = {
        **unsigned_manifest,
        "human_signature": human_sig_model,
        "merkle_leaf_index": 0,
        "merkle_root": m_root,
        "signer_key_id": ed_kid,
        "signer_mldsa65_key_id": pq_kid,
        "signature_ed25519": man_ed,
        "signature_mldsa65": man_pq,
        "created_at": DEMO_CREATED_AT,
    }
    unsigned_model_passport = {
        "passport_version": "2.0.0",
        "passport_id": "pass_demo_os_model_001",
        "demo_issuer": True,
        "demo_notice": DEMO_ISSUER_NOTICE,
        "run_id": run_id,
        "model_id": "demo-fraud-calibrated-v2",
        "version": "2.0.0",
        "track": "tabular_fraud",
        "candidate_artifact_sha256": weights_sha,
        "dataset_fingerprint": ds_fingerprint,
        "base_model_sha256": base_model_sha,
        "pipeline_spec_sha256": pipeline_spec_sha,
        "sbom_sha256": sbom_sha,
        "policy_decision_hash": policy_dec_hash,
        "validation_passed": True,
        "merkle_leaf_index": 0,
        "merkle_root": m_root,
        "human_approver": "Demo Risk Approver",
        "human_signature_verified": True,
        "compliance_frameworks": ["SR-11-7", "EU-AI-Act", "NIST-AI-RMF", "DoD-RMF-ATO"],
        "signer_ed25519_key_id": ed_kid,
        "signer_mldsa65_key_id": pq_kid,
    }
    mp_ed, mp_pq = _dual_sign(ed_priv, pq_priv, canonical_json_bytes(unsigned_model_passport))
    model_passport = {
        **unsigned_model_passport,
        "signature_ed25519": mp_ed,
        "signature_mldsa65": mp_pq,
        "created_at": DEMO_CREATED_AT,
    }
    run_record = {
        "run_id": run_id,
        "pipeline_spec": pipeline_spec,
        "pipeline_spec_sha256": pipeline_spec_sha,
        "status": "passed",
        "candidate_artifact_sha256": weights_sha,
        "created_at": DEMO_CREATED_AT,
    }

    trace_unsigned = {
        "action_id": "act_demo_001",
        "agent_id": "demo-triage-agent",
        "task_id": "task_demo_001",
        "action_type": "hold_payout_for_siu",
        "guardrail_level": "pause",
        "tool_effect": "action",
        "classified_by": "declared",
        "payload_sha256": hashlib.sha256(b"demo-action-payload").hexdigest(),
        "approval_id": "apr_demo_001",
        "approved_by": "Demo Risk Approver",
        "model_id": "demo-fraud-calibrated-v2",
        "model_digest": weights_sha,
        "training_run_id": run_id,
        "dataset_fingerprint": ds_fingerprint,
        "status": "executed",
        "citations": ["ds_demo_fraud_v2#row-1"],
        "prev_hash": "",
        "created_at": DEMO_CREATED_AT,
    }
    t_bytes = canonical_json_bytes(trace_unsigned)
    t_ed, t_pq = _dual_sign(ed_priv, pq_priv, t_bytes)
    agent_trace = {
        **trace_unsigned,
        "entry_hash": hashlib.sha256(t_bytes).hexdigest(),
        "signature_ed25519": t_ed,
        "signature_mldsa65": t_pq,
    }

    (m_dir / "authority_public_key.pem").write_text(ed_pub_pem, encoding="utf-8")
    (m_dir / "authority_mldsa65.pub.b64").write_text(pq_pub_b64 + "\n", encoding="utf-8")
    _write_json(m_dir / "run_record.json", run_record)
    _write_json(m_dir / "release_manifest.json", release_manifest)
    _write_json(m_dir / "model_passport.json", model_passport)
    _write_json(
        m_dir / "merkle_proof.json",
        {
            "leaf_index": 0,
            "tree_size": 2,
            "event_type": "release_manifest",
            "merkle_root": m_root,
            "payload_json": leaf0_model.decode("utf-8"),
            "proof": m_steps,
            "checkpoint": m_cp,
        },
    )
    _write_json(m_dir / "demo_agent_trace.json", agent_trace)

    m_report = verify_any_passport(
        m_dir,
        weights_path=weights_file,
        agent_trace_path=m_dir / "demo_agent_trace.json",
        require_post_quantum=True,
        trusted_ed25519_key_ids=[ed_kid],
        trusted_mldsa65_key_ids=[pq_kid],
    )
    assert m_report.verified and m_report.post_quantum_verified, m_report.errors
    bundles_meta.append(
        {
            "kind": "forge_os_model",
            "dir": "forge_os_model",
            "weights_file": "demo_model_weights.bin",
            "agent_trace_file": "demo_agent_trace.json",
            "expected_verified": True,
            "expected_checks": [c.name for c in m_report.checks],
            "passport_id": m_report.passport_id,
        }
    )

    # ------------------------------------------------------------------
    # 2. forge_os_graduation
    # ------------------------------------------------------------------
    g_dir = output_root / "forge_os_graduation"
    g_dir.mkdir(parents=True, exist_ok=True)
    g_art = g_dir / "demo_student_triage_v2.safetensors"
    g_art.write_bytes(b"577i-demo-graduated-student-weights-v2-golden-vector\n")
    g_art_sha = sha256_file(g_art)

    g_human_sig = _make_human_approval(
        approver_priv,
        approver_pub_pem,
        approver_kid,
        approver_id="usr_demo_approver",
        approver_name="Demo Risk Approver",
        approver_role="approver",
        digest_sha256=g_art_sha,
        nonce="demo-nonce-graduation-001",
    )
    g_base = {
        "passport_version": "2.0.0",
        "passport_kind": "forge_os_graduation",
        "passport_id": "gpass_demo_grad_001",
        "demo_issuer": True,
        "demo_notice": DEMO_ISSUER_NOTICE,
        "workflow_id": "wf_demo_claims_triage",
        "deployment_topology": "byoc_vpc",
        "previous_sovereignty_tier": "redacted_byok",
        "graduated_sovereignty_tier": "zero_egress",
        "teacher_provider_id": "byok-frontier-demo",
        "teacher_model_id": "demo-frontier-teacher",
        "student_model_id": "demo-local-student-7b",
        "student_artifact_sha256": g_art_sha,
        "artifact_filename": g_art.name,
        "artifact_sha256": g_art_sha,
        "sample_count": 50,
        "mean_parity_score": 0.96,
        "student_verifier_pass_rate": 0.98,
        "min_graduation_parity": 0.95,
        "min_student_verifier_pass_rate": 0.90,
        "estimated_savings_pct": 82.0,
        "human_approver": "Demo Risk Approver",
        "human_signature_verified": True,
        "signer_ed25519_key_id": ed_kid,
        "signer_mldsa65_key_id": pq_kid,
    }
    g_leaf0 = canonical_json_bytes(g_base)
    g_leaf1 = canonical_json_bytes({"event": "graduation_shadow_summary", "sample_count": 50})
    g_root, g_steps = _merkle_root_and_proof([g_leaf0, g_leaf1], 0)
    g_cp = _make_checkpoint(ed_priv, pq_priv, ed_kid, tree_size=2, merkle_root=g_root)
    g_unsigned = {**g_base, "merkle_leaf_index": 0, "merkle_root": g_root}
    g_ed, g_pq = _dual_sign(ed_priv, pq_priv, canonical_json_bytes(g_unsigned))

    (g_dir / "authority_public_key.pem").write_text(ed_pub_pem, encoding="utf-8")
    (g_dir / "authority_mldsa65.pub.b64").write_text(pq_pub_b64 + "\n", encoding="utf-8")
    _write_json(g_dir / "human_approval_signature.json", g_human_sig)
    _write_json(
        g_dir / "forge_passport.json",
        {**g_unsigned, "created_at": DEMO_CREATED_AT, "signature_ed25519": g_ed, "signature_mldsa65": g_pq},
    )
    _write_json(
        g_dir / "merkle_proof.json",
        {
            "leaf_index": 0,
            "tree_size": 2,
            "merkle_root": g_root,
            "payload_json": g_leaf0.decode("utf-8"),
            "proof": g_steps,
            "checkpoint": g_cp,
        },
    )
    g_report = verify_any_passport(
        g_dir,
        require_post_quantum=True,
        trusted_ed25519_key_ids=[ed_kid],
        trusted_mldsa65_key_ids=[pq_kid],
    )
    assert g_report.verified and g_report.post_quantum_verified and g_report.human_approval_verified, g_report.errors
    bundles_meta.append(
        {
            "kind": "forge_os_graduation",
            "dir": "forge_os_graduation",
            "expected_verified": True,
            "expected_checks": [c.name for c in g_report.checks],
            "passport_id": g_report.passport_id,
        }
    )

    # ------------------------------------------------------------------
    # 3. forge_evolve_modernization
    # ------------------------------------------------------------------
    e_dir = output_root / "forge_evolve_modernization"
    e_dir.mkdir(parents=True, exist_ok=True)
    e_art = e_dir / "modernized_slice.py"
    e_art.write_text(
        '"""Demo modernized PQC-safe digest helper."""\n\n'
        "import hashlib\n\n\n"
        "def digest_record(payload: bytes) -> str:\n"
        "    return hashlib.sha384(payload).hexdigest()\n",
        encoding="utf-8",
    )
    e_art_sha = sha256_file(e_art)
    legacy_sha = hashlib.sha256(b"legacy-md5-slice").hexdigest()
    e_leaf0 = canonical_json_bytes(
        {
            "event": "evolve_modernization_verified",
            "slice_id": "slice_demo_pqc_001",
            "mode": "pqc_upgrade",
            "legacy_sha256": legacy_sha,
            "modernized_sha256": e_art_sha,
            "cases_compared": 120,
            "rule_of_three_bound": 0.025,
        }
    )
    e_leaf1 = canonical_json_bytes({"event": "oracle_summary", "unexpected_violation_count": 0})
    e_root, e_steps = _merkle_root_and_proof([e_leaf0, e_leaf1], 0)
    e_cp = _make_checkpoint(ed_priv, pq_priv, ed_kid, tree_size=2, merkle_root=e_root)
    e_unsigned = {
        "passport_version": "2.0.0",
        "passport_kind": "forge_evolve_modernization",
        "passport_id": "epass_demo_evolve_001",
        "demo_issuer": True,
        "demo_notice": DEMO_ISSUER_NOTICE,
        "slice_id": "slice_demo_pqc_001",
        "mode": "pqc_upgrade",
        "legacy_sha256": legacy_sha,
        "artifact_filename": e_art.name,
        "artifact_sha256": e_art_sha,
        "cases_compared": 120,
        "unexpected_violation_count": 0,
        "rule_of_three_bound": 0.025,
        "merkle_root": e_root,
        "ed25519_key_id": ed_kid,
        "mldsa65_key_id": pq_kid,
    }
    e_ed, e_pq = _dual_sign(ed_priv, pq_priv, canonical_json_bytes(e_unsigned))
    (e_dir / "authority_public_key.pem").write_text(ed_pub_pem, encoding="utf-8")
    (e_dir / "authority_mldsa65.pub.b64").write_text(pq_pub_b64 + "\n", encoding="utf-8")
    _write_json(
        e_dir / "oracle_report.json",
        {"slice_id": "slice_demo_pqc_001", "cases_compared": 120, "unexpected_violation_count": 0},
    )
    _write_json(
        e_dir / "forge_passport.json",
        {**e_unsigned, "created_at": DEMO_CREATED_AT, "signature_ed25519": e_ed, "signature_mldsa65": e_pq},
    )
    _write_json(
        e_dir / "merkle_proof.json",
        {
            "leaf_index": 0,
            "tree_size": 2,
            "merkle_root": e_root,
            "payload_json": e_leaf0.decode("utf-8"),
            "proof": e_steps,
            "checkpoint": e_cp,
        },
    )
    e_report = verify_any_passport(
        e_dir,
        require_post_quantum=True,
        trusted_ed25519_key_ids=[ed_kid],
        trusted_mldsa65_key_ids=[pq_kid],
    )
    assert e_report.verified and e_report.post_quantum_verified, e_report.errors
    bundles_meta.append(
        {
            "kind": "forge_evolve_modernization",
            "dir": "forge_evolve_modernization",
            "expected_verified": True,
            "expected_checks": [c.name for c in e_report.checks],
            "passport_id": e_report.passport_id,
        }
    )

    # ------------------------------------------------------------------
    # 4. forge_kinetic_mission
    # ------------------------------------------------------------------
    k_dir = output_root / "forge_kinetic_mission"
    k_dir.mkdir(parents=True, exist_ok=True)
    k_art = k_dir / "mission_trace.json"
    _write_json(
        k_art,
        {
            "mission_id": "msn_demo_workcell_001",
            "robot_id": "workcell_sim_6dof_01",
            "simulation_only": True,
            "min_observed_human_m": 0.85,
            "shield_total_checks": 2000,
            "shield_interventions": 14,
        },
    )
    k_art_sha = sha256_file(k_art)
    k_leaf0 = canonical_json_bytes(
        {
            "event": "kinetic_mission_sealed",
            "mission_id": "msn_demo_workcell_001",
            "robot_id": "workcell_sim_6dof_01",
            "artifact_sha256": k_art_sha,
            "shield_policy": "cbf-iso-10218-v2",
            "shield_checks": 2000,
            "shield_interventions": 14,
        }
    )
    k_leaf1 = canonical_json_bytes({"event": "cbf_intervention_summary", "human_breaches": 0})
    k_root, k_steps = _merkle_root_and_proof([k_leaf0, k_leaf1], 0)
    k_cp = _make_checkpoint(ed_priv, pq_priv, ed_kid, tree_size=2, merkle_root=k_root)
    k_unsigned = {
        "passport_version": "2.0.0",
        "passport_kind": "forge_kinetic_mission",
        "passport_id": "kpass_demo_kinetic_001",
        "demo_issuer": True,
        "demo_notice": DEMO_ISSUER_NOTICE,
        "mission_id": "msn_demo_workcell_001",
        "robot_id": "workcell_sim_6dof_01",
        "artifact_filename": k_art.name,
        "artifact_sha256": k_art_sha,
        "merkle_root": k_root,
        "shield_policy_id": "cbf-iso-10218-v2",
        "shield_total_checks": 2000,
        "shield_interventions": 14,
        "min_observed_human_m": 0.85,
        "min_safe_human_distance_m": 0.5,
        "ed25519_key_id": ed_kid,
        "mldsa65_key_id": pq_kid,
    }
    k_ed, k_pq = _dual_sign(ed_priv, pq_priv, canonical_json_bytes(k_unsigned))
    (k_dir / "authority_public_key.pem").write_text(ed_pub_pem, encoding="utf-8")
    (k_dir / "authority_mldsa65.pub.b64").write_text(pq_pub_b64 + "\n", encoding="utf-8")
    _write_json(
        k_dir / "forge_passport.json",
        {**k_unsigned, "created_at": DEMO_CREATED_AT, "signature_ed25519": k_ed, "signature_mldsa65": k_pq},
    )
    _write_json(
        k_dir / "merkle_proof.json",
        {
            "leaf_index": 0,
            "tree_size": 2,
            "merkle_root": k_root,
            "payload_json": k_leaf0.decode("utf-8"),
            "proof": k_steps,
            "checkpoint": k_cp,
        },
    )
    k_report = verify_any_passport(
        k_dir,
        require_post_quantum=True,
        trusted_ed25519_key_ids=[ed_kid],
        trusted_mldsa65_key_ids=[pq_kid],
    )
    assert k_report.verified and k_report.post_quantum_verified, k_report.errors
    bundles_meta.append(
        {
            "kind": "forge_kinetic_mission",
            "dir": "forge_kinetic_mission",
            "expected_verified": True,
            "expected_checks": [c.name for c in k_report.checks],
            "passport_id": k_report.passport_id,
        }
    )

    # ------------------------------------------------------------------
    # 5. forge_qubit_pqc
    # ------------------------------------------------------------------
    q_dir = output_root / "forge_qubit_pqc"
    q_dir.mkdir(parents=True, exist_ok=True)
    q_art = q_dir / "cbom_cyclonedx_1_7.json"
    q_cbom_bytes = canonical_json_bytes(
        {
            "bomFormat": "CycloneDX",
            "specVersion": "1.7",
            "demo_issuer": True,
            "cryptoProperties": [
                {"algorithm": "ML-DSA-65", "fips": "FIPS-204", "quantumSafe": True},
                {"algorithm": "ML-KEM-768", "fips": "FIPS-203", "quantumSafe": True},
            ],
        }
    )
    q_art.write_bytes(q_cbom_bytes)
    q_art_sha = sha256_file(q_art)
    q_leaf0 = canonical_json_bytes(
        {
            "event": "qubit_cbom_sealed",
            "scan_id": "scan_demo_pqc_001",
            "cbom_sha256": q_art_sha,
            "cnsa2_readiness_pct": 92.5,
            "pqc_lab_all_verified": True,
        }
    )
    q_leaf1 = canonical_json_bytes({"event": "pqc_migration_plan", "plan_id": "plan_demo_cnsa2_001"})
    q_root, q_steps = _merkle_root_and_proof([q_leaf0, q_leaf1], 0)
    q_cp = _make_checkpoint(ed_priv, pq_priv, ed_kid, tree_size=2, merkle_root=q_root)
    q_unsigned = {
        "passport_version": "2.0.0",
        "passport_kind": "forge_qubit_pqc",
        "passport_id": "qpass_demo_qubit_001",
        "demo_issuer": True,
        "demo_notice": DEMO_ISSUER_NOTICE,
        "scan_id": "scan_demo_pqc_001",
        "plan_id": "plan_demo_cnsa2_001",
        "artifact_filename": q_art.name,
        "artifact_sha256": q_art_sha,
        "merkle_root": q_root,
        "cnsa2_readiness_pct": 92.5,
        "pqc_lab_all_verified": True,
        "ed25519_key_id": ed_kid,
        "mldsa65_key_id": pq_kid,
    }
    q_ed, q_pq = _dual_sign(ed_priv, pq_priv, canonical_json_bytes(q_unsigned))
    (q_dir / "authority_public_key.pem").write_text(ed_pub_pem, encoding="utf-8")
    (q_dir / "authority_mldsa65.pub.b64").write_text(pq_pub_b64 + "\n", encoding="utf-8")
    _write_json(
        q_dir / "forge_passport.json",
        {**q_unsigned, "created_at": DEMO_CREATED_AT, "signature_ed25519": q_ed, "signature_mldsa65": q_pq},
    )
    _write_json(
        q_dir / "merkle_proof.json",
        {
            "leaf_index": 0,
            "tree_size": 2,
            "merkle_root": q_root,
            "payload_json": q_leaf0.decode("utf-8"),
            "proof": q_steps,
            "checkpoint": q_cp,
        },
    )
    q_report = verify_any_passport(
        q_dir,
        require_post_quantum=True,
        trusted_ed25519_key_ids=[ed_kid],
        trusted_mldsa65_key_ids=[pq_kid],
    )
    assert q_report.verified and q_report.post_quantum_verified, q_report.errors
    bundles_meta.append(
        {
            "kind": "forge_qubit_pqc",
            "dir": "forge_qubit_pqc",
            "expected_verified": True,
            "expected_checks": [c.name for c in q_report.checks],
            "passport_id": q_report.passport_id,
        }
    )

    # Cross-language Python <-> TypeScript canonical JSON parity vectors
    jcs_inputs: list[tuple[str, Any]] = [
        ("key_sorting_and_integer_floats", {"z": 1.0, "a": {"y": 85.0, "x": -0.0}}),
        ("nested_fractions_and_booleans", {"parity": 0.95, "ok": True, "zero": 0.0, "items": [1.0, 2.5, None]}),
        ("unicode_passthrough", {"label": "577i-vérifié", "score": 100.0}),
    ]
    jcs_vectors = []
    for name, inp in jcs_inputs:
        encoded = canonical_json_bytes(inp)
        jcs_vectors.append(
            {
                "name": name,
                "input": inp,
                "expected_canonical_utf8": encoded.decode("utf-8"),
                "expected_sha256": hashlib.sha256(encoded).hexdigest(),
            }
        )

    manifest = {
        "schema_version": "2.0.0",
        "canonical_format": CANONICAL_FORMAT_VERSION,
        "demo_issuer": True,
        "demo_notice": DEMO_ISSUER_NOTICE,
        "demo_ed25519_key_id": ed_kid,
        "demo_mldsa65_key_id": pq_kid,
        "demo_approver_key_id": approver_kid,
        "canonical_json_vectors": jcs_vectors,
        "valid_bundles": bundles_meta,
    }
    _write_json(output_root / "MANIFEST.json", manifest)
    return manifest


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "samples" / "golden_v2"
    res = generate_golden_corpus(out)
    print(
        f"Generated {len(res['valid_bundles'])} golden v2 bundles in {out} "
        f"(demo ed25519={res['demo_ed25519_key_id']}, mldsa65={res['demo_mldsa65_key_id']})"
    )
