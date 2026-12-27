# Forge OS v1.0 — Open Fraud-Detection Benchmark Leaderboard

- **Dataset:** `ds_public-credit_card-n6000_9b577718` (`sha256:9b5777186c0925a6b84a1d2595c10051bd81f066e9f6b09863f4168f8373ed22`)
- **Source:** Public Credit Card Fraud Benchmark (Sparkov / ULB)
- **Preregistered Protocol SHA-256:** `952f9f8f3ed2d9f7b0afd77fdfbd2ef92ce189029be863e2793e993c7564250b`
- **Hardware:** `NVIDIA RTX PRO 1000 Blackwell Generation Laptop GPU` (8150.6 MB VRAM)
- **LLM Explainer Run:** `run_0913c440cbba` (`Qwen/Qwen2.5-0.5B-Instruct`)

| Rank | Model | PR-AUC | ROC-AUC | Recall@1%FPR | FPR | Net $ Saved | Fairness Disp. | p95 (ms) | VRAM (MB) | Run ID |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | LightGBM GBDT | 0.9079 | 0.9712 | 0.0000 | 0.0567 | $52,477 | 0.0784 | 3.04 | 0.0 | `run_4c79b9c34489` |
| 2 | XGBoost Hist GBDT | 0.8713 | 0.9418 | 0.0000 | 0.0388 | $52,289 | 0.0505 | 3.05 | 0.0 | `run_7fa73f72c774` |
| 3 | Forge Calibrated Hybrid Ensemble (GBDT + MLP + GNN) | 0.8542 | 0.9342 | 0.0000 | 0.0567 | $52,129 | 0.0905 | 11.35 | 162.6 | `run_9cae5302d75d` |
| 4 | PyTorch Tabular MLP (CUDA) | 0.7957 | 0.9389 | 0.0000 | 0.0985 | $52,850 | 0.0148 | 5.53 | 145.2 | `run_eb40e66ea010` |
| 5 | PyTorch GraphSAGE Ring GNN (CUDA) | 0.7464 | 0.9168 | 0.0000 | 0.0896 | $52,326 | 0.0431 | 2.76 | 162.6 | `run_3a1f18a450b4` |
| 6 | Logistic Regression (Baseline) | 0.7276 | 0.8951 | 0.0000 | 0.0806 | $52,878 | 0.0472 | 3.31 | 0.0 | `run_b048cf7f1d96` |
| 7 | Rule-Based Heuristic Baseline | 0.2536 | 0.5385 | 0.0000 | 0.1582 | $4,570 | 0.0450 | 0.05 | 0.0 | `baseline_rules` |
