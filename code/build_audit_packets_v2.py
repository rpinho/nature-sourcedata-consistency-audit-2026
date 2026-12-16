#!/usr/bin/env python3
"""
Phase 2 Probability Sampling & Anonymized Review Packet Builder (v2).

Implements HOLDOUT_PLAN_v2.md Sections 2 & 4:
  - Assigns every scanned paper to a single mutually exclusive stratum (S1..S6)
  - Allocates 100% of flagged papers (or proportional SRS capped at 350) + 200 unflagged
    (100 S5_UNFLAG_LIMITED + 100 S6_UNFLAG_CLEAN)
  - Generates randomized, anonymized Review Packet v2 bundles:
      * Stage 1 (blind skim: sheet/panel structure, headers, totals, captions, Methods; NO hit flags)
      * Stage 2 (unsealed: ALL scanner hits + raw cells + Excel formulas + local headers + captions)
"""

from __future__ import annotations

import gzip
import io
import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "code"))
from scan_workbook_v2 import (  # noqa: E402
    D4_MEAN_LABELS,
    D4_SUM_LABELS,
    col_letter,
    is_formula,
    to_finite_float,
)

AUDIT_SEED = 20261217
MAX_FLAGGED_AUDIT = 350
TARGET_UNFLAGGED_AUDIT = 200

STRATA_ORDER = (
    "S1_FLAG_D2",
    "S2_FLAG_D3_NO_D2",
    "S3_FLAG_D4_ONLY_OR_D1D4",
    "S4_FLAG_D1_ONLY",
    "S5_UNFLAG_LIMITED",
    "S6_UNFLAG_CLEAN",
)


def assign_stratum(rec: Dict[str, Any]) -> str:
    checks = set(rec.get("triggered_checks", []))
    if "D2" in checks:
        return "S1_FLAG_D2"
    if "D3" in checks:
        return "S2_FLAG_D3_NO_D2"
    if "D4" in checks:
        return "S3_FLAG_D4_ONLY_OR_D1D4"
    if "D1" in checks:
        return "S4_FLAG_D1_ONLY"

    wbs = rec.get("workbooks", [])
    limited = False
    for w in wbs:
        st = w.get("status")
        if st != "ok":
            limited = True
            break
        if (
            (w.get("truncated_rows", 0) or 0) > 0
            or (w.get("truncated_cols", 0) or 0) > 0
            or (w.get("truncated_series", 0) or 0) > 0
            or (w.get("n_series_extracted", 0) or 0) == 0
            or any((w.get("hits_truncated") or {}).values())
        ):
            limited = True
            break
    return "S5_UNFLAG_LIMITED" if limited else "S6_UNFLAG_CLEAN"


def _scrub_text(txt: str, doi: str, title: str) -> str:
    if not txt:
        return ""
    out = re.sub(r"10\.\d{4,}/[^\s)\]`\"']+", "[DOI_REDACTED]", txt)
    out = re.sub(r"\bPMC\d+\b", "[PMCID_REDACTED]", out)
    if title and len(title) >= 15:
        out = out.replace(title, "[TITLE_REDACTED]")
    return out


def _load_wb_pair(gz_path: str) -> Tuple[openpyxl.Workbook, openpyxl.Workbook]:
    raw = gzip.decompress(Path(gz_path).read_bytes())
    return (
        openpyxl.load_workbook(io.BytesIO(raw), data_only=False, read_only=True),
        openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True),
    )


def _col_str_to_idx(ref: str) -> Optional[int]:
    if not ref or ref.startswith("R"):
        return None
    idx = 0
    for ch in ref:
        if ch.isalpha():
            idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1 if idx > 0 else None


