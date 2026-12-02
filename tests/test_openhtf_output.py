"""The OpenHTF callback, against plain dicts and against a real OpenHTF test run."""

import pytest
from conftest import FIRMWARE

from factory_step_ledger import ledger
from factory_step_ledger.openhtf_output import LedgerOutput
from factory_step_ledger.record import RecordError


def openhtf_dict(**overrides):
    record = {
        "dut_id": "LC16-0001",
        "station_id": "hostname",
        "start_time_millis": 1_796_190_498_867,
        "end_time_millis": 1_796_190_499_867,
        "outcome": "PASS",
        "metadata": {"test_name": "olt_line_card_final", "part_number": "EX-LC-16"},
        "code_info": {"name": "", "docstring": None, "sourcecode": ""},
        "phases": [
            {"name": "trigger_phase", "measurements": {}},
            {
                "name": "confirm_firmware",
                "measurements": {
                    "firmware_sha256": {"name": "firmware_sha256", "measured_value": FIRMWARE}
                },
            },
        ],
    }
    record.update(overrides)
    return record


def test_writes_a_record_from_an_openhtf_dict(tmp_path, us_profile):
    callback = LedgerOutput(us_profile, tmp_path / "ledger", procedure_version="git:abc123")
    written = callback(openhtf_dict())
    assert written["unit"] == {"serial": "LC16-0001", "part_number": "EX-LC-16"}
    assert written["outcome"] == "pass"
    assert written["artifacts"] == [{"name": "firmware", "sha256": FIRMWARE}]
    assert written["procedure"]["name"] == "olt_line_card_final"
    assert written["procedure"]["version"] == "git:abc123"
    assert written["provenance"]["collected_by"] == "factory-step-ledger/openhtf-output"
    assert ledger.verify_file(tmp_path / "ledger" / "us-test-01.jsonl").ok


@pytest.mark.parametrize(
    "openhtf_outcome, outcome",
    [("PASS", "pass"), ("FAIL", "fail"), ("ERROR", "error"), ("ABORTED", "aborted")],
)
def test_maps_outcomes(tmp_path, us_profile, openhtf_outcome, outcome):
    written = LedgerOutput(us_profile, tmp_path)(openhtf_dict(outcome=openhtf_outcome))
    assert written["outcome"] == outcome


def test_skips_runs_without_a_dut_id(tmp_path, us_profile, caplog):
    assert LedgerOutput(us_profile, tmp_path)(openhtf_dict(dut_id=None)) is None
    assert "no dut_id" in caplog.text


def test_captured_source_becomes_the_procedure_version(tmp_path, us_profile):
    record = openhtf_dict(code_info={"sourcecode": "def phase(test): pass\n"})
    written = LedgerOutput(us_profile, tmp_path)(record)
    assert written["procedure"]["version"].startswith("sha256:")


def test_part_number_can_be_fixed(tmp_path, us_profile):
    record = openhtf_dict(metadata={"test_name": "t"})
    with pytest.raises(RecordError, match="no part number"):
        LedgerOutput(us_profile, tmp_path)(record)
    written = LedgerOutput(us_profile, tmp_path, part_number="EX-ONT-1G")(record)
    assert written["unit"]["part_number"] == "EX-ONT-1G"


def test_rejects_a_bad_artifact_measurement(tmp_path, us_profile):
    record = openhtf_dict()
    record["phases"][1]["measurements"]["firmware_sha256"]["measured_value"] = "v5.2.1"
    with pytest.raises(RecordError, match="lowercase hex SHA-256"):
        LedgerOutput(us_profile, tmp_path)(record)


def test_list_of_measurement_names_keeps_their_names(tmp_path, us_profile):
    callback = LedgerOutput(us_profile, tmp_path, artifact_measurements=["firmware_sha256"])
    assert callback(openhtf_dict())["artifacts"][0]["name"] == "firmware_sha256"


def test_refuses_a_step_the_station_does_not_declare(tmp_path, us_profile):
    with pytest.raises(RecordError, match="does not declare"):
        LedgerOutput(us_profile, tmp_path, step="software_integration")


def test_real_openhtf_run(tmp_path, us_profile):
    htf = pytest.importorskip("openhtf")

    @htf.measures(htf.Measurement("firmware_sha256").equals(FIRMWARE))
    def confirm_firmware(test):
        test.measurements.firmware_sha256 = FIRMWARE

    @htf.measures(htf.Measurement("pon_tx_power_dbm").in_range(0.5, 5.0))
    def optical_tx_power(test):
        test.measurements.pon_tx_power_dbm = 9.9  # out of range: the run fails

    results = []
    callback = LedgerOutput(us_profile, tmp_path / "ledger")
    test = htf.Test(confirm_firmware, optical_tx_power, test_name="final", part_number="EX-LC-16")
    test.add_output_callbacks(lambda record: results.append(callback(record)))
    test.execute(test_start=lambda: "LC16-0042")

    (written,) = results
    assert written["unit"]["serial"] == "LC16-0042"
    assert written["outcome"] == "fail"
    assert written["artifacts"] == [{"name": "firmware", "sha256": FIRMWARE}]
    assert written["procedure"]["framework"].startswith("openhtf ")
    assert ledger.verify_file(tmp_path / "ledger" / "us-test-01.jsonl").ok
