# `forge-verify` — Standalone Offline Post-Quantum Passport Verifier

Apache-2.0 zero-trust offline verifier for 577 Industries Cryptographic Passports (`Ed25519` + NIST FIPS 204 `ML-DSA-65` + RFC 9162 Merkle proofs + bit-exact artifact SHA-256 verification).

Supports all four 577i Passport formats:
- `forge_os_model` (Forge OS Model Passports)
- `forge_kinetic_mission` (Forge Kinetic Robotics Mission Passports)
- `forge_evolve_modernization` (Forge Evolve Modernization Passports)
- `forge_qubit_pqc` (Forge Qubit PQC Compliance Passports)

## Quickstart
```bash
pip install -e .
forge-verify ../forge-bench-fraud-public/passports/champion_fraud_model
```
