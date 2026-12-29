"""Demo modernized PQC-safe digest helper."""

import hashlib


def digest_record(payload: bytes) -> str:
    return hashlib.sha384(payload).hexdigest()
