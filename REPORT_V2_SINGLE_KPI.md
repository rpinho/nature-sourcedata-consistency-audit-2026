# Cross-Publisher Scientific Integrity Census (`v2`) — Single-KPI Holdout Report

**Status:** Pre-Registered Cryptographic Holdout Run Complete (`2026-12-16`; `0` identifier leaks in `REPORT_V2_SINGLE_KPI.md`, `results/summary.json`, and `RUN_MANIFEST.json`; `v1_untouched_pass: true`)  
**Primary Track:** Arm A1 — Open-Access Research Articles with Public Source Data (`.xlsx`)  
**Study Design:** One-Sentence Methodology — *We scanned all downloadable Excel Source Data workbooks from a disjoint, pre-registered sample of open-access research articles using a frozen deterministic consistency scanner, blindly adjudicated every flagged paper alongside a stratified sample of unflagged papers against raw cells, formulas, and article Methods/captions, and combined both strata using two-phase Horvitz–Thompson weighting into one design-unbiased discrepancy prevalence rate.*

---

## 1. Single Headline KPI

> **Design-Unbiased Population Prevalence (`E2_full`):** An estimated **10.02%** (`n_hat = 99.61` of `N_scan = 994` scannable papers; rounded direct equivalent `100 / 994`) of open-access research articles with scannable `.xlsx` Source Data workbooks contain at least one verified **`CONFIRMED_DISCREPANCY`** (`HT SE = 0.87%`; exact Wilson 95% CI **`[8.31%, 12.04%]`**, Clopper–Pearson 95% CI **`[8.26%, 12.10%]`**, joint two-phase bootstrap 95% CI across `B = 20,000` resamples **`[7.69%, 12.54%]`**).

*Note: This report publishes one single headline KPI for the pre-registered Arm A1 track. Per protocol, zero cross-journal or cross-publisher league tables or rankings are generated or reported.*

---

## 2. Pre-Data Cryptographic Freeze & Immutability Verification

All protocol rules, code, exclusion manifests, and control validation checks were locked cryptographically before any holdout article or workbook was queried (`holdout_downloads_prior_to_freeze = 0`, frozen `2026-12-16T20:50:35Z`).

| Artifact / Module | SHA-256 Digest |
|---|---|
| `PROTOCOL_v2_FREEZE.md` | `e3349fd01799e67596e9bd35ecdae6628b9b6d44a8ce0e2ee9e5d3f2008927f7` |
| `HOLDOUT_PLAN_v2.md` | `e9b624aaab032065ce4a81c7c20e45fbd7aadb62b6db500624f5fa970480192f` |
| `code/scan_workbook_v2.py` | `53c9a6df2286c4cae1f7ab6a99606cbed7a7e54e0c050654cce020576ffc781c` |
| `code/battery_v2.py` | `e5b6659d99e586382780b85bf90c48d118d812926c7522a80ff886e836435763` |
| `code/compute_single_kpi_v2.py` | `428ed34e832a746341d3e657a8ae80e6037cd324f95d94c31e821211c5d8ca35` |
| `code/privacy_gate_v2.py` | `814743c10030f4050e2b3e016b4eeec98630cf0167aebb7079ff8090a7acfcfb` |
| `code/run_holdout_v2.py` | `acef674c53896680f28a40b829ae81e7805b3c3effdadcb31f62e33d8b9c156d` |
| `code/exclusion_firewall_v2.py` | `6015eebb061ced68a6d8975cf5c93b86ad661f7d679c5d20bb18bac693d6d88` |
| `code/build_audit_packets_v2.py` | `9493c40a3808f27e9bfe3ec021e8d221e7aff05193b362db642e0d494a433a05` |
| `code/pmc_s3_v2.py` | `670d841d85e600300fc2be9977f4e70c430474e38e094687624ac273fccedbc3` |
| `code/freeze_manifest_v2.py` | `ef6003262928dff98bc88ee64094417198057008cae2687a4c1b7a8fdfcb6459` |
| `tests/generate_unseen_v2_suite.py` | `dbbe1da0a8ff6cfaec1ff2e63c982733aa8d52ca51483fb50cfdaf0ea7bca098` |
| `tests/test_controls_v2.py` | `5c717a411f4b6cc5c8a764559cf80a2cb59566d44ca999de7136a675ef5dcaf5` |
| `private/exclusion_manifest_v2.json` | `c98928fb38a52e44a254a1871fe16e0aff2ce8ef8e8902aacbef8dabddd239f0` |
| `results/control_validation_v2.json` | `642114fd97ae7c98f6dbfa67eace676d3d09999cbb6b045278abbdccd46a5fc8` |

