"""Standalone zero-trust offline verifier for ALL FIVE 577i Forge Passport formats.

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
import math
from collections.abc import Collection
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import mldsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

LEAF_PREFIX = b"\x00"
NODE_PREFIX = b"\x01"
CANONICAL_FORMAT_VERSION = "rfc8785-jcs-v2"

_MAX_JSON_BYTES = 4 * 1024 * 1024
_MAX_JSON_DEPTH = 64
_MAX_JSON_VALUES = 200_000
_HEX_CHARS = frozenset("0123456789abcdefABCDEF")

# Edwards25519 curve parameters (RFC 8032) for strict prime-order subgroup validation
_ED25519_P = (1 << 255) - 19
_ED25519_L = (1 << 252) + 27742317777372353535851937790883648493
_ED25519_D = (-121665 * pow(121666, _ED25519_P - 2, _ED25519_P)) % _ED25519_P
_ED25519_I = pow(2, (_ED25519_P - 1) // 4, _ED25519_P)

SUPPORTED_SUITE_KINDS: frozenset[str] = frozenset(
    {
        "forge_os_graduation",
        "forge_evolve_modernization",
        "forge_kinetic_mission",
        "forge_qubit_pqc",
    }
)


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
    human_approval_verified: bool | None = None
    issuer_ed25519_key_id: str | None = None
    issuer_mldsa65_key_id: str | None = None
    issuer_trust_verified: bool | None = None
    checks: list[VerificationCheck] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalize_jcs(obj: Any) -> Any:
    """RFC 8785 / ECMAScript-compatible JSON normalization for Python <-> JS/TS parity."""
    if isinstance(obj, dict):
        return {str(k): _normalize_jcs(v) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))}
    if isinstance(obj, (list, tuple)):
        return [_normalize_jcs(item) for item in obj]
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"Non-finite float cannot be canonically serialized: {obj}")
        if obj == 0.0:
            return 0
        rounded = round(obj, 12)
        if rounded == 0.0:
            return 0
        if rounded.is_integer() and abs(rounded) < 1e21:
            return int(rounded)
        return rounded
    return obj


def canonical_json_bytes(obj: Any) -> bytes:
    """RFC 8785 (JCS)-aligned deterministic UTF-8 JSON encoding matching JS JSON.stringify."""
    normalized = _normalize_jcs(obj)
    return json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _legacy_python_json_bytes(obj: Any) -> bytes:
    """Legacy v1.x Python json.dumps serialization (preserves `.0` on floats) for v1.0/v1.5 bundles."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _candidate_canonical_payloads(obj: Any, *, allow_legacy_v1: bool) -> list[bytes]:
    jcs = canonical_json_bytes(obj)
    if not allow_legacy_v1:
        return [jcs]
    legacy = _legacy_python_json_bytes(obj)
    return [jcs] if legacy == jcs else [jcs, legacy]


def _is_legacy_v1_version(version_str: Any) -> bool:
    if not isinstance(version_str, str) or not version_str.strip():
        return True
    return version_str.strip().startswith("1.")


