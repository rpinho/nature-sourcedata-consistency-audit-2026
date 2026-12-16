#!/usr/bin/env python3
"""
Pre-Data Validation Suite v2 (PROTOCOL_v2_FREEZE.md Sections 2, 3, 4.1, 4.3).

Executes BEFORE any fresh holdout data ingestion:
  1. 300 unseen clean synthetic workbooks -> 0 / 300 FPs
  2. 120 unseen seeded synthetic anomalies (20 each D1_vert, D1_horiz, D2, D3_offset, D3_shifted, D4)
  3. Adversarial stacked-panel FPs, non-contiguous blank/formula/integer/NA FPs, lower-panel TP,
     and complete cap/truncation/zero-series/hit-cap telemetry assertions
  4. Optional external real positive controls (loaded from OPEN_SCIENCE_CONTROLS_DIR if configured)
  5. Medical XML battery_v2 (100 clean incl. graphic_only/multi-tbody/multi-table/rowspan+colspan/sub-denom,
     40 seeded CORE_v2, DIAG_M3_HEADER segregation, method_coupled, M4 telemetry)
  6. PMC S3 ListObjectsV2 XML parsing & same-version <media> matching unit tests
"""

from __future__ import annotations

import json
import os
import random
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import openpyxl
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "tests"))

from scan_workbook_v2 import SCANNER_VERSION, scan_workbook_v2  # noqa: E402
from battery_v2 import BATTERY_VERSION, CORE_V2, DIAG_M3_HEADER, newcombe_wilson_ci, scan_jats_xml_v2, wald_ci  # noqa: E402
from pmc_s3_v2 import extract_xlsx_media_basenames, match_same_version_xlsx, parse_s3_listobjects_xml, select_latest_version_xml  # noqa: E402
from generate_unseen_v2_suite import _noisy, make_unseen_clean_workbook, make_unseen_seeded_workbook, wb_to_bytes  # noqa: E402

_CTRL_ENV = os.environ.get("OPEN_SCIENCE_CONTROLS_DIR", "").strip()
REAL_CONTROLS_DIR = Path(_CTRL_ENV) if _CTRL_ENV else None