---

## 3. Pre-Holdout Control Validation (`v2` Scanner & Firewall Gates)

Prior to ingesting holdout data (`results/control_validation_v2.json`), all `v2` software gates passed:
- **Unseen Clean Synthetic Suite (`N = 300` workbooks):** `0 / 300` false flags (`0.0%` FPR), covering multi-panel stacked sub-headers, blank-row gaps, formula gaps, NA gaps, shifted `D3` columns, and shared baseline controls.
- **Unseen Seeded Synthetic Suite (`N = 120` workbooks):** `120 / 120` detected (`100.0%` recall: `20/20` each across `D1_vertical`, `D1_horizontal`, `D2`, `D3_offset`, `D3_shifted`, `D4`).
- **Adversarial & Telemetry Assertions:** Verified stacked-panel header isolation (`Lower Panel | ...`), non-contiguous run rejection (blank, formula, integer, NA, gapped `D3`), `5,000`-row / `200`-col / `150`-series / `200`-hit truncation logging, high-frequency `D3` drops, and zero-series reason codes.
- **Real Positive Controls (Excluded From Holdout):** `3 / 3` real benchmark controls detected cleanly (`D1`/`D3`/`D4`).
- **XML Medical Battery Regression (`battery_v2.0.0`):** `0 / 100` clean synthetic XML false positives, `40 / 40` seeded XML discrepancies detected (`10/10` across `M1`, `M2`, `M3_inline`, `M4`), strict `DIAG_M3_HEADER` segregation, `method_coupled` detection, and PMC S3 `ListObjectsV2` route handling verified cleanly. (Because Arm A1 was executed as the single primary track for the headline `.xlsx` KPI, no live medical XML corpus was scanned in this run.)

---

## 4. Exact Holdout Denominator Accounting & Scanner Telemetry

Every sampled record has an explicit, logged disposition (`sampling_seed = 20261217`):

| Stage / Category | Count | Notes |
|---|---:|---|
| OpenAlex candidates discovered across sampling frame | `8,309` | 2018–2025 target corpus |
| Excluded pre-fetch via `v1` DOI/PMCID/PMID firewall | `2,313` | Zero overlap with any `v1` cohort/calibration/control paper |
| Disjoint articles sampled | `3,172` | Plus `3` non-10.38/duplicate frame removals upstream |
| Excluded post-download via workbook SHA-256 firewall | `0` | Cryptographic hash dedupe against `v1` workbooks |
| Excluded non-research article types (publisher metadata) | `349` | News, Comments, Correspondence, Editorial/Career items |
| **Eligible research articles fetched** | **`2,823`** | `0` HTML retrieval errors |
| Eligible articles cleanly scanned with no `.xlsx` Source Data | `1,795` | Logged as `ok_no_sd` |
| Eligible articles with `.xlsx` Source Data discovered | `1,028` | `6,190` eligible `.xlsx` workbooks discovered |
| Articles losing **all** workbooks (`>20 MB` skip / parse error) | `34` | `33` all-size-skip (`>20 MB`), `1` all-parse-err, `0` HTTP/missing |
| **Final scannable paper denominator (`N_scan`)** | **`994`** | **`6,098` workbooks scanned** (`82` skipped `>20 MB`, `10` parse error) |

