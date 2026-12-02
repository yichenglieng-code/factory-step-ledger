"""Per-unit coverage: which required steps have evidence of being performed in the US.

For each serial number, and for each step its product category requires, coverage looks
at the records in the trusted ledgers and reports one status:

``domestic``     the most recent passing record for that step ran at a US site
``outside_us``   the most recent passing record ran at a site outside the US
``not_passed``   records exist for that step, but none passed
``no_evidence``  the ledgers hold no record of that step for that unit

``no_evidence`` means the ledgers are silent, not that the step was skipped. Steps such
as PCB assembly are usually recorded in other systems. The gate only judges the steps
it is asked to require, which by default are the steps a station can record.

Records from a ledger file that fails verification are not used as evidence.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import TOOL
from .catalog import Catalog
from .ledger import read_records, verify_file
from .record import to_utc_iso

DOMESTIC_COUNTRY = "US"
STATUS_DOMESTIC = "domestic"
STATUS_OUTSIDE = "outside_us"
STATUS_NOT_PASSED = "not_passed"
STATUS_NONE = "no_evidence"

NOTE_NO_EVIDENCE = (
    "no_evidence means the ledgers hold no record of that step for that unit; it does not "
    "mean the step was not performed. Steps such as PCB assembly are usually recorded in "
    "other systems."
)
NOTE_SELF_DECLARED = (
    "Site and country come from each station's own profile. This report shows what the "
    "stations recorded; it is not a determination of compliance with any rule."
)


class CoverageError(ValueError):
    """An input to the coverage report is malformed."""


def load_parts(path: str | Path) -> dict[str, str]:
    """Read a CSV with columns ``part_number`` and ``category``."""
    mapping: dict[str, str] = {}
    for row_number, row in _csv_rows(path, ("part_number", "category")):
        part, category = row["part_number"].strip(), row["category"].strip()
        if not part or not category:
            raise CoverageError(f"{path}:{row_number}: part_number and category are required")
        if mapping.get(part, category) != category:
            raise CoverageError(
                f"{path}:{row_number}: part number {part!r} is mapped to two categories"
            )
        mapping[part] = category
    return mapping


def load_units(path: str | Path) -> list[str]:
    """Read a CSV with a ``serial`` column: the units a shipment or project contains."""
    serials: list[str] = []
    seen: set[str] = set()
    for row_number, row in _csv_rows(path, ("serial",)):
        serial = row["serial"].strip()
        if not serial:
            raise CoverageError(f"{path}:{row_number}: serial is required")
        if serial not in seen:
            seen.add(serial)
            serials.append(serial)
    return serials


def evaluate(
    ledgers: Sequence[str | Path],
    catalog: Catalog,
    parts: dict[str, str],
    *,
    units: Sequence[str] | None = None,
    require: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Build the coverage report as a JSON-ready dict."""
    required = tuple(require) if require is not None else catalog.station_recordable_steps
    undefined = [step for step in required if step not in catalog.steps]
    if undefined:
        raise CoverageError(f"required step(s) not in the catalog: {', '.join(undefined)}")
    unknown_categories = sorted(set(parts.values()) - set(catalog.categories))
    if unknown_categories:
        raise CoverageError(
            f"parts map uses categories not in catalog {catalog.catalog_id!r}: "
            f"{', '.join(unknown_categories)}"
        )

    ledger_reports = []
    by_serial: dict[str, list[dict[str, Any]]] = {}
    for path in ledgers:
        result = verify_file(path)
        trusted = result.ok
        ledger_reports.append(
            {
                "path": str(path),
                "records": result.records,
                "head_sha256": result.head_sha256,
                "integrity": "ok" if trusted else "failed",
                "findings": [str(finding) for finding in result.findings],
            }
        )
        if not trusted:
            continue
        for record in read_records(path):
            record["_ledger"] = str(path)
            by_serial.setdefault(record["unit"]["serial"], []).append(record)

    serials = list(units) if units is not None else sorted(by_serial)
    unit_reports = [
        _evaluate_unit(serial, by_serial.get(serial, []), catalog, parts, required)
        for serial in serials
    ]
    passing = sum(1 for unit in unit_reports if unit["gate"] == "pass")
    return {
        "generated_at": to_utc_iso(datetime.now(UTC)),
        "tool": TOOL,
        "catalog": catalog.summary(),
        "required_steps": list(required),
        "ledgers": ledger_reports,
        "units": unit_reports,
        "summary": {
            "units": len(unit_reports),
            "gate_pass": passing,
            "gate_fail": len(unit_reports) - passing,
            "ledgers_failed_integrity": sum(1 for r in ledger_reports if r["integrity"] != "ok"),
        },
        "notes": [NOTE_NO_EVIDENCE, NOTE_SELF_DECLARED],
    }


def _evaluate_unit(
    serial: str,
    records: list[dict[str, Any]],
    catalog: Catalog,
    parts: dict[str, str],
    required: tuple[str, ...],
) -> dict[str, Any]:
    problems: list[str] = []
    part_numbers = sorted({record["unit"]["part_number"] for record in records})
    part_number = category = None
    if not records:
        problems.append("no records in any trusted ledger")
    elif len(part_numbers) > 1:
        problems.append(f"records disagree on part number: {', '.join(part_numbers)}")
    else:
        part_number = part_numbers[0]
        category = parts.get(part_number)
        if category is None:
            problems.append(f"part number {part_number!r} is not in the parts map")

    steps = []
    if category is not None:
        for step in catalog.category_steps(category):
            entry = _evaluate_step(step, [r for r in records if r["step"] == step])
            entry["required"] = step in required
            steps.append(entry)
            if entry["required"] and entry["status"] != STATUS_DOMESTIC:
                problems.append(f"{step}: {entry['status']}")

    return {
        "serial": serial,
        "part_number": part_number,
        "category": category,
        "gate": "fail" if problems else "pass",
        "problems": problems,
        "steps": steps,
    }


