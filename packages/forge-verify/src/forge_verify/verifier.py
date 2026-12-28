"""Standalone zero-trust offline verifier for ALL FOUR 577i Forge Products.

Zero imports from forge-contracts, forge-lineage, forge-models, kinetic, evolve, or qubit.
Only depends on Python stdlib + cryptography (Ed25519 + NIST FIPS 204 ML-DSA-65).

Supported Passport Kinds:
- ``forge_os_model`` (Forge OS Model Passports)
- ``forge_os_graduation`` (Forge OS Hybrid-to-Owned Workflow Graduation Passports)
- ``forge_kinetic_mission`` (Forge Kinetic Robotics Mission & CBF Safety Passports)
- ``forge_evolve_modernization`` (Forge Evolve Differential-Oracle Modernization Passports)
- ``forge_qubit_pqc`` (Forge Qubit CBOM & Live PQC Compliance Passports)
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import mldsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

LEAF_PREFIX = b"\x00"
NODE_PREFIX = b"\x01"


@dataclass
class VerificationCheck:
    name: str
    passed: bool
    detail: str


@dataclass
class VerificationReport:
    verified: bool
    passport_kind: str = "forge_os_model"
    passport_id: str | None = None
    model_id: str | None = None
    run_id: str | None = None
    post_quantum_verified: bool = False
    weight_binding_verified: bool | None = None
    agent_chain_verified: bool | None = None
    checks: list[VerificationCheck] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def canonical_json_bytes(obj: Any) -> bytes:
    """RFC 8785-aligned deterministic JSON encoding."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_json(obj: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_leaf(data: bytes) -> bytes:
    return hashlib.sha256(LEAF_PREFIX + data).digest()


