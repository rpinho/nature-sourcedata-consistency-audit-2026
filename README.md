# *Nature* Portfolio Source Data Discrepancy Census (`v2` Single-KPI Study)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25309614.svg)](https://doi.org/10.5281/zenodo.25309614)
[![License: CC BY 4.0](https://img.shields.io/badge/Docs%20%26%20Data-CC%20BY%204.0-lightgrey.svg)](LICENSE)
[![License: MIT](https://img.shields.io/badge/Code-MIT-blue.svg)](LICENSE)

**Repository:** `[GITHUB_URL_PENDING]` (intended home: `https://github.com/rpinho/nature-sourcedata-v2`)  
**Zenodo Record:** `https://doi.org/10.5281/zenodo.25309614`  
**Author:** Ricardo Pinho (`0009-0006-2744-2599`)

---

## Method in One Sentence

I scanned every downloadable Excel Source Data file from a fresh, pre-registered sample of open-access *Nature* Portfolio research articles with a frozen deterministic consistency checker, audited every flagged paper and a stratified sample of unflagged papers directly against raw cells, formulas, and article Methods/captions, and combined both groups using two-phase Horvitz-Thompson weighting into one design-unbiased discrepancy rate.

## Headline Result (`1 in 10`)

- **Estimated population prevalence (`E2_full`):** **`10.02%`** (`n_hat = 99.61` of `N_scan = 994` scannable papers; rounded direct equivalent **`100 / 994`**, about **1 in 10**).
- **95% joint two-phase bootstrap CI (`B = 20,000`):** **`[7.69%, 12.54%]`** (stratified Horvitz-Thompson SE `0.87%`; exact Wilson 95% CI `[8.31%, 12.04%]`; exact Clopper-Pearson 95% CI `[8.26%, 12.10%]`).
- **Audit coverage:** **`6,098`** `.xlsx` workbooks scanned across **`994`** papers; **`511`** papers audited cell-by-cell (`311 / 311` flagged + `200 / 683` unflagged) plus **`115`** non-benign, `E3`-flagged, and borderline packets audited by an independent blind referee.

This release publishes one primary KPI for Arm A1. No cross-journal or cross-publisher league tables are computed or reported.

---

## Disclosures and Limits

Read these three scope limits first:

1. **AI-assisted adjudication, not dual human lab teams:** Phase 2 raw-cell adjudication against Excel values, formulas, and article text was AI-assisted, followed by an independent AI blind-referee (`research` subagent) checking `115` non-benign, `E3`-flagged, and borderline packets directly against [PROTOCOL_v2_FREEZE.md](PROTOCOL_v2_FREEZE.md). Three referee adjustments were verified in raw cells before finalizing [results/summary.json](results/summary.json). No cross-lab dual human review with Cohen's kappa was performed.
2. **Displayed discrepancies only, never intent or conclusions:** Classifications grade printed arithmetic, labeling, unit, and sequence-copy inconsistencies against raw `.xlsx` cells and Methods/captions. They never claim author intent, misconduct, or that a paper's main scientific conclusion changes.
3. **Zero paper identifiers published:** No DOIs, PMCIDs, PMIDs, article titles, author names, workbook filenames, or `V2_PKT_xxxx` review IDs are shipped here. Raw `.xlsx` archives and paper-level dossiers remain private.

---

## Exact Denominator Accounting and Scanner Telemetry

Every sampled record has a logged disposition (`sampling_seed = 20261217`).

| Stage / Category | Count | Notes |
|---|---:|---|
| OpenAlex candidates seen (2018-2025 frame) | `8,309` | 8 *Nature* Portfolio journals |
| Excluded pre-fetch via `v1` DOI/PMCID/PMID firewall | `2,313` | Zero overlap with `v1` cohorts or controls |
| Disjoint articles sampled | `3,172` | Fresh stratified draw |
| Excluded post-download via workbook SHA-256 firewall | `0` | Cryptographic hash dedupe against `v1` |
| Excluded non-research article types (publisher metadata) | `349` | News, Comments, Correspondence, Editorial/Career items |
| **Eligible research articles fetched** | **`2,823`** | `0` HTML retrieval errors |
| Eligible articles with no `.xlsx` Source Data | `1,795` | Logged as `ok_no_sd` |
| Eligible articles with `.xlsx` Source Data links | `1,028` | `6,190` eligible `.xlsx` workbooks discovered |
| Articles losing all workbooks (`>20 MB` / parse error) | `34` | `33` all-size-skip (`>20 MB`), `1` all-parse-err, `0` HTTP errors |
| **Final scannable paper denominator (`N_scan`)** | **`994`** | **`6,098` workbooks scanned** (`82` `>20 MB` skip, `10` parse error) |

### Explicit Cap and Zero-Series Telemetry (`6,098` Workbooks)

- **Workbooks truncated on >= 1 sheet:** `810` total (`649` rows `> 5,000`, `150` cols `> 200`, `158` series `> 150`, `12` hit lists capped at `> 200` hits/check).
- **Zero-series workbooks with logged reasons:** `1,844` total (`1,303` `no_numeric`, `414` `all_integer_sparse`, `72` `all_monotonic`, `48` `>50pct_zero_matrix`, `7` `all_formulas`).

---

## Strict Separation of `v2` Quantities (`E1` / `E2` / `E3`)

Per [PROTOCOL_v2_FREEZE.md](PROTOCOL_v2_FREEZE.md), raw alerts, trigger-level precision (`E1`), paper-level flagged yield (`E2`), unflagged false-negative rate, headline prevalence (`E2_full`), and quarantined incidental finds (`E3`) stay strictly separate:

| Quantity | Numerator / Denominator | Estimate | 95% Confidence Intervals |
|---|---|---:|---|
| **Raw Scanner Alert Rate** (`>=1` hit across `D1-D4`) | `311 / 994` papers (`442` workbooks) | `31.29%` | Wilson `[28.48%, 34.24%]`; Exact CP `[28.41%, 34.27%]` |
| **Trigger Precision (`E1` / PPV)** | `56 / 311` flagged papers | `18.01%` | Wilson `[14.13%, 22.66%]`; Exact CP `[13.90%, 22.74%]` |
| **Paper-Level Flagged PPV (`E2`)** | `73 / 311` flagged papers | `23.47%` | Wilson `[19.10%, 28.49%]`; Exact CP `[18.87%, 28.58%]` |
| **Unflagged Skim FNR (`S5 + S6`)** | `9 / 200` audited unflagged papers | `4.50%` | Wilson `[2.39%, 8.33%]`; Exact CP `[2.08%, 8.37%]` |
| **Estimated `v2` Scanner Sensitivity** | `73 / 99.61` (HT-weighted) | `73.29%` | Propagated inside joint bootstrap below |
| **Headline Prevalence (`E2_full`, HT-weighted)** | **`99.61 / 994`** (`k_eq = 100`) | **`10.02%`** | **HT SE `0.87%`; Joint Boot `[7.69%, 12.54%]`; Wilson `[8.31%, 12.04%]`** |
| **Quarantined `E3_INCIDENTAL`** *(Excluded from KPI)* | `2` papers (`1` in `S3`, `1` in `S4`) | - | Quarantined for future `v3` rule work only |

### Sensitivity Bounds

- **Including the `3` `UNRESOLVED` flagged packets (`1` each in `S2`, `S3`, `S4`):** `10.32%` (`102.61 / 994`, joint bootstrap 95% CI `[8.00%, 12.88%]`).
- **Missingness over `34` unscannable `.xlsx` papers (`1,028` total with `.xlsx` links):** `9.69%` (if all `34` are clean) to `13.00%` (if all `34` have discrepancies).

---

## Pre-Data Cryptographic Freeze and Control Gates

All code, protocol rules, exclusion manifests, and control tests were hashed into [RUN_MANIFEST.json](RUN_MANIFEST.json) on `2026-12-16T20:50:35Z` before any holdout article was downloaded (`holdout_downloads_prior_to_freeze = 0`).

- **Pre-holdout software validation ([results/control_validation_v2.json](results/control_validation_v2.json)):** `0 / 300` clean synthetic workbooks flagged (`0.0%` FPR), `120 / 120` seeded synthetic anomalies detected (`100%` recall across `D1-D4`), `3 / 3` local real positive controls detected (excluded from holdout), and `0 / 100` clean / `40 / 40` seeded XML checks passed on `battery_v2.0.0` (regression-tested only; no live XML corpus scanned in Arm A1).
- **Release scrubbing note:** Local filesystem paths in [PROTOCOL_v2_FREEZE.md](PROTOCOL_v2_FREEZE.md), [HOLDOUT_PLAN_v2.md](HOLDOUT_PLAN_v2.md), [RUN_MANIFEST.json](RUN_MANIFEST.json), [code/exclusion_firewall_v2.py](code/exclusion_firewall_v2.py), [code/freeze_manifest_v2.py](code/freeze_manifest_v2.py), [code/privacy_gate_v2.py](code/privacy_gate_v2.py), and [tests/test_controls_v2.py](tests/test_controls_v2.py) (plus external positive-control identifiers in the firewall/test files) were scrubbed to portable relative or environment-configured paths for public release, so their post-scrub SHA-256 digests differ from the pre-freeze local digests logged in [RUN_MANIFEST.json](RUN_MANIFEST.json). The core scanner, statistical estimator, report, and summary files remain byte-for-byte identical to the frozen run.

---

## Repository Contents

- [REPORT_V2_SINGLE_KPI.md](REPORT_V2_SINGLE_KPI.md): Full single-KPI report with stratum-by-stratum audit tables (`S1-S6`) and check breakdowns (`D1-D4`).
- [PROTOCOL_v2_FREEZE.md](PROTOCOL_v2_FREEZE.md): Pre-registered `v2` rules, 3-way rubric, scanner specs, and epistemic separation contract.
- [HOLDOUT_PLAN_v2.md](HOLDOUT_PLAN_v2.md): Disjoint sampling design, power calculations, and Horvitz-Thompson inference plan.
- [RUN_MANIFEST.json](RUN_MANIFEST.json): Pre-data UTC freeze timestamp and SHA-256 digests.
- [results/summary.json](results/summary.json): Final machine-readable denominator, audit, KPI, and sensitivity outputs.
- [results/control_validation_v2.json](results/control_validation_v2.json): Pre-freeze synthetic, adversarial, and control test outputs.
- [code/](code/): Frozen deterministic `.xlsx` scanner (`scan_workbook_v2.py`), XML regression battery (`battery_v2.py`), two-phase Horvitz-Thompson + bootstrap estimator (`compute_single_kpi_v2.py`), disjoint holdout runner (`run_holdout_v2.py`), audit packet builder (`build_audit_packets_v2.py`), exclusion firewall (`exclusion_firewall_v2.py`), freeze gate (`freeze_manifest_v2.py`), privacy gate (`privacy_gate_v2.py`), and PMC S3 matcher (`pmc_s3_v2.py`).
- [tests/](tests/): Independent unseen synthetic generator (`generate_unseen_v2_suite.py`) and pre-data validation suite (`test_controls_v2.py`).

### Running the Local Validation Suite

```sh
python3 tests/test_controls_v2.py
```

Running the suite without `OPEN_SCIENCE_CONTROLS_DIR` executes all `300` clean synthetic workbooks, `120` seeded synthetic anomalies, adversarial/telemetry checks, `140` medical XML battery checks, and PMC S3 matching unit tests in memory (`~10-20s`), and writes [results/control_validation_v2.json](results/control_validation_v2.json) locally.

---

## License

Dual-licensed: documentation, protocols, and aggregate data outputs are licensed under **CC-BY-4.0**, and source code and test suites are licensed under the **MIT License**. See [LICENSE](LICENSE).