def _evaluate_step(step: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    records = sorted(records, key=lambda r: (r["ended_at"], r["station"]["station_id"], r["seq"]))
    passing = [record for record in records if record["outcome"] == "pass"]
    if passing:
        decisive = passing[-1]
        domestic = decisive["station"]["country"] == DOMESTIC_COUNTRY
        status = STATUS_DOMESTIC if domestic else STATUS_OUTSIDE
    elif records:
        decisive, status = records[-1], STATUS_NOT_PASSED
    else:
        decisive, status = None, STATUS_NONE

    warnings = []
    if status == STATUS_DOMESTIC and any(
        record["station"]["country"] != DOMESTIC_COUNTRY for record in passing
    ):
        warnings.append("this step also passed at a site outside the US")
    if decisive is not None and any(
        instrument.get("calibration_current") is False
        for instrument in decisive["station_state"]["instruments"]
    ):
        warnings.append("an instrument on the station was past its calibration due date")

    return {
        "step": step,
        "status": status,
        "attempts": len(records),
        "evidence": None if decisive is None else _evidence(decisive),
        "warnings": warnings,
    }


def _evidence(record: dict[str, Any]) -> dict[str, Any]:
    station = record["station"]
    return {
        "record_id": record["record_id"],
        "record_sha256": record["record_sha256"],
        "ledger": record["_ledger"],
        "seq": record["seq"],
        "outcome": record["outcome"],
        "ended_at": record["ended_at"],
        "station_id": station["station_id"],
        "site_id": station["site_id"],
        "site_name": station["site_name"],
        "country": station["country"],
        "operator_org": station["operator_org"],
        "artifacts": record["artifacts"],
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Human-readable rendering of a coverage report."""
    catalog = report["catalog"]
    summary = report["summary"]
    lines = [
        "# Step coverage report",
        "",
        f"Generated {report['generated_at']} by {report['tool']}.",
        "",
        f"Catalog: **{catalog['catalog_id']}**, {catalog['title']} "
        f"(sources checked {catalog['verified_on']}).",
        "",
        f"Required to be `domestic` for the gate: {', '.join(report['required_steps'])}.",
        "",
        f"**{summary['gate_pass']} of {summary['units']} unit(s) pass the gate.** "
        f"{summary['ledgers_failed_integrity']} ledger file(s) failed integrity checks.",
        "",
        "## Ledgers",
        "",
        "| Ledger | Records | Integrity | Head SHA-256 |",
        "|---|---:|---|---|",
    ]
    for ledger in report["ledgers"]:
        head = ledger["head_sha256"] or "-"
        lines.append(
            f"| `{ledger['path']}` | {ledger['records']} | {ledger['integrity']} | `{head}` |"
        )
    failures = [f for ledger in report["ledgers"] for f in ledger["findings"]]
    if failures:
        lines += ["", "Integrity findings (records from these files were not used):", ""]
        lines += [f"- {finding}" for finding in failures]

    lines += ["", "## Units", ""]
    if not report["units"]:
        lines.append("No units to report.")
    else:
        lines += [
            "| Serial | Part number | Category | Gate | Required steps |",
            "|---|---|---|---|---|",
        ]
        for unit in report["units"]:
            required = [step for step in unit["steps"] if step["required"]]
            cells = ", ".join(_step_cell(step) for step in required) or "-"
            lines.append(
                f"| {unit['serial']} | {unit['part_number'] or '-'} | {unit['category'] or '-'} "
                f"| {unit['gate']} | {cells} |"
            )

    flagged = [unit for unit in report["units"] if unit["problems"]]
    if flagged:
        lines += ["", "## Problems", ""]
        for unit in flagged:
            lines.append(f"- **{unit['serial']}**: {'; '.join(unit['problems'])}")
    warned = [
        (unit["serial"], step["step"], warning)
        for unit in report["units"]
        for step in unit["steps"]
        for warning in step["warnings"]
    ]
    if warned:
        lines += ["", "## Warnings", ""]
        lines += [f"- **{serial}** `{step}`: {warning}" for serial, step, warning in warned]

    lines += ["", "## Notes", ""]
    lines += [f"- {note}" for note in report["notes"]]
    return "\n".join(lines) + "\n"


def _step_cell(step: dict[str, Any]) -> str:
    evidence = step["evidence"]
    where = f" @ {evidence['station_id']} ({evidence['country']})" if evidence else ""
    return f"`{step['step']}`: {step['status']}{where}"


def _csv_rows(path: str | Path, columns: tuple[str, ...]) -> Iterable[tuple[int, dict[str, str]]]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in columns if column not in (reader.fieldnames or [])]
        if missing:
            raise CoverageError(f"{path}: missing column(s): {', '.join(missing)}")
        for row_number, row in enumerate(reader, start=2):
            yield row_number, {key: (value or "") for key, value in row.items() if key}
