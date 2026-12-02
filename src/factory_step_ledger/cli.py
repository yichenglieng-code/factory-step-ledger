"""Command line: record, verify, head, coverage, catalog.

Exit codes are stable so the commands drop into scripts, Ansible, and CI:
``0`` success, ``1`` the input was readable but something failed (a broken ledger, a
unit that fails the gate), ``2`` the input could not be used at all.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from . import TOOL, ledger
from .canonical import is_sha256_hex, sha256_file
from .catalog import DEFAULT_CATALOG, CatalogError, load_catalog
from .coverage import CoverageError, evaluate, load_parts, load_units, render_markdown
from .profile import ProfileError, load_profile
from .record import OUTCOMES, RecordError, build_record

EXIT_OK, EXIT_FINDINGS, EXIT_UNUSABLE = 0, 1, 2
COLLECTED_BY = "factory-step-ledger/cli"


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (ProfileError, CatalogError, RecordError, CoverageError, ledger.LedgerError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_UNUSABLE
    except FileNotFoundError as exc:
        print(f"error: {exc.filename or exc}: no such file", file=sys.stderr)
        return EXIT_UNUSABLE


def entrypoint() -> None:
    sys.exit(main())


def _cmd_record(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile)
    catalog = load_catalog(args.catalog)
    now = datetime.now(UTC)
    body = build_record(
        profile=profile,
        catalog=catalog,
        step=args.step,
        serial=args.serial,
        part_number=args.part_number,
        outcome=args.outcome,
        started_at=_parse_time(args.started_at) if args.started_at else now,
        ended_at=_parse_time(args.ended_at) if args.ended_at else now,
        collected_by=COLLECTED_BY,
        artifacts=dict(_parse_artifact(spec) for spec in args.artifact),
        procedure={
            "name": args.procedure_name,
            "version": args.procedure_version,
            "framework": None,
        },
    )
    record = ledger.append(args.ledger, body)
    if args.json:
        print(json.dumps(record, indent=2, sort_keys=True))
    else:
        path = ledger.ledger_path(args.ledger, profile.station_id)
        print(f"{path} seq={record['seq']} record_sha256={record['record_sha256']}")
    return EXIT_OK


def _cmd_verify(args: argparse.Namespace) -> int:
    paths = ledger.discover(args.paths)
    if not paths:
        print("error: no ledger files found", file=sys.stderr)
        return EXIT_UNUSABLE
    failed = 0
    for path in paths:
        result = ledger.verify_file(path)
        if result.ok:
            print(f"ok    {path}  records={result.records}  head={result.head_sha256}")
        else:
            failed += 1
            print(f"FAIL  {path}  records={result.records}")
            for finding in result.findings:
                print(f"      {finding}")
    print(f"{len(paths) - failed} ok, {failed} failed")
    return EXIT_FINDINGS if failed else EXIT_OK


def _cmd_head(args: argparse.Namespace) -> int:
    result = ledger.verify_file(args.path)
    if not result.ok:
        for finding in result.findings:
            print(finding, file=sys.stderr)
        return EXIT_FINDINGS
    out = {
        "ledger": str(args.path),
        "records": result.records,
        "head_sha256": result.head_sha256,
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "tool": TOOL,
    }
    print(json.dumps(out, indent=2))
    return EXIT_OK


def _cmd_coverage(args: argparse.Namespace) -> int:
    catalog = load_catalog(args.catalog)
    paths = ledger.discover(args.ledgers)
    if not paths:
        print("error: no ledger files found", file=sys.stderr)
        return EXIT_UNUSABLE
    report = evaluate(
        paths,
        catalog,
        load_parts(args.parts),
        units=load_units(args.units) if args.units else None,
        require=args.require.split(",") if args.require else None,
    )
    text = json.dumps(report, indent=2) + "\n" if args.format == "json" else render_markdown(report)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    summary = report["summary"]
    print(
        f"{summary['gate_pass']} of {summary['units']} unit(s) pass; "
        f"{summary['ledgers_failed_integrity']} ledger(s) failed integrity",
        file=sys.stderr,
    )
    failed = summary["gate_fail"] or summary["ledgers_failed_integrity"]
    return EXIT_FINDINGS if failed else EXIT_OK


def _cmd_catalog(args: argparse.Namespace) -> int:
    catalog = load_catalog(args.catalog)
    print(f"{catalog.catalog_id}: {catalog.title}")
    print(f"sources checked {catalog.verified_on}")
    for source in catalog.sources:
        detail = ", ".join(str(source[k]) for k in ("publisher", "date", "pages") if k in source)
        print(f"  [{source.get('id')}] {source.get('title')} ({detail})")
        print(f"       {source.get('url')}")
    print("categories:")
    for category_id, category in catalog.categories.items():
        print(f"  {category_id}: {category.get('label', '')}")
        for step in category["steps"]:
            marker = "*" if step in catalog.station_recordable_steps else " "
            print(f"    {marker} {step}")
    print("(* = a step a station can record; the coverage gate requires these by default)")
    return EXIT_OK


def _parse_time(value: str) -> datetime:
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as exc:
        raise RecordError(f"{value!r} is not an ISO 8601 time") from exc
    if moment.tzinfo is None:
        raise RecordError(f"{value!r} has no time zone; add Z or an offset such as -05:00")
    return moment


def _parse_artifact(spec: str) -> tuple[str, str]:
    name, sep, value = spec.partition("=")
    if not sep or not name or not value:
        raise RecordError(f"--artifact {spec!r} must look like NAME=PATH or NAME=SHA256")
    if is_sha256_hex(value):
        return name, value
    path = Path(value)
    if not path.is_file():
        raise RecordError(f"--artifact {name}: {value!r} is neither a file nor a SHA-256")
    return name, sha256_file(path)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="factory-step-ledger",
        description="Per-unit, tamper-evident records of where manufacturing steps ran.",
    )
    parser.add_argument("--version", action="version", version=TOOL)
    sub = parser.add_subparsers(dest="command", required=True)

    record = sub.add_parser("record", help="append one step record for one unit")
    record.add_argument("--profile", required=True, help="station profile (TOML)")
    record.add_argument("--ledger", required=True, help="ledger directory")
    record.add_argument("--serial", required=True)
    record.add_argument("--part-number", required=True)
    record.add_argument("--step", required=True, help="catalog step id")
    record.add_argument("--outcome", default="pass", choices=OUTCOMES)
    record.add_argument(
        "--artifact",
        action="append",
        default=[],
        metavar="NAME=PATH|SHA256",
        help="artifact digest, e.g. firmware=/images/olt-5.2.1.bin (repeatable)",
    )
    record.add_argument("--procedure-name")
    record.add_argument("--procedure-version")
    record.add_argument("--started-at", help="ISO 8601 with zone; default now")
    record.add_argument("--ended-at", help="ISO 8601 with zone; default now")
    record.add_argument("--catalog", default=DEFAULT_CATALOG)
    record.add_argument("--json", action="store_true", help="print the full record")
    record.set_defaults(handler=_cmd_record)

    verify = sub.add_parser("verify", help="check ledger integrity")
    verify.add_argument("paths", nargs="+", help="ledger files or directories")
    verify.set_defaults(handler=_cmd_verify)

    head = sub.add_parser("head", help="print a verified ledger's head digest for anchoring")
    head.add_argument("path")
    head.set_defaults(handler=_cmd_head)

    coverage = sub.add_parser("coverage", help="per-unit step coverage and shipping gate")
    coverage.add_argument("ledgers", nargs="+", help="ledger files or directories")
    coverage.add_argument("--parts", required=True, help="CSV: part_number,category")
    coverage.add_argument("--units", help="CSV with a serial column; default: every serial seen")
    coverage.add_argument("--require", help="comma-separated steps the gate requires")
    coverage.add_argument("--catalog", default=DEFAULT_CATALOG)
    coverage.add_argument("--format", choices=("markdown", "json"), default="markdown")
    coverage.add_argument("-o", "--output", help="write the report here instead of stdout")
    coverage.set_defaults(handler=_cmd_coverage)

    catalog = sub.add_parser("catalog", help="show a requirement catalog and its sources")
    catalog.add_argument("--catalog", default=DEFAULT_CATALOG)
    catalog.set_defaults(handler=_cmd_catalog)
    return parser


if __name__ == "__main__":  # pragma: no cover
    entrypoint()
