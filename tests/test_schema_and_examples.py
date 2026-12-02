"""Records match the published JSON Schema, and the shipped examples keep working."""

import json
import subprocess
import sys

import pytest
from conftest import EXAMPLES, REPO

from factory_step_ledger import ledger

SCHEMA = json.loads((REPO / "schemas" / "v0" / "step_record.schema.json").read_text())


@pytest.fixture
def validator():
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    return jsonschema.Draft202012Validator(SCHEMA)


def test_written_records_match_the_schema(validator, writer, us_profile):
    for serial in ("SN-1", "SN-2"):
        record = writer.add(us_profile, serial)
        errors = sorted(validator.iter_errors(record), key=str)
        assert not errors, errors


def test_schema_rejects_an_unknown_field(validator, writer, us_profile):
    record = writer.add(us_profile, "SN-1")
    record["comment"] = "not part of the contract"
    assert not validator.is_valid(record)


def test_schema_and_code_agree_on_required_fields():
    assert set(SCHEMA["required"]) == set(ledger.REQUIRED_FIELDS)


def test_demo_runs_and_reports_the_expected_gate(tmp_path):
    out = tmp_path / "demo"
    subprocess.run(
        [sys.executable, str(EXAMPLES / "demo.py"), "--out", str(out)],
        check=True,
        capture_output=True,
        text=True,
    )
    report = json.loads((out / "coverage.json").read_text())
    gates = {unit["serial"]: unit["gate"] for unit in report["units"]}
    assert gates == {
        "LC16-0001": "pass",
        "LC16-0002": "pass",
        "LC16-0003": "fail",
        "LC16-0004": "pass",
        "LC16-0005": "fail",
    }


def test_demo_tamper_is_caught(tmp_path):
    out = tmp_path / "demo"
    subprocess.run(
        [sys.executable, str(EXAMPLES / "demo.py"), "--out", str(out), "--tamper"],
        check=True,
        capture_output=True,
        text=True,
    )
    report = json.loads((out / "coverage.json").read_text())
    assert report["summary"]["ledgers_failed_integrity"] == 1
