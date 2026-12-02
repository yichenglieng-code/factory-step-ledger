"""End-to-end demo with no hardware: OLT line cards built on two lines, one shipment.

What it simulates:

- LC16-0001..0004 have firmware integrated on a US programming station.
- LC16-0001 and LC16-0004 pass final test in the US.
- LC16-0002 fails final test in the US once, then passes on retest.
- LC16-0003 is final-tested on the line outside the US.
- LC16-0005 is on the shipment list but has no records at all.

    python examples/demo.py            # writes demo-out/ and prints the coverage report
    python examples/demo.py --tamper   # also edits one record, to show verify catching it
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

from factory_step_ledger import ledger
from factory_step_ledger.canonical import sha256_hex
from factory_step_ledger.catalog import load_catalog
from factory_step_ledger.coverage import evaluate, load_parts, load_units, render_markdown
from factory_step_ledger.profile import load_profile
from factory_step_ledger.record import build_record

HERE = Path(__file__).resolve().parent
PART = "EX-LC-16"
FIRMWARE = sha256_hex(b"example OLT line card firmware 5.2.1")
SOFTWARE_INTEGRATION = "software_integration"
FINAL_TEST = "testing_and_quality_assurance"


class Line:
    """Writes simulated step records with a clock that moves forward."""

    def __init__(self, ledger_dir: Path) -> None:
        self.ledger_dir = ledger_dir
        self.catalog = load_catalog()
        self.clock = datetime.now(UTC).replace(microsecond=0)

    def run(self, station: str, step: str, serial: str, outcome: str = "pass") -> None:
        profile = load_profile(HERE / "stations" / f"{station}.toml")
        started = self.clock
        self.clock += timedelta(minutes=3)
        body = build_record(
            profile=profile,
            catalog=self.catalog,
            step=step,
            serial=serial,
            part_number=PART,
            outcome=outcome,
            started_at=started,
            ended_at=self.clock,
            collected_by="examples/demo.py",
            artifacts={"firmware": FIRMWARE},
            procedure={"name": "flash_and_record" if step == SOFTWARE_INTEGRATION else "final"},
        )
        ledger.append(self.ledger_dir, body)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="demo-out", help="output directory (replaced)")
    parser.add_argument("--tamper", action="store_true", help="edit one record afterwards")
    args = parser.parse_args()

    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    ledger_dir = out / "ledger"
    line = Line(ledger_dir)

    for n in range(1, 5):
        line.run("us-plant1-flash-01", SOFTWARE_INTEGRATION, f"LC16-000{n}")
    line.run("us-plant1-test-01", FINAL_TEST, "LC16-0001")
    line.run("us-plant1-test-01", FINAL_TEST, "LC16-0002", outcome="fail")
    line.run("us-plant1-test-01", FINAL_TEST, "LC16-0002")
    line.run("mx-plant2-test-01", FINAL_TEST, "LC16-0003")
    line.run("us-plant1-test-01", FINAL_TEST, "LC16-0004")

    if args.tamper:
        # Turn LC16-0002's recorded failure into a pass, the way someone hiding a
        # failure might. The digest no longer matches, so verify flags the file.
        path = ledger.ledger_path(ledger_dir, "us-plant1-test-01")
        lines = path.read_text(encoding="utf-8").splitlines()
        lines[1] = lines[1].replace('"outcome":"fail"', '"outcome":"pass"')
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    report = evaluate(
        ledger.discover([ledger_dir]),
        line.catalog,
        load_parts(HERE / "parts.csv"),
        units=load_units(HERE / "units.csv"),
    )
    markdown = render_markdown(report)
    (out / "coverage.md").write_text(markdown, encoding="utf-8")
    (out / "coverage.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(markdown)
    print(f"Wrote {out / 'coverage.md'} and {out / 'coverage.json'}; ledgers in {ledger_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