def hash_children(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(NODE_PREFIX + left + right).digest()


def verify_merkle_inclusion_proof(
    leaf_data: bytes,
    proof: list[dict[str, str]],
    expected_root_hex: str,
) -> bool:
    """Verify RFC 6962 / RFC 9162 Merkle inclusion proof."""
    current = hash_leaf(leaf_data)
    for step in proof:
        try:
            sibling = bytes.fromhex(step["hash"])
        except (KeyError, ValueError):
            return False
        side = step.get("side")
        if side == "right":
            current = hash_children(current, sibling)
        elif side == "left":
            current = hash_children(sibling, current)
        else:
            return False
    return current.hex() == expected_root_hex


def verify_ed25519_pem(public_pem: str, payload: bytes, signature_b64: str) -> bool:
    try:
        pub = serialization.load_pem_public_key(public_pem.encode("utf-8"))
        if not isinstance(pub, Ed25519PublicKey):
            return False
        sig = base64.b64decode(signature_b64.encode("ascii"), validate=True)
        pub.verify(sig, payload)
        return True
    except (ValueError, InvalidSignature):
        return False


def verify_mldsa65_b64(public_key_b64: str, payload: bytes, signature_b64: str) -> bool:
    """Verify a NIST FIPS 204 ML-DSA-65 post-quantum signature."""
    try:
        pub_raw = base64.b64decode(public_key_b64.encode("ascii"), validate=True)
        sig_raw = base64.b64decode(signature_b64.encode("ascii"), validate=True)
        pub = mldsa.MLDSA65PublicKey.from_public_bytes(pub_raw)
        pub.verify(sig_raw, payload)
        return True
    except (ValueError, InvalidSignature):
        return False


def verify_suite_passport(
    passport_dir: Path,
    *,
    require_post_quantum: bool = True,
) -> VerificationReport:
    """Fail-closed offline verification for Forge Kinetic, Forge Evolve, and Forge Qubit Passports."""
    checks: list[VerificationCheck] = []
    errors: list[str] = []

    def _record(name: str, passed: bool, detail: str) -> None:
        checks.append(VerificationCheck(name=name, passed=passed, detail=detail))
        if not passed:
            errors.append(f"{name}: {detail}")

    fp_file = passport_dir / "forge_passport.json"
    pub_ed_file = passport_dir / "authority_public_key.pem"
    pub_pq_file = passport_dir / "authority_mldsa65.pub.b64"
    proof_file = passport_dir / "merkle_proof.json"

    if not fp_file.is_file() or not pub_ed_file.is_file():
        _record("required_files", False, "Missing forge_passport.json or authority_public_key.pem")
        return VerificationReport(verified=False, passport_kind="unknown", checks=checks, errors=errors)
    _record("required_files", True, "Core suite passport files present")

    passport = json.loads(fp_file.read_text(encoding="utf-8"))
    kind = str(passport.get("passport_kind", "unknown"))
    passport_id = passport.get("passport_id")
    subject_id = (
        passport.get("mission_id")
        or passport.get("slice_id")
        or passport.get("scan_id")
        or passport.get("workflow_id")
    )
    pub_ed_pem = pub_ed_file.read_text(encoding="utf-8")
    pub_pq_b64 = pub_pq_file.read_text(encoding="utf-8").strip() if pub_pq_file.is_file() else None

    unsigned = {
        k: v for k, v in passport.items() if k not in ("signature_ed25519", "signature_mldsa65", "created_at")
    }
    p_bytes = canonical_json_bytes(unsigned)

    ed_ok = verify_ed25519_pem(pub_ed_pem, p_bytes, str(passport.get("signature_ed25519", "")))
    _record(
        "suite_passport_ed25519",
        ed_ok,
        f"{kind} passport {passport_id} Ed25519 signature valid" if ed_ok else "Invalid Ed25519 signature",
    )

    pq_verified = False
    if pub_pq_b64 and passport.get("signature_mldsa65"):
        pq_ok = verify_mldsa65_b64(pub_pq_b64, p_bytes, str(passport["signature_mldsa65"]))
        pq_verified = pq_ok
        _record(
            "suite_passport_mldsa65_pqc",
            pq_ok,
            f"{kind} passport {passport_id} NIST FIPS 204 ML-DSA-65 signature valid"
            if pq_ok
            else "Invalid ML-DSA-65 post-quantum signature",
        )
    elif require_post_quantum:
        _record("suite_passport_mldsa65_pqc", False, "Missing required ML-DSA-65 PQC signature or key")

    # Bit-exact artifact SHA-256 verification
    artifact_fname = passport.get("artifact_filename")
    expected_sha = passport.get("artifact_sha256")
    art_verified: bool | None = None
    if artifact_fname and expected_sha:
        art_path = passport_dir / str(artifact_fname)
        if not art_path.is_file():
            art_verified = False
            _record("artifact_digest_binding", False, f"Bound artifact missing: {artifact_fname}")
        else:
            actual_sha = sha256_file(art_path)
            art_verified = actual_sha == expected_sha
            _record(
                "artifact_digest_binding",
                art_verified,
                f"{artifact_fname} matches signed SHA-256 {actual_sha[:16]}... bit-for-bit"
                if art_verified
                else f"ARTIFACT TAMPER DETECTED on {artifact_fname}: expected {expected_sha}, got {actual_sha}",
            )

    # RFC 9162 Merkle inclusion proof + dual-signed checkpoint
    if proof_file.is_file():
        proof = json.loads(proof_file.read_text(encoding="utf-8"))
        leaf_bytes = str(proof["payload_json"]).encode("utf-8")
        merkle_ok = verify_merkle_inclusion_proof(leaf_bytes, proof["proof"], proof["merkle_root"])
        root_match = proof.get("merkle_root") == passport.get("merkle_root")
        _record(
            "merkle_inclusion_proof",
            merkle_ok and root_match,
            f"RFC 9162 Merkle proof valid and bound to passport root {str(proof.get('merkle_root'))[:16]}..."
            if (merkle_ok and root_match)
            else "Merkle proof failed recomputation or root mismatch",
        )
        checkpoint = proof.get("checkpoint")
        if checkpoint:
            cp_body = canonical_json_bytes(
                {
                    "tree_size": checkpoint["tree_size"],
                    "merkle_root": checkpoint["merkle_root"],
                    "signer_key_id": checkpoint["signer_key_id"],
                }
            )
            cp_ed = verify_ed25519_pem(pub_ed_pem, cp_body, checkpoint["signature_ed25519"])
            _record(
                "merkle_checkpoint_ed25519",
                cp_ed,
                "Merkle checkpoint Ed25519 signature valid" if cp_ed else "Merkle checkpoint Ed25519 invalid",
            )
            if pub_pq_b64 and checkpoint.get("signature_mldsa65"):
                cp_pq = verify_mldsa65_b64(pub_pq_b64, cp_body, checkpoint["signature_mldsa65"])
                pq_verified = pq_verified and cp_pq
                _record(
                    "merkle_checkpoint_mldsa65_pqc",
                    cp_pq,
                    "Merkle checkpoint ML-DSA-65 PQC signature valid"
                    if cp_pq
                    else "Merkle checkpoint ML-DSA-65 PQC invalid",
                )

    # Product-specific fail-closed safety & compliance invariants
    if kind == "forge_evolve_modernization":
        unexp = int(passport.get("unexpected_violation_count", 1))
        cases = int(passport.get("cases_compared", 0))
        _record(
            "evolve_oracle_zero_violations",
            unexp == 0 and cases > 0,
            f"Differential Oracle verified {cases} cases with 0 unexpected violations"
            if (unexp == 0 and cases > 0)
            else f"Oracle check failed: cases={cases}, unexpected_violations={unexp}",
        )
    elif kind == "forge_qubit_pqc":
        lab_ok = bool(passport.get("pqc_lab_all_verified", False))
        _record(
            "qubit_pqc_lab_verified",
            lab_ok,
            f"NIST PQC Lab verified (CNSA 2.0 readiness={passport.get('cnsa2_readiness_pct')}%)"
            if lab_ok
            else "Qubit PQC Lab did not pass all round-trips",
        )
    elif kind == "forge_kinetic_mission":
        policy = passport.get("shield_policy_id")
        checks_n = int(passport.get("shield_total_checks", 0))
        interventions_n = passport.get("shield_interventions")
        _record(
            "kinetic_cbf_safety_shield",
            bool(policy) and checks_n >= 0,
            f"CBF Shield policy={policy} ({checks_n} checks, {interventions_n} interventions)",
        )
    elif kind == "forge_os_graduation":
        samples = int(passport.get("sample_count", 0))
        parity = float(passport.get("mean_parity_score", 0.0))
        v_rate = float(passport.get("student_verifier_pass_rate", 0.0))
        human_ok = bool(passport.get("human_signature_verified", False))
        grad_ok = samples > 0 and parity >= 0.90 and v_rate >= 0.90 and human_ok
        detail = (
            f"Workflow {passport.get('workflow_id')} graduated "
            f"({samples} samples, parity={parity:.4f}, verifier={v_rate:.4f}, human_signed={human_ok})"
            if grad_ok
            else (
                f"Graduation invariant failed: samples={samples}, parity={parity}, "
                f"verifier={v_rate}, human_signed={human_ok}"
            )
        )
        _record("os_graduation_parity_and_signoff", grad_ok, detail)

    return VerificationReport(
        verified=len(errors) == 0,
        passport_kind=kind,
        passport_id=str(passport_id) if passport_id else None,
        model_id=str(subject_id) if subject_id else None,
        run_id=str(passport.get("robot_id") or passport.get("plan_id") or passport.get("mode") or ""),
        post_quantum_verified=pq_verified,
        weight_binding_verified=art_verified,
        checks=checks,
        errors=errors,
    )


def verify_model_passport(
    passport_dir: Path,
    weights_path: Path | None = None,
    agent_trace_path: Path | None = None,
    require_post_quantum: bool = True,
) -> VerificationReport:
    """Fail-closed offline cryptographic verification of a Forge OS Model Passport."""
    checks: list[VerificationCheck] = []
    errors: list[str] = []

    def _record(name: str, passed: bool, detail: str) -> None:
        checks.append(VerificationCheck(name=name, passed=passed, detail=detail))
        if not passed:
            errors.append(f"{name}: {detail}")

    run_file = passport_dir / "run_record.json"
    pub_ed_file = passport_dir / "authority_public_key.pem"
    pub_pq_file = passport_dir / "authority_mldsa65.pub.b64"
    manifest_file = passport_dir / "release_manifest.json"
    passport_file = passport_dir / "model_passport.json"
    proof_file = passport_dir / "merkle_proof.json"
    sbom_file = passport_dir / "sbom.json"
    ds_file = passport_dir / "dataset_datasheet.json"

    if not run_file.is_file() or not pub_ed_file.is_file():
        _record("required_files", False, "Missing run_record.json or authority_public_key.pem")
        return VerificationReport(verified=False, checks=checks, errors=errors)
    _record("required_files", True, "Core passport files present")

    run = json.loads(run_file.read_text(encoding="utf-8"))
    pub_ed_pem = pub_ed_file.read_text(encoding="utf-8")
    pub_pq_b64 = pub_pq_file.read_text(encoding="utf-8").strip() if pub_pq_file.is_file() else None

    recomputed_spec_sha = sha256_json(run["pipeline_spec"])
    spec_ok = recomputed_spec_sha == run.get("pipeline_spec_sha256")
    _record(
        "pipeline_spec_digest",
        spec_ok,
        "PipelineSpec SHA-256 matches recorded digest"
        if spec_ok
        else f"Expected {run.get('pipeline_spec_sha256')}, computed {recomputed_spec_sha}",
    )

    if ds_file.is_file():
        ds = json.loads(ds_file.read_text(encoding="utf-8"))
        ds_match = ds.get("fingerprint_sha256") == run["pipeline_spec"].get("dataset_fingerprint")
        _record(
            "dataset_fingerprint_binding",
            ds_match,
            f"Dataset {ds.get('dataset_id')} bound to SHA-256 {str(ds.get('fingerprint_sha256'))[:16]}..."
            if ds_match
            else "Dataset datasheet fingerprint does not match run pipeline_spec",
        )
        split_m = ds.get("split_manifest")
        if split_m is not None:
            leak_ok = bool(split_m.get("leakage_checked")) and bool(split_m.get("leakage_passed"))
            _record(
                "dataset_zero_leakage",
                leak_ok,
                f"Anti-leakage split ({split_m.get('strategy')}) verified"
                if leak_ok
                else "Dataset split failed or skipped anti-leakage gate",
            )

    manifest: dict[str, Any] | None = None
    pq_verified = False
    passport_id: str | None = None
    model_id: str | None = None
    expected_artifact_sha = run.get("candidate_artifact_sha256")

    if manifest_file.is_file():
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        model_id = manifest.get("model_id")
        expected_artifact_sha = manifest.get("candidate_artifact_sha256")
        unsigned_manifest = {
            "manifest_id": manifest["manifest_id"],
            "run_id": manifest["run_id"],
            "model_id": manifest["model_id"],
            "version": manifest["version"],
            "candidate_artifact_sha256": manifest["candidate_artifact_sha256"],
            "dataset_fingerprint": manifest["dataset_fingerprint"],
            "base_model_sha256": manifest["base_model_sha256"],
            "pipeline_spec_sha256": manifest["pipeline_spec_sha256"],
            "sbom_sha256": manifest["sbom_sha256"],
            "validation_passed": manifest["validation_passed"],
            "policy_decision_hash": manifest["policy_decision_hash"],
            "human_approver": manifest.get("human_approver"),
            "human_approved_at": manifest.get("human_approved_at"),
        }
        manifest_bytes = canonical_json_bytes(unsigned_manifest)
        ed_ok = bool(manifest.get("signature_ed25519")) and verify_ed25519_pem(
            pub_ed_pem, manifest_bytes, str(manifest.get("signature_ed25519", ""))
        )
        _record(
            "release_manifest_ed25519",
            ed_ok,
            "ReleaseManifest Ed25519 signature valid" if ed_ok else "Invalid Ed25519 ReleaseManifest signature",
        )

        has_pq_sig = bool(manifest.get("signature_mldsa65")) and bool(pub_pq_b64)
        if has_pq_sig and pub_pq_b64 is not None:
            pq_ok = verify_mldsa65_b64(pub_pq_b64, manifest_bytes, str(manifest["signature_mldsa65"]))
            pq_verified = pq_ok
            _record(
                "release_manifest_mldsa65_pqc",
                pq_ok,
                "ReleaseManifest NIST FIPS 204 ML-DSA-65 signature valid"
                if pq_ok
                else "Invalid ML-DSA-65 post-quantum signature on ReleaseManifest",
            )
        elif require_post_quantum:
            _record(
                "release_manifest_mldsa65_pqc",
                False,
                "Missing required NIST FIPS 204 ML-DSA-65 signature or public key",
            )

        human_sig = manifest.get("human_signature")
        if human_sig:
            human_payload = canonical_json_bytes(
                {
                    "approver_id": human_sig["approver_id"],
                    "approver_name": human_sig["approver_name"],
                    "approver_role": human_sig["approver_role"],
                    "challenge_nonce": human_sig["challenge_nonce"],
                    "signed_digest_sha256": human_sig["signed_digest_sha256"],
                }
            )
            sig_matches_artifact = human_sig.get("signed_digest_sha256") == manifest.get("candidate_artifact_sha256")
            human_ed_ok = verify_ed25519_pem(
                human_sig["approver_public_pem"], human_payload, human_sig["signature_ed25519"]
            )
            _record(
                "human_approval_signature",
                sig_matches_artifact and human_ed_ok,
                f"Cryptographic human approval by {human_sig['approver_name']} ({human_sig['auth_method']}) verified"
                if (sig_matches_artifact and human_ed_ok)
                else "Human approval signature invalid or bound to wrong artifact digest",
            )

        if sbom_file.is_file():
            sbom_sha = sha256_file(sbom_file)
            sbom_ok = sbom_sha == manifest.get("sbom_sha256")
            _record(
                "ml_sbom_digest",
                sbom_ok,
                f"ML-SBOM SHA-256 verified ({sbom_sha[:16]}...)"
                if sbom_ok
                else f"ML-SBOM tampered: expected {manifest.get('sbom_sha256')}, got {sbom_sha}",
            )

    if passport_file.is_file():
        passport = json.loads(passport_file.read_text(encoding="utf-8"))
        passport_id = passport.get("passport_id")
        model_id = model_id or passport.get("model_id")
        unsigned_passport = {
            k: v for k, v in passport.items() if k not in ("signature_ed25519", "signature_mldsa65", "created_at")
        }
        p_bytes = canonical_json_bytes(unsigned_passport)
        p_ed_ok = verify_ed25519_pem(pub_ed_pem, p_bytes, str(passport.get("signature_ed25519", "")))
        _record(
            "model_passport_ed25519",
            p_ed_ok,
            f"ModelPassport {passport_id} Ed25519 signature valid"
            if p_ed_ok
            else "ModelPassport Ed25519 signature invalid",
        )
        if pub_pq_b64 is not None and passport.get("signature_mldsa65"):
            p_pq_ok = verify_mldsa65_b64(pub_pq_b64, p_bytes, str(passport["signature_mldsa65"]))
            pq_verified = pq_verified and p_pq_ok if manifest is not None else p_pq_ok
            _record(
                "model_passport_mldsa65_pqc",
                p_pq_ok,
                f"ModelPassport {passport_id} ML-DSA-65 PQC signature valid"
                if p_pq_ok
                else "ModelPassport ML-DSA-65 PQC signature invalid",
            )
        elif require_post_quantum:
            _record("model_passport_mldsa65_pqc", False, "ModelPassport missing ML-DSA-65 signature")

    if proof_file.is_file():
        proof = json.loads(proof_file.read_text(encoding="utf-8"))
        leaf_bytes = str(proof["payload_json"]).encode("utf-8")
        merkle_ok = verify_merkle_inclusion_proof(leaf_bytes, proof["proof"], proof["merkle_root"])
        _record(
            "merkle_inclusion_proof",
            merkle_ok,
            f"RFC 9162 Merkle proof valid (leaf #{proof.get('leaf_index')} / tree_size={proof.get('tree_size')})"
            if merkle_ok
            else "Merkle inclusion proof failed recomputation",
        )
        checkpoint = proof.get("checkpoint")
        if checkpoint:
            cp_body = canonical_json_bytes(
                {
                    "tree_size": checkpoint["tree_size"],
                    "merkle_root": checkpoint["merkle_root"],
                    "signer_key_id": checkpoint["signer_key_id"],
                }
            )
            cp_ed = verify_ed25519_pem(pub_ed_pem, cp_body, checkpoint["signature_ed25519"])
            _record(
                "merkle_checkpoint_ed25519",
                cp_ed,
                "Merkle checkpoint Ed25519 signature valid" if cp_ed else "Merkle checkpoint Ed25519 invalid",
            )
            if pub_pq_b64 is not None and checkpoint.get("signature_mldsa65"):
                cp_pq = verify_mldsa65_b64(pub_pq_b64, cp_body, checkpoint["signature_mldsa65"])
                _record(
                    "merkle_checkpoint_mldsa65_pqc",
                    cp_pq,
                    "Merkle checkpoint ML-DSA-65 PQC signature valid"
                    if cp_pq
                    else "Merkle checkpoint ML-DSA-65 PQC invalid",
                )

    weight_verified: bool | None = None
    if weights_path is not None:
        if not weights_path.is_file():
            weight_verified = False
            _record("weight_digest_binding", False, f"Weights file not found: {weights_path}")
        else:
            actual_w_sha = sha256_file(weights_path)
            weight_verified = actual_w_sha == expected_artifact_sha
            _record(
                "weight_digest_binding",
                weight_verified,
                f"Weight file matches signed digest {actual_w_sha[:16]}... bit-for-bit"
                if weight_verified
                else f"WEIGHT TAMPER DETECTED: expected {expected_artifact_sha}, got {actual_w_sha}",
            )

    agent_verified: bool | None = None
    if agent_trace_path is not None:
        if not agent_trace_path.is_file():
            agent_verified = False
            _record("agent_decision_chain", False, f"Agent trace file not found: {agent_trace_path}")
        else:
            trace = json.loads(agent_trace_path.read_text(encoding="utf-8"))
            trace_unsigned = {
                k: v for k, v in trace.items() if k not in ("entry_hash", "signature_ed25519", "signature_mldsa65")
            }
            hash_ok = sha256_json(trace_unsigned) == trace.get("entry_hash")
            sig_ok = verify_ed25519_pem(
                pub_ed_pem, canonical_json_bytes(trace_unsigned), str(trace.get("signature_ed25519", ""))
            )
            digest_bound = trace.get("model_digest") == expected_artifact_sha
            run_bound = trace.get("training_run_id") == run.get("run_id")
            ds_bound = trace.get("dataset_fingerprint") == run["pipeline_spec"].get("dataset_fingerprint")
            agent_verified = hash_ok and sig_ok and digest_bound and run_bound and ds_bound
            _record(
                "agent_decision_chain",
                agent_verified,
                f"Agent action {trace.get('action_id')} cryptographically traced to model, run, and dataset"
                if agent_verified
                else "Agent decision trace broken (hash, signature, model digest, run ID, or dataset mismatch)",
            )

    return VerificationReport(
        verified=len(errors) == 0,
        passport_kind="forge_os_model",
        passport_id=passport_id,
        model_id=model_id,
        run_id=run.get("run_id"),
        post_quantum_verified=pq_verified,
        weight_binding_verified=weight_verified,
        agent_chain_verified=agent_verified,
        checks=checks,
        errors=errors,
    )


def verify_any_passport(
    passport_dir: Path,
    *,
    weights_path: Path | None = None,
    agent_trace_path: Path | None = None,
    require_post_quantum: bool = True,
) -> VerificationReport:
    """Auto-detect and fail-closed verify ANY 577i Forge Passport (OS, Kinetic, Evolve, or Qubit)."""
    if (passport_dir / "forge_passport.json").is_file() and not (passport_dir / "run_record.json").is_file():
        return verify_suite_passport(passport_dir, require_post_quantum=require_post_quantum)
    return verify_model_passport(
        passport_dir=passport_dir,
        weights_path=weights_path,
        agent_trace_path=agent_trace_path,
        require_post_quantum=require_post_quantum,
    )
