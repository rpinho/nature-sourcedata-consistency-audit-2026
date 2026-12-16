# Revised Frozen Protocol (`PROTOCOL_v2_FREEZE.md`) — Cross-Publisher Integrity Census (`v2`)

- **Protocol Status:** **PRE-REGISTERED DESIGN FREEZE (`v2`) — NO NEW `v2` OR HOLDOUT DATA HAVE BEEN TOUCHED.**
- **Date:** `2026-12-16`
- **Governing Basis:** Implements Section 8 of `ADJUDICATION_CENSUS_FINAL.md`, Sections 7–9 of `ADJUDICATION_CENSUS_FINAL_v1_provisional.md`, and `RESPONSE_TO_ADJUDICATION_AGY.md` (internal `v1` adjudication records).
- **Firewall Rule:** All `v1` census snapshots (`nature_sourcedata_census_2026` and `lane2..lane5`) remain permanently frozen/read-only. Neither `v1` calibration cases (`68` workbook papers, `30` medical papers) nor the `850` retained flagged workbooks nor the `398`/`483` Lane 3 exploratory S3 files may enter any `v2` prevalence estimate.

---

## 1. Pre-Specified Endpoint, Outcome Rubric & Epistemic Separation

### 1.1 Single Primary Endpoint
- **Primary Unit & Endpoint:** Paper-level share of eligible, retrievable articles containing at least one **`CONFIRMED_DISCREPANCY`** (verified displayed reporting inconsistency between printed values, column/row headings, units, test statistics, or intervals within the article or its public source-data workbooks).
- **Mandatory Separation of Quantities:** Every `v2` report must publish four distinct quantities cleanly separated in dedicated sections and never merged:
  1. **Raw Scanner Alert Rate:** Uncalibrated deterministic trigger share under documented code version (`v2`) and limits.
  2. **Trigger Precision (`E1` / PPV):** Share of flagged papers (or triggers) whose scanner alert is `CONFIRMED_DISCREPANCY`, audited across **all flagged hits on the paper** (eliminating `v1`'s `first_hit` truncation).
  3. **Estimated Scanner Sensitivity:** Share of confirmed discrepancies detected by the `v2` scanner, estimated strictly via the audited unflagged stratum in [HOLDOUT_PLAN_v2.md](HOLDOUT_PLAN_v2.md).
  4. **Design-Unbiased Population Prevalence (`E2_full` via Two-Phase Horvitz–Thompson):** Weighted combination of flagged and unflagged probability strata across a strictly defined retrieval universe.
- **Strict Quarantine of `E3` Incidental Logs:** Any discrepancy spotted manually outside the scanner's trigger universe (and outside the fixed-time unflagged skim protocol) is logged separately as `E3_INCIDENTAL` for future `v3` engineering only and **never** added to `v2` PPV, sensitivity, or prevalence numerators.
- **No Analytical-Error or Intent Claims:** Unless code/raw trial data show a conclusion changed, all `v2` classifications grade displayed consistency only, never underlying analytical correctness or author intent.

### 1.2 Written Three-Way Adjudication Rubric

Every reviewed paper (and every hit within it) receives one pre-registered classification against raw `.xlsx` cells/formulas/captions or live JATS XML/Methods text:

| Outcome | Exact Criteria |
|---|---|
| **`CONFIRMED_DISCREPANCY`** | Direct contradiction visible in displayed data/labels/units/intervals without unverified assumptions: (a) distinct experimental conditions, densities, timepoints, or substrates sharing `>= 8` (`>= 12` constant-scaled/offset) non-trivial values or exact `ROUND_HALF_UP` concatenated copies contradicted by Methods/captions; (b) incompatible unit labels on identical measurements where geometry/cross-sheet scale disproves `factor=1`; (c) summary mean matching a single replicate across replicates; (d) `k > N`, wrong integer-% summation (`> 1` pp beyond double-rounding and missing-subset bounds), reversed CI (`L > U`), point estimate outside stated symmetric asymptotic CI, or test statistic vs `p`-value inversion not explained by rounding, `df` swap, or multiplicity; OR (e) internal table-to-table contradiction (e.g., identical subgroup comparison printed with opposite CI sign elsewhere in the same paper). Record separately whether a unit/header label error has low or material impact on plotted magnitudes. |
| **`UNRESOLVED`** | Arithmetic or statistical mismatch that plausibly admits an undocumented legitimate explanation requiring original author records or proprietary code: (a) listed bins falling short of printed totals where an unprinted category (e.g., insertions) is referenced in text without counts; (b) apparent weighted/pooled summary averages without published weights; (c) regression/GLM, overlap-weighted, or bootstrap (`>= 200` resamples) rate-difference CIs diverging from crude Wald intervals; (d) single-channel export or multi-block boundary ambiguity lacking sub-headers. |
| **`BENIGN_OR_EXPLAINED`** | Trigger completely explained by layout, shared baseline controls under consistent experiment numbers, stacked-panel header shift, domain software identities, normalization/unit formulas, or explicitly noted subgroup/missing denominators. Table-header vs ITT-population mismatches where **100% of body cells fit stated Methods ITT counts** are graded `BENIGN_OR_EXPLAINED` for body arithmetic alongside a mandatory non-arithmetic `header_labelling_conflict` boolean tag. |

---

## 2. Spreadsheet Scanner `v2` Specification (`code/scan_workbook_v2.py`)

`scan_workbook_v2.py` introduces a fresh version identifier (never reusing `v1` hashes) incorporating all fixes identified during adjudication:

1. **Physical Contiguity Enforcement (`D1`, `D3`):**
   - `D1` contiguous runs require consecutive physical worksheet row indices (`r == prev_r + 1`) across non-empty, non-formula matching cells.
   - `D3` contiguous runs require consecutive aligned row offsets (`o == prev_o + 1`) within each local segmented panel block.
2. **Stacked-Panel Local Segmentation (`extract_columns_segmented`):**
   - Partition columns dynamically whenever a worksheet contains internal non-numeric text sub-headers, summary/formula separator rows (`Total`, `Sum`, `Mean`, formula rows), or block-wide blank rows (`>= 2` empty cols across panel width).
   - Assign a strictly **panel-local `data_start_row`** and **panel-local forward-filled headers** (explicitly preserving calendar/year headers `1900–2100` in header propagation rather than leaking top-of-sheet headers into lower sub-panels).
3. **Variable-Identity Matching & Missing Paths Implemented:**
   - **`D3` Token-Set & Unit-Synonym Matching:** Normalize column titles using token-set + unit synonym canonicalization (e.g., normalizing percentage phrasings and minor word reordering) so identical series in shifted panels are compared against true variable identities.
   - **Horizontal `D1` & Arbitrary Shifted `D3`:** Implement and benchmark both row-wise series scanning (`horizontal D1`) and arbitrary contiguous subsequence matching (`shifted D3`), each explicitly listed in `FREEZE v1` but omitted in `v1` code.
   - **Real-World Guardrails:** Minimum variance/scale guard (`D2` ratio noise floor above `1e-6`), sparse single-cell matrix exclusion (`> 50%` exact `0` entries excluded from `D1/D2/D3`), boxplot summary-stat exclusions (`Min/Q1/Median/Q3/Max`), index/time column guards, and `AVG` exact-token boundary guards in `D4`.
4. **Retain All Hits & Complete Per-Workbook Cap/Truncation Telemetry:**
   - Remove silent `[:25]` / `[:20]` hit dropping or cap silently; keep **all hits** up to an explicitly logged upper guardrail (e.g., `200` hits/check) and log `hits_truncated`.
   - Every scanned workbook JSONL record MUST include mandatory fields: `max_row_seen`, `max_col_seen`, `eligible_series_seen`, `truncated_rows` (`> 5,000`), `truncated_cols` (`> 200`), `truncated_series` (`> 150`), `d3_dropped_high_freq_vals` (`> 30` occurrences), `zero_series_reason` (`no_numeric`, `all_formulas`, `all_monotonic`, `all_integer_sparse`, `>50pct_zero_matrix`), and `scanner_version`.

---

## 3. Medical & XML Scanner `v2` Specification (`src/battery_v2.py`)

1. **Structural Parser Fixes:**
   - Handle `<table-wrap>` elements lacking `<table>` (graphic-only tables) gracefully without `KeyError: 'col_headers'`, logging `wrapper_type = "graphic_only"`.
   - Iterate and parse **all `<tbody>` sections** (fixing the `8` *NEJM* wrappers skipping `124` rows) and **all `<table>` elements** per `<table-wrap>`.
   - Maintain a full 2D `(row, col)` occupancy grid across `<thead>` `rowspan`/`colspan` cells and parse explicit inline sub-denominator rows (`n = ...` inside `<tbody>` section headers) directly before checking column-header `%`.
2. **Pre-Registered High-Precision Core (Frozen Before Data):**
   - Lock Core definition in code and protocol hash prior to ingestion: **`CORE_v2 = {M1, M2, M3_inline, M4}`**, with **`M3_header`** strictly segregated into a non-core diagnostic stratum (`DIAG_M3_HEADER`) and never blended post-hoc.
3. **Coverage & Method-Reconstruction Telemetry:**
   - Log both **`evaluate_m4` actual calls** AND **`broad_ci_candidates`** per article/family so CI-header gate bypass differences (*Lancet* vs *BMJ* vs *NEJM* vs *JAMA*) are measured explicitly.
   - Record the exact statistical reconstruction (`Wald`, `Newcombe_Wilson`, `Clopper_Pearson`, `Fisher_exact`, `Pearson_chi2`) and automatically label any comparison in a table/row mentioning GLMs, Cox, GEE, propensity/overlap weighting, or bootstrap (`>= 100` resamples) as `method_coupled = true` (requiring `UNRESOLVED` under Section 1.2 unless internally self-contradictory across bounds or identical sibling tables).

---

## 4. Synthetic Fixtures, Unseen-Control Firewall & Multi-Route Retrieval

1. **Independent Unseen Synthetic Generator:** Build `tests/generate_unseen_v2_suite.py` from independent layout/parser specifications **not authored by tuning on `v1` calibration failures**, covering: stacked panels, merged headings, formula/blank/NA gaps, horizontal series, multi-`<tbody>`, graphic-only `<table-wrap>`, and shared controls. Synthetic controls are reported strictly as deterministic **regression tests**, never real-world FPR or sensitivity.
2. **Cryptographic Control & `v1` Exclusion Firewall:** Build `exclusion_manifest_v2.json` containing every DOI, PMCID, PMID, and workbook SHA-256 from all `v1` cohorts (`3,198 + 2,200 + 2,100 + 2,000 + 2,308` sampled articles, `12,482+` workbook hashes, `3` real regression controls, `850` retained flagged workbooks, `398`/`483` Lane 3 S3 exploratory objects, and `v1` targeted high-cite supplements). Enforce automatic pre-fetch exclusion by both article ID and post-download file hash.
3. **Explicit Multi-Route Retrieval & Durable Manifests:**
   - Named routes per lane: `pmc_s3_listobjectsv2` (enumerating `{PMCID}.*` prefixes and matching `<media>` basenames directly inside the **same version's XML**), `ncbi_efetch`, `europe_pmc_xml`, `publisher_oa_html`. External repositories (`zenodo`, `figshare`, `osf`, `dryad`) are audited in a dedicated repository route and **never** merged into PMC package denominators.
   - Log a durable outcome row for **100% of sampled records** (`ok`, `no_body`, `no_table`, `not_in_s3`, `size_skip`, `http_403_404`, `parse_err`, `not_retrievable`). Missing/unretrievable files remain `not_retrievable` (never clean) and enter worst/best-case missingness sensitivity bounds.
   - Archive raw compressed `.xlsx` and XML files **privately for 100% of flagged papers AND 100% of audited unflagged papers**, along with verbatim publisher article-type metadata (`Research Article` vs `News`/`Comment`/`Letter`) and verbatim linked PubMed/Crossref correction texts.

---

## 5. Privacy, Release Rules & Pre-Data Cryptographic Freeze Gate

1. **Aggregates-Only External Artifacts:** Shareable reports and JSON summaries contain **aggregates only**: zero row-level JSONLs, zero unsalted `sha256(doi)` or DOI-derived filenames, zero PMCID maps in code, zero verbatim statistical/test quotes, and zero control author names. All private record IDs use HMAC-SHA256 with a local secret key stored solely outside shareable directories.
2. **Small-Cell Suppression Rule:** Any stratum, journal, year, or tier cell with **`n < 10`** contributing papers (such as flagship *JAMA* `n = 2` in `v1`) is automatically suppressed or pooled into its parent family/stratum. Coarsened example descriptions remain at check × journal granularity at most.
3. **Pre-Data Cryptographic Freeze Gate (Mandatory Before Any Fetch):**
   - Step 1: Finalize `PROTOCOL_v2_FREEZE.md`, `HOLDOUT_PLAN_v2.md`, `scan_workbook_v2.py`, `battery_v2.py`, and `exclusion_manifest_v2.json`.
   - Step 2: Record immutable UTC timestamps and SHA-256 digests of every protocol, code, and exclusion file into `v2_freeze_manifest.json` (`0` real holdout downloads allowed beforehand).
   - Step 3: Lock all rule/core definitions permanently for the duration of the `v2` holdout run. Any post-freeze discovery enters a separate `v3` backlog and never alters `v2` outcomes or tests.
