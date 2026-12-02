from datetime import date

import pytest
from conftest import write_profile

from factory_step_ledger import ledger
from factory_step_ledger.coverage import (
    CoverageError,
    evaluate,
    load_parts,
    load_units,
    render_markdown,
)
from factory_step_ledger.profile import load_profile

PARTS = {"EX-LC-16": "olt_line_card", "EX-ONT-1G": "standalone_ont_onu"}
BOTH = ("software_integration", "testing_and_quality_assurance")


@pytest.fixture
def stations(tmp_path):
    root = tmp_path / "profiles"
    return {
        "us": load_profile(write_profile(root, "us-01", "US", BOTH)),
        "mx": load_profile(write_profile(root, "mx-01", "MX", BOTH)),
    }


def report_for(writer, catalog, **kwargs):
    return evaluate(ledger.discover([writer.ledger_dir]), catalog, PARTS, **kwargs)


def unit(report, serial):
    return next(u for u in report["units"] if u["serial"] == serial)


def step(unit_report, name):
    return next(s for s in unit_report["steps"] if s["step"] == name)


def test_unit_with_both_steps_in_the_us_passes(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", step="software_integration")
    writer.add(stations["us"], "SN-1")
    result = unit(report_for(writer, catalog), "SN-1")
    assert result["gate"] == "pass"
    assert result["category"] == "olt_line_card"
    assert step(result, "testing_and_quality_assurance")["status"] == "domestic"
    assert step(result, "pcb_assembly")["status"] == "no_evidence"
    assert step(result, "pcb_assembly")["required"] is False


def test_testing_outside_the_us_fails_the_gate(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", step="software_integration")
    writer.add(stations["mx"], "SN-1")
    result = unit(report_for(writer, catalog), "SN-1")
    assert result["gate"] == "fail"
    assert "testing_and_quality_assurance: outside_us" in result["problems"]


def test_the_latest_passing_record_decides(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", step="software_integration")
    writer.add(stations["us"], "SN-1")
    writer.add(stations["mx"], "SN-1")  # a later retest outside the US
    tested = step(unit(report_for(writer, catalog), "SN-1"), "testing_and_quality_assurance")
    assert tested["status"] == "outside_us"
    assert tested["attempts"] == 2


def test_a_us_retest_after_an_mx_pass_is_domestic_with_a_warning(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", step="software_integration")
    writer.add(stations["mx"], "SN-1")
    writer.add(stations["us"], "SN-1")
    tested = step(unit(report_for(writer, catalog), "SN-1"), "testing_and_quality_assurance")
    assert tested["status"] == "domestic"
    assert tested["warnings"] == ["this step also passed at a site outside the US"]


def test_failed_attempts_only(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", step="software_integration")
    writer.add(stations["us"], "SN-1", outcome="fail")
    result = unit(report_for(writer, catalog), "SN-1")
    assert step(result, "testing_and_quality_assurance")["status"] == "not_passed"
    assert result["gate"] == "fail"


def test_expired_calibration_is_a_warning(writer, catalog, tmp_path):
    profile = load_profile(
        write_profile(tmp_path / "old", "us-old", "US", BOTH, calibration_due="2026-01-31")
    )
    writer.add(profile, "SN-1", step="software_integration", today=date(2026, 11, 2))
    writer.add(profile, "SN-1", today=date(2026, 11, 2))
    tested = step(unit(report_for(writer, catalog), "SN-1"), "testing_and_quality_assurance")
    assert tested["status"] == "domestic"
    assert any("calibration" in w for w in tested["warnings"])


def test_units_list_flags_serials_without_records(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", step="software_integration")
    report = report_for(writer, catalog, units=["SN-1", "SN-404"])
    assert unit(report, "SN-404")["problems"] == ["no records in any trusted ledger"]
    assert report["summary"] == {
        "units": 2,
        "gate_pass": 0,
        "gate_fail": 2,
        "ledgers_failed_integrity": 0,
    }


def test_unknown_part_and_conflicting_part_numbers(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", part_number="EX-NEW")
    writer.add(stations["us"], "SN-2", part_number="EX-LC-16")
    writer.add(stations["us"], "SN-2", part_number="EX-ONT-1G")
    report = report_for(writer, catalog)
    assert "not in the parts map" in unit(report, "SN-1")["problems"][0]
    assert "disagree on part number" in unit(report, "SN-2")["problems"][0]


def test_records_from_a_tampered_ledger_are_not_evidence(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", step="software_integration")
    writer.add(stations["us"], "SN-1")
    path = ledger.ledger_path(writer.ledger_dir, "us-01")
    path.write_text(path.read_text().replace('"site_name":"Test Site US"', '"site_name":"X"'))
    report = report_for(writer, catalog)
    assert report["summary"]["ledgers_failed_integrity"] == 1
    assert report["units"] == []


def test_custom_required_steps(writer, catalog, stations):
    writer.add(stations["us"], "SN-1")
    passing = report_for(writer, catalog, require=["testing_and_quality_assurance"])
    assert unit(passing, "SN-1")["gate"] == "pass"
    with pytest.raises(CoverageError, match="not in the catalog"):
        report_for(writer, catalog, require=["teleportation"])


def test_parts_map_must_use_catalog_categories(writer, catalog, stations):
    writer.add(stations["us"], "SN-1")
    with pytest.raises(CoverageError, match="categories not in catalog"):
        evaluate(ledger.discover([writer.ledger_dir]), catalog, {"EX-LC-16": "router"})


def test_markdown_rendering(writer, catalog, stations):
    writer.add(stations["us"], "SN-1", step="software_integration")
    writer.add(stations["mx"], "SN-1")
    text = render_markdown(report_for(writer, catalog))
    assert "**0 of 1 unit(s) pass the gate.**" in text
    assert "outside_us @ mx-01 (MX)" in text
    assert "## Problems" in text and "## Notes" in text


def test_csv_loaders(tmp_path):
    parts = tmp_path / "parts.csv"
    parts.write_text("﻿part_number,category\nEX-LC-16,olt_line_card\n")
    assert load_parts(parts) == {"EX-LC-16": "olt_line_card"}

    conflicting = tmp_path / "conflict.csv"
    conflicting.write_text("part_number,category\nA,olt\nA,olt_line_card\n")
    with pytest.raises(CoverageError, match="two categories"):
        load_parts(conflicting)

    units = tmp_path / "units.csv"
    units.write_text("serial,note\nSN-1,a\nSN-2,b\nSN-1,dup\n")
    assert load_units(units) == ["SN-1", "SN-2"]

    wrong = tmp_path / "wrong.csv"
    wrong.write_text("sn\nSN-1\n")
    with pytest.raises(CoverageError, match="missing column"):
        load_units(wrong)
