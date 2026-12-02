"""OpenHTF output callback: write one step record per test run.

Usage::

    import openhtf as htf
    from factory_step_ledger.openhtf_output import LedgerOutput

    test = htf.Test(*phases, test_name="olt_line_card_final", part_number="EX-LC-16")
    test.add_output_callbacks(LedgerOutput("station.toml", "/var/lib/factory-step-ledger"))
    test.execute(test_start=...)

The callback reads the test record that OpenHTF hands every output callback, so the
test code itself does not change. OpenHTF is only imported if a callback receives a
``TestRecord`` object; a plain dict (for example a record loaded from OpenHTF's JSON
output) works without it.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from importlib import metadata
from pathlib import Path
from typing import Any

from . import ledger
from .canonical import is_sha256_hex, sha256_hex
from .catalog import DEFAULT_CATALOG, Catalog, load_catalog
from .profile import StationProfile, load_profile
from .record import RecordError, build_record

log = logging.getLogger(__name__)

COLLECTED_BY = "factory-step-ledger/openhtf-output"
DEFAULT_ARTIFACT_MEASUREMENTS = {"firmware_sha256": "firmware"}
OUTCOME_MAP = {
    "PASS": "pass",
    "FAIL": "fail",
    "ERROR": "error",
    "TIMEOUT": "timeout",
    "ABORTED": "aborted",
}


class LedgerOutput:
    """An OpenHTF output callback that appends a step record to the station ledger.

    ``step`` is the catalog step this station performs in this test, by default testing
    and quality assurance. ``part_number`` may be fixed here or read from the test's
    metadata (``htf.Test(..., part_number="...")``).

    ``artifact_measurements`` maps measurement names to artifact names, by default
    ``{"firmware_sha256": "firmware"}``: the SHA-256 of the firmware image the test
    confirmed on the unit, recorded under the same artifact name the ``record`` command
    uses. A plain list keeps each measurement's own name. Each measurement must hold a
    lowercase 64-character hex digest.
    """

    def __init__(
        self,
        profile: StationProfile | str | Path,
        ledger_dir: str | Path,
        *,
        step: str = "testing_and_quality_assurance",
        part_number: str | None = None,
        part_number_key: str = "part_number",
        artifact_measurements: Mapping[str, str] | Iterable[str] | None = None,
        procedure_version: str | None = None,
        catalog: Catalog | str | Path = DEFAULT_CATALOG,
    ) -> None:
        self.profile = profile if isinstance(profile, StationProfile) else load_profile(profile)
        self.catalog = catalog if isinstance(catalog, Catalog) else load_catalog(catalog)
        if step not in self.catalog.steps:
            raise RecordError(f"step {step!r} is not in catalog {self.catalog.catalog_id!r}")
        if step not in self.profile.steps:
            raise RecordError(f"station {self.profile.station_id!r} does not declare {step!r}")
        self.ledger_dir = Path(ledger_dir)
        self.step = step
        self.part_number = part_number
        self.part_number_key = part_number_key
        if artifact_measurements is None:
            artifact_measurements = DEFAULT_ARTIFACT_MEASUREMENTS
        if isinstance(artifact_measurements, Mapping):
            self.artifact_measurements = dict(artifact_measurements)
        else:
            self.artifact_measurements = {name: name for name in artifact_measurements}
        self.procedure_version = procedure_version

    def __call__(self, test_record: Any) -> dict[str, Any] | None:
        record = _as_dict(test_record)
        serial = record.get("dut_id")
        if not serial:
            log.warning("factory-step-ledger: test record has no dut_id; nothing recorded")
            return None
        metadata_block = record.get("metadata") or {}
        part_number = self.part_number or metadata_block.get(self.part_number_key)
        if not part_number:
            raise RecordError(
                f"no part number: pass part_number= to LedgerOutput or set "
                f"{self.part_number_key}= in the test's metadata"
            )
        outcome = OUTCOME_MAP.get(str(record.get("outcome", "")).upper())
        if outcome is None:
            raise RecordError(f"unrecognized OpenHTF outcome {record.get('outcome')!r}")

        body = build_record(
            profile=self.profile,
            catalog=self.catalog,
            step=self.step,
            serial=str(serial),
            part_number=str(part_number),
            outcome=outcome,
            started_at=record["start_time_millis"],
            ended_at=record["end_time_millis"],
            collected_by=COLLECTED_BY,
            artifacts=self._artifacts(record),
            procedure={
                "name": metadata_block.get("test_name") or None,
                "version": self.procedure_version or _source_digest(record),
                "framework": _framework_version(),
            },
        )
        return ledger.append(self.ledger_dir, body)

    def _artifacts(self, record: dict[str, Any]) -> dict[str, str]:
        found: dict[str, str] = {}
        for phase in record.get("phases") or []:
            for name, measurement in (phase.get("measurements") or {}).items():
                artifact = self.artifact_measurements.get(name)
                if artifact is None:
                    continue
                value = (measurement or {}).get("measured_value")
                if value is None:
                    continue
                if not is_sha256_hex(value):
                    raise RecordError(
                        f"measurement {name!r} must hold a lowercase hex SHA-256, got {value!r}"
                    )
                if found.get(artifact, value) != value:
                    raise RecordError(f"artifact {artifact!r} has two different values in one run")
                found[artifact] = value
        return found


def _as_dict(test_record: Any) -> dict[str, Any]:
    if isinstance(test_record, dict):
        return test_record
    from openhtf.util import data  # imported lazily: only needed for live TestRecords

    converted = data.convert_to_base_types(test_record)
    if not isinstance(converted, dict):
        raise RecordError("could not convert the OpenHTF test record to a dict")
    return converted


def _source_digest(record: dict[str, Any]) -> str | None:
    """Digest of the test's captured source code, when OpenHTF captured it."""
    source = (record.get("code_info") or {}).get("sourcecode")
    if isinstance(source, str) and source.strip():
        return "sha256:" + sha256_hex(source.encode("utf-8"))
    return None


def _framework_version() -> str | None:
    try:
        return f"openhtf {metadata.version('openhtf')}"
    except metadata.PackageNotFoundError:
        return None
