# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Until 1.0, minor versions may change the
record format; the record's `schema_version` says which format a record uses.

## [0.1.0] - 2026-12-01

### Added

- Step record format, schema version 0.1.0, with a JSON Schema (2020-12) definition.
- Station profiles in TOML: site and country, the steps a station may record, software
  to hash into every record, and instruments whose calibration state is recorded.
- Append-only, hash-chained ledgers, one JSON Lines file per station, with `flock`
  serialization of concurrent writers and a verifier that detects edited, deleted,
  inserted, reordered, relocated, and truncated records.
- Built-in requirement catalog `bead-baba-2024`: the manufacturing processes the BEAD
  Build America, Buy America waiver requires in the US for OLTs/rOLTs, OLT line cards,
  optic pluggables, and standalone ONTs/ONUs, each entry cited (see docs/sources.md).
- Per-unit coverage report and shipping gate, in Markdown and JSON.
- OpenHTF output callback, `factory_step_ledger.openhtf_output.LedgerOutput`.
- CLI: `record`, `verify`, `head`, `coverage`, `catalog`.
- Examples: a hardware-free demo, a runnable OpenHTF station, and an Ansible playbook
  for programming stations.