def sha256_json(obj: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_ed25519_key_id(public_pem: str) -> str:
    return hashlib.sha256(public_pem.encode("utf-8")).hexdigest()[:16]


def compute_mldsa65_key_id(public_key_b64: str) -> str | None:
    try:
        if not isinstance(public_key_b64, str) or not public_key_b64:
            return None
        pub_raw = base64.b64decode(public_key_b64.encode("ascii"), validate=True)
        if not pub_raw:
            return None
        return f"mldsa65-{hashlib.sha256(pub_raw).hexdigest()[:16]}"
    except (ValueError, TypeError):
        return None


def _ed25519_decode_canonical(raw: bytes) -> tuple[int, int] | None:
    """Strictly decode a 32-byte RFC 8032 Edwards25519 point (rejects y >= p and non-canonical x == 0)."""
    if len(raw) != 32:
        return None
    raw_int = int.from_bytes(raw, "little")
    y = raw_int & ((1 << 255) - 1)
    x_sign = raw_int >> 255
    p = _ED25519_P
    if y >= p:
        return None
    y2 = (y * y) % p
    u = (y2 - 1) % p
    v = (_ED25519_D * y2 + 1) % p
    v3 = (v * v * v) % p
    v7 = (v3 * v3 * v) % p
    x = (u * v3 * pow((u * v7) % p, (p - 5) // 8, p)) % p
    vx2 = (v * x * x) % p
    if vx2 == (-u) % p:
        x = (x * _ED25519_I) % p
    elif vx2 != u:
        return None
    if x == 0 and x_sign == 1:
        return None
    if (x & 1) != x_sign:
        x = (p - x) % p
    return (x, y)


def _ed25519_point_add(
    p1: tuple[int, int, int, int],
    p2: tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    """Complete unified extended twisted Edwards point addition (a = -1 mod p)."""
    p = _ED25519_P
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % p
    b = ((y1 + x1) * (y2 + x2)) % p
    c = (2 * _ED25519_D * t1 * t2) % p
    d = (2 * z1 * z2) % p
    e = (b - a) % p
    f = (d - c) % p
    g = (d + c) % p
    h = (b + a) % p
    return ((e * f) % p, (g * h) % p, (f * g) % p, (e * h) % p)


def _ed25519_is_prime_order_point(raw: bytes) -> bool:
    """Return True iff raw encodes a canonical, non-identity, torsion-free (order L) Edwards25519 point."""
    pt = _ed25519_decode_canonical(raw)
    if pt is None:
        return False
    x, y = pt
    if x == 0 and y == 1:
        return False
    acc = (0, 1, 1, 0)
    addend = (x, y, 1, (x * y) % _ED25519_P)
    k = _ED25519_L
    while k:
        if k & 1:
            acc = _ed25519_point_add(acc, addend)
        addend = _ed25519_point_add(addend, addend)
        k >>= 1
    rx, ry, rz, _ = acc
    return rz != 0 and rx == 0 and (ry % _ED25519_P) == (rz % _ED25519_P)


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
    if not isinstance(proof, list) or not isinstance(expected_root_hex, str) or not expected_root_hex:
        return False
    current = hash_leaf(leaf_data)
    for step in proof:
        if not isinstance(step, dict):
            return False
        raw_hash = step.get("hash")
        if not isinstance(raw_hash, str) or len(raw_hash) != 64 or not all(c in _HEX_CHARS for c in raw_hash):
            return False
        try:
            sibling = bytes.fromhex(raw_hash)
        except ValueError:
            return False
        side = step.get("side")
        if side == "right":
            current = hash_children(current, sibling)
        elif side == "left":
            current = hash_children(sibling, current)
        else:
            return False
    return current.hex() == expected_root_hex


def verify_ed25519_pem(public_pem: Any, payload: bytes, signature_b64: Any) -> bool:
    try:
        if not isinstance(public_pem, str) or not isinstance(signature_b64, str) or not signature_b64:
            return False
        pub = serialization.load_pem_public_key(public_pem.encode("utf-8"))
        if not isinstance(pub, Ed25519PublicKey):
            return False
        sig = base64.b64decode(signature_b64.encode("ascii"), validate=True)
        if len(sig) != 64:
            return False
        if int.from_bytes(sig[32:], "little") >= _ED25519_L:
            return False
        pub_raw = pub.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        if not _ed25519_is_prime_order_point(pub_raw):
            return False
        if not _ed25519_is_prime_order_point(sig[:32]):
            return False
        pub.verify(sig, payload)
        return True
    except (ValueError, TypeError, InvalidSignature, UnsupportedAlgorithm):
        return False


def verify_mldsa65_b64(public_key_b64: Any, payload: bytes, signature_b64: Any) -> bool:
    """Verify a NIST FIPS 204 ML-DSA-65 post-quantum signature."""
    try:
        if not isinstance(public_key_b64, str) or not isinstance(signature_b64, str) or not signature_b64:
            return False
        pub_raw = base64.b64decode(public_key_b64.encode("ascii"), validate=True)
        sig_raw = base64.b64decode(signature_b64.encode("ascii"), validate=True)
        pub = mldsa.MLDSA65PublicKey.from_public_bytes(pub_raw)
        pub.verify(sig_raw, payload)
        return True
    except (ValueError, TypeError, InvalidSignature, UnsupportedAlgorithm):
        return False


def _verify_human_approval_dict(
    human_sig: Any,
    *,
    expected_digest_sha256: str,
    expected_approver_name: Any = None,
    allow_legacy_v1: bool = False,
) -> tuple[bool, str]:
    """Fail-closed cryptographic verification of a HumanApprovalSignature JSON object."""
    if not isinstance(human_sig, dict):
        return False, "Human approval signature object is missing or malformed"

    required_fields = (
        "approver_id",
        "approver_name",
        "approver_role",
        "approver_public_pem",
        "challenge_nonce",
        "signed_digest_sha256",
        "signature_ed25519",
    )
    missing = [f for f in required_fields if not isinstance(human_sig.get(f), str) or not str(human_sig[f]).strip()]
    if missing:
        return False, f"Human approval signature missing required fields: {', '.join(missing)}"

    role = str(human_sig["approver_role"])
    if role not in ("approver", "admin"):
        return False, f"Human approver role '{role}' is not authorized to sign approvals"

    if expected_approver_name is not None:
        if not isinstance(expected_approver_name, str):
            return False, f"Human approver field must be a string, got {type(expected_approver_name).__name__}"
        if expected_approver_name.strip() and str(human_sig["approver_name"]).strip() != expected_approver_name.strip():
            return (
                False,
                (
                    f"Human approver mismatch: signature by '{human_sig['approver_name']}', "
                    f"passport names '{expected_approver_name}'"
                ),
            )

    if str(human_sig["signed_digest_sha256"]) != expected_digest_sha256:
        return False, "Human approval signature bound to wrong artifact digest"

    declared_key_id = human_sig.get("approver_key_id")
    try:
        computed_key_id = compute_ed25519_key_id(str(human_sig["approver_public_pem"]))
    except ValueError:
        return False, "Human approver public key PEM contains invalid UTF-8 characters"
    if declared_key_id is not None and (
        not isinstance(declared_key_id, str) or (declared_key_id and declared_key_id != computed_key_id)
    ):
        return False, "Human approver key_id does not match approver_public_pem fingerprint"

    payload_obj = {
        "approver_id": human_sig["approver_id"],
        "approver_name": human_sig["approver_name"],
        "approver_role": human_sig["approver_role"],
        "challenge_nonce": human_sig["challenge_nonce"],
        "signed_digest_sha256": human_sig["signed_digest_sha256"],
    }
    try:
        candidates = _candidate_canonical_payloads(payload_obj, allow_legacy_v1=allow_legacy_v1)
    except (ValueError, RecursionError):
        return False, "Human approval signature payload cannot be canonically encoded"

    sig_ok = any(
        verify_ed25519_pem(
            str(human_sig["approver_public_pem"]),
            candidate,
            str(human_sig["signature_ed25519"]),
        )
        for candidate in candidates
    )
    if not sig_ok:
        return False, "Human approval Ed25519 signature invalid"

    auth_method = str(human_sig.get("auth_method", "ed25519_keypair"))
    return True, f"Cryptographic human approval by {human_sig['approver_name']} ({auth_method}) verified"


def _verify_issuer_trust(
    *,
    ed_key_id: str | None,
    pq_key_id: str | None,
    trusted_ed25519_key_ids: Collection[str] | None,
    trusted_mldsa65_key_ids: Collection[str] | None,
) -> tuple[bool | None, str | None]:
    if trusted_ed25519_key_ids is None and trusted_mldsa65_key_ids is None:
        return None, None
    ed_ok = True if trusted_ed25519_key_ids is None else (ed_key_id in trusted_ed25519_key_ids)
    pq_ok = True if trusted_mldsa65_key_ids is None else (pq_key_id in trusted_mldsa65_key_ids)
    ok = bool(ed_ok and pq_ok)
    if ok:
        return True, f"Issuer keys trusted out-of-band (ed25519={ed_key_id}, mldsa65={pq_key_id})"
    return False, f"Untrusted issuer key fingerprint (ed25519={ed_key_id}, mldsa65={pq_key_id})"


def _no_duplicate_keys_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"Duplicate JSON object key: {k!r}")
        obj[k] = v
    return obj


def _validate_json_limits(data: Any) -> None:
    """Iteratively enforce safe nesting depth and value count limits on parsed JSON."""
    stack: list[tuple[Any, int]] = [(data, 0)]
    count = 0
    while stack:
        node, depth = stack.pop()
        if depth > _MAX_JSON_DEPTH:
            raise ValueError(f"JSON nesting exceeds maximum depth ({_MAX_JSON_DEPTH})")
        count += 1
        if count > _MAX_JSON_VALUES:
            raise ValueError(f"JSON value count exceeds limit ({_MAX_JSON_VALUES})")
        if isinstance(node, dict):
            for v in node.values():
                stack.append((v, depth + 1))
        elif isinstance(node, list):
            for item in node:
                stack.append((item, depth + 1))


def _loads_strict_json_dict(raw_text: str, label: str) -> tuple[dict[str, Any] | None, str | None]:
    if len(raw_text) > _MAX_JSON_BYTES:
        return None, f"{label} exceeds maximum JSON size ({_MAX_JSON_BYTES} bytes)"
    try:
        data = json.loads(raw_text, object_pairs_hook=_no_duplicate_keys_hook)
        _validate_json_limits(data)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        return None, f"Failed to parse {label}: {exc}"
    if not isinstance(data, dict):
        return None, f"{label} must contain a JSON object"
    return data, None


def _load_json_dict(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        if path.stat().st_size > _MAX_JSON_BYTES:
            return None, f"{path.name} exceeds maximum JSON size ({_MAX_JSON_BYTES} bytes)"
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"Failed to read {path.name}: {exc}"
    return _loads_strict_json_dict(raw_text, path.name)


def _read_text_safe(path: Path) -> str | None:
    try:
        if path.stat().st_size > _MAX_JSON_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _is_safe_relative_path(name: str) -> bool:
    """Reject null bytes, absolute paths, drive letters, and any `..` escaping above the bundle root."""
    if not name or "\x00" in name:
        return False
    if name.startswith(("/", "\\")) or (len(name) >= 2 and name[1] == ":" and name[0].isalpha()):
        return False
    depth = 0
    for part in name.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            depth -= 1
            if depth < 0:
                return False
        else:
            depth += 1
    return depth > 0


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_strict_number(val: Any) -> bool:
    if not isinstance(val, (int, float)) or isinstance(val, bool):
        return False
    try:
        return math.isfinite(float(val))
    except OverflowError:
        return False


def verify_suite_passport(
    passport_dir: Path,
    *,
    require_post_quantum: bool = True,
    trusted_ed25519_key_ids: Collection[str] | None = None,
    trusted_mldsa65_key_ids: Collection[str] | None = None,
) -> VerificationReport:
    """Fail-closed offline verification for Graduation, Kinetic, Evolve, and Qubit Passports."""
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

    missing_core = [
        p.name
        for p in (fp_file, pub_ed_file, proof_file)
        if not p.is_file()
    ]
    if require_post_quantum and not pub_pq_file.is_file():
        missing_core.append(pub_pq_file.name)
    if missing_core:
        _record("required_files", False, f"Missing required suite passport files: {', '.join(missing_core)}")
        return VerificationReport(verified=False, passport_kind="unknown", checks=checks, errors=errors)
    _record("required_files", True, "All required suite passport files present")

    passport, fp_err = _load_json_dict(fp_file)
    if passport is None:
        _record("passport_json_parse", False, fp_err or "Invalid forge_passport.json")
        return VerificationReport(verified=False, passport_kind="unknown", checks=checks, errors=errors)

    kind = str(passport.get("passport_kind", "unknown"))
    if kind not in SUPPORTED_SUITE_KINDS:
        _record("supported_passport_kind", False, f"Unsupported or missing passport_kind: {kind!r}")
        return VerificationReport(verified=False, passport_kind=kind, checks=checks, errors=errors)

    passport_id = passport.get("passport_id")
    subject_id = (
        passport.get("mission_id")
        or passport.get("slice_id")
        or passport.get("scan_id")
        or passport.get("workflow_id")
    )
    pub_ed_pem = _read_text_safe(pub_ed_file)
    pub_pq_raw = _read_text_safe(pub_pq_file) if pub_pq_file.is_file() else None
    pub_pq_b64 = pub_pq_raw.strip() if pub_pq_raw is not None else None
    ed_key_id = compute_ed25519_key_id(pub_ed_pem) if pub_ed_pem is not None else None
    pq_key_id = compute_mldsa65_key_id(pub_pq_b64) if pub_pq_b64 else None

    # Verify declared authority key IDs match bundle keys when present
    declared_ed_kid = passport.get("signer_ed25519_key_id") or passport.get("ed25519_key_id")
    declared_pq_kid = passport.get("signer_mldsa65_key_id") or passport.get("mldsa65_key_id")
    kid_mismatch: list[str] = []
    if declared_ed_kid and str(declared_ed_kid) != ed_key_id:
        kid_mismatch.append(f"ed25519 declared={declared_ed_kid} actual={ed_key_id}")
    if declared_pq_kid and pub_pq_file.is_file() and str(declared_pq_kid) != pq_key_id:
        kid_mismatch.append(f"mldsa65 declared={declared_pq_kid} actual={pq_key_id}")
    _record(
        "authority_key_fingerprint_binding",
        len(kid_mismatch) == 0,
        f"Authority key fingerprints bound (ed25519={ed_key_id}, mldsa65={pq_key_id})"
        if not kid_mismatch
        else "Authority key ID mismatch: " + "; ".join(kid_mismatch),
    )

    allow_legacy_v1 = _is_legacy_v1_version(passport.get("passport_version") or passport.get("schema_version"))
    unsigned = {
        k: v for k, v in passport.items() if k not in ("signature_ed25519", "signature_mldsa65", "created_at")
    }
    try:
        candidate_payloads = _candidate_canonical_payloads(unsigned, allow_legacy_v1=allow_legacy_v1)
    except (ValueError, RecursionError) as exc:
        _record("canonical_json_encoding", False, str(exc))
        return VerificationReport(
            verified=False,
            passport_kind=kind,
            passport_id=str(passport_id) if passport_id else None,
            issuer_ed25519_key_id=ed_key_id,
            issuer_mldsa65_key_id=pq_key_id,
            checks=checks,
            errors=errors,
        )

    matched_payload: bytes | None = None
    ed_sig = str(passport.get("signature_ed25519", ""))
    for candidate in candidate_payloads:
        if verify_ed25519_pem(pub_ed_pem, candidate, ed_sig):
            matched_payload = candidate
            break
    ed_ok = matched_payload is not None
    _record(
        "suite_passport_ed25519",
        ed_ok,
        f"{kind} passport {passport_id} Ed25519 signature valid" if ed_ok else "Invalid Ed25519 signature",
    )

    pq_verified = False
    pq_payloads = [matched_payload] if matched_payload is not None else candidate_payloads
    if pub_pq_b64 and passport.get("signature_mldsa65"):
        pq_sig = str(passport["signature_mldsa65"])
        pq_ok = any(verify_mldsa65_b64(pub_pq_b64, c, pq_sig) for c in pq_payloads)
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

    # Fail-closed bit-exact artifact SHA-256 verification (cannot be omitted)
    artifact_fname = passport.get("artifact_filename")
    expected_sha = passport.get("artifact_sha256")
    art_verified = False
    if (
        not isinstance(artifact_fname, str)
        or not artifact_fname.strip()
        or not isinstance(expected_sha, str)
        or len(expected_sha) != 64
    ):
        _record(
            "artifact_digest_binding",
            False,
            "Missing or malformed artifact_filename / artifact_sha256 in forge_passport.json",
        )
    else:
        if not _is_safe_relative_path(artifact_fname):
            _record(
                "artifact_digest_binding",
                False,
                f"Rejected unsafe artifact_filename path traversal: {artifact_fname!r}",
            )
        else:
            try:
                resolved_root = passport_dir.resolve()
                art_path = (passport_dir / artifact_fname).resolve()
                in_root = art_path.is_relative_to(resolved_root)
                is_file = in_root and art_path.is_file()
            except (OSError, ValueError) as exc:
                _record(
                    "artifact_digest_binding",
                    False,
                    f"Rejected invalid artifact_filename {artifact_fname!r}: {exc}",
                )
            else:
                if not in_root:
                    _record(
                        "artifact_digest_binding",
                        False,
                        f"Rejected unsafe artifact_filename path traversal: {artifact_fname!r}",
                    )
                elif not is_file:
                    _record("artifact_digest_binding", False, f"Bound artifact missing: {artifact_fname}")
                else:
                    try:
                        actual_sha = sha256_file(art_path)
                    except OSError as exc:
                        _record("artifact_digest_binding", False, f"Unable to read bound artifact: {exc}")
                    else:
                        art_verified = actual_sha == expected_sha
                        _record(
                            "artifact_digest_binding",
                            art_verified,
                            f"{artifact_fname} matches signed SHA-256 {actual_sha[:16]}... bit-for-bit"
                            if art_verified
                            else (
                                f"ARTIFACT TAMPER DETECTED on {artifact_fname}: "
                                f"expected {expected_sha}, got {actual_sha}"
                            ),
                        )

    # Mandatory RFC 9162 Merkle inclusion proof + leaf-to-artifact binding + dual-signed checkpoint
    proof, proof_err = _load_json_dict(proof_file)
    if proof is None:
        _record("merkle_inclusion_proof", False, proof_err or "Invalid merkle_proof.json")
    else:
        raw_payload_json = proof.get("payload_json")
        raw_steps = proof.get("proof")
        proof_root = proof.get("merkle_root")
        if not isinstance(raw_payload_json, str) or not isinstance(raw_steps, list) or not isinstance(proof_root, str):
            _record("merkle_inclusion_proof", False, "merkle_proof.json missing payload_json, proof, or merkle_root")
        else:
            try:
                leaf_bytes = raw_payload_json.encode("utf-8")
                merkle_ok = verify_merkle_inclusion_proof(leaf_bytes, raw_steps, proof_root)
            except UnicodeEncodeError:
                merkle_ok = False
            root_match = proof_root == passport.get("merkle_root")
            # Verify the Merkle leaf payload binds this passport's artifact digest
            leaf_obj, _ = _loads_strict_json_dict(raw_payload_json, "merkle_proof.payload_json")
            leaf_bound = (
                leaf_obj is not None
                and isinstance(expected_sha, str)
                and any(
                    leaf_obj.get(field_name) == expected_sha
                    for field_name in (
                        "artifact_sha256",
                        "student_artifact_sha256",
                        "modernized_sha256",
                        "cbom_sha256",
                    )
                )
            )

            _record(
                "merkle_inclusion_proof",
                merkle_ok and root_match and leaf_bound,
                f"RFC 9162 Merkle proof valid and leaf bound to passport root {proof_root[:16]}..."
                if (merkle_ok and root_match and leaf_bound)
                else (
                    "Merkle proof failed recomputation, root mismatch, or leaf payload does not bind artifact digest"
                ),
            )

            checkpoint = proof.get("checkpoint")
            if not isinstance(checkpoint, dict):
                _record("merkle_checkpoint_ed25519", False, "Missing required Merkle checkpoint in merkle_proof.json")
                if require_post_quantum:
                    pq_verified = False
                    _record("merkle_checkpoint_mldsa65_pqc", False, "Missing required Merkle checkpoint PQC signature")
            else:
                cp_root_ok = checkpoint.get("merkle_root") == proof_root
                try:
                    cp_body = canonical_json_bytes(
                        {
                            "tree_size": checkpoint["tree_size"],
                            "merkle_root": checkpoint["merkle_root"],
                            "signer_key_id": checkpoint["signer_key_id"],
                        }
                    )
                    cp_ed = cp_root_ok and verify_ed25519_pem(
                        pub_ed_pem, cp_body, str(checkpoint.get("signature_ed25519", ""))
                    )
                except (KeyError, ValueError, RecursionError):
                    cp_body = b""
                    cp_ed = False
                _record(
                    "merkle_checkpoint_ed25519",
                    cp_ed,
                    "Merkle checkpoint Ed25519 signature valid"
                    if cp_ed
                    else "Merkle checkpoint Ed25519 invalid or root mismatch",
                )
                if pub_pq_b64 and checkpoint.get("signature_mldsa65") and cp_body:
                    cp_pq = cp_root_ok and verify_mldsa65_b64(
                        pub_pq_b64, cp_body, str(checkpoint["signature_mldsa65"])
                    )
                    pq_verified = pq_verified and cp_pq
                    _record(
                        "merkle_checkpoint_mldsa65_pqc",
                        cp_pq,
                        "Merkle checkpoint ML-DSA-65 PQC signature valid"
                        if cp_pq
                        else "Merkle checkpoint ML-DSA-65 PQC invalid",
                    )
                elif require_post_quantum:
                    pq_verified = False
                    _record(
                        "merkle_checkpoint_mldsa65_pqc",
                        False,
                        "Missing required ML-DSA-65 PQC signature on Merkle checkpoint",
                    )

    human_verified: bool | None = None

    # Product-specific fail-closed safety & compliance invariants
    if kind == "forge_evolve_modernization":
        raw_unexp = passport.get("unexpected_violation_count")
        raw_cases = passport.get("cases_compared")
        ok_ev = _is_strict_int(raw_unexp) and _is_strict_int(raw_cases) and raw_unexp == 0 and raw_cases > 0
        _record(
            "evolve_oracle_zero_violations",
            ok_ev,
            f"Differential Oracle verified {raw_cases} cases with 0 unexpected violations"
            if ok_ev
            else f"Oracle check failed: cases={raw_cases!r}, unexpected_violations={raw_unexp!r}",
        )
    elif kind == "forge_qubit_pqc":
        lab_ok = passport.get("pqc_lab_all_verified") is True
        readiness = passport.get("cnsa2_readiness_pct")
        readiness_ok = _is_strict_number(readiness) and 0.0 <= float(readiness) <= 100.0
        _record(
            "qubit_pqc_lab_verified",
            lab_ok and readiness_ok,
            f"NIST PQC Lab verified (CNSA 2.0 readiness={readiness}%)"
            if (lab_ok and readiness_ok)
            else f"Qubit PQC invariant failed: pqc_lab_all_verified={lab_ok}, cnsa2_readiness_pct={readiness!r}",
        )
    elif kind == "forge_kinetic_mission":
        policy = passport.get("shield_policy_id")
        checks_n = passport.get("shield_total_checks")
        interventions_n = passport.get("shield_interventions")
        min_human = passport.get("min_observed_human_m")
        min_safe = passport.get("min_safe_human_distance_m")
        policy_ok = isinstance(policy, str) and bool(policy.strip())
        counts_ok = (
            _is_strict_int(checks_n)
            and checks_n > 0
            and _is_strict_int(interventions_n)
            and 0 <= interventions_n <= checks_n
        )
        human_sep_ok = min_human is None or (
            _is_strict_number(min_human)
            and float(min_human) > 0.0
            and (min_safe is None or (_is_strict_number(min_safe) and float(min_human) >= float(min_safe)))
        )
        shield_ok = policy_ok and counts_ok and human_sep_ok
        _record(
            "kinetic_cbf_safety_shield",
            shield_ok,
            f"CBF Shield policy={policy} ({checks_n} checks, {interventions_n} interventions, "
            f"min_human_m={min_human})"
            if shield_ok
            else (
                f"CBF safety invariant failed: policy={policy!r}, checks={checks_n!r}, "
                f"interventions={interventions_n!r}, min_observed_human_m={min_human!r}"
            ),
        )
    elif kind == "forge_os_graduation":
        raw_samples = passport.get("sample_count")
        raw_parity = passport.get("mean_parity_score")
        raw_vrate = passport.get("student_verifier_pass_rate")
        raw_min_parity = passport.get("min_graduation_parity", 0.90)
        raw_min_vrate = passport.get("min_student_verifier_pass_rate", 0.90)
        student_sha = passport.get("student_artifact_sha256")
        sha_match = isinstance(student_sha, str) and student_sha == expected_sha

        thresholds_ok = (
            _is_strict_number(raw_min_parity)
            and 0.0 < float(raw_min_parity) <= 1.0
            and _is_strict_number(raw_min_vrate)
            and 0.0 < float(raw_min_vrate) <= 1.0
        )
        metrics_ok = (
            _is_strict_int(raw_samples)
            and raw_samples > 0
            and _is_strict_number(raw_parity)
            and _is_strict_number(raw_vrate)
            and thresholds_ok
            and float(raw_parity) >= float(raw_min_parity)
            and float(raw_vrate) >= float(raw_min_vrate)
            and sha_match
        )

        # Cryptographically verify human_approval_signature.json rather than trusting boolean flag alone
        hsig_file = passport_dir / "human_approval_signature.json"
        if not hsig_file.is_file():
            human_verified = False
            _record(
                "human_approval_signature",
                False,
                "Missing required human_approval_signature.json for forge_os_graduation passport",
            )
        else:
            hsig_obj, hsig_err = _load_json_dict(hsig_file)
            if hsig_obj is None:
                human_verified = False
                _record("human_approval_signature", False, hsig_err or "Invalid human_approval_signature.json")
            else:
                h_ok, h_detail = _verify_human_approval_dict(
                    hsig_obj,
                    expected_digest_sha256=str(expected_sha or ""),
                    expected_approver_name=passport.get("human_approver"),
                    allow_legacy_v1=allow_legacy_v1,
                )
                human_verified = h_ok and (passport.get("human_signature_verified") is True)
                if h_ok and passport.get("human_signature_verified") is not True:
                    h_detail = "Passport flag human_signature_verified is not true"
                _record("human_approval_signature", human_verified, h_detail)

        grad_ok = metrics_ok and bool(human_verified)
        detail = (
            f"Workflow {passport.get('workflow_id')} graduated "
            f"({raw_samples} samples, parity={float(raw_parity):.4f}>={float(raw_min_parity):.4f}, "
            f"verifier={float(raw_vrate):.4f}>={float(raw_min_vrate):.4f}, human_signed=True)"
            if grad_ok
            else (
                f"Graduation invariant failed: samples={raw_samples!r}, parity={raw_parity!r} "
                f"(min={raw_min_parity!r}), verifier={raw_vrate!r} (min={raw_min_vrate!r}), "
                f"sha_match={sha_match}, human_verified={human_verified}"
            )
        )
        _record("os_graduation_parity_and_signoff", grad_ok, detail)

    trust_ok, trust_detail = _verify_issuer_trust(
        ed_key_id=ed_key_id,
        pq_key_id=pq_key_id,
        trusted_ed25519_key_ids=trusted_ed25519_key_ids,
        trusted_mldsa65_key_ids=trusted_mldsa65_key_ids,
    )
    if trust_ok is not None and trust_detail is not None:
        _record("issuer_trust_root", trust_ok, trust_detail)

    return VerificationReport(
        verified=len(errors) == 0,
        passport_kind=kind,
        passport_id=str(passport_id) if passport_id else None,
        model_id=str(subject_id) if subject_id else None,
        run_id=str(passport.get("robot_id") or passport.get("plan_id") or passport.get("mode") or ""),
        post_quantum_verified=pq_verified,
        weight_binding_verified=art_verified,
        human_approval_verified=human_verified,
        issuer_ed25519_key_id=ed_key_id,
        issuer_mldsa65_key_id=pq_key_id,
        issuer_trust_verified=trust_ok,
        checks=checks,
        errors=errors,
    )


def verify_model_passport(
    passport_dir: Path,
    weights_path: Path | None = None,
    agent_trace_path: Path | None = None,
    require_post_quantum: bool = True,
    trusted_ed25519_key_ids: Collection[str] | None = None,
    trusted_mldsa65_key_ids: Collection[str] | None = None,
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

    required_files = [run_file, pub_ed_file, manifest_file, passport_file, proof_file, sbom_file]
    if require_post_quantum:
        required_files.append(pub_pq_file)
    missing = [p.name for p in required_files if not p.is_file()]
    if missing:
        _record("required_files", False, f"Missing required passport bundle files: {', '.join(missing)}")
        return VerificationReport(verified=False, checks=checks, errors=errors)
    _record("required_files", True, "All required Model Passport bundle files present")

    run, run_err = _load_json_dict(run_file)
    manifest, man_err = _load_json_dict(manifest_file)
    passport, pass_err = _load_json_dict(passport_file)
    proof, proof_err = _load_json_dict(proof_file)
    if run is None or manifest is None or passport is None or proof is None:
        detail = "; ".join(e for e in (run_err, man_err, pass_err, proof_err) if e)
        _record("bundle_json_parse", False, detail or "Malformed JSON in Model Passport bundle")
        return VerificationReport(verified=False, checks=checks, errors=errors)

    pub_ed_pem = _read_text_safe(pub_ed_file)
    pub_pq_raw = _read_text_safe(pub_pq_file) if pub_pq_file.is_file() else None
    pub_pq_b64 = pub_pq_raw.strip() if pub_pq_raw is not None else None
    ed_key_id = compute_ed25519_key_id(pub_ed_pem) if pub_ed_pem is not None else None
    pq_key_id = compute_mldsa65_key_id(pub_pq_b64) if pub_pq_b64 else None
    allow_legacy_v1 = _is_legacy_v1_version(passport.get("passport_version"))

    # Verify PipelineSpec SHA-256 (RFC 8785 JCS; legacy v1 fallback only for v1.x passports)
    pipeline_spec = run.get("pipeline_spec")
    if not isinstance(pipeline_spec, dict):
        _record("pipeline_spec_digest", False, "run_record.json missing pipeline_spec object")
    else:
        recorded_spec_sha = run.get("pipeline_spec_sha256")
        try:
            spec_candidates = _candidate_canonical_payloads(pipeline_spec, allow_legacy_v1=allow_legacy_v1)
            computed_hashes = [hashlib.sha256(c).hexdigest() for c in spec_candidates]
            spec_ok = recorded_spec_sha in computed_hashes
            _record(
                "pipeline_spec_digest",
                spec_ok,
                "PipelineSpec SHA-256 matches recorded digest"
                if spec_ok
                else f"Expected {recorded_spec_sha}, computed {computed_hashes[0]}",
            )
        except (ValueError, RecursionError) as exc:
            _record("pipeline_spec_digest", False, str(exc))

    if ds_file.is_file():
        ds, ds_err = _load_json_dict(ds_file)
        if ds is None:
            _record("dataset_fingerprint_binding", False, ds_err or "Invalid dataset_datasheet.json")
        else:
            ds_match = isinstance(pipeline_spec, dict) and ds.get("fingerprint_sha256") == pipeline_spec.get(
                "dataset_fingerprint"
            )
            _record(
                "dataset_fingerprint_binding",
                ds_match,
                f"Dataset {ds.get('dataset_id')} bound to SHA-256 {str(ds.get('fingerprint_sha256'))[:16]}..."
                if ds_match
                else "Dataset datasheet fingerprint does not match run pipeline_spec",
            )
            split_m = ds.get("split_manifest")
            if split_m is not None:
                leak_ok = (
                    isinstance(split_m, dict)
                    and bool(split_m.get("leakage_checked"))
                    and bool(split_m.get("leakage_passed"))
                )
                _record(
                    "dataset_zero_leakage",
                    leak_ok,
                    f"Anti-leakage split ({split_m.get('strategy')}) verified"
                    if leak_ok
                    else "Dataset split failed or skipped anti-leakage gate",
                )

    passport_id = passport.get("passport_id")
    model_id = manifest.get("model_id") or passport.get("model_id")
    expected_artifact_sha = manifest.get("candidate_artifact_sha256")

    # Cross-file consistency binding across run_record, release_manifest, and model_passport
    consistency_errors: list[str] = []
    if manifest.get("run_id") != run.get("run_id"):
        consistency_errors.append("manifest.run_id != run.run_id")
    if passport.get("run_id") != run.get("run_id"):
        consistency_errors.append("passport.run_id != run.run_id")
    if passport.get("candidate_artifact_sha256") != manifest.get("candidate_artifact_sha256"):
        consistency_errors.append("passport.candidate_artifact_sha256 != manifest.candidate_artifact_sha256")
    if passport.get("pipeline_spec_sha256") != run.get("pipeline_spec_sha256"):
        consistency_errors.append("passport.pipeline_spec_sha256 != run.pipeline_spec_sha256")
    if manifest.get("pipeline_spec_sha256") != run.get("pipeline_spec_sha256"):
        consistency_errors.append("manifest.pipeline_spec_sha256 != run.pipeline_spec_sha256")
    if passport.get("sbom_sha256") != manifest.get("sbom_sha256"):
        consistency_errors.append("passport.sbom_sha256 != manifest.sbom_sha256")
    if passport.get("signer_ed25519_key_id") and passport.get("signer_ed25519_key_id") != ed_key_id:
        consistency_errors.append("passport.signer_ed25519_key_id mismatch")
    if (
        passport.get("signer_mldsa65_key_id")
        and pub_pq_file.is_file()
        and passport.get("signer_mldsa65_key_id") != pq_key_id
    ):
        consistency_errors.append("passport.signer_mldsa65_key_id mismatch")
    _record(
        "cross_file_binding",
        len(consistency_errors) == 0,
        "run_record, release_manifest, model_passport, and authority keys cross-bound"
        if not consistency_errors
        else "Cross-file binding mismatch: " + "; ".join(consistency_errors),
    )

    # ReleaseManifest dual signature
    pq_verified = False
    try:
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
        man_candidates = _candidate_canonical_payloads(unsigned_manifest, allow_legacy_v1=allow_legacy_v1)
    except (KeyError, ValueError, RecursionError) as exc:
        man_candidates = []
        _record("release_manifest_ed25519", False, f"ReleaseManifest malformed: {exc}")

    if man_candidates:
        man_sig_ed = str(manifest.get("signature_ed25519", ""))
        man_matched = next((c for c in man_candidates if verify_ed25519_pem(pub_ed_pem, c, man_sig_ed)), None)
        ed_ok = man_matched is not None
        _record(
            "release_manifest_ed25519",
            ed_ok,
            "ReleaseManifest Ed25519 signature valid" if ed_ok else "Invalid Ed25519 ReleaseManifest signature",
        )
        man_pq_payloads = [man_matched] if man_matched is not None else man_candidates
        if pub_pq_b64 is not None and manifest.get("signature_mldsa65"):
            pq_ok = any(
                verify_mldsa65_b64(pub_pq_b64, c, str(manifest["signature_mldsa65"])) for c in man_pq_payloads
            )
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

    # Cryptographic human approval verification (if present OR claimed verified by passport)
    human_verified: bool | None = None
    human_sig = manifest.get("human_signature")
    if human_sig is not None:
        h_ok, h_detail = _verify_human_approval_dict(
            human_sig,
            expected_digest_sha256=str(expected_artifact_sha or ""),
            expected_approver_name=manifest.get("human_approver"),
            allow_legacy_v1=allow_legacy_v1,
        )
        human_verified = h_ok
        _record("human_approval_signature", h_ok, h_detail)
    elif passport.get("human_signature_verified") is True:
        human_verified = False
        _record(
            "human_approval_signature",
            False,
            "ModelPassport claims human_signature_verified=true but release_manifest.json has no human_signature",
        )

    # Mandatory ML-SBOM digest verification
    try:
        sbom_sha = sha256_file(sbom_file)
    except OSError as exc:
        _record("ml_sbom_digest", False, f"Unable to read ML-SBOM: {exc}")
    else:
        sbom_ok = sbom_sha == manifest.get("sbom_sha256")
        _record(
            "ml_sbom_digest",
            sbom_ok,
            f"ML-SBOM SHA-256 verified ({sbom_sha[:16]}...)"
            if sbom_ok
            else f"ML-SBOM tampered: expected {manifest.get('sbom_sha256')}, got {sbom_sha}",
        )

    # ModelPassport dual signature
    unsigned_passport = {
        k: v for k, v in passport.items() if k not in ("signature_ed25519", "signature_mldsa65", "created_at")
    }
    try:
        pass_candidates = _candidate_canonical_payloads(unsigned_passport, allow_legacy_v1=allow_legacy_v1)
    except (ValueError, RecursionError) as exc:
        pass_candidates = []
        _record("model_passport_ed25519", False, f"ModelPassport malformed: {exc}")

    if pass_candidates:
        p_sig_ed = str(passport.get("signature_ed25519", ""))
        p_matched = next((c for c in pass_candidates if verify_ed25519_pem(pub_ed_pem, c, p_sig_ed)), None)
        p_ed_ok = p_matched is not None
        _record(
            "model_passport_ed25519",
            p_ed_ok,
            f"ModelPassport {passport_id} Ed25519 signature valid"
            if p_ed_ok
            else "ModelPassport Ed25519 signature invalid",
        )
        p_pq_payloads = [p_matched] if p_matched is not None else pass_candidates
        if pub_pq_b64 is not None and passport.get("signature_mldsa65"):
            p_pq_ok = any(
                verify_mldsa65_b64(pub_pq_b64, c, str(passport["signature_mldsa65"])) for c in p_pq_payloads
            )
            pq_verified = pq_verified and p_pq_ok
            _record(
                "model_passport_mldsa65_pqc",
                p_pq_ok,
                f"ModelPassport {passport_id} ML-DSA-65 PQC signature valid"
                if p_pq_ok
                else "ModelPassport ML-DSA-65 PQC signature invalid",
            )
        elif require_post_quantum:
            pq_verified = False
            _record("model_passport_mldsa65_pqc", False, "ModelPassport missing ML-DSA-65 signature")

    # Mandatory RFC 9162 Merkle inclusion proof + leaf-to-manifest binding + dual-signed checkpoint
    raw_payload_json = proof.get("payload_json")
    raw_steps = proof.get("proof")
    proof_root = proof.get("merkle_root")
    if not isinstance(raw_payload_json, str) or not isinstance(raw_steps, list) or not isinstance(proof_root, str):
        _record("merkle_inclusion_proof", False, "merkle_proof.json missing payload_json, proof, or merkle_root")
    else:
        try:
            leaf_bytes = raw_payload_json.encode("utf-8")
            merkle_ok = verify_merkle_inclusion_proof(leaf_bytes, raw_steps, proof_root)
        except UnicodeEncodeError:
            merkle_ok = False
        leaf_obj, _ = _loads_strict_json_dict(raw_payload_json, "merkle_proof.payload_json")
        leaf_bound = (
            leaf_obj is not None
            and leaf_obj.get("run_id") == run.get("run_id")
            and leaf_obj.get("candidate_artifact_sha256") == expected_artifact_sha
            and leaf_obj.get("manifest_id") == manifest.get("manifest_id")
        )
        _record(
            "merkle_inclusion_proof",
            merkle_ok and leaf_bound,
            (
                f"RFC 9162 Merkle proof valid and leaf bound "
                f"(leaf #{proof.get('leaf_index')} / tree_size={proof.get('tree_size')})"
            )
            if (merkle_ok and leaf_bound)
            else "Merkle inclusion proof failed recomputation or leaf payload does not match release_manifest",
        )

        checkpoint = proof.get("checkpoint")
        if not isinstance(checkpoint, dict):
            _record("merkle_checkpoint_ed25519", False, "Missing required Merkle checkpoint in merkle_proof.json")
            if require_post_quantum:
                pq_verified = False
                _record("merkle_checkpoint_mldsa65_pqc", False, "Missing required Merkle checkpoint PQC signature")
        else:
            cp_root_ok = checkpoint.get("merkle_root") == proof_root
            try:
                cp_body = canonical_json_bytes(
                    {
                        "tree_size": checkpoint["tree_size"],
                        "merkle_root": checkpoint["merkle_root"],
                        "signer_key_id": checkpoint["signer_key_id"],
                    }
                )
                cp_ed = cp_root_ok and verify_ed25519_pem(
                    pub_ed_pem, cp_body, str(checkpoint.get("signature_ed25519", ""))
                )
            except (KeyError, ValueError, RecursionError):
                cp_body = b""
                cp_ed = False
            _record(
                "merkle_checkpoint_ed25519",
                cp_ed,
                "Merkle checkpoint Ed25519 signature valid"
                if cp_ed
                else "Merkle checkpoint Ed25519 invalid or root mismatch",
            )
            if pub_pq_b64 is not None and checkpoint.get("signature_mldsa65") and cp_body:
                cp_pq = cp_root_ok and verify_mldsa65_b64(
                    pub_pq_b64, cp_body, str(checkpoint["signature_mldsa65"])
                )
                pq_verified = pq_verified and cp_pq
                _record(
                    "merkle_checkpoint_mldsa65_pqc",
                    cp_pq,
                    "Merkle checkpoint ML-DSA-65 PQC signature valid"
                    if cp_pq
                    else "Merkle checkpoint ML-DSA-65 PQC invalid",
                )
            elif require_post_quantum:
                pq_verified = False
                _record(
                    "merkle_checkpoint_mldsa65_pqc",
                    False,
                    "Missing required ML-DSA-65 PQC signature on Merkle checkpoint",
                )

    weight_verified: bool | None = None
    if weights_path is not None:
        if not weights_path.is_file():
            weight_verified = False
            _record("weight_digest_binding", False, f"Weights file not found: {weights_path}")
        else:
            try:
                actual_w_sha = sha256_file(weights_path)
            except OSError as exc:
                weight_verified = False
                _record("weight_digest_binding", False, f"Unable to read weights file: {exc}")
            else:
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
            trace, trace_err = _load_json_dict(agent_trace_path)
            if trace is None:
                agent_verified = False
                _record("agent_decision_chain", False, trace_err or "Invalid agent trace JSON")
            else:
                trace_unsigned = {
                    k: v
                    for k, v in trace.items()
                    if k not in ("entry_hash", "signature_ed25519", "signature_mldsa65")
                }
                try:
                    trace_candidates = _candidate_canonical_payloads(
                        trace_unsigned, allow_legacy_v1=allow_legacy_v1
                    )
                except (ValueError, RecursionError):
                    trace_candidates = []
                hash_ok = any(hashlib.sha256(c).hexdigest() == trace.get("entry_hash") for c in trace_candidates)
                sig_ok = any(
                    verify_ed25519_pem(pub_ed_pem, c, str(trace.get("signature_ed25519", "")))
                    for c in trace_candidates
                )
                digest_bound = trace.get("model_digest") == expected_artifact_sha
                run_bound = trace.get("training_run_id") == run.get("run_id")
                ds_bound = isinstance(pipeline_spec, dict) and trace.get("dataset_fingerprint") == pipeline_spec.get(
                    "dataset_fingerprint"
                )
                agent_verified = (
                    bool(trace_candidates) and hash_ok and sig_ok and digest_bound and run_bound and ds_bound
                )
                _record(
                    "agent_decision_chain",
                    agent_verified,
                    f"Agent action {trace.get('action_id')} cryptographically traced to model, run, and dataset"
                    if agent_verified
                    else "Agent decision trace broken (hash, signature, model digest, run ID, or dataset mismatch)",
                )

    trust_ok, trust_detail = _verify_issuer_trust(
        ed_key_id=ed_key_id,
        pq_key_id=pq_key_id,
        trusted_ed25519_key_ids=trusted_ed25519_key_ids,
        trusted_mldsa65_key_ids=trusted_mldsa65_key_ids,
    )
    if trust_ok is not None and trust_detail is not None:
        _record("issuer_trust_root", trust_ok, trust_detail)

    return VerificationReport(
        verified=len(errors) == 0,
        passport_kind="forge_os_model",
        passport_id=str(passport_id) if passport_id else None,
        model_id=str(model_id) if model_id else None,
        run_id=str(run.get("run_id")) if run.get("run_id") else None,
        post_quantum_verified=pq_verified,
        weight_binding_verified=weight_verified,
        agent_chain_verified=agent_verified,
        human_approval_verified=human_verified,
        issuer_ed25519_key_id=ed_key_id,
        issuer_mldsa65_key_id=pq_key_id,
        issuer_trust_verified=trust_ok,
        checks=checks,
        errors=errors,
    )


def verify_any_passport(
    passport_dir: Path,
    *,
    weights_path: Path | None = None,
    agent_trace_path: Path | None = None,
    require_post_quantum: bool = True,
    trusted_ed25519_key_ids: Collection[str] | None = None,
    trusted_mldsa65_key_ids: Collection[str] | None = None,
) -> VerificationReport:
    """Auto-detect and fail-closed verify ANY 577i Forge Passport (all 5 formats)."""
    if (passport_dir / "forge_passport.json").is_file() and not (passport_dir / "run_record.json").is_file():
        return verify_suite_passport(
            passport_dir,
            require_post_quantum=require_post_quantum,
            trusted_ed25519_key_ids=trusted_ed25519_key_ids,
            trusted_mldsa65_key_ids=trusted_mldsa65_key_ids,
        )
    return verify_model_passport(
        passport_dir=passport_dir,
        weights_path=weights_path,
        agent_trace_path=agent_trace_path,
        require_post_quantum=require_post_quantum,
        trusted_ed25519_key_ids=trusted_ed25519_key_ids,
        trusted_mldsa65_key_ids=trusted_mldsa65_key_ids,
    )