def _build_adversarial_suite(rng: np.random.Generator) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    m20 = _noisy(rng, 20, 50.0, 6.0)
    m18 = _noisy(rng, 18, 120.0, 10.0)
    m8 = _noisy(rng, 8, 20.0, 3.0)
    diff_a = _noisy(rng, 20, 40.0, 5.0)
    diff_b = _noisy(rng, 20, 80.0, 5.0)

    # 1. Stacked blank-separated benign re-plot across sheets (must NOT flag D3)
    wb = openpyxl.Workbook()
    ws1 = wb.active; ws1.title = "S1"; ws2 = wb.create_sheet("S2")
    ws1.append(["Patient", "Survival status"])
    for i in range(1, 23): ws1.append([f"p{i}", i % 2])
    ws1.append([None, None]); ws1.append(["Panel B", None]); ws1.append(["Patient", "Biomarker X (pg/ml)"])
    for i in range(20): ws1.append([f"p{i+1}", m20[i]])
    ws2.append(["Patient", "Treatment code"])
    for i in range(1, 23): ws2.append([f"p{i}", (i % 3) * 10])
    ws2.append([None, None]); ws2.append(["Panel C", None]); ws2.append(["Patient", "Biomarker X (pg/ml)"])
    for i in range(20): ws2.append([f"p{i+1}", m20[i]])
    r = scan_workbook_v2(wb_to_bytes(wb), "adv_stacked_blank.xlsx")
    out["adv_stacked_blank_benign"] = {"flagged": r["is_flagged"], "pass": not r["is_flagged"]}

    # 2. Stacked subheader NO blank row (must NOT flag D3)
    wb = openpyxl.Workbook()
    ws1 = wb.active; ws1.title = "Fig1"; ws2 = wb.create_sheet("Fig6")
    ws1.append(["Group", "ER volume %"])
    for i in range(20): ws1.append(["STD", round(15.0 + 0.123 * i, 4)])
    ws1.append(["Mitochondria", None]); ws1.append(["Group", "Mitochondria volume %"])
    for i in range(20): ws1.append(["WT", m20[i]])
    ws2.append(["Group", "Golgi volume %"])
    for i in range(20): ws2.append(["STD", round(45.0 + 0.234 * i, 4)])
    ws2.append(["Mitochondria", None]); ws2.append(["Group", "Mitochondria volume %"])
    for i in range(20): ws2.append(["WT ctrl", m20[i]])
    r = scan_workbook_v2(wb_to_bytes(wb), "adv_stacked_subhdr.xlsx")
    out["adv_stacked_subhdr_benign"] = {"flagged": r["is_flagged"], "pass": not r["is_flagged"]}

    # 3. Genuine duplication in lower stacked panel AFTER binary top panel (MUST catch D1 with true local headers)
    wb = openpyxl.Workbook(); ws1 = wb.active; ws1.title = "Main"
    ws1.append(["ID", "Binary_State", "Flag"])
    for i in range(1, 21): ws1.append([i, i % 2, (i + 1) % 2])
    ws1.append([None, None, None]); ws1.append(["Lower Panel", None, None]); ws1.append(["ID", "Inhibitor_Alpha", "Placebo_Beta"])
    for i in range(18): ws1.append([i + 1, m18[i], m18[i]])
    r = scan_workbook_v2(wb_to_bytes(wb), "adv_lower_dup.xlsx")
    d1h = r["hits"]["D1"]
    hdr_ok = bool(
        d1h
        and "Inhibitor_Alpha" in d1h[0]["header_a"]
        and "Placebo_Beta" in d1h[0]["header_b"]
        and d1h[0]["data_start_a"] == 25
    )
    out["adv_lower_panel_genuine_dup"] = {"counts": r["counts"], "hdr_ok": hdr_ok, "header_a": d1h[0]["header_a"] if d1h else "", "header_b": d1h[0]["header_b"] if d1h else "", "pass": r["counts"]["D1"] == 1 and hdr_ok}

    # 4. Non-contiguous blank/formula/integer/NA separated D1 traps (must NOT flag)
    for label, sep_fn in [
        ("adv_noncontig_blank", lambda k: [None, None]),
        ("adv_noncontig_formula", lambda k: [f"={10+k}.12+1", f"={80+k}.34+1"]),
        ("adv_noncontig_int", lambda k: [42 + k, 42 + k]),
        ("adv_noncontig_na", lambda k: ["NA", "NA"]),
    ]:
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "S1"
        ws.append(["TreatX", "TreatY"])
        for k in range(8):
            ws.append([m8[k], m8[k]])
            if k < 7:
                ws.append(sep_fn(k))
        for k in range(19):
            ws.append([diff_a[k % 20], diff_b[k % 20] + k * 0.13])
        r = scan_workbook_v2(wb_to_bytes(wb), f"{label}.xlsx")
        out[label] = {"flagged": r["is_flagged"], "pass": not r["is_flagged"]}

    # 5. Non-contiguous D3 gapped 15 among 70 (must NOT flag)
    m15 = _noisy(rng, 15, 30.0, 4.0)
    da70 = _noisy(rng, 70, 111.0, 9.0)
    db70 = _noisy(rng, 70, 222.0, 9.0)
    wb = openpyxl.Workbook(); ws1 = wb.active; ws1.title = "S1"; ws2 = wb.create_sheet("S2")
    ws1.append(["Alpha"]); ws2.append(["Beta"])
    for k in range(15):
        ws1.append([m15[k]]); ws2.append([m15[k]])
        if k < 14:
            ws1.append([None]); ws2.append([None])
    for k in range(55):
        ws1.append([da70[k] + k * 0.07]); ws2.append([db70[k] + k * 0.11])
    r = scan_workbook_v2(wb_to_bytes(wb), "adv_d3_gapped.xlsx")
    out["adv_noncontig_d3_gapped"] = {"flagged": r["is_flagged"], "pass": not r["is_flagged"]}

    # 6. Telemetry tests: >5000 rows, >200 cols, >150 series, >200 hits cap, D3 freq drop, zero_series_reason
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "BigRows"
    ws.append(["idx", "A", "B"])
    for i in range(5010):
        ws.append([i + 1, round(10.0 + (i % 7) * 0.123, 4), round(50.0 + (i % 11) * 0.234, 4)])
    r_rows = scan_workbook_v2(wb_to_bytes(wb), "tel_rows.xlsx")
    out["tel_truncated_rows"] = {
        "max_row_seen": r_rows["max_row_seen"],
        "truncated_rows": r_rows["truncated_rows"],
        "truncated_sheets": r_rows["truncated_sheets"],
        "pass": r_rows["max_row_seen"] == 5011 and r_rows["truncated_rows"] == 1 and r_rows["truncated_sheets"] == 1,
    }

    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "WideCols"
    ws.append(["idx"] + [f"C{k}" for k in range(2, 206)])
    for i in range(15):
        ws.append([i + 1] + [None] * 200 + [m18[i], m18[i], 1.111, 2.222])
    r_cols = scan_workbook_v2(wb_to_bytes(wb), "tel_cols.xlsx")
    out["tel_truncated_cols"] = {
        "max_col_seen": r_cols["max_col_seen"],
        "truncated_cols": r_cols["truncated_cols"],
        "truncated_sheets": r_cols["truncated_sheets"],
        "pass": r_cols["max_col_seen"] == 205 and r_cols["truncated_cols"] == 1 and r_cols["truncated_sheets"] == 1,
    }

    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "ManySeries"
    ws.append(["idx"] + [f"Ser_{k}" for k in range(160)])
    mat = np.round(10.0 + rng.normal(0, 3.0, size=(20, 160)), 6)
    for i in range(20):
        ws.append([i + 1] + mat[i].tolist())
    r_ser = scan_workbook_v2(wb_to_bytes(wb), "tel_series.xlsx")
    out["tel_truncated_series"] = {
        "eligible_series_seen": r_ser["eligible_series_seen"],
        "n_series_extracted": r_ser["n_series_extracted"],
        "truncated_series": r_ser["truncated_series"],
        "pass": r_ser["eligible_series_seen"] >= 160 and r_ser["n_series_extracted"] == 150 and r_ser["truncated_series"] == 1,
    }

    # > 200 hits cap test (25 identical columns -> C(25,2)=300 D1 pairs > 200 cap)
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "HitCap"
    ws.append([f"Grp_{k}" for k in range(25)])
    for i in range(14):
        ws.append([m18[i]] * 25)
    r_hc = scan_workbook_v2(wb_to_bytes(wb), "tel_hitcap.xlsx")
    out["tel_hits_truncated"] = {
        "d1_count": r_hc["counts"]["D1"],
        "hits_truncated": r_hc["hits_truncated"],
        "extra_d1": r_hc["hits_truncated_extra_counts"]["D1"],
        "pass": r_hc["counts"]["D1"] == 200 and r_hc["hits_truncated"]["D1"] is True and r_hc["hits_truncated_extra_counts"]["D1"] == 100,
    }

    # D3 dropped high-freq vals (>30 columns sharing same values)
    wb = openpyxl.Workbook()
    ws1 = wb.active; ws1.title = "Sheet0"
    ws1.append([f"A_{k}" for k in range(20)])
    for i in range(12): ws1.append([m18[i]] * 20)
    ws2 = wb.create_sheet("Sheet1")
    ws2.append([f"B_{k}" for k in range(20)])
    for i in range(12): ws2.append([m18[i]] * 20)
    r_hf = scan_workbook_v2(wb_to_bytes(wb), "tel_d3_freq.xlsx")
    out["tel_d3_high_freq_drop"] = {
        "d3_dropped_high_freq_vals": r_hf["d3_dropped_high_freq_vals"],
        "pass": r_hf["d3_dropped_high_freq_vals"] >= 10,
    }

    # Zero-series reasons check
    z_checks = {}
    wb_nn = openpyxl.Workbook(); ws_nn = wb_nn.active; ws_nn.append(["A", "B"]); ws_nn.append(["x", "y"])
    z_checks["no_numeric"] = scan_workbook_v2(wb_to_bytes(wb_nn))["zero_series_reason"]
    wb_af = openpyxl.Workbook(); ws_af = wb_af.active; ws_af.append(["A"]); [ws_af.append([f"=1+{i}*0.123"]) for i in range(12)]
    z_checks["all_formulas"] = scan_workbook_v2(wb_to_bytes(wb_af))["zero_series_reason"]
    wb_am = openpyxl.Workbook(); ws_am = wb_am.active; ws_am.append(["Time"]); [ws_am.append([1.111 + i * 0.5]) for i in range(12)]
    z_checks["all_monotonic"] = scan_workbook_v2(wb_to_bytes(wb_am))["zero_series_reason"]
    wb_ai = openpyxl.Workbook(); ws_ai = wb_ai.active; ws_ai.append(["Counts"]); [ws_ai.append([i + 10]) for i in range(12)]
    z_checks["all_integer_sparse"] = scan_workbook_v2(wb_to_bytes(wb_ai))["zero_series_reason"]
    wb_zm = openpyxl.Workbook(); ws_zm = wb_zm.active; ws_zm.append(["Gene"]); [ws_zm.append([0.0 if i < 10 else 1.234 + i * 0.1]) for i in range(14)]
    z_checks[">50pct_zero_matrix"] = scan_workbook_v2(wb_to_bytes(wb_zm))["zero_series_reason"]
    out["tel_zero_series_reasons"] = {
        "observed": z_checks,
        "pass": all(k == v for k, v in z_checks.items()),
    }

    return out


