# 577i Forge Passport Canonical JSON Specification (`rfc8785-jcs-v2`)

This specification guarantees **100% byte-for-byte signature parity** between the Python reference CLI (`forge-verify`) and browser/TypeScript verifiers (WebCrypto Ed25519 + local JS/WASM FIPS 204 ML-DSA-65).

## 1. Canonicalization Rules (`canonical_json_bytes`)

Given any JSON value `obj`:

1. **Object keys:** Recursively sort all object keys lexicographically by Unicode code point (UTF-8 / standard JS `Array.prototype.sort()` for BMP/ASCII keys; use `a < b ? -1 : a > b ? 1 : 0` in JS, NOT `localeCompare`).
2. **Whitespace & encoding:** Compact separators `","` and `":"` with zero extra whitespace, UTF-8 encoded, non-ASCII characters unescaped (`ensure_ascii=False` in Python; standard `JSON.stringify` in JS).
3. **Numbers:**
   - Reject `NaN`, `+Infinity`, and `-Infinity` fail-closed.
   - Normalize `-0.0` to `0`.
   - Any finite floating-point number whose exact value is an integer with `|x| < 1e21` MUST serialize **without** `.0` (e.g., `1.0 -> 1`, `85.0 -> 85`, `150.0 -> 150`, `0.0 -> 0`), matching ECMAScript `Number.prototype.toString()` / RFC 8785 JCS.
   - Non-integer finite floats serialize in shortest round-trip decimal form (`round(x, 12)` in Python emitters).
4. **Legacy v1.x fallback (verify-only):** Bundles declaring `passport_version` or `schema_version` starting with `"1."` (published before v2.0.0) may contain Python `json.dumps` `.0` floats (e.g. `150.0` in `pipeline_spec`). New `v2.0.0` passports MUST verify strictly under `rfc8785-jcs-v2`.

## 2. Exact Signed Payloads by Artifact

| Artifact | Excluded Keys (Strip Before Signing/Verifying) | Signature Algorithm(s) |
|---|---|---|
| `forge_passport.json` (suite: graduation, evolve, kinetic, qubit) | `signature_ed25519`, `signature_mldsa65`, `created_at` | Ed25519 (`authority_public_key.pem`) + ML-DSA-65 (`authority_mldsa65.pub.b64`) |
| `model_passport.json` (`forge_os_model`) | `signature_ed25519`, `signature_mldsa65`, `created_at` | Ed25519 + ML-DSA-65 |
| `release_manifest.json` (`forge_os_model`) | Fixed 13-key subset: `manifest_id`, `run_id`, `model_id`, `version`, `candidate_artifact_sha256`, `dataset_fingerprint`, `base_model_sha256`, `pipeline_spec_sha256`, `sbom_sha256`, `validation_passed`, `policy_decision_hash`, `human_approver`, `human_approved_at` | Ed25519 + ML-DSA-65 |
| `merkle_proof.json -> checkpoint` | Fixed 3-key subset: `tree_size`, `merkle_root`, `signer_key_id` | Ed25519 + ML-DSA-65 |
| `human_approval_signature.json` / `release_manifest.human_signature` | Fixed 5-key subset: `approver_id`, `approver_name`, `approver_role`, `challenge_nonce`, `signed_digest_sha256` | Ed25519 (`approver_public_pem`) |

## 3. RFC 9162 Merkle Inclusion Proof

- Leaf hash: `SHA256(0x00 || UTF8(merkle_proof.payload_json))`
- Internal node hash: `SHA256(0x01 || left_32bytes || right_32bytes)`
- For each step in `merkle_proof.proof`:
  - `side == "right"` -> `current = hash_children(current, bytes.fromhex(step.hash))`
  - `side == "left"` -> `current = hash_children(bytes.fromhex(step.hash), current)`
- Must match `merkle_proof.merkle_root == checkpoint.merkle_root`, and for suite passports `merkle_proof.merkle_root == forge_passport.merkle_root`.

## 4. Authority Key Fingerprints (Out-of-Band Trust Pinning)

- `issuer_ed25519_key_id = sha256(UTF8(authority_public_key.pem)).hexdigest()[:16]`
- `issuer_mldsa65_key_id = "mldsa65-" + sha256(base64_decode(authority_mldsa65.pub.b64)).hexdigest()[:16]`
- Sample bundles in `samples/golden_v2/` are signed with clearly labeled **demo-only issuer keys** (`demo_issuer: true`); never treat demo keys as a production trust root.
