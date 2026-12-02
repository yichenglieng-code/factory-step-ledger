"""Building one step record: one unit, one manufacturing step, on one station.

The record body is everything a reviewer needs to answer "where, when, and with what was
this step performed on this serial number". The ledger adds the chain fields (``seq``,
``prev_record_sha256``, ``record_sha256``) when it appends the body.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

from . import TOOL
from .canonical import is_sha256_hex
from .catalog import Catalog
from .profile import StationProfile

SCHEMA_VERSION = "0.1.0"
OUTCOMES = ("pass", "fail", "error", "aborted", "timeout")
ARTIFACT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_PROCEDURE_KEYS = ("name", "version", "framework")


class RecordError(ValueError):
    """A step record could not be built from the given values."""


def to_utc_iso(value: datetime | int | float) -> str:
    """Render a time as ISO 8601 in UTC with millisecond precision and a ``Z`` suffix.

    Integers and floats are read as Unix epoch milliseconds, which is what OpenHTF
    records carry. Naive datetimes are refused: a record that can be misread by a time
    zone is not evidence of when something happened.
    """
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise RecordError("naive datetime; pass a timezone-aware datetime")
        moment = value.astimezone(UTC)
    elif isinstance(value, int | float) and not isinstance(value, bool):
        moment = datetime.fromtimestamp(value / 1000, tz=UTC)
    else:
        raise RecordError(f"cannot interpret {value!r} as a time")
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def build_record(
    *,
    profile: StationProfile,
    catalog: Catalog,
    step: str,
    serial: str,
    part_number: str,
    outcome: str,
    started_at: datetime | int | float,
    ended_at: datetime | int | float,
    collected_by: str,
    artifacts: Mapping[str, str] | None = None,
    procedure: Mapping[str, str | None] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Build a record body. Raises ``RecordError`` on any value a reviewer could not trust."""
    if step not in catalog.steps:
        raise RecordError(
            f"step {step!r} is not defined in catalog {catalog.catalog_id!r}; "
            f"defined: {', '.join(sorted(catalog.steps))}"
        )
    if step not in profile.steps:
        raise RecordError(
            f"station {profile.station_id!r} is not declared to perform {step!r}; "
            f"its profile declares: {', '.join(profile.steps)}"
        )
    if outcome not in OUTCOMES:
        raise RecordError(f"outcome {outcome!r} must be one of {', '.join(OUTCOMES)}")
    for label, value in (("serial", serial), ("part_number", part_number)):
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise RecordError(f"{label} must be a non-empty string without surrounding spaces")
    if not isinstance(collected_by, str) or not collected_by.strip():
        raise RecordError("collected_by must name the producing system")

    started = to_utc_iso(started_at)
    ended = to_utc_iso(ended_at)
    if ended < started:
        raise RecordError(f"ended_at {ended} is before started_at {started}")

    now = datetime.now(UTC)
    return {
        "schema_version": SCHEMA_VERSION,
        "record_id": str(uuid.uuid4()),
        "unit": {"serial": serial, "part_number": part_number},
        "step": step,
        "step_catalog": catalog.catalog_id,
        "outcome": outcome,
        "started_at": started,
        "ended_at": ended,
        "station": profile.station_block(),
        "station_state": profile.state_block(today or now.date()),
        "artifacts": _artifacts(artifacts or {}),
        "procedure": _procedure(procedure or {}),
        "provenance": {
            "source_org": profile.operator_org,
            "collected_by": collected_by,
            "collected_at": to_utc_iso(now),
            "tool": TOOL,
        },
    }


def _artifacts(artifacts: Mapping[str, str]) -> list[dict[str, str]]:
    out = []
    for name, digest in sorted(artifacts.items()):
        if not isinstance(name, str) or not ARTIFACT_NAME.match(name):
            raise RecordError(f"artifact name {name!r} must be 1-64 letters, digits, '.', '_', '-'")
        if not is_sha256_hex(digest):
            raise RecordError(f"artifact {name!r}: {digest!r} is not a lowercase hex SHA-256")
        out.append({"name": name, "sha256": digest})
    return out


def _procedure(procedure: Mapping[str, str | None]) -> dict[str, str | None]:
    unknown = sorted(set(procedure) - set(_PROCEDURE_KEYS))
    if unknown:
        raise RecordError(f"unknown procedure key(s): {', '.join(unknown)}")
    out: dict[str, str | None] = {}
    for key in _PROCEDURE_KEYS:
        value = procedure.get(key)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise RecordError(f"procedure {key} must be a non-empty string or omitted")
        out[key] = value
    return out
