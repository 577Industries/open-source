# `forge-verify` — Standalone Offline Post-Quantum Passport Verifier

Apache-2.0 zero-trust offline verifier for all five 577 Industries Cryptographic Passport formats (`Ed25519` + NIST FIPS 204 `ML-DSA-65` + RFC 9162 Merkle proofs + bit-exact artifact SHA-256 verification + cryptographic human approval checks).

Supports all five 577i Passport formats:
- `forge_os_model` (Forge OS Model Passports)
- `forge_os_graduation` (Forge OS Hybrid-to-Owned Workflow Graduation Passports)
- `forge_kinetic_mission` (Forge Kinetic Robotics Mission & CBF Safety Passports)
- `forge_evolve_modernization` (Forge Evolve Differential-Oracle Modernization Passports)
- `forge_qubit_pqc` (Forge Qubit CBOM & Live PQC Compliance Passports)

## Verification Layers (Explicitly Separated)
1. **Content & artifact integrity:** Bit-exact SHA-256 of bound artifacts, ML-SBOM, and pipeline specs.
2. **Dual cryptographic signatures & transparency:** Classical `Ed25519` + post-quantum NIST FIPS 204 `ML-DSA-65` signatures over RFC 8785 (JCS)-aligned canonical JSON, RFC 9162 Merkle inclusion proofs, dual-signed checkpoints, and Ed25519 human approval signatures.
3. **Out-of-band issuer trust root:** Always reports `issuer_ed25519_key_id` and `issuer_mldsa65_key_id`; pass `--trusted-ed25519-key-id` / `--trusted-mldsa65-key-id` to pin trusted authority key fingerprints out-of-band.

## Quickstart
```bash
pip install -e .
forge-verify ./samples/golden_v2/forge_os_model
forge-verify ./samples/golden_v2/forge_os_graduation --json
```

See [CANONICAL_JSON_SPEC.md](./CANONICAL_JSON_SPEC.md) for the exact Python <-> TypeScript canonical JSON specification and [samples/golden_v2/MANIFEST.json](./samples/golden_v2/MANIFEST.json) for the 5-format demo-key golden corpus.
