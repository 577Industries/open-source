# Forge OS v1.0 Regulatory Compliance Dossier — Run `run_0913c440cbba`

- **Generated:** `2026-12-27T11:54:24.703792+00:00`
- **Model Passport ID:** `pass_fd089fdf3766`
- **Model:** `forge-fraud-explainer-qwen25` v`1.0.0`
- **Weight SHA-256:** `bb5c3eadfb1292de3459707125a6515c7c505facdf6433f05db070c15ef980d6`

## 1. Federal Reserve / OCC SR 11-7 (Model Risk Management)
- **Dataset Fingerprint:** `db35124ef2fc06b8a2dbe3ff0ad7b7c35402e96c249e1d56279f87194af2158a`
- **Split Strategy & Zero Leakage:** `stratified` (verified=`True`)
- **Policy Gate:** `opa_rego_v1` (passed=`True`)
- **Human Approver:** `Thomas G. Waweru` (crypto_verified=`False`)
- **Independent Verification:** `forge-verify <passport_dir> --weights <artifact>`

## 2. EU AI Act Technical Documentation (Articles 10, 11, 14, 15, 72)
- **Data Governance (Art. 10):** rows=18, PII redacted=True, fairness disparity=None
- **Technical Docs (Art. 11):** git=`0aa0c50`, SBOM components=139
- **Cybersecurity & Provenance (Art. 15):** Ed25519 + NIST FIPS 204 ML-DSA-65, Merkle root=`59cb22e3074450d4f03f06fc659361d6397eaa48565ed3f5ad6229a95b7c0624`
- **Post-Market Monitoring (Art. 72):** Enabled (human edits/approvals re-enter Stage 6 gated pipeline)

## 3. NIST AI RMF 1.0 (GOVERN / MAP / MEASURE / MANAGE)
- **OPA Policy SHA-256:** `806a056606880d03bb81adc8cde6cabf7cf43d73781e56992e518a452b16acc2`
- **Decision SHA-256:** `fc122920f094632b0edc0a26bd5fe575c27218aaf5a8616afa03cb9bf8603570`
- **Intended Use:** Open-Weight Fraud Investigator Explainer (Qwen/Qwen2.5-0.5B-Instruct)

## 4. DoD RMF / IL5-IL6 Sovereign AI ATO Evidence
- **Boundary:** Zero external AI API egress; air-gap verifiable via standalone forge-verify
- **Cryptography:** Ed25519 + NIST FIPS 204 ML-DSA-65
- **ML-SBOM SHA-256:** `fb5acbd9949bdf9d9c37f4d9849fd3eaadcb1ab4a1808262182ca17dcf0a21e5`
- **Replay Command:** `forge reproduce run_0913c440cbba`
