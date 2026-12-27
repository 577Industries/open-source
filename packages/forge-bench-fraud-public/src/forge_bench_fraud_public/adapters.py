"""Open public fraud benchmark dataset adapters (v1.0):
- NeurIPS Bank Account Fraud (BAF)
- Elliptic / Elliptic++ Bitcoin Transaction Graph
- ULB / IEEE-CIS Credit Card Fraud
- PaySim Mobile Money Fraud
- Custom Enterprise Fraud CSV/Parquet
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_baf_dataset(
    path: Path,
    max_rows: int | None = None,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Normalize a NeurIPS Bank Account Fraud (BAF) CSV/Parquet file into Forge OS schema."""
    df = pd.read_parquet(path) if path.suffix.lower() == ".parquet" else pd.read_csv(path)
    if max_rows is not None and len(df) > max_rows:
        df = df.head(max_rows).copy()

    out = pd.DataFrame()
    out["claim_id"] = [f"BAF-{i:07d}" for i in range(len(df))]
    out["entity_id"] = [f"BAF-ENT-{i:07d}" for i in range(len(df))]
    out["device_id"] = [f"BAF-DEV-{i % max(len(df) // 4, 1):06d}" for i in range(len(df))]
    out["event_day"] = df["month"].astype(int) * 30 if "month" in df.columns else range(len(df))
    out["amount"] = (
        df["intended_balcon_amount"].astype(float).clip(lower=0.0) if "intended_balcon_amount" in df.columns else 1000.0
    )
    out["velocity_24h"] = df["velocity_24h"].astype(float) if "velocity_24h" in df.columns else 0.0
    out["velocity_7d"] = df["velocity_4w"].astype(float) if "velocity_4w" in df.columns else 0.0
    out["account_age_days"] = df["days_since_request"].astype(float) if "days_since_request" in df.columns else 30.0
    out["device_trust_score"] = (
        df["device_fraud_count"].astype(float).rsub(1.0).clip(lower=0.0, upper=1.0)
        if "device_fraud_count" in df.columns
        else 0.8
    )
    out["subgroup"] = (
        df["customer_age"].apply(lambda a: "age_50_plus" if float(a) >= 50 else "age_under_50")
        if "customer_age" in df.columns
        else "all"
    )
    label_col = "fraud_bool" if "fraud_bool" in df.columns else "is_fraud"
    out["is_fraud"] = df[label_col].astype(int)

    meta = {
        "source_benchmark": "NeurIPS Bank Account Fraud (BAF)",
        "license": "CC-BY-NC-ND-4.0 (external public benchmark)",
        "label_column": "is_fraud",
        "time_column": "event_day",
        "entity_column": "entity_id",
    }
    return out, meta


