# Forge OS v1.0 Regulatory Compliance Dossier — Run `run_9cae5302d75d`

- **Generated:** `2026-12-27T11:54:24.699253+00:00`
- **Model Passport ID:** `pass_ad0c13474d41`
- **Model:** `fraud-forge_calibrated_ensemble` v`1.0.0`
- **Weight SHA-256:** `6abed14d08b29013295de2e82500b0e1de7fb070c1b3855ca1995062b6e9aca0`

## 1. Federal Reserve / OCC SR 11-7 (Model Risk Management)
- **Dataset Fingerprint:** `9b5777186c0925a6b84a1d2595c10051bd81f066e9f6b09863f4168f8373ed22`
- **Split Strategy & Zero Leakage:** `temporal_entity` (verified=`True`)
- **Policy Gate:** `opa_rego_v1` (passed=`False`)
- **Human Approver:** `Thomas G. Waweru` (crypto_verified=`False`)
- **Independent Verification:** `forge-verify <passport_dir> --weights <artifact>`

## 2. EU AI Act Technical Documentation (Articles 10, 11, 14, 15, 72)
- **Data Governance (Art. 10):** rows=6000, PII redacted=True, fairness disparity=0.0905
- **Technical Docs (Art. 11):** git=`0aa0c50`, SBOM components=139
- **Cybersecurity & Provenance (Art. 15):** Ed25519 + NIST FIPS 204 ML-DSA-65, Merkle root=`e29b10356239c9477cc2c64b55328c51eed8f0d2e501320aee978e5e893fe31b`
- **Post-Market Monitoring (Art. 72):** Enabled (human edits/approvals re-enter Stage 6 gated pipeline)

## 3. NIST AI RMF 1.0 (GOVERN / MAP / MEASURE / MANAGE)
- **OPA Policy SHA-256:** `806a056606880d03bb81adc8cde6cabf7cf43d73781e56992e518a452b16acc2`
- **Decision SHA-256:** `0664b197144262a315ec186a07e6d780df127b8255c79a1c4e87ef716da0d2c5`
- **Intended Use:** Forge Calibrated Hybrid Ensemble (GBDT + MLP + GNN)

## 4. DoD RMF / IL5-IL6 Sovereign AI ATO Evidence
- **Boundary:** Zero external AI API egress; air-gap verifiable via standalone forge-verify
- **Cryptography:** Ed25519 + NIST FIPS 204 ML-DSA-65
- **ML-SBOM SHA-256:** `fb5acbd9949bdf9d9c37f4d9849fd3eaadcb1ab4a1808262182ca17dcf0a21e5`
- **Replay Command:** `forge reproduce run_9cae5302d75d`
