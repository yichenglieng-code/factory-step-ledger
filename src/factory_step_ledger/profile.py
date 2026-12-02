"""Station profiles: what a station is, where it is, what it runs, and what it does.

A profile is a small TOML file kept on the station, under the same change control as
the station's other configuration. Every record the station writes carries a digest of
the profile, of the software it lists, and the calibration state of the instruments it
lists, as they were when the step ran.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .canonical import sha256_hex, sha256_tree

STATION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
STEP_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
COUNTRY = re.compile(r"^[A-Z]{2}$")

_TOP_LEVEL = {"station_id", "site", "steps", "software", "instruments"}
_SITE_KEYS = {"site_id", "name", "address", "country", "operator_org"}
_SOFTWARE_KEYS = {"name", "path"}
_INSTRUMENT_KEYS = {"model", "serial", "calibration_due"}


class ProfileError(ValueError):
    """A station profile is missing a field or has an invalid value."""


@dataclass(frozen=True)
class Instrument:
    model: str
    serial: str
    calibration_due: date | None

    def state(self, today: date) -> dict[str, Any]:
        due = self.calibration_due
        return {
            "model": self.model,
            "serial": self.serial,
            "calibration_due": due.isoformat() if due else None,
            "calibration_current": None if due is None else today <= due,
        }


@dataclass(frozen=True)
class SoftwareItem:
    name: str
    path: Path

    def state(self) -> dict[str, Any]:
        return {"name": self.name, "sha256": sha256_tree(self.path)}


@dataclass(frozen=True)
class StationProfile:
    station_id: str
    site_id: str
    site_name: str
    address: str
    country: str
    operator_org: str
    steps: tuple[str, ...]
    software: tuple[SoftwareItem, ...]
    instruments: tuple[Instrument, ...]
    source_path: Path
    profile_sha256: str

    def station_block(self) -> dict[str, Any]:
        return {
            "station_id": self.station_id,
            "site_id": self.site_id,
            "site_name": self.site_name,
            "address": self.address,
            "country": self.country,
            "operator_org": self.operator_org,
        }

    def state_block(self, today: date) -> dict[str, Any]:
        """Station state at the moment a step runs: config, software, calibration."""
        return {
            "profile_sha256": self.profile_sha256,
            "software": [item.state() for item in self.software],
            "instruments": [instrument.state(today) for instrument in self.instruments],
        }


def load_profile(path: str | Path) -> StationProfile:
    """Load and validate a station profile. Raises ``ProfileError`` with the field path."""
    path = Path(path)
    raw = path.read_bytes()
    try:
        doc = tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ProfileError(f"{path}: not valid TOML: {exc}") from exc

    where = str(path)
    _reject_unknown(doc, _TOP_LEVEL, where)

    station_id = _required_str(doc, "station_id", where)
    if not STATION_ID.match(station_id):
        raise ProfileError(
            f"{where}: station_id {station_id!r} must be 1-128 characters of letters, digits, "
            "'.', '_' or '-', starting with a letter or digit (it names the ledger file)"
        )

    site = doc.get("site")
    if not isinstance(site, dict):
        raise ProfileError(f"{where}: missing [site] table")
    site_where = f"{where} [site]"
    _reject_unknown(site, _SITE_KEYS, site_where)
    country = _required_str(site, "country", site_where)
    if not COUNTRY.match(country):
        raise ProfileError(
            f"{site_where}: country {country!r} must be an upper-case ISO 3166-1 alpha-2 "
            "code, such as US or MX"
        )

    steps = doc.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ProfileError(f"{where}: steps must be a non-empty list of step ids")
    for step in steps:
        if not isinstance(step, str) or not STEP_ID.match(step):
            raise ProfileError(f"{where}: step id {step!r} must be lower_snake_case")
    if len(set(steps)) != len(steps):
        raise ProfileError(f"{where}: steps contains duplicates")

    software = tuple(
        _software_item(entry, path.parent, f"{where} [[software]] #{index}")
        for index, entry in enumerate(_table_list(doc, "software", where), start=1)
    )
    instruments = tuple(
        _instrument(entry, f"{where} [[instruments]] #{index}")
        for index, entry in enumerate(_table_list(doc, "instruments", where), start=1)
    )

    return StationProfile(
        station_id=station_id,
        site_id=_required_str(site, "site_id", site_where),
        site_name=_required_str(site, "name", site_where),
        address=_required_str(site, "address", site_where),
        country=country,
        operator_org=_required_str(site, "operator_org", site_where),
        steps=tuple(steps),
        software=software,
        instruments=instruments,
        source_path=path,
        profile_sha256=sha256_hex(raw),
    )


def _software_item(entry: dict[str, Any], base: Path, where: str) -> SoftwareItem:
    _reject_unknown(entry, _SOFTWARE_KEYS, where)
    raw_path = _required_str(entry, "path", where)
    resolved = (base / raw_path).resolve()
    if not resolved.exists():
        raise ProfileError(f"{where}: path {raw_path!r} does not exist (resolved to {resolved})")
    name = entry.get("name", raw_path)
    if not isinstance(name, str) or not name.strip():
        raise ProfileError(f"{where}: name must be a non-empty string")
    return SoftwareItem(name=name, path=resolved)


def _instrument(entry: dict[str, Any], where: str) -> Instrument:
    _reject_unknown(entry, _INSTRUMENT_KEYS, where)
    due = entry.get("calibration_due")
    if isinstance(due, str):
        try:
            due = date.fromisoformat(due)
        except ValueError as exc:
            raise ProfileError(f"{where}: calibration_due {due!r} is not a date") from exc
    # TOML date-times parse to datetime, a subclass of date, so check the exact type.
    if due is not None and type(due) is not date:
        raise ProfileError(
            f"{where}: calibration_due must be a plain date such as 2027-03-31, "
            f"not {type(due).__name__}"
        )
    return Instrument(
        model=_required_str(entry, "model", where),
        serial=_required_str(entry, "serial", where),
        calibration_due=due,
    )


def _table_list(doc: dict[str, Any], key: str, where: str) -> list[dict[str, Any]]:
    value = doc.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ProfileError(f"{where}: {key} must be an array of tables ([[{key}]])")
    return value


def _required_str(table: dict[str, Any], key: str, where: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ProfileError(f"{where}: {key} is required and must be a non-empty string")
    return value


def _reject_unknown(table: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ProfileError(
            f"{where}: unknown key(s) {', '.join(unknown)}; allowed: {', '.join(sorted(allowed))}"
        )