def load_credit_card_fraud_dataset(
    path: Path,
    max_rows: int | None = 12000,
    seed: int = 42,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Normalize ULB/IEEE-CIS (`Time, V1..V28, Amount, Class`) OR Sparkov Credit Card Fraud
    (`unix_time, cc_num, merchant, category, amt, lat, long, merch_lat, merch_long, is_fraud`).

    Preserves chronological order and positive fraud cases when subsampling large 1M+ row files.
    """
    if path.suffix.lower() == ".parquet":
        df = pd.read_parquet(path)
    else:
        # Read efficiently when file is huge (1M+ rows)
        read_limit = max_rows * 12 if max_rows else None
        df = pd.read_csv(path, nrows=read_limit, low_memory=False)

    label_col = next((c for c in ("Class", "isFraud", "is_fraud", "fraud") if c in df.columns), None)
    if label_col is None:
        raise ValueError(f"Could not locate fraud label column in {path}; columns={list(df.columns)[:10]}")

    y_raw = pd.to_numeric(df[label_col], errors="coerce").fillna(0).astype(int)
    df = df.copy()
    df["_y"] = y_raw

    if max_rows is not None and len(df) > max_rows:
        pos = df[df["_y"] == 1]
        neg = df[df["_y"] == 0]
        n_neg = max(max_rows - len(pos), min(len(neg), 500))
        neg_sample = neg.sample(n=min(len(neg), n_neg), random_state=seed)
        df = pd.concat([pos, neg_sample], ignore_index=True)

    time_col = next((c for c in ("unix_time", "Time", "TransactionDT", "event_day") if c in df.columns), None)
    if time_col:
        df = df.sort_values(time_col, kind="mergesort").reset_index(drop=True)
        t_vals = pd.to_numeric(df[time_col], errors="coerce").fillna(0.0)
        span = max(float(t_vals.max() - t_vals.min()), 1.0)
        event_day = ((t_vals - t_vals.min()) / max(span / 60.0, 1.0)).astype(int)
    else:
        event_day = pd.Series(np.arange(len(df)) // max(len(df) // 60, 1))

    amt_col = next((c for c in ("amt", "Amount", "TransactionAmt", "amount") if c in df.columns), None)
    amounts = (
        pd.to_numeric(df[amt_col], errors="coerce").fillna(0.0).clip(lower=0.0)
        if amt_col
        else pd.Series(np.full(len(df), 100.0))
    )

    out = pd.DataFrame()
    out["claim_id"] = (
        df["trans_num"].astype(str) if "trans_num" in df.columns else [f"CCF-{i:07d}" for i in range(len(df))]
    )
    out["entity_id"] = (
        df["cc_num"].astype(str).apply(lambda s: f"CARD-{abs(hash(s)) % 10_000_000:07d}")
        if "cc_num" in df.columns
        else [f"CCF-ENT-{i // 3:06d}" for i in range(len(df))]
    )
    out["device_id"] = (
        df["merchant"].astype(str) if "merchant" in df.columns else [f"CCF-DEV-{i // 5:06d}" for i in range(len(df))]
    )
    out["event_day"] = event_day.astype(int)
    out["amount"] = amounts.astype(float)

    if "gender" in df.columns:
        out["subgroup"] = df["gender"].astype(str)
    else:
        out["subgroup"] = np.where(amounts >= float(amounts.quantile(0.75)), "high_ticket", "standard_ticket")

    if all(c in df.columns for c in ("lat", "long", "merch_lat", "merch_long")):
        dlat = pd.to_numeric(df["merch_lat"], errors="coerce").fillna(0.0) - pd.to_numeric(
            df["lat"], errors="coerce"
        ).fillna(0.0)
        dlon = pd.to_numeric(df["merch_long"], errors="coerce").fillna(0.0) - pd.to_numeric(
            df["long"], errors="coerce"
        ).fillna(0.0)
        out["geo_distance_km"] = np.sqrt(dlat**2 + dlon**2) * 111.0
    if "city_pop" in df.columns:
        out["log_city_pop"] = np.log1p(pd.to_numeric(df["city_pop"], errors="coerce").fillna(0.0).clip(lower=0.0))
    if "category" in df.columns:
        out["category_code"] = pd.Categorical(df["category"].astype(str)).codes.astype(float)
    if "unix_time" in df.columns:
        ut = pd.to_numeric(df["unix_time"], errors="coerce").fillna(0.0)
        out["hour_of_day"] = ((ut // 3600) % 24).astype(float)

    # Preserve additional numeric features (e.g., ULB V1..V28) excluding raw ID/unnamed index columns
    skip_extra = {
        label_col,
        "_y",
        time_col,
        amt_col,
        "cc_num",
        "zip",
        "Unnamed: 0",
        "lat",
        "long",
        "merch_lat",
        "merch_long",
        "city_pop",
    }
    keep_num = [
        c
        for c in df.columns
        if c not in skip_extra and not str(c).startswith("Unnamed") and pd.api.types.is_numeric_dtype(df[c])
    ][:28]
    for col in keep_num:
        out[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)

    out["is_fraud"] = df["_y"].astype(int)
    meta = {
        "source_benchmark": "Public Credit Card Fraud Benchmark (Sparkov / ULB)",
        "license": "CC0 / ODbL-1.0 Public Benchmark",
        "label_column": "is_fraud",
        "time_column": "event_day",
        "entity_column": "entity_id",
    }
    return out, meta


def load_elliptic_dataset(
    features_path: Path,
    classes_path: Path | None = None,
    max_rows: int | None = 15000,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Normalize Elliptic / Elliptic++ Bitcoin Transaction Graph dataset into Forge OS schema."""
    feat_df = (
        pd.read_parquet(features_path) if features_path.suffix.lower() == ".parquet" else pd.read_csv(features_path)
    )
    if classes_path is not None and classes_path.is_file():
        cls_df = pd.read_csv(classes_path)
        id_col = feat_df.columns[0]
        cls_id_col = cls_df.columns[0]
        merged = feat_df.merge(cls_df, left_on=id_col, right_on=cls_id_col, how="inner")
        cls_col = cls_df.columns[1]
    else:
        merged = feat_df.copy()
        cls_col = next((c for c in ("class", "Class", "is_fraud", "label") if c in merged.columns), merged.columns[-1])

    # Keep labeled rows: Elliptic uses '1' (illicit) and '2' (licit), skipping 'unknown'
    str_cls = merged[cls_col].astype(str).str.strip().str.lower()
    labeled = merged[str_cls.isin({"1", "2", "0", "illicit", "licit"})].copy()
    if max_rows is not None and len(labeled) > max_rows:
        labeled = labeled.head(max_rows).copy()

    y = labeled[cls_col].astype(str).str.strip().str.lower().isin({"1", "illicit"}).astype(int)
    num_cols = [c for c in labeled.columns if c != cls_col and pd.api.types.is_numeric_dtype(labeled[c])][:32]

    out = pd.DataFrame()
    out["claim_id"] = [f"ELL-{i:07d}" for i in range(len(labeled))]
    out["entity_id"] = [f"ELL-ADDR-{i // 2:06d}" for i in range(len(labeled))]
    out["device_id"] = [f"ELL-CLUSTER-{i // 4:06d}" for i in range(len(labeled))]
    time_src = num_cols[0] if num_cols else None
    out["event_day"] = (
        pd.to_numeric(labeled[time_src], errors="coerce").fillna(1).astype(int)
        if time_src
        else np.arange(len(labeled)) // max(len(labeled) // 49, 1)
    )
    out["amount"] = 1000.0
    out["subgroup"] = np.where(out["event_day"] >= 35, "late_window", "early_window")
    for idx, col in enumerate(num_cols[1:25], start=1):
        out[f"ell_f{idx}"] = pd.to_numeric(labeled[col], errors="coerce").fillna(0.0).astype(float)
    out["is_fraud"] = y.to_numpy()

    meta = {
        "source_benchmark": "Elliptic++ Transaction Graph Benchmark",
        "license": "Elliptic Open Research Dataset",
        "label_column": "is_fraud",
        "time_column": "event_day",
        "entity_column": "entity_id",
    }
    return out, meta


def load_paysim_dataset(
    path: Path,
    max_rows: int | None = 15000,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Normalize PaySim Mobile Money Fraud CSV/Parquet into Forge OS schema."""
    df = pd.read_parquet(path) if path.suffix.lower() == ".parquet" else pd.read_csv(path)
    if max_rows is not None and len(df) > max_rows:
        df = df.head(max_rows).copy()
    out = pd.DataFrame()
    out["claim_id"] = [f"PAYSIM-{i:07d}" for i in range(len(df))]
    out["entity_id"] = (
        df["nameOrig"].astype(str) if "nameOrig" in df.columns else [f"PS-ENT-{i:07d}" for i in range(len(df))]
    )
    out["device_id"] = (
        df["nameDest"].astype(str) if "nameDest" in df.columns else [f"PS-DST-{i:07d}" for i in range(len(df))]
    )
    out["event_day"] = (df["step"].astype(int) // 24) if "step" in df.columns else range(len(df))
    out["amount"] = df["amount"].astype(float) if "amount" in df.columns else 500.0
    for col in ("oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest"):
        if col in df.columns:
            out[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)
    out["subgroup"] = df["type"].astype(str) if "type" in df.columns else "TRANSFER"
    label_col = "isFraud" if "isFraud" in df.columns else "is_fraud"
    out["is_fraud"] = df[label_col].astype(int)

    meta = {
        "source_benchmark": "PaySim Mobile Money Fraud Benchmark",
        "license": "CC-BY-SA-4.0",
        "label_column": "is_fraud",
        "time_column": "event_day",
        "entity_column": "entity_id",
    }
    return out, meta


def load_custom_fraud_file(
    path: Path,
    label_column: str = "is_fraud",
    entity_column: str | None = None,
    time_column: str | None = None,
) -> pd.DataFrame:
    df = pd.read_parquet(path) if path.suffix.lower() == ".parquet" else pd.read_csv(path)
    if label_column not in df.columns:
        raise ValueError(f"Expected label column '{label_column}' in {path}")
    out = df.copy()
    if "claim_id" not in out.columns:
        out["claim_id"] = [f"CUST-{i:07d}" for i in range(len(out))]
    if entity_column and entity_column != "entity_id":
        out["entity_id"] = out[entity_column].astype(str)
    elif "entity_id" not in out.columns:
        out["entity_id"] = out["claim_id"]
    if time_column and time_column != "event_day":
        out["event_day"] = out[time_column]
    if label_column != "is_fraud":
        out["is_fraud"] = out[label_column].astype(int)
    return out
