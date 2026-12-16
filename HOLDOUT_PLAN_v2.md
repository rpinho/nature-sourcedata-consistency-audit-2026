# Unseen Holdout & Power Plan (`HOLDOUT_PLAN_v2.md`) — Cross-Publisher Integrity Census (`v2`)

- **Status:** **PRE-REGISTERED STATISTICAL DESIGN — NO HOLDOUT DATA SAMPLED OR TOUCHED.**
- **Date:** `2026-12-16`
- **Prerequisite:** Executed strictly under the frozen scanner, parser, exclusion firewall, and 3-way adjudication contract in [PROTOCOL_v2_FREEZE.md](PROTOCOL_v2_FREEZE.md).
- **Zero Contamination Firewall:** Every candidate work must clear `exclusion_manifest_v2.json` by DOI, PMCID, PMID, and SHA-256 file hash — excluding all `v1` sampled cohorts, the `850` retained flagged workbooks, the `3` real regression controls, the `398`/`483` Lane 3 exploratory S3 objects, and `v1` targeted high-citation supplements (`105` Lane 5 + `671` Lane 3).

---

## 1. Fresh Stratified Holdout Arms (Mutually Exclusive of `v1`)

1. **Arm A — Open-Access Spreadsheet Comparison (Two-Phase Design):**
   - **Arm A1 (*Nature* Portfolio `Source Data`):** Stratified fresh random draw across the same `8` journals (`2018–2025`), targeting **`N_scan = 1,000` scannable `.xlsx` papers** (~`3,100–3,300` OA research articles queried, excluding non-research formats via captured publisher-side article-type metadata).
   - **Arm A2 (*eLife* / *PLOS*):** Stratified fresh random draw across *eLife*, *PLOS Biology*, and *PLOS Medicine* (`2018–2025`), targeting **`N_scan = 1,000` scannable `.xlsx` papers** (~`2,200–2,300` OA articles queried).
   - **Arm A3 (*Science* Family & *PNAS* S3 Amendment — Exploratory Feasibility Holdout):** Stratified fresh sample of OA PMC-listed articles using documented `pmc-oa-opendata` `ListObjectsV2` same-version XML `<media>` matching (`N_queried = 2,000` disjoint from `v1`, expected ~`130–145` S3-matched `.xlsx` papers; analyzed conditionally on S3 deposit coverage alongside *Cell Press* S3 `.xlsx` as a deposit-route amendment, never equated to full publisher `Source Data` without deposit weights).
2. **Arm B — Premier Medical High-Precision Core & XML Holdout (`9` Journals, `4` Families):**
   - Fresh random sample across *BMJ*, *JAMA* family (*JAMA*, *JAMA Internal Medicine*, *JAMA Oncology*), *Lancet* family (*The Lancet*, *Lancet Oncology*, *Lancet Infectious Diseases*, *Lancet Neurology*), and *NEJM* (`2018–2025`), excluding all `2,308` `v1` records, targeting **`N_scan = 2,500–3,000` valid full-text JATS XMLs** evaluated with repaired `battery_v2.py` under the frozen Core (`M1`, `M2`, `M3_inline`, `M4`).
   - *(Separate `v1` Non-Re-Verified Audit Queue: Independent dual-reviewer verification of the `6` `v1` *Cell Press* XML cases and `4` `v1` *Science* XML cases will be logged as a `v1` addendum only and never combined with fresh `v2` holdout counts.)*

---

## 2. Two-Phase Probability Sampling & Sensitivity Estimation

To eliminate `v1`'s overlapping check-inclusion bias and unmeasured false-negative rate, **Phase 2 auditing assigns every Phase 1 paper to a single mutually exclusive primary stratum** (unique inclusion probability $\pi_h \in (0, 1]$, zero multiple-counting):

### 2.1 Mutually Exclusive Phase 2 Strata

- **Spreadsheet Arms (`A1`, `A2`):**
  1. `S1_FLAG_D2`: Any paper triggering `D2` (`v2`).
  2. `S2_FLAG_D3_NO_D2`: Remaining flagged papers triggering `D3` (without `D2`).
  3. `S3_FLAG_D4_ONLY_OR_D1D4`: Remaining flagged papers triggering `D4` (without `D2/D3`).
  4. `S4_FLAG_D1_ONLY`: Papers triggering `D1` only.
  5. `S5_UNFLAG_LIMITED`: Unflagged papers with row/column/series truncation or `0` eligible series (audited to quantify truncation blind spots).
  6. `S6_UNFLAG_CLEAN`: Remaining unflagged papers (`15`-minute standardized manual skim).
- **Medical Arm (`B`):**
  1. `M_CORE`: All papers triggering frozen `CORE_v2` (`M1`, `M2`, `M3_inline`, `M4`).
  2. `M_HDR_ONLY`: Stratified sample of papers triggering `DIAG_M3_HEADER` only.
  3. `M_UNFLAG`: Stratified sample of unflagged articles (`15`-minute standardized table/prose skim).

**Allocation:** Audit **`100%` of flagged Core / spreadsheet flagged papers** ($\pi_h = 1.00$, capped only by pre-registered proportional SRS if alerts exceed `350`/arm) plus **`n_unflagged = 200` unflagged papers per arm** (`100` from `S5_UNFLAG_LIMITED` + `100` from `S6_UNFLAG_CLEAN` when present, or proportional SRS in Medical `M_UNFLAG`), plus up to `125` `M_HDR_ONLY` papers in Medical.

---

## 3. Pre-Registered Power & Sample-Size Justification

Using closed-form two-phase Horvitz–Thompson variance and exact binomial two-sided power ($\alpha = 0.05$):

