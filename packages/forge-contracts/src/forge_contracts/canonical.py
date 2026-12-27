"""Deterministic canonical JSON serialization and SHA-256 helpers."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def _normalize(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return _normalize(obj.model_dump(mode="json"))
    if isinstance(obj, dict):
        return {str(k): _normalize(v) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))}
    if isinstance(obj, (list, tuple)):
        return [_normalize(item) for item in obj]
    if isinstance(obj, Path):
        return obj.as_posix()
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, float):
        # Canonicalize -0.0 to 0.0 and guard against NaN/Inf.
        if obj != obj or obj in (float("inf"), float("-inf")):
            raise ValueError(f"Non-finite float cannot be canonically serialized: {obj}")
        return 0.0 if obj == 0.0 else round(obj, 12)
    return obj


def canonical_json_bytes(obj: Any) -> bytes:
    """Return canonical UTF-8 JSON bytes with sorted keys and no extraneous whitespace."""
    normalized = _normalize(obj)
    return json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    """Return lowercase hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_json(obj: Any) -> str:
    """Return lowercase hex SHA-256 digest of canonically serialized JSON."""
    return sha256_bytes(canonical_json_bytes(obj))


def sha256_file(path: Path) -> str:
    """Return lowercase hex SHA-256 digest of a file streamed in 1 MiB chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()