# ---------------------------------------------------------------------------
# Medical XML Battery v2 Synthetic + Edge-Case Suite
# ---------------------------------------------------------------------------

def _wrap_jats(body: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<article><front><article-meta><title-group><article-title>Synthetic</article-title></title-group></article-meta></front>"
        f"<body>{body}</body></article>"
    ).encode("utf-8")


def _build_medical_v2_tests() -> Dict[str, Any]:
    rng = random.Random(20261217)
    clean_fp = []
    for idx in range(100):
        parts = []
        df_t = rng.randint(25, 250)
        t_val = round(rng.uniform(0.4, 3.8), 2)
        p_t = 2.0 * stats.t.sf(t_val, df_t)
        parts.append(f"<p>Effect size t({df_t}) = {t_val:.2f}, p = {p_t:.3f}.</p>" if p_t >= 0.001 else f"<p>Effect t({df_t}) = {t_val:.2f}, p &lt; 0.001.</p>")

        # Graphic-only table-wrap (must NOT crash!)
        if idx % 5 == 0:
            parts.append('<table-wrap id="tab_gfx"><label>Table 1</label><caption><p>Image table.</p></caption><graphic href="t1.png"/></table-wrap>')

        # Multi-tbody + multi-table + rowspan/colspan thead + inline sub-denominator row
        n1, n2 = rng.randint(90, 220), rng.randint(90, 220)
        k1, k2 = rng.randint(20, n1 - 20), rng.randint(20, n2 - 20)
        rd = (k1 / n1 - k2 / n2) * 100.0
        lo, hi = newcombe_wilson_ci(k1, n1, k2, n2)
        _, pf = stats.fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])
        pf_s = f"{pf:.3f}" if pf >= 0.001 else "&lt;0.001"
        sub_n1, sub_n2 = 60, 65
        sk1, sk2 = 18, 26
        parts.append(f"""
        <table-wrap id="tab_main">
          <label>Table 2</label>
          <caption><p>Outcomes across arms.</p></caption>
          <table>
            <thead>
              <tr><th rowspan="2">Outcome</th><th colspan="2">Study Arms</th><th rowspan="2">Risk difference (95% CI)</th><th rowspan="2">p value</th></tr>
              <tr><th>Drug (n={n1})</th><th>Placebo (n={n2})</th></tr>
            </thead>
            <tbody>
              <tr><td>Primary event</td><td>{k1}/{n1} ({100*k1/n1:.1f}%)</td><td>{k2}/{n2} ({100*k2/n2:.1f}%)</td><td>{rd:.1f}% ({lo:.1f} to {hi:.1f})</td><td>{pf_s}</td></tr>
            </tbody>
            <tbody>
              <tr><td>Subgroup A</td><td>n = {sub_n1}</td><td>n = {sub_n2}</td><td></td><td></td></tr>
              <tr><td>Subgroup response</td><td>{sk1} ({100*sk1/sub_n1:.1f}%)</td><td>{sk2} ({100*sk2/sub_n2:.1f}%)</td><td></td><td></td></tr>
            </tbody>
          </table>
        </table-wrap>
        """)
        res = scan_jats_xml_v2(_wrap_jats("\n".join(parts)))
        if not res["ok"] or len(res["hits"]) > 0:
            clean_fp.append({"idx": idx, "hits": res["hits"], "error": res.get("error")})

    # Seeded CORE_v2 anomalies (10 each M1, M2, M3_inline, M4) + DIAG_M3_HEADER + method_coupled
    core_det = {"M1": 0, "M2": 0, "M3_inline": 0, "M4": 0}
    for i in range(10):
        # M1
        r1 = scan_jats_xml_v2(_wrap_jats(f"<p>Test yielded t(50) = 0.65, p = 0.008.</p>"))
        if any(h["check"] == "M1" and h["is_core"] for h in r1["core_hits"]):
            core_det["M1"] += 1
        # M2 (with multi-tbody second section to verify multi-tbody scanning!)
        r2 = scan_jats_xml_v2(_wrap_jats(f"""
        <table-wrap id="t2"><table>
          <thead><tr><th>Outcome</th><th>Arm A (n=100)</th><th>Arm B (n=100)</th><th>Risk difference (95% CI)</th><th>p value</th></tr></thead>
          <tbody><tr><td>Row 1</td><td>40/100 (40.0%)</td><td>30/100 (30.0%)</td><td>10.0% (-3.2 to 23.2)</td><td>0.14</td></tr></tbody>
          <tbody><tr><td>Row 2</td><td>45/100 (45.0%)</td><td>30/100 (30.0%)</td><td>15.0% (11.5 to 18.5)</td><td>0.03</td></tr></tbody>
        </table></table-wrap>"""))
        if any(h["check"] in ("M2a", "M2b") and h["is_core"] for h in r2["core_hits"]):
            core_det["M2"] += 1
        # M3_inline
        r3 = scan_jats_xml_v2(_wrap_jats(f"""
        <table-wrap id="t3"><table>
          <thead><tr><th>Char</th><th>Cohort</th></tr></thead>
          <tbody><tr><td>Baseline X</td><td>30/120 (48.0%)</td></tr></tbody>
        </table></table-wrap>"""))
        if any(h["check"] == "M3_inline" and h["is_core"] for h in r3["core_hits"]):
            core_det["M3_inline"] += 1
        # M4
        r4 = scan_jats_xml_v2(_wrap_jats("<p>The effect was 0.85 (95% CI, 0.92 to 0.74).</p>"))
        if any(h["check"] == "M4" and h["is_core"] for h in r4["core_hits"]):
            core_det["M4"] += 1

    # Verify DIAG_M3_HEADER stays strictly out of CORE_v2 & method_coupled flags GLM/bootstrap
    r_hdr = scan_jats_xml_v2(_wrap_jats("""
    <table-wrap id="t_hdr"><table>
      <thead><tr><th>Char</th><th>Group (n=100)</th></tr></thead>
      <tbody><tr><td>Event</td><td>30 (49.0%)</td></tr></tbody>
    </table></table-wrap>"""))
    hdr_seg_ok = (len(r_hdr["core_hits"]) == 0 and len(r_hdr["diag_m3_header_hits"]) == 1 and r_hdr["diag_m3_header_hits"][0]["core_class"] == DIAG_M3_HEADER)

    r_mc = scan_jats_xml_v2(_wrap_jats("""
    <table-wrap id="t_mc"><caption><p>Multivariable log-binomial GLM with 500 bootstrap resamples.</p></caption><table>
      <thead><tr><th>Outcome</th><th>Arm A (n=100)</th><th>Arm B (n=100)</th><th>Risk difference (95% CI)</th><th>p value</th></tr></thead>
      <tbody><tr><td>Row</td><td>45/100 (45.0%)</td><td>30/100 (30.0%)</td><td>15.0% (11.5 to 18.5)</td><td>0.03</td></tr></tbody>
    </table></table-wrap>"""))
    mc_ok = bool(r_mc["core_hits"] and all(h["method_coupled"] is True for h in r_mc["core_hits"]))

    return {
        "battery_version": BATTERY_VERSION,
        "core_v2_locked": sorted(CORE_V2),
        "clean_100": {"total": 100, "false_positives": len(clean_fp), "pass": len(clean_fp) == 0, "examples": clean_fp[:3]},
        "seeded_40": {"detected": core_det, "total": sum(core_det.values()), "pass": sum(core_det.values()) == 40},
        "diag_m3_header_segregated": hdr_seg_ok,
        "method_coupled_detected": mc_ok,
        "pass": len(clean_fp) == 0 and sum(core_det.values()) == 40 and hdr_seg_ok and mc_ok,
    }


