from pathlib import Path

import pytest
from forge_contracts import (
    EXPORTABLE_MODELS,
    STAGE_ORDER,
    BaseModelPin,
    PipelineSpec,
    canonical_json_bytes,
    export_json_schemas,
    sha256_json,
)


def test_canonical_json_key_order_invariance() -> None:
    a = {"z": 1, "a": {"y": 2.0, "x": -0.0}}
    b = {"a": {"x": 0.0, "y": 2}, "z": 1}
    assert canonical_json_bytes(a) == b'{"a":{"x":0,"y":2},"z":1}'
    assert canonical_json_bytes(a) == canonical_json_bytes(b)
    assert sha256_json(a) == sha256_json(b)


def test_canonical_json_rejects_nan() -> None:
    with pytest.raises(ValueError, match="Non-finite float"):
        canonical_json_bytes({"bad": float("nan")})


def test_seven_stages_exact_order() -> None:
    assert STAGE_ORDER == (
        "data_prep",
        "training",
        "aggregation",
        "evaluation",
        "benchmarking",
        "validation",
        "deployment",
    )


def test_schema_export_and_pipeline_spec(tmp_path: Path) -> None:
    files = export_json_schemas(tmp_path)
    assert len(files) == len(EXPORTABLE_MODELS)
    assert all(f.exists() and f.stat().st_size > 100 for f in files)

    spec = PipelineSpec(
        pipeline_id="fraud-v1",
        name="Fraud Ensemble v1",
        track="tabular_fraud",
        dataset_id="ds_fraud_synth",
        dataset_fingerprint="a" * 64,
        base_model=BaseModelPin(
            model_id="forge-gbdt-stack",
            family="gbdt+mlp+gnn",
            weight_sha256="b" * 64,
        ),
    )
    assert len(sha256_json(spec)) == 64
