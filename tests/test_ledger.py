import json
import multiprocessing
from pathlib import Path

import pytest

from factory_step_ledger import ledger
from factory_step_ledger.canonical import canonical_json


def lines_of(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def write_lines(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_append_chains_records(writer, us_profile):
    first = writer.add(us_profile, "SN-1")
    second = writer.add(us_profile, "SN-2")
    assert first["seq"] == 0 and first["prev_record_sha256"] is None
    assert second["seq"] == 1 and second["prev_record_sha256"] == first["record_sha256"]
    assert ledger.record_digest(second) == second["record_sha256"]

    path = ledger.ledger_path(writer.ledger_dir, us_profile.station_id)
    result = ledger.verify_file(path)
    assert result.ok, result.findings
    assert result.records == 2
    assert result.head_sha256 == second["record_sha256"]


def test_lines_are_canonical_json(writer, us_profile):
    record = writer.add(us_profile, "SN-1")
    path = ledger.ledger_path(writer.ledger_dir, us_profile.station_id)
    assert path.read_bytes() == canonical_json(record) + b"\n"


def test_append_refuses_chain_fields(tmp_path, us_profile, catalog, writer):
    record = writer.add(us_profile, "SN-1")
    with pytest.raises(ledger.LedgerError, match="assigned by the ledger"):
        ledger.append(tmp_path / "other", record)


@pytest.fixture
def three(writer, us_profile):
    for serial in ("SN-1", "SN-2", "SN-3"):
        writer.add(us_profile, serial)
    return ledger.ledger_path(writer.ledger_dir, us_profile.station_id)


def test_detects_an_edited_record(three):
    lines = lines_of(three)
    lines[1] = lines[1].replace('"outcome":"pass"', '"outcome":"fail"')
    write_lines(three, lines)
    messages = [f.message for f in ledger.verify_file(three).findings]
    assert any("does not match record_sha256" in m for m in messages)


def test_detects_a_deleted_record(three):
    lines = lines_of(three)
    del lines[1]
    write_lines(three, lines)
    messages = [f.message for f in ledger.verify_file(three).findings]
    assert any("sequence break" in m for m in messages)
    assert any("chain broken" in m for m in messages)


def test_detects_reordered_records(three):
    lines = lines_of(three)
    lines[0], lines[1] = lines[1], lines[0]
    write_lines(three, lines)
    assert not ledger.verify_file(three).ok


def test_detects_a_re_hashed_edit_through_the_chain(three):
    # Editing a record and recomputing its own digest still breaks the next link.
    lines = lines_of(three)
    record = json.loads(lines[0])
    record["station"]["country"] = "XX"
    record["record_sha256"] = ledger.record_digest(record)
    lines[0] = canonical_json(record).decode()
    write_lines(three, lines)
    findings = ledger.verify_file(three).findings
    assert [f.line for f in findings] == [2]
    assert "chain broken" in findings[0].message


def test_detects_non_canonical_rewrites(three):
    lines = lines_of(three)
    lines[0] = json.dumps(json.loads(lines[0]), indent=1).replace("\n", "")
    write_lines(three, lines)
    messages = [f.message for f in ledger.verify_file(three).findings]
    assert any("canonical form" in m for m in messages)


def test_detects_a_torn_last_line_and_refuses_to_append(three, writer, us_profile):
    three.write_bytes(three.read_bytes()[:-20])
    messages = [f.message for f in ledger.verify_file(three).findings]
    assert any("incomplete" in m for m in messages)
    with pytest.raises(ledger.LedgerError, match="incomplete"):
        writer.add(us_profile, "SN-4")


def test_refuses_to_append_after_an_edited_last_record(three, writer, us_profile):
    lines = lines_of(three)
    lines[-1] = lines[-1].replace('"outcome":"pass"', '"outcome":"fail"')
    write_lines(three, lines)
    with pytest.raises(ledger.LedgerError, match="digest"):
        writer.add(us_profile, "SN-4")


def test_detects_a_record_moved_to_another_station_file(three, tmp_path):
    moved = three.with_name("someone-else.jsonl")
    three.rename(moved)
    messages = [f.message for f in ledger.verify_file(moved).findings]
    assert any("does not match the ledger file name" in m for m in messages)


def test_reports_garbage_lines(tmp_path):
    path = tmp_path / "x.jsonl"
    path.write_text('not json\n[1]\n{"a": 1}\n\n')
    messages = [f.message for f in ledger.verify_file(path).findings]
    assert messages[0].startswith("not valid JSON")
    assert messages[1] == "not a JSON object"
    assert messages[2].startswith("missing field(s)")
    assert messages[3] == "empty line"


def test_discover_expands_directories(three, tmp_path):
    other = tmp_path / "loose.jsonl"
    other.write_text("")
    assert ledger.discover([three.parent, other]) == [three, other]


def _append_many(args):
    ledger_dir, profile_path, start = args
    from datetime import UTC, datetime, timedelta

    from factory_step_ledger.catalog import load_catalog
    from factory_step_ledger.profile import load_profile
    from factory_step_ledger.record import build_record

    profile, catalog = load_profile(profile_path), load_catalog()
    moment = datetime(2026, 11, 2, tzinfo=UTC)
    for n in range(start, start + 25):
        body = build_record(
            profile=profile,
            catalog=catalog,
            step="testing_and_quality_assurance",
            serial=f"SN-{n}",
            part_number="EX-LC-16",
            outcome="pass",
            started_at=moment,
            ended_at=moment + timedelta(seconds=1),
            collected_by="tests",
        )
        ledger.append(ledger_dir, body)


def test_concurrent_writers_keep_the_chain_intact(tmp_path, us_profile):
    ledger_dir = tmp_path / "ledger"
    jobs = [(ledger_dir, us_profile.source_path, start) for start in (0, 100, 200, 300)]
    with multiprocessing.get_context("spawn").Pool(4) as pool:
        pool.map(_append_many, jobs)
    result = ledger.verify_file(ledger.ledger_path(ledger_dir, us_profile.station_id))
    assert result.ok, result.findings
    assert result.records == 100