def _build_pmc_s3_tests() -> Dict[str, Any]:
    xml_list = b"""<?xml version="1.0" encoding="UTF-8"?>
    <ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
      <IsTruncated>false</IsTruncated>
      <Contents><Key>PMC9999999.1/PMC9999999.1.xml</Key><Size>12345</Size></Contents>
      <Contents><Key>PMC9999999.1/supp_data_1.xlsx</Key><Size>50000</Size></Contents>
      <Contents><Key>PMC9999999.2/PMC9999999.2.xml</Key><Size>12456</Size></Contents>
      <Contents><Key>PMC9999999.2/supp_data_1.xlsx</Key><Size>51000</Size></Contents>
      <Contents><Key>PMC9999999.2/huge_data.xlsx</Key><Size>25000000</Size></Contents>
    </ListBucketResult>"""
    objs, tok = parse_s3_listobjects_xml(xml_list)
    latest_xml = select_latest_version_xml("PMC9999999", objs)
    art_xml = b"""<article><body><sec><supplementary-material xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="supp_data_1.xlsx"/><media xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="huge_data.xlsx"/><media xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="missing_file.xlsx"/></sec></body></article>"""
    st, basenames = extract_xlsx_media_basenames(art_xml)
    matched = match_same_version_xlsx(latest_xml, basenames, objs)
    statuses = {m["basename"]: m["status"] for m in matched}
    passed = (
        tok is None
        and latest_xml == "PMC9999999.2/PMC9999999.2.xml"
        and st == "ok"
        and statuses == {"supp_data_1.xlsx": "ok", "huge_data.xlsx": "size_skip", "missing_file.xlsx": "not_in_s3"}
    )
    return {"latest_xml": latest_xml, "statuses": statuses, "pass": passed}


