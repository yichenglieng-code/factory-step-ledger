# Sources

Every federal or state requirement this project encodes rests on a source below.
Nothing about BEAD or Build America, Buy America (BABA) is asserted here on this
project's own authority. Content has been paraphrased; consult the primary documents
for authoritative text.

Sources were read, and the catalog checked against them, on **2026-12-01**.

| Id | Document | Publisher | Date |
|---|---|---|---|
| W | [BEAD Program Build America, Buy America waiver](https://www.commerce.gov/sites/default/files/2024-02/BABA%20Waiver%20Signed.pdf), Section III.A.2.a (Electronics), p. 13 | U.S. Department of Commerce / NTIA | February 2024 |
| S1 | [Build America, Buy America Compliance and Documentation Requirements and Procedures](https://broadbandusa.ntia.gov/sites/default/files/2025-10/NTIA_BABA_Compliance_and_Reporting_Requirements.pdf) | NTIA | October 2025 |
| S2 | [Build America, Buy America (BABA) Guidance, Version 1](https://dceo.illinois.gov/content/dam/soi/en/web/dceo/broadband/documents/iob-bead-build-america-buy-america-guidance.pdf) | Illinois Office of Broadband | April 10, 2026 |

W is the normative text. This project located it through S1 (footnote 16) but could not
extract text from the PDF, so the per-category process lists in the built-in catalog are
taken from S2, which reproduces them. **Confirm against W before relying on them.**

## What each part rests on

| Where in this project | What the source says | Source |
|---|---|---|
| The four `categories` in `bead_baba_2024.json` | The BEAD BABA waiver waives most electronics; four categories are not waived: OLTs and rOLTs, OLT line cards, optic pluggables, and standalone ONTs/ONUs. | S1 fn. 16, citing W §III.A.2.a; S2 p. 3 |
| Each category's `steps` list | For each of the four, the processes that, at a minimum, must be conducted entirely in the US. OLTs/rOLTs: PCB assembly (for any PCB with line card functionality), software integration, chassis assembly, testing and quality assurance, packaging and shipping. OLT line cards: PCB assembly, line card assembly, software integration, chassis assembly, testing and quality assurance, packaging and shipping. Optic pluggables: optical sub-assembly installation, housing assembly, software integration, testing and quality assurance, packaging and shipping. Standalone ONTs/ONUs: PCB assembly, software integration, chassis assembly, testing and quality assurance, packaging and shipping. | S2 pp. 4-5 |
| The `software_integration` definition | Software integration includes firmware integration, installation of licensed software, and customer-specific configuration. | S2 pp. 4-5 |
| `station_recordable_steps` | Project judgment, not a source: software integration and testing are the two listed processes performed on programming and test stations, and so the two a station can record about itself. | — |
| Why per-unit records matter (README) | Recipients must be able to provide BABA compliance documentation on request; the Department may request it at any time, including in desk reviews, site visits, and closeout; failure to provide it could violate the award's terms, with corrective action that can include removing and replacing improperly purchased goods. | S1 p. 10 |
| Certification letter context (README) | Manufacturers of equipment requiring domestic production may self-certify, at risk of penalty, on a public Commerce list; a manufacturer certification letter's key elements are the requirement reference, product name, description and quantity, location of manufacturing, and an authorized signature; subrecipients keep the letters for the Eligible Entity or NTIA. | S1 pp. 11-12 |

## Open questions

1. **Component cost.** S2's lead-in to the process lists also says the processes must
   "meet the 55 percent cost of components requirement". S1 (footnote 10), describing
   the parallel TBCP 2 waiver for the same four categories, says NTIA waived the 55
   percent requirement for them. This project does not encode the component-cost test
   either way, and a station ledger could not evidence it. Consult W.
2. **Currency.** Waivers and guidance can be revised, and W applies only to awards in
   its stated effective window. Re-check W, S1, and the current BEAD FAQ before relying
   on the catalog, and update `verified_on` when you do.
3. **State variation.** Eligible Entities may add their own documentation requirements.
   S2 is one state's guidance; other states may differ in detail.

## Licensing of source material

The sources are works of the U.S. government or are published by state agencies for
public use. Content on this page has been rephrased and condensed; consult the primary
sources for authoritative text.