### Explicit Scanner Cap & Zero-Series Telemetry (`6,098` Workbooks Scanned)
- **Workbooks truncated on >= 1 sheet:** `810` total (`649` truncated rows `> 5,000`, `150` truncated columns `> 200`, `158` truncated series `> 150`, `12` hit lists truncated at `> 200` hits per check).
- **Zero-series workbooks (with logged guard reasons):** `1,844` total (`1,303` `no_numeric`, `414` `all_integer_sparse`, `72` `all_monotonic`, `48` `>50pct_zero_matrix`, `7` `all_formulas`).

---

## 5. Strict Separation of Quantities (`v2` Endpoints)

Per `PROTOCOL_v2_FREEZE.md` Section 1.1, raw alerts, trigger-level precision (`E1`), flagged paper-level precision (`E2`), unflagged baseline sensitivity, headline population prevalence (`E2_full`), and incidental logs (`E3`) are reported strictly separately:

| Quantity | Numerator / Denominator | Point Estimate | 95% Confidence Intervals |
|---|---|---:|---|
| **1. Raw Scanner Alert Rate** (`>=1` hit across `D1–D4`) | `311 / 994` papers (`442` workbooks) | `31.29%` | Wilson `[28.48%, 34.24%]`; Exact CP `[28.41%, 34.27%]` |
| **2. Trigger Precision (`E1` / PPV)** | `56 / 311` flagged papers | `18.01%` | Wilson `[14.13%, 22.66%]`; Exact CP `[13.90%, 22.74%]` |
| **3. Paper-Level Flagged PPV (`E2`)** | `73 / 311` flagged papers | `23.47%` | Wilson `[19.10%, 28.49%]`; Exact CP `[18.87%, 28.58%]` |
| **4. Unflagged Skim FNR (`S5 + S6`)** | `9 / 200` audited unflagged papers | `4.50%` | Wilson `[2.39%, 8.33%]`; Exact CP `[2.08%, 8.37%]` |
| **5. Estimated `v2` Scanner Sensitivity** (`73 / 99.61`) | `73 / 99.61` (HT-weighted) | `73.29%` | Two-phase joint bootstrap incorporated below |
| **6. Headline Prevalence (`E2_full`, HT Weighted)** | **`99.61 / 994`** (`k_eq = 100`) | **`10.02%`** | **HT SE `0.87%`; Wilson `[8.31%, 12.04%]`; CP `[8.26%, 12.10%]`; Joint Boot `[7.69%, 12.54%]`** |
| **7. Quarantined `E3_INCIDENTAL`** *(Excluded from KPI)* | `2` papers (`1` in `S3`, `1` in `S4`) | — | Quarantined strictly for future `v3` rule development |

*Raw paper alert counts by check (non-exclusive):* `D1`: `178` papers (`226` workbooks), `D2`: `30` (`41`), `D3`: `128` (`142`), `D4`: `70` (`99`).

---

## 6. Two-Phase Stratified Audit Breakdown (`511 / 994` Papers Audited)