def run_all_controls_v2() -> Dict[str, Any]:
    rng = np.random.default_rng(20261217)

    # 1. 300 unseen clean synthetic workbooks
    fp_list = []
    for i in range(300):
        raw = make_unseen_clean_workbook(rng, i)
        res = scan_workbook_v2(raw, filename=f"unseen_clean_{i:03d}.xlsx")
        if res["is_flagged"]:
            fp_list.append({"idx": i, "pattern": i % 6, "triggered": res["triggered_checks"], "hits": {k: v[:1] for k, v in res["hits"].items() if v}})

    # 2. 120 unseen seeded synthetic anomalies
    categories = ("D1_vertical", "D1_horizontal", "D2", "D3_offset", "D3_shifted", "D4")
    seeded_recall = {}
    seeded_total = 0
    for cat in categories:
        expected_chk = cat.split("_")[0]
        det = 0
        for i in range(20):
            raw = make_unseen_seeded_workbook(rng, cat, i)
            res = scan_workbook_v2(raw, filename=f"unseen_seeded_{cat}_{i:02d}.xlsx")
            if expected_chk in res["triggered_checks"]:
                det += 1
        seeded_recall[cat] = det
        seeded_total += det

    # 3. Adversarial & telemetry suite
    adv = _build_adversarial_suite(rng)
    adv_pass = all(v["pass"] for v in adv.values())

    # 4. Optional local real positive controls (not shipped in public release bundle)
    real_controls: Dict[str, Any] = {}
    if REAL_CONTROLS_DIR is not None and REAL_CONTROLS_DIR.is_dir():
        for idx, xp in enumerate(sorted(REAL_CONTROLS_DIR.glob("*.xlsx")), 1):
            r = scan_workbook_v2(xp)
            real_controls[f"local_control_{idx}"] = {
                "triggered": r["triggered_checks"],
                "counts": r["counts"],
                "pass": bool(r["triggered_checks"]),
            }

    # 5. Medical XML battery_v2 + 6. PMC S3
    med = _build_medical_v2_tests()
    s3 = _build_pmc_s3_tests()

    all_passed = (
        len(fp_list) == 0
        and all(v >= 19 for v in seeded_recall.values())
        and adv_pass
        and (all(v["pass"] for v in real_controls.values()) if real_controls else True)
        and med["pass"]
        and s3["pass"]
    )

    return {
        "scanner_version": SCANNER_VERSION,
        "battery_version": BATTERY_VERSION,
        "unseen_clean_300": {"total": 300, "false_flags": len(fp_list), "fpr": len(fp_list) / 300.0, "pass": len(fp_list) == 0, "examples": fp_list[:5]},
        "unseen_seeded_120": {"total": 120, "detected": seeded_total, "recall": seeded_total / 120.0, "by_category": seeded_recall, "pass": all(v >= 19 for v in seeded_recall.values())},
        "adversarial_and_telemetry": adv,
        "real_positive_controls": real_controls,
        "medical_battery_v2": med,
        "pmc_s3_v2": s3,
        "all_gates_passed": all_passed,
    }


if __name__ == "__main__":
    summary = run_all_controls_v2()
    out_path = ROOT / "results" / "control_validation_v2.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if not summary["all_gates_passed"]:
        sys.exit(1)
