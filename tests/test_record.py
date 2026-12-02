from datetime import UTC, datetime, timedelta, timezone

import pytest
from conftest import FIRMWARE

from factory_step_ledger.record import RecordError, build_record, to_utc_iso

START = datetime(2026, 11, 2, 15, 0, tzinfo=UTC)


def make(profile, catalog, **overrides):
    values = dict(
        profile=profile,
        catalog=catalog,
        step="testing_and_quality_assurance",
        serial="LC16-0001",
        part_number="EX-LC-16",
        outcome="pass",
        started_at=START,
        ended_at=START + timedelta(minutes=4),
        collected_by="tests",
        artifacts={"firmware": FIRMWARE},
    )
    values.update(overrides)
    return build_record(**values)


def test_builds_a_complete_body(us_profile, catalog):
    body = make(us_profile, catalog, procedure={"name": "final", "version": "v3"})
    assert body["unit"] == {"serial": "LC16-0001", "part_number": "EX-LC-16"}
    assert body["station"]["country"] == "US"
    assert body["step_catalog"] == "bead-baba-2024"
    assert body["started_at"] == "2026-11-02T15:00:00.000Z"
    assert body["artifacts"] == [{"name": "firmware", "sha256": FIRMWARE}]
    assert body["procedure"] == {"name": "final", "version": "v3", "framework": None}
    assert body["provenance"]["source_org"] == "Test EMS"
    assert "seq" not in body and "record_sha256" not in body


def test_times_are_normalized_to_utc():
    eastern = timezone(timedelta(hours=-5))
    assert to_utc_iso(datetime(2026, 11, 2, 10, 0, tzinfo=eastern)) == "2026-11-02T15:00:00.000Z"
    assert to_utc_iso(1_796_190_498_867) == "2026-12-02T05:48:18.867Z"


def test_naive_times_are_refused():
    with pytest.raises(RecordError, match="naive"):
        to_utc_iso(datetime(2026, 11, 2, 15, 0))


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"step": "pcb_assembly"}, "not declared to perform"),
        ({"step": "teleportation"}, "not defined in catalog"),
        ({"outcome": "passed"}, "outcome"),
        ({"serial": " LC16-0001"}, "serial"),
        ({"serial": ""}, "serial"),
        ({"part_number": ""}, "part_number"),
        ({"ended_at": START - timedelta(seconds=1)}, "before started_at"),
        ({"artifacts": {"firmware": "not-a-digest"}}, "SHA-256"),
        ({"artifacts": {"bad name": FIRMWARE}}, "artifact name"),
        ({"procedure": {"nme": "typo"}}, "unknown procedure"),
        ({"collected_by": ""}, "collected_by"),
    ],
)
def test_rejects_values_a_reviewer_could_not_trust(us_profile, catalog, overrides, message):
    with pytest.raises(RecordError, match=message):
        make(us_profile, catalog, **overrides)


def test_each_record_gets_a_fresh_id(us_profile, catalog):
    assert make(us_profile, catalog)["record_id"] != make(us_profile, catalog)["record_id"]
