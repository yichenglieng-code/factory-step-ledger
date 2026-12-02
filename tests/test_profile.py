from datetime import date

import pytest
from conftest import EXAMPLES, write_profile

from factory_step_ledger.profile import ProfileError, load_profile


def test_loads_a_valid_profile(tmp_path):
    profile = load_profile(write_profile(tmp_path))
    assert profile.station_id == "us-test-01"
    assert profile.country == "US"
    assert profile.steps == ("testing_and_quality_assurance",)
    assert profile.instruments[0].calibration_due == date(2099, 12, 31)
    assert len(profile.profile_sha256) == 64


def test_state_block_hashes_software_and_reports_calibration(tmp_path):
    profile = load_profile(write_profile(tmp_path, calibration_due="2026-01-31"))
    state = profile.state_block(date(2026, 2, 1))
    assert state["software"][0]["name"] == "sequence"
    assert len(state["software"][0]["sha256"]) == 64
    assert state["instruments"][0]["calibration_current"] is False
    assert profile.state_block(date(2026, 1, 31))["instruments"][0]["calibration_current"] is True


def test_profile_digest_changes_when_the_file_changes(tmp_path):
    path = write_profile(tmp_path)
    before = load_profile(path).profile_sha256
    path.write_text(path.read_text().replace("Test EMS", "Other EMS"))
    assert load_profile(path).profile_sha256 != before


@pytest.mark.parametrize(
    "old, new, message",
    [
        ('country = "US"', 'country = "usa"', "ISO 3166-1"),
        ('station_id = "us-test-01"', 'station_id = "../escape"', "station_id"),
        ('steps = ["testing_and_quality_assurance"]', "steps = []", "non-empty"),
        ('steps = ["testing_and_quality_assurance"]', 'steps = ["Testing"]', "lower_snake_case"),
        ('operator_org = "Test EMS"', "", "operator_org is required"),
        ('path = "sequence.py"', 'path = "missing.py"', "does not exist"),
        ("calibration_due = 2099-12-31", "calibration_due = 2099-12-31T00:00:00Z", "plain date"),
        ("calibration_due = 2099-12-31", 'calibration_due = "soon"', "not a date"),
        ('station_id = "us-test-01"', 'station_id = "us-test-01"\nstaton = "typo"', "unknown key"),
    ],
)
def test_rejects_invalid_profiles(tmp_path, old, new, message):
    path = write_profile(tmp_path)
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))
    with pytest.raises(ProfileError, match=message):
        load_profile(path)


def test_rejects_invalid_toml(tmp_path):
    path = tmp_path / "bad.toml"
    path.write_text("station_id = ")
    with pytest.raises(ProfileError, match="not valid TOML"):
        load_profile(path)


@pytest.mark.parametrize("name", sorted(p.name for p in (EXAMPLES / "stations").glob("*.toml")))
def test_example_profiles_load(name):
    profile = load_profile(EXAMPLES / "stations" / name)
    assert profile.station_id == name.removesuffix(".toml")
