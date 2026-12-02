import hashlib
import json

import pytest
from conftest import write_profile

from factory_step_ledger.cli import main

BOTH = ("software_integration", "testing_and_quality_assurance")


@pytest.fixture
def setup(tmp_path):
    profile = write_profile(tmp_path / "profiles", "us-01", "US", BOTH)
    image = tmp_path / "image.bin"
    image.write_bytes(b"firmware image")
    parts = tmp_path / "parts.csv"
    parts.write_text("part_number,category\nEX-LC-16,olt_line_card\n")
    return {"profile": profile, "image": image, "parts": parts, "ledger": tmp_path / "ledger"}


def record(setup, *extra):
    return main(
        [
            "record",
            "--profile", str(setup["profile"]),
            "--ledger", str(setup["ledger"]),
            "--serial", "SN-1",
            "--part-number", "EX-LC-16",
            *extra,
        ]
    )  # fmt: skip


def test_record_hashes_a_file_artifact(setup, capsys):
    code = record(
        setup,
        "--step", "software_integration",
        "--artifact", f"firmware={setup['image']}",
        "--started-at", "2026-11-02T10:00:00-05:00",
        "--ended-at", "2026-11-02T10:02:00-05:00",
        "--json",
    )  # fmt: skip
    assert code == 0
    written = json.loads(capsys.readouterr().out)
    assert written["artifacts"] == [
        {"name": "firmware", "sha256": hashlib.sha256(b"firmware image").hexdigest()}
    ]
    assert written["started_at"] == "2026-11-02T15:00:00.000Z"
    assert written["provenance"]["collected_by"] == "factory-step-ledger/cli"


def test_record_accepts_a_digest_artifact(setup):
    assert (
        record(setup, "--step", "software_integration", "--artifact", "firmware=" + "c" * 64) == 0
    )


@pytest.mark.parametrize(
    "extra, message",
    [
        (["--step", "pcb_assembly"], "not declared to perform"),
        (["--step", "software_integration", "--artifact", "firmware"], "NAME=PATH"),
        (["--step", "software_integration", "--artifact", "fw=/no/such"], "neither a file"),
        (["--step", "software_integration", "--started-at", "2026-11-02T10:00:00"], "time zone"),
    ],
)
def test_record_usage_errors_exit_2(setup, capsys, extra, message):
    assert record(setup, *extra) == 2
    assert message in capsys.readouterr().err


def test_missing_profile_exits_2(setup, capsys):
    setup["profile"] = setup["profile"].with_name("missing.toml")
    assert record(setup, "--step", "software_integration") == 2
    assert "no such file" in capsys.readouterr().err


def test_verify_head_and_coverage(setup, capsys):
    record(setup, "--step", "software_integration")
    record(setup, "--step", "testing_and_quality_assurance")
    capsys.readouterr()

    assert main(["verify", str(setup["ledger"])]) == 0
    assert "1 ok, 0 failed" in capsys.readouterr().out

    assert main(["head", str(setup["ledger"] / "us-01.jsonl")]) == 0
    assert json.loads(capsys.readouterr().out)["records"] == 2

    out = setup["ledger"].parent / "report.json"
    code = main(
        ["coverage", str(setup["ledger"]), "--parts", str(setup["parts"]),
         "--format", "json", "-o", str(out)]
    )  # fmt: skip
    assert code == 0
    assert json.loads(out.read_text())["summary"]["gate_pass"] == 1


def test_verify_and_coverage_exit_1_on_tampering(setup, capsys):
    record(setup, "--step", "software_integration")
    record(setup, "--step", "testing_and_quality_assurance")
    path = setup["ledger"] / "us-01.jsonl"
    path.write_text(path.read_text().replace('"country":"US"', '"country":"CA"', 1))
    assert main(["verify", str(path)]) == 1
    assert main(["head", str(path)]) == 1
    assert main(["coverage", str(path), "--parts", str(setup["parts"])]) == 1
    assert "1 ledger(s) failed integrity" in capsys.readouterr().err


def test_coverage_exits_1_when_a_listed_unit_has_no_records(setup, tmp_path):
    record(setup, "--step", "software_integration")
    record(setup, "--step", "testing_and_quality_assurance")
    units = tmp_path / "units.csv"
    units.write_text("serial\nSN-1\nSN-2\n")
    args = ["coverage", str(setup["ledger"]), "--parts", str(setup["parts"])]
    assert main([*args, "--units", str(units)]) == 1


def test_verify_with_no_ledgers_exits_2(tmp_path, capsys):
    assert main(["verify", str(tmp_path)]) == 2


def test_catalog_lists_categories_and_sources(capsys):
    assert main(["catalog"]) == 0
    out = capsys.readouterr().out
    assert "olt_line_card" in out and "[S2]" in out and "* software_integration" in out