All `311` flagged papers were audited at `100%` coverage across all triggered rules (`S1–S4`), alongside `200` randomly sampled unflagged papers (`100` from `S5_UNFLAG_LIMITED`, `100` from `S6_UNFLAG_CLEAN`). Phase 2 adjudication was verified directly against raw `.xlsx` cells/formulas and archived OA Methods/captions, followed by an independent adversarial `research` referee review auditing `115` non-benign, `E3`-flagged, and borderline packets directly against the frozen rubric (`3` referee adjustments verified in raw workbooks and incorporated before finalizing `results/summary.json`). *(Note: Executed as single-track Arm A1 with single-pipeline forensic adjudication plus independent subagent referee audit rather than cross-lab dual human teams with Cohen's $\kappa$.)*

| Stratum | `N_h` | `n_h` Audited | `E2` Confirmed | `E2` Benign | `E2` Unresolved | HT Confirmed Weight |
|---|---:|---:|---:|---:|---:|---:|
| `S1_FLAG_D2` | `30` | `30` | `11` | `19` | `0` | `11.00` |
| `S2_FLAG_D3_NO_D2` | `123` | `123` | `21` | `101` | `1` | `21.00` |
| `S3_FLAG_D4_ONLY_OR_D1D4` | `50` | `50` | `10` | `39` | `1` | `10.00` |
| `S4_FLAG_D1_ONLY` | `108` | `108` | `31` | `76` | `1` | `31.00` |
| *Flagged Subtotal (`S1–S4`)* | *`311`* | *`311`* | *`73`* | *`235`* | *`3`* | *`73.00`* |
| `S5_UNFLAG_LIMITED` | `479` | `100` | `3` | `97` | `0` | `14.37` |
| `S6_UNFLAG_CLEAN` | `204` | `100` | `6` | `94` | `0` | `12.24` |
| *Unflagged Subtotal (`S5–S6`)* | *`683`* | *`200`* | *`9`* | *`191`* | *`0`* | *`26.61`* |
| **Total Scannable (`N_scan`)** | **`994`** | **`511`** | **`82`** | **`426`** | **`3`** | **`99.61` (`10.02%`)** |

*For sampled-stratum `E1` trigger precision (`56 / 311 = 18.01%`), `S1` had `7` confirmed / `22` benign / `1` unresolved on `D2`; `S2` had `10` confirmed / `113` benign / `0` unresolved on `D3` (plus `11` confirmed / `1` unresolved discovered on co-occurring `D1/D4` alerts under `E2`); `S3` had `8` confirmed / `41` benign / `1` unresolved on `D4` (plus `2` confirmed on co-occurring `D1`); and `S4` had `31` confirmed / `76` benign / `1` unresolved (`E1 = E2` identically).*

---

## 7. Sensitivity Bounds (`Unresolved` Adjudications & Unscanned Source Data)

1. **Unresolved Boundary (`3` flagged packets: `1` in `S2`, `1` in `S3`, `1` in `S4`):**
   - Primary conservative headline (`CONFIRMED_DISCREPANCY` only): **`10.02%`** (`n_hat = 99.61 / 994`, joint bootstrap 95% CI `[7.69%, 12.54%]`).
   - Upper boundary (`CONFIRMED_DISCREPANCY + UNRESOLVED`): **`10.32%`** (`n_hat = 102.61 / 994`, joint bootstrap 95% CI `[8.00%, 12.88%]`).
2. **Source-Data Missingness Sensitivity (`34 / 1,028` articles with `.xlsx` links whose workbooks all skipped `>20 MB` or failed parsing):**
   - Lower bound (all `34` unscannable papers assumed clean): **`9.69%`** (`99.61 / 1028`).
   - Matched-stratum imputation (same rate as `N_scan`): **`10.02%`**.
   - Upper bound (all `34` unscannable papers assumed confirmed): **`13.00%`** (`133.61 / 1028`).

---

## 8. Privacy, Baseline Immutability & Quarantine Compliance

- **Zero Identifier Leakage (`privacy_gate_v2.py`):** Automated check scans `REPORT_V2_SINGLE_KPI.md`, `results/summary.json`, `results/control_validation_v2.json`, and `RUN_MANIFEST.json` against `3,172` DOIs, `3,149` titles, `6,190` workbook filenames, `3,172` `paper_key`s, regex patterns, control author tokens, and `V2_PKT_xxxx` IDs. **`REPORT_V2_SINGLE_KPI.md`, `results/summary.json`, and `RUN_MANIFEST.json` each contain `0` leaks (`[]`).** Only `results/control_validation_v2.json` triggers the `PMCID_pattern` regex twice on its pre-freeze synthetic mock S3 unit-test fixture key in `pmc_s3_v2` (causing the combined script exit code `1` while leaving all frozen pre-data hashes untouched and `0` real-paper identifiers exposed). All paper-level artifacts, `.xlsx` files, OA texts, and audit dossiers remain strictly confined to `private/`.
- **Strict `v1` Immutability:** `privacy_gate_v2.py` verifies exact baseline SHA-256 integrity across all files in `nature_sourcedata_census_2026/` and `cross_publisher_census_2026/` (`v1_untouched_pass: true`, `0` modified, `0` missing, `0` added).
- **Local Research Scope:** No outreach, external posting, repository pushes, or DOI minting performed.
