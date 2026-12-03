"""Shared SHA-256 verification for downloads (Stage 9 D5).

The database stores the expected SHA-256 digest computed while the file was
accepted. Downloads verify the bytes on disk against that digest before any
content is served. A missing or malformed digest is treated as unverifiable and
therefore unsafe to serve.
"""

import hashlib
from pathlib import Path

CHUNK_SIZE = 64 * 1024


def hash_file(path):
    """Return the SHA-256 hex digest of ``path`` using bounded reads."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_file(path, expected_checksum, expected_size=None):
    """Return ``(ok, actual_checksum)`` for a stored object.

    ``ok`` is false when the object is missing, the expected digest is absent or
    malformed, the size differs, or the digest differs. The expected value is
    never rewritten.
    """
    expected = (expected_checksum or "").strip().lower()
    if len(expected) != 64 or any(ch not in "0123456789abcdef" for ch in expected):
        return False, None
    candidate = Path(path)
    try:
        if not candidate.is_file():
            return False, None
        if expected_size is not None and candidate.stat().st_size != expected_size:
            return False, None
        actual = hash_file(candidate)
    except OSError:
        return False, None
    return actual == expected, actual
