# 577 Industries — Open Source

Canonical public monorepo for **577 Industries Inc.** Apache-2.0 open-core specifications, independent offline verification tools, reproducible benchmarks, agent libraries, and archived research artifacts.

> **Open-Core IP Boundary:** Core commercial engines (**Forge OS** training/flywheel/broker platform, **Forge Kinetic** robotics & CBF embodied autonomy suite, **Forge Evolve** modernization/Oracle/CAD redaction studio, and **Forge Qubit** PQC migration, GPU QUBO optimization, and quantum sensing SDK) are proprietary commercial software of 577 Industries Inc. This public repository publishes the open specifications, independent offline verifiers, benchmarks, and foundational libraries that let auditors, developers, and researchers verify 577i outputs without requiring access to proprietary internals.

---

## Core Open-Core Packages (`packages/`)

| Package | License | Purpose |
|---|---|---|
| [`packages/forge-verify/`](packages/forge-verify/) | Apache-2.0 | **Standalone Zero-Trust Offline PQC Passport Verifier (`forge-verify` v2.0.0):** Verifies dual classical + post-quantum signatures (`Ed25519` + NIST FIPS 204 `ML-DSA-65`), RFC 9162 Merkle proofs, weight digests, and audit chains across all five 577i Passport formats (`forge_os_model`, `forge_os_graduation`, `forge_kinetic_mission`, `forge_evolve_modernization`, `forge_qubit_pqc`). Depends only on `cryptography`. |
| [`packages/forge-contracts/`](packages/forge-contracts/) | Apache-2.0 | **Canonical Schemas & Deterministic Hashing (`forge-contracts` v2.0.0):** Shared Pydantic v2 schemas (including 3-tier sovereignty, deployment topologies, BYOK providers, shadow evaluation, and Graduation Passports), canonical JSON serialization, and envelope definitions for the Forge Suite. |
| [`packages/forge-bench-fraud-public/`](packages/forge-bench-fraud-public/) | Apache-2.0 | **Open Preregistered Fraud Benchmark & Verifiable Receipts:** Preregistered temporal/entity anti-leakage benchmark protocol, public dataset adapters (BAF, Credit Card Fraud, Elliptic++, PaySim), measured RTX PRO 1000 Blackwell leaderboard, SHA-256 manifest, and signed PQC Model Passports verifiable offline with `forge-verify`. |
| [`packages/forge-os-libs/`](packages/forge-os-libs/) | Apache-2.0 | **Five TypeScript Agent-Infrastructure Libraries:** `@577-industries/agent-memory`, `@577-industries/model-router`, `@577-industries/tool-guardrails`, `@577-industries/workflow-dag`, and `@577-industries/hashchain-audit`. |

---

## The Four-Product Commercial Forge Suite

| Product | Commercial Capability | Public Open-Core Interface |
|---|---|---|
| **Forge OS** | Self-hosted sovereign AI control plane and Hybrid BYOK-to-Owned Graduation Engine (On-Prem / Air-Gap, BYOC Commercial VPC, AWS GovCloud Enclave; 3-tier sovereignty & reversible PII redaction; GRPO verifier-guided post-training, QLoRA/DPO, Track C embodied CUDA training, distillation, ABAC `pgvector` RLS, Capability Credential Broker, WebAuthn approvals, Suite Federation Hub) | `forge-verify`, `forge-contracts`, `forge-bench-fraud-public`, `forge-os-libs` |
| **Forge Kinetic** | Multi-platform robotics & embodied autonomy suite (universal URDF/Pinocchio registry, certified Cartesian/BiRRT* planning, TAMP manipulation, Hybrid A*/MPPI fleet coordination, MuJoCo twin, CBF mathematical safety shield, ROS 2) | `forge_kinetic_mission` Passport verification via `forge-verify` |
| **Forge Evolve** | Oracle-verified legacy code modernization, PQC migration, ASME Y14.5 GD&T parsing, and watertight CAD redaction studio | `forge_evolve_modernization` Passport verification via `forge-verify` + archived C#/.NET TMPC harness in `programs/evolve/forge-evolve-tmpc/` |
| **Forge Qubit** | Post-Quantum Cryptography (NIST FIPS 203/204) CBOM & interop lab, GPU-accelerated Discrete Simulated Bifurcation QUBO optimizer, OpenQASM 3.0 QAOA compiler, and quantum sensing SDK | `forge_qubit_pqc` Passport verification via `forge-verify` + archived synthetic twin in `programs/qbit/forge-qbit-qsparx/` |

---

## Archived Research Reference Implementations (`programs/`)

| Program | Path | Contents |
|---|---|---|
| **HELIOS** | [`programs/helios/`](programs/helios/) | Calibrated heliophysics space-weather fusion, provenance schema, 6 connectors, and May 2024 Gannon G5 RTK-GNSS retrospective. |
| **Evolve (TMPC Reference)** | [`programs/evolve/forge-evolve-tmpc/`](programs/evolve/forge-evolve-tmpc/) | Runnable offline C#/.NET differential verification harness on a synthetic surrogate (see its `ERRATUM.md`). |
| **QSPARX (Synthetic Twin)** | [`programs/qbit/forge-qbit-qsparx/`](programs/qbit/forge-qbit-qsparx/) | Deterministic synthetic PQC migration mission twin on fictional data. |
| **AEGIS** | [`programs/aegis/aegisgraph/`](programs/aegis/aegisgraph/) | Graph-driven secure messaging assessment engine and sanitized review collection. |
| **FORGE Intelligence** | [`programs/intelligence/forge-intelligence/`](programs/intelligence/forge-intelligence/) | OSINT fusion console over public-domain feeds. |
| **Counter-Swarm** | [`programs/counter-swarm/`](programs/counter-swarm/) | Unclassified synthetic surrogate benchmark data. |

---

## Verify a Signed Model Passport in 10 Seconds

```bash
cd packages/forge-verify
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/forge-verify ../forge-bench-fraud-public/passports/champion_fraud_model
```

## License

Apache License, Version 2.0 (see [`LICENSE`](LICENSE)) unless noted in a subdirectory's `LICENSE` file.
