"""A minimal OpenHTF final test that writes its run to the station ledger.

No hardware is needed: the phases set fixed values where a real station would read an
instrument or the unit. The only line that involves this project is the
``add_output_callbacks`` call; the test itself is ordinary OpenHTF.

    pip install -e ".[openhtf]"
    python examples/openhtf_station.py LC16-0001 --ledger demo-out/ledger
"""

from __future__ import annotations

import argparse
from pathlib import Path

import openhtf as htf

from factory_step_ledger.canonical import sha256_hex
from factory_step_ledger.openhtf_output import LedgerOutput

HERE = Path(__file__).resolve().parent

# The digest of the firmware image this product is supposed to run. A real station
# would read the running image's digest back from the unit.
EXPECTED_FIRMWARE_SHA256 = sha256_hex(b"example OLT line card firmware 5.2.1")


@htf.measures(htf.Measurement("firmware_sha256").equals(EXPECTED_FIRMWARE_SHA256))
def confirm_firmware(test):
    test.measurements.firmware_sha256 = EXPECTED_FIRMWARE_SHA256


@htf.measures(htf.Measurement("pon_tx_power_dbm").in_range(0.5, 5.0))
def optical_tx_power(test):
    test.measurements.pon_tx_power_dbm = 2.7


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("serial", help="unit serial number (becomes the OpenHTF dut_id)")
    parser.add_argument("--ledger", default="demo-out/ledger", help="ledger directory")
    parser.add_argument(
        "--profile",
        default=str(HERE / "stations" / "us-plant1-test-01.toml"),
        help="station profile",
    )
    parser.add_argument("--part-number", default="EX-LC-16")
    args = parser.parse_args()

    test = htf.Test(
        confirm_firmware,
        optical_tx_power,
        test_name="olt_line_card_final",
        part_number=args.part_number,
    )
    test.add_output_callbacks(LedgerOutput(args.profile, args.ledger))
    test.execute(test_start=lambda: args.serial)


if __name__ == "__main__":
    main()
