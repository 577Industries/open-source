"""Deterministic RFC 8785 (JCS)-aligned canonical JSON serialization and SHA-256 helpers.

Cross-language rule (Python <-> TypeScript/JavaScript):
- Object keys are sorted lexicographically by Unicode code point.
- No extraneous whitespace (`separators=(",", ":")`, UTF-8, `ensure_ascii=False`).
- Non-finite floats (`NaN`, `Infinity`, `-Infinity`) are rejected fail-closed.
- `-0.0` normalizes to integer `0`.
- Finite floats whose value is an exact integer within ECMAScript safe range (`|x| < 1e21`)
  serialize without a trailing `.0` (e.g. `1.0 -> 1`, `85.0 -> 85`), matching JavaScript
  `JSON.stringify` / RFC 8785 JCS byte-for-byte.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

CANONICAL_FORMAT_VERSION = "rfc8785-jcs-v2"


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
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"Non-finite float cannot be canonically serialized: {obj}")
        if obj == 0.0:
            return 0
        rounded = round(obj, 12)
        if rounded == 0.0:
            return 0
        if rounded.is_integer() and abs(rounded) < 1e21:
            return int(rounded)
        return rounded
    return obj


def canonical_json_bytes(obj: Any) -> bytes:
    """Return RFC 8785 (JCS)-aligned canonical UTF-8 JSON bytes."""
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
