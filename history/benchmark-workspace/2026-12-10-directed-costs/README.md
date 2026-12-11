# Directed-cost capabilities — 2026-12-10

This additive archive preserves the catalog cohort measured when the application stopped limiting engines by the direction of costs: jsprit, and LKH, HiGHS and SCIP for single tours, accept costs and travel times that differ each way. It does not replace the 2026-10-22 workspace snapshot, the 2026-10-23 repair archive or the earlier 544-measurement history. The SPA continues to load the root `manifest.json` and `scenarios/`; the viewer export from this cohort is data commit `4ca8289f5e389ae2886571df09c2145846db40b1`.

## Scope and results

Cohort `catalog-2026-12-10-directed-costs-611c1cf31882fdb0` plans 4,720 runs over 832 scenarios. Only the catalog's one directed scenario, `routing-euro-neurips-ortec-ortec-vrptw-asym-00c5356f-d1-n258-k12`, was measured: all five compatible engines, at its original 30-second budget. A reviewed capability migration, named by the before and after hashes of the application's `src/lab/instances/capabilities.ts`, recovered the other 4,715 observations from 13 earlier reports with their original dates, costs, times and provenance. The directed scenario's four earlier observations were not carried across, so its engines are compared within one cohort.

| Engine   | Earlier observation (2026-10-17) | This cohort |
| -------- | -------------------------------: | ----------: |
| OR-Tools |                      no solution | no solution |
| LKH-3    |                          116,975 |     117,153 |
| PyVRP    |                          114,133 |     114,279 |
| VROOM    |                          121,539 |     122,157 |
| jsprit   |                      not offered |     129,989 |

Every new route set was audited against the original directed matrix: 258 customers served by 12 vehicles. A search without a complete incumbent does not prove infeasibility.

The cohort's audit, `audit.json` with SHA-256 `cd545a2b0919737ed819de402a543ffa9ae729cdcf0ebb9067ffb4d6fa4c5b30`, is valid with no issues and names the SHA-256 of `report.json`, `1575e02cef124b8ee86f05f3849bbb98c0c85be29c1b7c1b33fb13728f05a8aa`. The 163 application sources the report hashes match application commit `3b3cfd47f7d94ea9e49e4bce98f17725ef82d1ff`. In the viewer export, only the directed scenario's records changed their measurements. Every other scenario file changed only its suite provenance (the new cohort), the review dates of recovered solutions, and, for XL-n6168, one VROOM observation now marked as recovered from the 2026-10-23 cohort with its result unchanged.

## Evidence retained

- The cohort directory: `report.json`, `audit.json`, `runs/`, and `origins/`, which holds byte-for-byte copies of the 13 origin reports and audits that recovered runs cite, so their provenance verifies from this archive alone.
- `latest.json` and `execution.json` as the measurement finished.
- `run-2026-12-10-directed-costs.log`, the measurement's console output.

Source caches and unrelated benchmark directories are excluded; restore them from the 2026-10-22 snapshot for a full rerun.

## Integrity and recovery

`manifest.json` lists `4751` original files totaling `959064266` bytes, with each original path, byte length and SHA-256. `22` archives total `99078632` bytes. Every compressed part is at most 25 MiB and has its own SHA-256. `tools/archive-catalog-cohort.py` verified every archived member against its original file before publishing the directory, and refuses to run unless the cohort is the latest, finished and validly audited one.

From the data repository root, verify without restoring:

```sh
python3 tools/restore-benchmark-workspace.py --manifest history/benchmark-workspace/2026-12-10-directed-costs/manifest.json --verify-only
```

Restore only this evidence into an empty workspace directory:

```sh
python3 tools/restore-benchmark-workspace.py --manifest history/benchmark-workspace/2026-12-10-directed-costs/manifest.json --destination /absolute/path/to/directed-costs-workspace
```

No measurements are executed during archival or restoration.

The comparison publication generated from this cohort is preserved as a verified compressed file indexed by [comparison-publication.json](comparison-publication.json): 134,619,029 bytes of JSON in 5,805,750 compressed bytes. Decompression restores the original bytes and SHA-256; it does not replace the root saved-route dataset.