def _extract_hit_raw_context(wb_f: openpyxl.Workbook, wb_v: openpyxl.Workbook, hit: Dict[str, Any]) -> Dict[str, Any]:
    chk = hit["check"]
    ctx: Dict[str, Any] = {}

    if chk in ("D1", "D2"):
        sh = hit["sheet"]
        if sh not in wb_v.sheetnames:
            return {"error": f"sheet_missing:{sh}"}
        ws_v, ws_f = wb_v[sh], wb_f[sh]
        rows_v = [list(r[:40]) for _, r in zip(range(80), ws_v.iter_rows(values_only=True))]
        rows_f = [list(r[:40]) for _, r in zip(range(80), ws_f.iter_rows(values_only=True))]
        if hit.get("orientation") == "horizontal":
            r1 = int(hit["col_a"][1:]) - 1
            r2 = int(hit["col_b"][1:]) - 1
            ctx["row_a_preview"] = rows_v[r1][:20] if r1 < len(rows_v) else []
            ctx["row_b_preview"] = rows_v[r2][:20] if r2 < len(rows_v) else []
            ctx["top_rows_preview"] = rows_v[:4]
        else:
            ca = _col_str_to_idx(hit["col_a"])
            cb = _col_str_to_idx(hit["col_b"])
            start_r = max(0, int(hit.get("data_start_a", 1)) - 6)
            # Re-read around start_r if beyond 80
            if start_r + 25 > 80:
                rows_v = [list(r[:40]) for i, r in enumerate(ws_v.iter_rows(values_only=True)) if i < start_r + 25]
                rows_f = [list(r[:40]) for i, r in enumerate(ws_f.iter_rows(values_only=True)) if i < start_r + 25]
            slice_rows = []
            for ri in range(start_r, min(len(rows_v), start_r + 25)):
                rv = rows_v[ri]
                rf = rows_f[ri] if ri < len(rows_f) else []
                va = rv[ca] if (ca is not None and ca < len(rv)) else None
                vb = rv[cb] if (cb is not None and cb < len(rv)) else None
                fa = rf[ca] if (ca is not None and ca < len(rf)) else None
                fb = rf[cb] if (cb is not None and cb < len(rf)) else None
                slice_rows.append({
                    "row_1based": ri + 1,
                    "col0": rv[0] if rv else None,
                    "a": va,
                    "b": vb,
                    "f_a": fa if is_formula(fa) else None,
                    "f_b": fb if is_formula(fb) else None,
                })
            ctx["local_panel_slice"] = slice_rows

    elif chk == "D3":
        for side, sh_key, col_key, ds_key in (
            ("side_a", "sheet_a", "col_a", "data_start_a"),
            ("side_b", "sheet_b", "col_b", "data_start_b"),
        ):
            sh = hit[sh_key]
            if sh not in wb_v.sheetnames:
                ctx[side] = {"error": f"sheet_missing:{sh}"}
                continue
            ws_v, ws_f = wb_v[sh], wb_f[sh]
            ci = _col_str_to_idx(hit[col_key])
            start_r = max(0, int(hit.get(ds_key, 1)) - 6)
            rows_v = [list(r[:40]) for i, r in enumerate(ws_v.iter_rows(values_only=True)) if i < start_r + 22]
            rows_f = [list(r[:40]) for i, r in enumerate(ws_f.iter_rows(values_only=True)) if i < start_r + 22]
            ctx[side] = [
                {
                    "row_1based": ri + 1,
                    "col0": rows_v[ri][0] if rows_v[ri] else None,
                    "val": rows_v[ri][ci] if (ci is not None and ci < len(rows_v[ri])) else None,
                    "formula": rows_f[ri][ci] if (ri < len(rows_f) and ci is not None and ci < len(rows_f[ri]) and is_formula(rows_f[ri][ci])) else None,
                    "row_preview": rows_v[ri][:8],
                }
                for ri in range(start_r, min(len(rows_v), start_r + 22))
            ]

    elif chk == "D4":
        sh = hit["sheet"]
        if sh not in wb_v.sheetnames:
            return {"error": f"sheet_missing:{sh}"}
        ws_v, ws_f = wb_v[sh], wb_f[sh]
        cell = hit["cell"]
        col_str = "".join(ch for ch in cell if ch.isalpha())
        row_num = int("".join(ch for ch in cell if ch.isdigit()))
        ci = _col_str_to_idx(col_str) or 0
        ctx_rows = []
        for i, (rv, rf) in enumerate(zip(ws_v.iter_rows(values_only=True), ws_f.iter_rows(values_only=True))):
            r1 = i + 1
            if r1 <= 5 or (row_num - 12 <= r1 <= row_num + 2):
                c_lo, c_hi = max(0, ci - 6), ci + 3
                ctx_rows.append({
                    "row_1based": r1,
                    "c0": rv[0] if len(rv) > 0 else None,
                    "c1": rv[1] if len(rv) > 1 else None,
                    "slice": list(rv[c_lo:c_hi]),
                    "target_formula": rf[ci] if (ci < len(rf) and is_formula(rf[ci])) else None,
                })
            if r1 > row_num + 2:
                break
        ctx["d4_context"] = ctx_rows

    return ctx


def _extract_blind_wb_summary(gz_path: str, wb_idx: int) -> Dict[str, Any]:
    """Summarize sheets, headers, dimensions, and potential manual skim features without hits."""
    wb_f, wb_v = _load_wb_pair(gz_path)
    sheets_info = []
    try:
        for sh in wb_v.sheetnames:
            ws_v = wb_v[sh]
            ws_f = wb_f[sh]
            top_rows = []
            formula_cnt = 0
            n_rows = 0
            max_c = 0
            for ri, (rv, rf) in enumerate(zip(ws_v.iter_rows(values_only=True), ws_f.iter_rows(values_only=True))):
                n_rows = ri + 1
                if len(rv) > max_c:
                    max_c = len(rv)
                if ri < 8:
                    top_rows.append([x for x in list(rv[:12])])
                if ri < 500:
                    formula_cnt += sum(1 for x in rf[:50] if is_formula(x))
                if ri >= 5500:
                    break
            sheets_info.append({
                "sheet": sh,
                "rows_sampled": n_rows,
                "max_c_sampled": max_c,
                "formulas_first_500r": formula_cnt,
                "top_rows_preview": top_rows,
            })
    finally:
        wb_f.close()
        wb_v.close()
    return {"wb_idx": wb_idx, "n_sheets": len(sheets_info), "sheets": sheets_info}


