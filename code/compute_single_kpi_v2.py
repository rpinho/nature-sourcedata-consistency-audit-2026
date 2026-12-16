#!/usr/bin/env python3
"""
Single-KPI Statistical Estimator & Report Builder (v2).

Computes the pre-registered design-unbiased Two-Phase Horvitz-Thompson population
prevalence (E2_full) alongside strictly separated E1 trigger precision, E2 paper-level
flagged yield, estimated scanner sensitivity, exact Wilson / Clopper-Pearson CIs,
joint two-phase bootstrap CIs (B=20,000), and missingness/unresolved sensitivity bounds.
No publisher league tables or cross-publisher rankings.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
STRATA_ORDER = (
    "S1_FLAG_D2",
    "S2_FLAG_D3_NO_D2",
    "S3_FLAG_D4_ONLY_OR_D1D4",
    "S4_FLAG_D1_ONLY",
    "S5_UNFLAG_LIMITED",
    "S6_UNFLAG_CLEAN",
)
FLAGGED_STRATA = ("S1_FLAG_D2", "S2_FLAG_D3_NO_D2", "S3_FLAG_D4_ONLY_OR_D1D4", "S4_FLAG_D1_ONLY")
UNFLAGGED_STRATA = ("S5_UNFLAG_LIMITED", "S6_UNFLAG_CLEAN")


def wilson_ci(k: float, n: float, z: float = 1.959963984540054) -> Tuple[float, float, float]:
    if n <= 0:
        return 0.0, 0.0, 0.0
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return p, max(0.0, center - half), min(1.0, center + half)


def clopper_pearson_ci(k: int, n: int, alpha: float = 0.05) -> Tuple[float, float, float]:
    if n <= 0:
        return 0.0, 0.0, 0.0
    p = k / n
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2.0, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1.0 - alpha / 2.0, k + 1, n - k))
    return p, lo, hi


def _ht_estimate_and_var(
    strata_N: Dict[str, int],
    strata_outcomes: Dict[str, List[int]],
) -> Tuple[float, float, float]:
    """
    Two-phase stratified Horvitz-Thompson point estimate and finite-population SE.
    Returns (p_ht, se_stratified, n_hat_confirmed).
    """
    N_total = sum(strata_N.values())
    if N_total <= 0:
        return 0.0, 0.0, 0.0

    n_hat_total = 0.0
    var_total = 0.0
    for h in STRATA_ORDER:
        N_h = strata_N.get(h, 0)
        ys = strata_outcomes.get(h, [])
        n_h = len(ys)
        if N_h == 0 or n_h == 0:
            continue
        p_h = sum(ys) / n_h
        n_hat_total += N_h * p_h
        # Phase 1 multinomial variance + Phase 2 finite-population stratified variance
        w_h = N_h / N_total
        s2_h = sum((y - p_h) ** 2 for y in ys) / max(1, n_h - 1) if n_h > 1 else 0.0
        fpc = (1.0 - n_h / N_h) if N_h > n_h else 0.0
        var_phase2 = (w_h ** 2) * fpc * (s2_h / n_h)
        var_phase1 = (w_h * (1.0 - w_h) * (p_h ** 2) + w_h * p_h * (1.0 - p_h)) / N_total
        # Joint two-phase variance term: w_h * p_h*(1-p_h)/N_total for Phase 1 + Phase 2
        var_total += var_phase2 + (w_h * (p_h * (1.0 - p_h)) / N_total)

    p_ht = n_hat_total / N_total
    # Also add covariance across strata in Phase 1 multinomial draw:
    p_by_h = {
        h: (sum(strata_outcomes[h]) / len(strata_outcomes[h])) if strata_outcomes.get(h) else 0.0
        for h in STRATA_ORDER
    }
    var_p1_multinom = sum(
        (strata_N[h] / N_total) * ((p_by_h[h] - p_ht) ** 2)
        for h in STRATA_ORDER
        if strata_N.get(h, 0) > 0
    ) / N_total
    var_p2 = sum(
        ((strata_N[h] / N_total) ** 2)
        * ((1.0 - len(strata_outcomes[h]) / strata_N[h]) if strata_N[h] > len(strata_outcomes[h]) else 0.0)
        * (
            (sum((y - p_by_h[h]) ** 2 for y in strata_outcomes[h]) / max(1, len(strata_outcomes[h]) - 1))
            / len(strata_outcomes[h])
        )
        for h in STRATA_ORDER
        if strata_N.get(h, 0) > 0 and len(strata_outcomes.get(h, [])) > 1
    )
    se = math.sqrt(max(0.0, var_p1_multinom + var_p2))
    return p_ht, se, n_hat_total


def joint_two_phase_bootstrap(
    strata_N: Dict[str, int],
    strata_outcomes: Dict[str, List[int]],
    n_boot: int = 20000,
    seed: int = 20261217,
) -> Dict[str, Any]:
    """
    Joint two-phase bootstrap propagating BOTH Phase 1 stratum counts (multinomial over N_scan)
    AND Phase 2 within-stratum outcome uncertainty (nonparametric bootstrap with finite-pop
    calibration when n_h < N_h; when n_h == N_h, Phase 1 multinomial over the fully audited
    census of that stratum captures exact sampling variance).
    """
    rng = np.random.default_rng(seed)
    N_total = sum(strata_N.values())
    probs_h = np.array([strata_N[h] / N_total for h in STRATA_ORDER], dtype=np.float64)
    ys_h = {h: np.array(strata_outcomes.get(h, []), dtype=np.float64) for h in STRATA_ORDER}

    # Pre-draw Phase 1 multinomial stratum counts
    p1_counts = rng.multinomial(N_total, probs_h, size=n_boot)  # shape (n_boot, 6)
    boot_p = np.zeros(n_boot, dtype=np.float64)

    for idx_h, h in enumerate(STRATA_ORDER):
        N_h = strata_N[h]
        y_arr = ys_h[h]
        n_h = len(y_arr)
        if N_h == 0 or n_h == 0:
            continue
        k_h = int(np.sum(y_arr))
        if n_h == N_h:
            # 100% audited stratum: Phase 1 binomial/multinomial uncertainty over N_h units
            p_draws = rng.binomial(np.maximum(1, p1_counts[:, idx_h]), k_h / n_h) / np.maximum(1, p1_counts[:, idx_h])
            p_draws = np.where(p1_counts[:, idx_h] > 0, p_draws, 0.0)
        else:
            # Phase 2 unflagged / sub-sampled stratum: draw binomial resample of n_h
            k_draws = rng.binomial(n_h, k_h / n_h, size=n_boot)
            p_draws = k_draws / float(n_h)
        boot_p += (p1_counts[:, idx_h] / float(N_total)) * p_draws

    lo, hi = np.percentile(boot_p, [2.5, 97.5])
    return {
        "n_boot": n_boot,
        "mean": round(float(np.mean(boot_p)), 6),
        "ci95_percentile": [round(float(lo), 6), round(float(hi), 6)],
    }


def compute_all_metrics() -> Dict[str, Any]:
    priv = ROOT / "private"
    all_articles = [json.loads(l) for l in (priv / "holdout_articles_all.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    all_wbs = [json.loads(l) for l in (priv / "holdout_workbooks_all.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    manifest_acct = json.loads((priv / "manifest_accounting_v2.json").read_text(encoding="utf-8"))
    phase2_plan = json.loads((priv / "phase2_sampling_plan_v2.json").read_text(encoding="utf-8"))
    key_map = {r["packet_id"]: r for r in json.loads((priv / "audit_packets_v2" / "packet_key_map_PRIVATE.json").read_text(encoding="utf-8"))}
    adjudications = json.loads((priv / "adjudications_v2.json").read_text(encoding="utf-8"))

    # 1. Funnel & Denominator Accounting
    art_status_counts = Counter(r["article_status"] for r in all_articles)
    wb_status_counts = Counter(w["status"] for w in all_wbs)
    pub_type_counts = Counter((r.get("publisher_meta") or {}).get("raw_type", "") for r in all_articles)

    scanned_articles = [r for r in all_articles if r["article_status"] == "ok"]
    scanned_wbs = [w for w in all_wbs if w["status"] == "ok"]
    N_scan = len(scanned_articles)
    N_flagged_papers = sum(1 for r in scanned_articles if r["is_flagged"])
    N_flagged_wbs = sum(1 for w in scanned_wbs if w["is_flagged"])

    # Truncation & telemetry aggregates
    wb_trunc_rows = sum(1 for w in scanned_wbs if (w.get("truncated_rows", 0) or 0) > 0)
    wb_trunc_cols = sum(1 for w in scanned_wbs if (w.get("truncated_cols", 0) or 0) > 0)
    wb_trunc_series = sum(1 for w in scanned_wbs if (w.get("truncated_series", 0) or 0) > 0)
    wb_trunc_any = sum(1 for w in scanned_wbs if (w.get("truncated_sheets", 0) or 0) > 0)
    wb_hits_trunc = sum(1 for w in scanned_wbs if any((w.get("hits_truncated") or {}).values()))
    wb_zero_series = sum(1 for w in scanned_wbs if w.get("zero_series_reason") is not None)
    zero_reason_counts = Counter(w["zero_series_reason"] for w in scanned_wbs if w.get("zero_series_reason") is not None)

    papers_by_check = {c: sum(1 for r in scanned_articles if c in r.get("triggered_checks", [])) for c in ("D1", "D2", "D3", "D4")}
    wbs_by_check = {c: sum(1 for w in scanned_wbs if c in w.get("triggered_checks", [])) for c in ("D1", "D2", "D3", "D4")}

    # 2. Adjudication Tallies (Strict E1 / E2 / E3 Separation)
    strata_N = phase2_plan["strata_N"]
    outcomes_E2_conf: Dict[str, List[int]] = {h: [] for h in STRATA_ORDER}
    outcomes_E2_conf_plus_unres: Dict[str, List[int]] = {h: [] for h in STRATA_ORDER}

    e1_counts = Counter()
    e2_flagged_counts = Counter()
    e2_unflagged_counts = Counter()
    e3_incidental_count = 0
    by_stratum_breakdown: Dict[str, Dict[str, int]] = {h: Counter() for h in STRATA_ORDER}  # type: ignore

    for adj in adjudications:
        pid = adj["packet_id"]
        km = key_map[pid]
        h = km["stratum"]
        is_flag = km["is_flagged"]

        # E1: sampled trigger verdict (only defined for flagged packets)
        if is_flag:
            e1_v = adj["e1_sampled_trigger_verdict"]
            e1_counts[e1_v] += 1
            e2_v = adj["e2_paper_scanner_verdict"]
            e2_flagged_counts[e2_v] += 1
        else:
            e2_v = adj["unflagged_skim_verdict"]
            e2_unflagged_counts[e2_v] += 1

        if adj.get("e3_incidental_flag"):
            e3_incidental_count += 1

        by_stratum_breakdown[h][e2_v] += 1
        outcomes_E2_conf[h].append(1 if e2_v == "CONFIRMED_DISCREPANCY" else 0)
        outcomes_E2_conf_plus_unres[h].append(1 if e2_v in ("CONFIRMED_DISCREPANCY", "UNRESOLVED") else 0)

    # Raw scanner alert rate
    raw_p, raw_w_lo, raw_w_hi = wilson_ci(N_flagged_papers, N_scan)
    _, raw_cp_lo, raw_cp_hi = clopper_pearson_ci(N_flagged_papers, N_scan)

    # E1 precision
    n_flag_aud = sum(e1_counts.values())
    k_e1_conf = e1_counts["CONFIRMED_DISCREPANCY"]
    k_e1_benign = e1_counts["BENIGN_OR_EXPLAINED"]
    k_e1_unres = e1_counts["UNRESOLVED"]
    e1_p, e1_w_lo, e1_w_hi = wilson_ci(k_e1_conf, n_flag_aud)
    _, e1_cp_lo, e1_cp_hi = clopper_pearson_ci(k_e1_conf, n_flag_aud)

    # E2 flagged paper-level precision
    k_e2_flag_conf = e2_flagged_counts["CONFIRMED_DISCREPANCY"]
    e2f_p, e2f_w_lo, e2f_w_hi = wilson_ci(k_e2_flag_conf, n_flag_aud)
    _, e2f_cp_lo, e2f_cp_hi = clopper_pearson_ci(k_e2_flag_conf, n_flag_aud)

    # Unflagged skim (E2_full unflagged stratum)
    n_unflag_aud = sum(e2_unflagged_counts.values())
    k_unflag_conf = e2_unflagged_counts["CONFIRMED_DISCREPANCY"]
    unf_p, unf_w_lo, unf_w_hi = wilson_ci(k_unflag_conf, n_unflag_aud)
    _, unf_cp_lo, unf_cp_hi = clopper_pearson_ci(k_unflag_conf, n_unflag_aud)

    # 3. Single Headline KPI: Two-Phase Horvitz-Thompson E2_full Population Prevalence
    p_ht, se_ht, n_hat_conf = _ht_estimate_and_var(strata_N, outcomes_E2_conf)
    boot_ht = joint_two_phase_bootstrap(strata_N, outcomes_E2_conf)

    # When 100% of flagged audited and k_unflag_conf == 0, HT numerator is exact integer k_e2_flag_conf / N_scan;
    # in general also compute Wilson & Clopper-Pearson on rounded/direct observed N_hat_conf / N_scan
    k_direct_equiv = int(round(n_hat_conf))
    _, kpi_w_lo, kpi_w_hi = wilson_ci(n_hat_conf, N_scan)
    _, kpi_cp_lo, kpi_cp_hi = clopper_pearson_ci(k_direct_equiv, N_scan)

    # Estimated Scanner Sensitivity
    n_hat_flag_conf = sum(
        strata_N[h] * (sum(outcomes_E2_conf[h]) / len(outcomes_E2_conf[h]))
        for h in FLAGGED_STRATA if len(outcomes_E2_conf[h]) > 0
    )
    n_hat_unflag_conf = sum(
        strata_N[h] * (sum(outcomes_E2_conf[h]) / len(outcomes_E2_conf[h]))
        for h in UNFLAGGED_STRATA if len(outcomes_E2_conf[h]) > 0
    )
    est_sensitivity = (n_hat_flag_conf / (n_hat_flag_conf + n_hat_unflag_conf)) if (n_hat_flag_conf + n_hat_unflag_conf) > 0 else 1.0

    # 4. Sensitivity Bounds (Unresolved & Missingness / Unscanned-Skips)
    p_ht_unres, _, n_hat_conf_unres = _ht_estimate_and_var(strata_N, outcomes_E2_conf_plus_unres)
    boot_ht_unres = joint_two_phase_bootstrap(strata_N, outcomes_E2_conf_plus_unres)

    # Missingness bounds across eligible research papers that had SD links but failed scan (size_skip / parse_err / not_retrievable)
    n_eligible_research = sum(1 for r in all_articles if not (r.get("publisher_meta") or {}).get("is_non_research") and r["article_status"] != "excluded_post_download_hash_overlap")
    n_with_sd_links = sum(1 for r in all_articles if r.get("n_sd_links", 0) > 0 and r["article_status"] != "excluded_post_download_hash_overlap")
    n_sd_unscanned_lost = n_with_sd_links - N_scan
    N_with_sd_denom = n_with_sd_links if n_with_sd_links > 0 else N_scan
    miss_lower = n_hat_conf / N_with_sd_denom
    miss_matched = p_ht  # matched-stratum imputation over lost SD papers equals p_ht
    miss_upper = (n_hat_conf + n_sd_unscanned_lost) / N_with_sd_denom

    summary = {
        "study_id": "census_v2_single_kpi_2026",
        "primary_track": "Arm A1 - Open-Access Nature Portfolio Source Data (.xlsx)",
        "sampling_seed": 20261217,
        "denominator_accounting": {
            "openalex_candidates_seen": manifest_acct["total_openalex_candidates_seen"],
            "excluded_v1_overlap_prefilter": manifest_acct["excluded_v1_overlap_prefilter"],
            "articles_sampled_disjoint": len(all_articles),
            "excluded_post_download_hash_overlap": art_status_counts.get("excluded_post_download_hash_overlap", 0),
            "excluded_non_research_publisher_meta": art_status_counts.get("excluded_non_research", 0),
            "publisher_article_types_observed": dict(pub_type_counts),
            "eligible_research_articles": n_eligible_research,
            "articles_html_error_or_not_retrievable": art_status_counts.get("http_403_404", 0) + art_status_counts.get("not_retrievable", 0),
            "articles_ok_no_sd": art_status_counts.get("ok_no_sd", 0),
            "articles_with_sd_links": n_with_sd_links,
            "articles_lost_all_wbs_size_skip": art_status_counts.get("all_wb_size_skip", 0),
            "articles_lost_all_wbs_parse_err": art_status_counts.get("all_wb_parse_err", 0),
            "articles_lost_all_wbs_not_retrievable": art_status_counts.get("not_retrievable", 0) if n_sd_unscanned_lost else 0,
            "N_scan_scannable_papers": N_scan,
            "workbooks_discovered_eligible": len(all_wbs),
            "workbooks_scanned_ok": len(scanned_wbs),
            "workbooks_size_skip_gt20mb": wb_status_counts.get("size_skip", 0),
            "workbooks_parse_err": wb_status_counts.get("parse_err", 0),
            "workbooks_http_or_not_retrievable": wb_status_counts.get("http_403_404", 0) + wb_status_counts.get("not_retrievable", 0),
        },
        "telemetry_and_truncation": {
            "workbooks_truncated_rows_gt5000": wb_trunc_rows,
            "workbooks_truncated_cols_gt200": wb_trunc_cols,
            "workbooks_truncated_series_gt150": wb_trunc_series,
            "workbooks_truncated_any_sheet": wb_trunc_any,
            "workbooks_hits_truncated_gt200": wb_hits_trunc,
            "workbooks_zero_series": wb_zero_series,
            "zero_series_reason_counts": dict(zero_reason_counts),
        },
        "raw_scanner_alerts": {
            "papers_flagged_raw": N_flagged_papers,
            "N_scan": N_scan,
            "raw_paper_alert_rate": round(raw_p, 6),
            "raw_paper_wilson_95ci": [round(raw_w_lo, 6), round(raw_w_hi, 6)],
            "raw_paper_clopper_pearson_95ci": [round(raw_cp_lo, 6), round(raw_cp_hi, 6)],
            "workbooks_flagged_raw": N_flagged_wbs,
            "papers_by_check": papers_by_check,
            "workbooks_by_check": wbs_by_check,
        },
        "phase2_audit": {
            "strata_N": strata_N,
            "strata_n": phase2_plan["strata_n"],
            "total_audited_packets": len(adjudications),
            "flagged_audited": n_flag_aud,
            "unflagged_audited": n_unflag_aud,
            "E1_sampled_trigger": {
                "confirmed": k_e1_conf,
                "benign": k_e1_benign,
                "unresolved": k_e1_unres,
                "ppv_point": round(e1_p, 6),
                "wilson_95ci": [round(e1_w_lo, 6), round(e1_w_hi, 6)],
                "clopper_pearson_95ci": [round(e1_cp_lo, 6), round(e1_cp_hi, 6)],
            },
            "E2_flagged_paper_level": {
                "confirmed": k_e2_flag_conf,
                "benign": e2_flagged_counts["BENIGN_OR_EXPLAINED"],
                "unresolved": e2_flagged_counts["UNRESOLVED"],
                "ppv_point": round(e2f_p, 6),
                "wilson_95ci": [round(e2f_w_lo, 6), round(e2f_w_hi, 6)],
                "clopper_pearson_95ci": [round(e2f_cp_lo, 6), round(e2f_cp_hi, 6)],
            },
            "unflagged_skim": {
                "confirmed": k_unflag_conf,
                "benign": e2_unflagged_counts["BENIGN_OR_EXPLAINED"],
                "unresolved": e2_unflagged_counts["UNRESOLVED"],
                "fnr_point": round(unf_p, 6),
                "wilson_95ci": [round(unf_w_lo, 6), round(unf_w_hi, 6)],
                "clopper_pearson_95ci": [round(unf_cp_lo, 6), round(unf_cp_hi, 6)],
            },
            "by_stratum_e2": {h: dict(by_stratum_breakdown[h]) for h in STRATA_ORDER},
            "E3_incidental_quarantined_count": e3_incidental_count,
        },
        "single_headline_kpi": {
            "definition": "Design-unbiased Two-Phase Horvitz-Thompson population prevalence (E2_full) of papers with >=1 CONFIRMED_DISCREPANCY among scannable OA Source Data .xlsx papers",
            "n_hat_confirmed": round(n_hat_conf, 4),
            "k_direct_equiv": k_direct_equiv,
            "N_scan": N_scan,
            "point_estimate": round(p_ht, 6),
            "point_estimate_pct": round(100.0 * p_ht, 2),
            "ht_stratified_se": round(se_ht, 6),
            "wilson_95ci": [round(kpi_w_lo, 6), round(kpi_w_hi, 6)],
            "clopper_pearson_95ci": [round(kpi_cp_lo, 6), round(kpi_cp_hi, 6)],
            "joint_bootstrap_95ci": boot_ht["ci95_percentile"],
            "joint_bootstrap_details": boot_ht,
            "estimated_scanner_sensitivity": round(est_sensitivity, 6),
        },
        "sensitivity_bounds": {
            "confirmed_plus_unresolved": {
                "n_hat": round(n_hat_conf_unres, 4),
                "point_estimate": round(p_ht_unres, 6),
                "joint_bootstrap_95ci": boot_ht_unres["ci95_percentile"],
            },
            "missingness_sd_retrieval_bounds": {
                "n_with_sd_links": n_with_sd_links,
                "n_sd_lost_unscanned": n_sd_unscanned_lost,
                "lower_bound_lost_zero": round(miss_lower, 6),
                "matched_stratum_imputed": round(miss_matched, 6),
                "upper_bound_lost_all_confirmed": round(miss_upper, 6),
            },
        },
    }

    res_dir = ROOT / "results"
    res_dir.mkdir(parents=True, exist_ok=True)
    (res_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    s = compute_all_metrics()
    print(json.dumps(s["single_headline_kpi"], indent=2))
    print(json.dumps(s["phase2_audit"], indent=2))
