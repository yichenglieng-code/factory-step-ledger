"""Append-only, hash-chained ledgers: one JSON Lines file per station.

Each line is one record in canonical JSON. ``record_sha256`` is the SHA-256 of the
canonical record without that field; ``prev_record_sha256`` is the previous line's
``record_sha256``; ``seq`` counts from zero. Together they make an edit, deletion,
insertion, or reordering of any earlier line detectable by ``verify_file``.

What the chain does not do: someone with write access can rewrite the whole file and
recompute every digest. Detecting that needs the head digest recorded somewhere the
station cannot rewrite; see ``head`` and the README.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from .canonical import canonical_json, is_sha256_hex, sha256_hex

try:
    import fcntl
except ImportError:  # pragma: no cover - not available on Windows
    fcntl = None  # type: ignore[assignment]

SUFFIX = ".jsonl"
CHAIN_FIELDS = ("seq", "prev_record_sha256", "record_sha256")
REQUIRED_FIELDS = (
    "schema_version",
    "record_id",
    "unit",
    "step",
    "step_catalog",
    "outcome",
    "started_at",
    "ended_at",
    "station",
    "station_state",
    "artifacts",
    "procedure",
    "provenance",
    *CHAIN_FIELDS,
)


class LedgerError(Exception):
    """A ledger cannot be appended to safely."""


@dataclass(frozen=True)
class Finding:
    path: str
    line: int | None
    message: str

    def __str__(self) -> str:
        where = self.path if self.line is None else f"{self.path}:{self.line}"
        return f"{where}: {self.message}"


@dataclass
class VerifyResult:
    path: str
    records: int = 0
    head_sha256: str | None = None
    findings: list[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.findings


def ledger_path(ledger_dir: str | Path, station_id: str) -> Path:
    return Path(ledger_dir) / f"{station_id}{SUFFIX}"


def record_digest(record: dict[str, Any]) -> str:
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    return sha256_hex(canonical_json(body))


def append(ledger_dir: str | Path, body: dict[str, Any]) -> dict[str, Any]:
    """Append a record body to its station's ledger and return the chained record.

    Concurrent writers on one host are serialized with an exclusive ``flock``. The line
    is fsynced before the lock is released, so a record that was returned is on disk.
    """
    present = [name for name in CHAIN_FIELDS if name in body]
    if present:
        raise LedgerError(f"chain fields are assigned by the ledger: {', '.join(present)}")
    path = ledger_path(ledger_dir, body["station"]["station_id"])
    path.parent.mkdir(parents=True, exist_ok=True)

    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
    with os.fdopen(fd, "r+b") as handle:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            last = _last_record(handle, path)
            record = dict(body)
            record["seq"] = 0 if last is None else last["seq"] + 1
            record["prev_record_sha256"] = None if last is None else last["record_sha256"]
            record["record_sha256"] = record_digest(record)
            handle.seek(0, os.SEEK_END)
            handle.write(canonical_json(record) + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        finally:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return record


def verify_file(path: str | Path) -> VerifyResult:
    """Check every line of one ledger file. Never raises for content problems."""
    path = Path(path)
    result = VerifyResult(path=str(path))
    try:
        data = path.read_bytes()
    except OSError as exc:
        result.findings.append(Finding(str(path), None, f"cannot read: {exc}"))
        return result

    if data and not data.endswith(b"\n"):
        result.findings.append(
            Finding(str(path), None, "last line is incomplete (no trailing newline)")
        )
    expected_seq = 0
    prev: str | None = None
    station_from_name = path.name[: -len(SUFFIX)] if path.name.endswith(SUFFIX) else None

    for number, raw in enumerate(data.splitlines(), start=1):
        record, problems = _check_line(raw, expected_seq, prev, station_from_name)
        result.findings.extend(Finding(str(path), number, problem) for problem in problems)
        if record is None:
            continue
        stored = record["record_sha256"]
        result.records += 1
        result.head_sha256 = stored if isinstance(stored, str) else None
        expected_seq = record["seq"] + 1 if isinstance(record["seq"], int) else expected_seq + 1
        prev = stored if isinstance(stored, str) else None
    return result


def _check_line(
    raw: bytes, expected_seq: int, prev: str | None, station_from_name: str | None
) -> tuple[dict[str, Any] | None, list[str]]:
    """Check one ledger line. Returns the parsed record (if it has the chain fields)."""
    if not raw.strip():
        return None, ["empty line"]
    try:
        record = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, [f"not valid JSON: {exc.msg}"]
    if not isinstance(record, dict):
        return None, ["not a JSON object"]
    missing = [name for name in REQUIRED_FIELDS if name not in record]
    if missing:
        return None, [f"missing field(s): {', '.join(missing)}"]

    problems = []
    stored = record["record_sha256"]
    if not is_sha256_hex(stored) or record_digest(record) != stored:
        problems.append("content does not match record_sha256 (edited after it was written?)")
    if raw != canonical_json(record):
        problems.append("line is not in canonical form (rewritten by another tool?)")
    if record["seq"] != expected_seq:
        problems.append(f"sequence break: expected seq {expected_seq}, found {record['seq']!r}")
    if record["prev_record_sha256"] != prev:
        problems.append("chain broken: prev_record_sha256 does not match the previous record")
    station = record["station"] if isinstance(record["station"], dict) else {}
    station_id = station.get("station_id")
    if station_from_name is not None and station_id != station_from_name:
        problems.append(f"station_id {station_id!r} does not match the ledger file name")
    return record, problems


def read_records(path: str | Path) -> list[dict[str, Any]]:
    """Parse every record in a ledger. Call ``verify_file`` first to know you can trust them."""
    return [json.loads(line) for line in Path(path).read_bytes().splitlines() if line.strip()]


def discover(paths: list[str | Path]) -> list[Path]:
    """Expand directories to the ledger files inside them; keep files as given."""
    found: list[Path] = []
    for entry in paths:
        entry = Path(entry)
        if entry.is_dir():
            found.extend(sorted(entry.glob(f"*{SUFFIX}")))
        else:
            found.append(entry)
    return found


def _last_record(handle: BinaryIO, path: Path) -> dict[str, Any] | None:
    handle.seek(0, os.SEEK_END)
    size = handle.tell()
    if size == 0:
        return None
    handle.seek(size - 1)
    if handle.read(1) != b"\n":
        raise LedgerError(f"{path}: last line is incomplete; run verify before appending")

    end = size - 1
    pos = end
    tail = b""
    while True:
        start = max(0, pos - 8192)
        handle.seek(start)
        tail = handle.read(pos - start) + tail
        pos = start
        newline = tail.rfind(b"\n")
        if newline != -1:
            line = tail[newline + 1 :]
            break
        if pos == 0:
            line = tail
            break

    try:
        last = json.loads(line)
    except json.JSONDecodeError as exc:
        raise LedgerError(f"{path}: last record is not valid JSON; run verify") from exc
    if (
        not isinstance(last, dict)
        or not isinstance(last.get("seq"), int)
        or not is_sha256_hex(last.get("record_sha256"))
        or record_digest(last) != last["record_sha256"]
    ):
        raise LedgerError(f"{path}: last record fails its own digest check; run verify")
    return last
