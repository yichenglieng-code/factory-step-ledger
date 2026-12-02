"""Canonical serialization and digests.

Every digest in this project is computed over the same canonical JSON encoding, so any
party, in any language, can re-hash a record and compare byte for byte: UTF-8, object
keys sorted, no insignificant whitespace, and no NaN or Infinity.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

HEX64 = re.compile(r"^[0-9a-f]{64}$")
_CHUNK = 1 << 20


def canonical_json(obj: Any) -> bytes:
    """Encode ``obj`` as canonical JSON bytes."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_sha256_hex(value: object) -> bool:
    """True for a lowercase, 64-character hex SHA-256 digest."""
    return isinstance(value, str) and HEX64.match(value) is not None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_tree(path: Path) -> str:
    """Digest of a single file, or of a directory tree.

    A directory digest covers every regular file's relative path and contents, and every
    symlink's relative path and target, in sorted order. Symlinks are not followed, so a
    link pointing outside the tree cannot change the digest by way of its target's
    contents. Permissions, timestamps, and empty directories are deliberately not
    covered: they do not change what the station runs.
    """
    path = Path(path)
    if path.is_file() and not path.is_symlink():
        return sha256_file(path)
    if not path.is_dir():
        raise FileNotFoundError(f"{path}: not a file or directory")

    entries: list[list[str]] = []
    for root, dirs, files in os.walk(path, followlinks=False):
        here = Path(root)
        for name in dirs + files:
            entry = here / name
            relative = entry.relative_to(path).as_posix()
            if entry.is_symlink():
                entries.append([relative, "symlink", os.readlink(entry)])
            elif entry.is_file():
                entries.append([relative, "file", sha256_file(entry)])
    entries.sort()
    return sha256_hex(canonical_json(entries))