def build_packets() -> Dict[str, Any]:
    priv = ROOT / "private"
    all_articles = [json.loads(l) for l in (priv / "holdout_articles_all.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    flagged_full = {r["doi"]: r for r in (json.loads(l) for l in (priv / "holdout_flagged.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())}

    scanned_papers = [r for r in all_articles if r["article_status"] == "ok"]
    by_stratum: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in scanned_papers:
        st = assign_stratum(rec)
        rec["stratum"] = st
        by_stratum[st].append(rec)

    rng = random.Random(AUDIT_SEED)
    strata_counts = {st: len(by_stratum[st]) for st in STRATA_ORDER}

    # Allocate Phase 2 audit sample
    flagged_strata = ("S1_FLAG_D2", "S2_FLAG_D3_NO_D2", "S3_FLAG_D4_ONLY_OR_D1D4", "S4_FLAG_D1_ONLY")
    total_flagged = sum(strata_counts[st] for st in flagged_strata)

    sampled_by_stratum: Dict[str, List[Dict[str, Any]]] = {}
    if total_flagged <= MAX_FLAGGED_AUDIT:
        for st in flagged_strata:
            pool = list(by_stratum[st])
            pool.sort(key=lambda r: r["paper_key"])
            sampled_by_stratum[st] = pool
    else:
        # Proportional SRS across flagged strata totaling MAX_FLAGGED_AUDIT
        raw_alloc = {st: MAX_FLAGGED_AUDIT * strata_counts[st] / total_flagged for st in flagged_strata}
        int_alloc = {st: min(strata_counts[st], int(math.floor(raw_alloc[st]))) for st in flagged_strata}
        rem = MAX_FLAGGED_AUDIT - sum(int_alloc.values())
        for st in sorted(flagged_strata, key=lambda s: -(raw_alloc[s] - int_alloc[s])):
            if rem <= 0:
                break
            if int_alloc[st] < strata_counts[st]:
                int_alloc[st] += 1
                rem -= 1
        for st in flagged_strata:
            pool = sorted(by_stratum[st], key=lambda r: r["paper_key"])
            rng.shuffle(pool)
            sampled_by_stratum[st] = pool[:int_alloc[st]]

    # Unflagged strata allocation: 100 S5_UNFLAG_LIMITED + 100 S6_UNFLAG_CLEAN (backfill if one < 100)
    s5_pool = sorted(by_stratum["S5_UNFLAG_LIMITED"], key=lambda r: r["paper_key"])
    s6_pool = sorted(by_stratum["S6_UNFLAG_CLEAN"], key=lambda r: r["paper_key"])
    rng.shuffle(s5_pool)
    rng.shuffle(s6_pool)
    n5 = min(100, len(s5_pool))
    n6 = min(TARGET_UNFLAGGED_AUDIT - n5, len(s6_pool))
    if n5 + n6 < TARGET_UNFLAGGED_AUDIT and len(s5_pool) > n5:
        n5 = min(len(s5_pool), TARGET_UNFLAGGED_AUDIT - n6)
    sampled_by_stratum["S5_UNFLAG_LIMITED"] = s5_pool[:n5]
    sampled_by_stratum["S6_UNFLAG_CLEAN"] = s6_pool[:n6]

    # Combine & randomize packet order (blind mix of flagged + unflagged)
    audit_items: List[Dict[str, Any]] = []
    for st in STRATA_ORDER:
        N_h = len(by_stratum[st])
        n_h = len(sampled_by_stratum[st])
        pi_h = (n_h / N_h) if N_h > 0 else 1.0
        for rec in sampled_by_stratum[st]:
            audit_items.append({
                "rec": rec,
                "stratum": st,
                "N_h": N_h,
                "n_h": n_h,
                "pi_h": pi_h,
            })

    rng.shuffle(audit_items)

    pkt_dir = priv / "audit_packets_v2"
    s1_dir = pkt_dir / "stage1_blind_skim"
    s2_dir = pkt_dir / "stage2_unsealed"
    s1_dir.mkdir(parents=True, exist_ok=True)
    s2_dir.mkdir(parents=True, exist_ok=True)

    key_map: List[Dict[str, Any]] = []
    for idx, item in enumerate(audit_items, 1):
        pkt_id = f"V2_PKT_{idx:04d}"
        rec = item["rec"]
        doi = rec["doi"]
        title = rec.get("title", "")
        full_rec = flagged_full.get(doi, rec)
        scanned_wbs = [w for w in full_rec.get("workbooks", []) if w.get("status") == "ok"]

        # Load extracted OA HTML text
        oa_text: Dict[str, Any] = {}
        if scanned_wbs and scanned_wbs[0].get("text_archive_gz"):
            tp = Path(scanned_wbs[0]["text_archive_gz"])
            if tp.exists():
                raw_txt = json.loads(gzip.decompress(tp.read_bytes()).decode("utf-8"))
                oa_text = {
                    "abstract": _scrub_text(raw_txt.get("abstract", ""), doi, title),
                    "figure_captions": [_scrub_text(c, doi, title) for c in raw_txt.get("figure_captions", [])],
                    "methods": _scrub_text(raw_txt.get("methods", ""), doi, title),
                    "supplementary_info": [_scrub_text(s, doi, title) for s in raw_txt.get("supplementary_info", [])],
                }

        # Stage 1 blind packet (NO hit flags, NO journal/DOI/title)
        wb_summaries = [_extract_blind_wb_summary(w["archive_gz"], wi) for wi, w in enumerate(scanned_wbs)]
        stage1 = {
            "packet_id": pkt_id,
            "year": rec["year"],
            "n_workbooks": len(scanned_wbs),
            "workbooks_blind": [
                {
                    "wb_idx": wi,
                    "n_sheets": w.get("n_sheets"),
                    "n_series_extracted": w.get("n_series_extracted"),
                    "truncated_rows": w.get("truncated_rows"),
                    "truncated_cols": w.get("truncated_cols"),
                    "truncated_series": w.get("truncated_series"),
                    "zero_series_reason": w.get("zero_series_reason"),
                    **wb_summaries[wi],
                }
                for wi, w in enumerate(scanned_wbs)
            ],
            "oa_text_scrubbed": oa_text,
        }
        (s1_dir / f"{pkt_id}.json").write_text(json.dumps(stage1, indent=2, default=str), encoding="utf-8")

        # Stage 2 unsealed packet (ALL automated hits + raw cells + archive_gz paths)
        all_hits_enriched: List[Dict[str, Any]] = []
        for wi, w in enumerate(scanned_wbs):
            if not w.get("is_flagged"):
                continue
            wb_f, wb_v = _load_wb_pair(w["archive_gz"])
            try:
                for chk in w.get("triggered_checks", []):
                    for hi, h in enumerate(w.get("hits", {}).get(chk, [])):
                        all_hits_enriched.append({
                            "wb_idx": wi,
                            "hit_idx_in_check": hi,
                            "check": chk,
                            "hit": h,
                            "raw_context": _extract_hit_raw_context(wb_f, wb_v, h),
                        })
            finally:
                wb_f.close()
                wb_v.close()

        stage2 = {
            "packet_id": pkt_id,
            "is_flagged": full_rec["is_flagged"],
            "triggered_checks": full_rec.get("triggered_checks", []),
            "n_total_hits": len(all_hits_enriched),
            "all_hits": all_hits_enriched,
            "wb_archive_paths": [w["archive_gz"] for w in scanned_wbs],
            "oa_text_scrubbed": oa_text,
        }
        (s2_dir / f"{pkt_id}.json").write_text(json.dumps(stage2, indent=2, default=str), encoding="utf-8")

        key_map.append({
            "packet_id": pkt_id,
            "paper_key": rec["paper_key"],
            "doi": doi,
            "journal": rec["journal"],
            "year": rec["year"],
            "cited_by_count": rec["cited_by_count"],
            "citation_tier": rec["citation_tier"],
            "stratum": item["stratum"],
            "N_h": item["N_h"],
            "n_h": item["n_h"],
            "pi_h": item["pi_h"],
            "is_flagged": full_rec["is_flagged"],
            "triggered_checks": full_rec.get("triggered_checks", []),
            "n_total_hits": len(all_hits_enriched),
        })

    (pkt_dir / "packet_key_map_PRIVATE.json").write_text(json.dumps(key_map, indent=2), encoding="utf-8")
    plan_summary = {
        "N_scan": len(scanned_papers),
        "strata_N": strata_counts,
        "strata_n": {st: len(sampled_by_stratum[st]) for st in STRATA_ORDER},
        "total_packets": len(audit_items),
        "total_flagged_packets": sum(1 for k in key_map if k["is_flagged"]),
        "total_unflagged_packets": sum(1 for k in key_map if not k["is_flagged"]),
    }
    (priv / "phase2_sampling_plan_v2.json").write_text(json.dumps(plan_summary, indent=2), encoding="utf-8")
    print(json.dumps(plan_summary, indent=2))
    return plan_summary


if __name__ == "__main__":
    build_packets()