1. **Within-Arm Prevalence Precision Target (`<= ±3.0` percentage points half-width):**
   - **Spreadsheet Arms (`N_scan = 1,000`, `100%` flagged ~`280` reviewed + `n_unflagged = 200` reviewed):** Under `v1`-calibrated expectations (`r_flag ~ 28%`, `PPV ~ 18%`, unflagged `FNR = 0.5%–1.0%`), overall prevalence (~`5.4%–5.8%`) is estimated with two-sided 95% CI half-width **`±1.52 pp` to `±1.67 pp`** (`±1.58–1.77 pp` even at `n_unflagged = 150`), well inside `±3.0 pp`. If `0/200` unflagged papers show discrepancies, the exact Clopper–Pearson 95% upper bound on unflagged FNR is **`1.83%`** (`2.43%` at `0/150`).
   - **Medical Arm (`N_scan = 2,500–3,000` XMLs, `100%` core ~`65–75` + `M_HDR_ONLY` + `n_unflagged = 200`):** Achieves two-sided 95% CI half-width **`±1.07 pp` to `±1.10 pp`** around ~`3.06%`.
2. **Two-Arm Contrast Power (`α = 0.05`, Two-Sided):**
   - **Spreadsheet Arm A1 vs Arm A2 (`N_scan = 1,000`/arm, effective `n ≈ 450–500` after design/adjustment weights):** **`89.9%` power** to detect `6.0%` vs `2.0%` (`82.4%` at effective `n = 400`) and **`91.0%` power** to detect `8.0%` vs `3.0%`.
   - **Medical High-Volume Family Contrasts (*BMJ* vs *Lancet* vs *JAMA*):** At `n >= 800` valid XMLs per family, achieves **`90.5%` power** to detect `2.0%` vs `5.0%`. Flagged-core trigger PPV comparisons (`n = 60` vs `n = 60` core flags) have **`87.6%` power** for `85%` vs `60%`.
3. **Explicit Underpowered-Stratum Guardrail (*NEJM* & Small Cells):**
   - After excluding `v1`'s `277` *NEJM* OA articles, remaining `2018–2025` OA research inventory in *NEJM* is naturally bounded (~`300–500` articles). Even `n = 300–500` vs `n = 2,000` pooled others carries only **`30.4%–52.1%` power** for a `1.1%` vs `2.6%` core difference.
   - **Pre-Registered Rule:** **Do NOT test a superiority ranking hypothesis for *NEJM*** under bounded OA volume. Report *NEJM* descriptively with exact Clopper–Pearson 95% CIs (testing only equivalence/non-superiority within a pre-specified `±2.5 pp` margin or deferring cross-publisher ranking until non-OA/expanded multi-year corpora achieve `>= 80%` power). Suppress/pool any stratum cell with `n < 10`.

---

## 4. Blinded Dual-Reviewer Protocol & Pre-Registered Statistical Inference

1. **Two-Stage Blinded Review Protocol:**
   - Export anonymized review bundles (`Review Packet v2`) stripping journal titles, DOIs, author names, publisher XML CSS, and source URLs. Mix flagged and unflagged packets in randomized order.
   - Assign **two independent reviewers per packet**, at least one from an outside harness/team, blind to lane/journal/publisher and initially blind to flagged status.
   - **Stage 1 (Unflagged Timed Skim):** Both reviewers audit all packets via the `15`-minute checklist (`N2/N36`-style scaling/unit mismatches, duplicated panels, total/CI/percentage checks) before seeing automated hits, recording any discrepancy independently.
   - **Stage 2 (Unseal Trigger Coordinates):** Automated `v2` hit coordinates are unsealed only for flagged packets so reviewers verify every automated trigger (`all hits`, zero `first_hit` truncation).
   - **Tie-Breaking:** A **third independent raw-cell adjudicator** resolves all disagreements using direct cell/formula/XML/caption verification. Report inter-rater reliability (Cohen's $\kappa$).
2. **Pre-Registered Primary & Sensitivity Estimators (Locked Before Unblinding):**
   - **Primary Estimator:** Stratified Horvitz–Thompson population prevalence per arm, $\hat{p}_{\text{HT}} = \frac{1}{N} \sum_{h} \frac{N_h}{n_h} \sum_{i \in S_h} y_i$, with finite-population stratified variance and exact/stratified-percentile intervals respecting `0`-count strata (never applying prior-dominated Beta smoothing to an unadjusted point estimate).
   - **Primary Cross-Arm Test:** Report BOTH (i) unadjusted weighted risk difference & Wald/permutation `p` AND (ii) **pre-registered design-weighted multivariable logistic/binomial regression** adjusting for research discipline (`physical/materials/energy` vs `biomedical/clinical`), publication year (`2018–2025`), workbook bundling structure (single-paper bundle vs per-figure workbooks), and screening opportunity (`log(1 + eligible_series)` or `log(1 + evaluate_m4_calls)`).
   - **Missingness Sensitivity Bounds:** Report explicit Lee-type / deterministic bounds treating `not_retrievable` and `truncated_unscanned` records under both best-case (`0%`) and matched-stratum imputation.

---

## 5. Stopping, Anti-Tuning & Leakage Safeguards

- **Hard Freeze After Draw:** Once `exclusion_manifest_v2.json` clears and Phase 1 begins, **zero changes** may be made to `scan_workbook_v2.py`, `battery_v2.py`, `CORE_v2`, stratum definitions, or the 3-way rubric.
- **No Optional Stopping / Peeking:** Sample sizes (`N_scan`, `n_unflagged`) are fixed in advance; unblinding occurs **only after** `100%` of Phase 2 review packets are finalized and hashed.
- **Post-Hoc Discovery Quarantine:** Any new scanner bug discovered during Phase 2 review goes solely into a separate engineering appendix (`v3` backlog) and never alters `v2` primary endpoints, p-values, or sample exclusions.
