from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from factory_step_ledger import ledger
from factory_step_ledger.catalog import load_catalog
from factory_step_ledger.profile import StationProfile, load_profile
from factory_step_ledger.record import build_record

REPO = Path(__file__).resolve().parent.parent
EXAMPLES = REPO / "examples"
FIRMWARE = "ab" * 32

PROFILE_TEMPLATE = """\
station_id = "{station_id}"
steps = {steps}

[site]
site_id = "{site_id}"
name = "Test Site {country}"
address = "1 Test Road, {country}"
country = "{country}"
operator_org = "Test EMS"

[[software]]
name = "sequence"
path = "sequence.py"

[[instruments]]
model = "Meter"
serial = "M-1"
calibration_due = {calibration_due}
"""


def write_profile(
    directory: Path,
    station_id: str = "us-test-01",
    country: str = "US",
    steps: tuple[str, ...] = ("testing_and_quality_assurance",),
    calibration_due: str = "2099-12-31",
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sequence.py").write_text("print('test sequence')\n", encoding="utf-8")
    path = directory / f"{station_id}.toml"
    path.write_text(
        PROFILE_TEMPLATE.format(
            station_id=station_id,
            steps="[" + ", ".join(f'"{s}"' for s in steps) + "]",
            site_id=f"site-{country.lower()}",
            country=country,
            calibration_due=calibration_due,
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def catalog():
    return load_catalog()


@pytest.fixture
def us_profile(tmp_path) -> StationProfile:
    return load_profile(write_profile(tmp_path / "profiles"))


class Writer:
    """Appends records with a monotonically advancing clock."""

    def __init__(self, ledger_dir: Path, catalog) -> None:
        self.ledger_dir = ledger_dir
        self.catalog = catalog
        self.clock = datetime(2026, 11, 2, 15, 0, tzinfo=UTC)

    def add(
        self,
        profile,
        serial,
        step="testing_and_quality_assurance",
        outcome="pass",
        part_number="EX-LC-16",
        today=None,
    ):
        started = self.clock
        self.clock += timedelta(minutes=5)
        body = build_record(
            profile=profile,
            catalog=self.catalog,
            step=step,
            serial=serial,
            part_number=part_number,
            outcome=outcome,
            started_at=started,
            ended_at=self.clock,
            collected_by="tests",
            artifacts={"firmware": FIRMWARE},
            today=today,
        )
        return ledger.append(self.ledger_dir, body)


@pytest.fixture
def writer(tmp_path, catalog) -> Writer:
    return Writer(tmp_path / "ledger", catalog)
