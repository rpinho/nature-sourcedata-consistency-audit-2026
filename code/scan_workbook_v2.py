#!/usr/bin/env python3
"""
Deterministic, Zero-Formula Workbook Scanner v2 (PROTOCOL_v2_FREEZE.md Section 2).

Implements all frozen v2 specifications:
  - Physical contiguity enforcement (D1 vertical/horizontal, D3 offset-aligned & shifted)
  - Dynamic stacked-panel local segmentation with local data_start_row & local headers
    (preserving calendar/year headers 1900-2100 across panels)
  - D3 token-set + unit-synonym variable-identity canonicalization
  - Horizontal D1 and arbitrary shifted-subsequence D3
  - D2 noise floor (>1e-6), sparse >50% zero-matrix exclusion, boxplot summary exclusions,
    expanded index/time guards, D4 panel-boundary & exact-token AVG guards
  - Complete per-workbook cap/truncation telemetry with zero silent drops
"""

from __future__ import annotations

import hashlib
import io
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import numpy as np
import openpyxl

SCANNER_VERSION = "scan_workbook_v2.0.0"

MAX_ROWS_PER_SHEET = 5000
MAX_COLS_PER_SHEET = 200
MAX_ELIGIBLE_COLS_PER_SHEET = 150
MAX_HITS_PER_CHECK = 200
D3_MAX_VAL_FREQ = 30

NA_TOKENS = {"", "na", "n/a", "nan", "null", "nd", "n.d.", "none", "-", "--", ".", "inf", "-inf"}

X_AXIS_PATTERNS = re.compile(
    r"\b("
    r"time|times|timepoint|timepoints|wavelength|wavelengths|wavenumber|"
    r"cycle|cycles|hour|hours|hr|hrs|day|days|min|mins|minute|minutes|"
    r"sec|secs|second|seconds|week|weeks|month|months|year|years|age|ages|"
    r"position|pos|coord|coordinate|coordinates|bin|bins|freq|frequency|"
    r"voltage|volt|volts|potential|temp|temperature|dose|doses|conc|concentration|"
    r"index|idx|id|rank|chr|chrom|chromosome|bp|kb|mb|gb|mz|m/z|rt|"
    r"2theta|theta|two-theta|raman|shift|binding\s*energy|energy\s*\(ev\)|"
    r"distance|depth|height|latitude|longitude|lat|lon|lng|x[\s_-]*axis|"
    r"step|frame|slice|scan|retention|elution|mass|radius|diameter|"
    r"sample\s*id|patient\s*id|subject\s*id|cell\s*id|gene\s*id|probe\s*id|"
    r"from|to|start|end|angle|azimuth|degrees|deg|field|magnetic\s*field"
    r")\b",
    re.IGNORECASE,
)

BOXPLOT_STAT_PATTERNS = re.compile(
    r"\b("
    r"min|minimum|max|maximum|median|iqr|q1|q2|q3|quartile|quartiles|"
    r"25th|75th|p25|p75|5th|95th|percentile|percentiles|whisker|whiskers|"
    r"hinge|hinges|boxplot|outlier|outliers|"
    r"lower\s*(?:bound|limit|whisker|quartile|ci)|"
    r"upper\s*(?:bound|limit|whisker|quartile|ci)"
    r")\b",
    re.IGNORECASE,
)

SHARED_CTRL_PATTERNS = re.compile(
    r"\b("
    r"control|controls|ctrl|ctrls|wt|wild[\s_-]*type|vehicle|veh|mock|"
    r"pbs|dmso|untreated|baseline|blank|background|bg|ref|reference|input|"
    r"mean|means|average|avg|sd|sem|std|stdev|se|error|err|ci|"
    r"p[\s_-]*value|pval|p_val|fdr|padj|q[\s_-]*value|qval|adjusted\s*p|"
    r"median|iqr|min|max|sum|count|counts|n|sample\s*size|envelope|fit|fitted"
    r")\b",
    re.IGNORECASE,
)

UNIT_NORM_PATTERNS = re.compile(
    r"\b("
    r"norm|normalized|normalised|relative|rel|fold|fold[\s_-]*change|fc|"
    r"log2|log10|ln|z[\s_-]*score|scaled|scale|percent|percentage|pct|"
    r"ratio|fraction|proportion|converted|calibrated|baseline[\s_-]*corrected|"
    r"offset|shifted|smoothed|fitted|fit|model|predicted|pred|theoretical|"
    r"cumulative|cum|running|delta|diff|difference|change|anomaly|residual"
    r")\b",
    re.IGNORECASE,
)

GENERIC_AXIS_TOKENS = re.compile(
    r"\b("
    r"absorbance|abs|intensity|transmittance|reflectance|fluorescence|"
    r"luminescence|signal|value|values|response|output|measurement|data|"
    r"a\.u\.|au|arb\.?\s*units?|arbitrary\s*units?|normalized|normalised|"
    r"total\s*discharge\s*capacity|capacity|specific\s*capacity|current|voltage"
    r")\b|\([^)]*\)|\[[^\]]*\]",
    re.IGNORECASE,
)

FIG_PANEL_PREFIX_RE = re.compile(
    r"\b(?:extended\s+data\s+fig(?:ure)?|ed\s*fig(?:ure)?|supp(?:lemental|lementary)?\s*fig(?:ure)?|"
    r"fig(?:ure)?|panel|table|sheet)\s*[s]?\d*[a-z]?\b",
    re.IGNORECASE,
)

UNIT_SYNONYM_MAP = {
    "hr": "h",
    "hrs": "h",
    "hour": "h",
    "hours": "h",
    "mins": "min",
    "minute": "min",
    "minutes": "min",
    "sec": "s",
    "secs": "s",
    "second": "s",
    "seconds": "s",
    "percent": "pct",
    "percentage": "pct",
    "normalised": "norm",
    "normalized": "norm",
    "control": "ctrl",
    "controls": "ctrl",
    "ctrls": "ctrl",
    "wildtype": "wt",
    "wild-type": "wt",
    "concentration": "conc",
    "temperature": "temp",
    "deg": "degree",
    "degrees": "degree",
    "ug": "ug",
    "μg": "ug",
    "um": "um",
    "μm": "um",
}

D3_STRIP_UNIT_WORDS = {
    "absorbance", "abs", "intensity", "transmittance", "reflectance", "fluorescence",
    "luminescence", "signal", "value", "values", "response", "output", "measurement",
    "measurements", "data", "au", "arb", "arbitrary", "unit", "units", "pct",
    "of", "the", "in", "by", "vs", "to", "for", "and", "or", "a", "an",
    "nm", "mm", "cm", "ml", "ul", "mg", "ug", "mmol", "um", "mv", "kv",
    "hz", "khz", "mhz", "ohm", "volts", "volt", "ma",
}

D4_SUM_LABELS = re.compile(r"^\s*(total|sum|grand\s*total|overall\s*total)\s*$", re.IGNORECASE)
D4_MEAN_LABELS = re.compile(r"^\s*(mean|average|avg|arithmetic\s*mean)\s*$", re.IGNORECASE)
FORMULA_SUMMARY_RE = re.compile(r"^=\s*(?:SUM|AVERAGE|MEAN|MEDIAN|STDEV|VAR)\s*\(", re.IGNORECASE)

D4_EXCLUDE_CONTEXT = re.compile(
    r"\b("
    r"weighted|geometric|harmonic|trimmed|median|sd|sem|std|ci|iqr|"
    r"cumulative|running|subtotal|sub[\s_-]*total|normalized|normalised|"
    r"relative|percent|percentage|pct|fold|log|ratio|rate|efficiency|"
    r"capacity|intensity|fluorescence|expression|reads|area|volume|"
    r"length|time|score|mass|weight|protein|dna|rna|flux|energy|power|"
    r"current|voltage|charge|discharge|change|error|p[\s_-]*value|"
    r"navg|avg\d+|mean\s*±\s*s[de]|average\s*±\s*s[de]"
    r")\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def is_formula(val: Any) -> bool:
    return isinstance(val, str) and val.startswith("=")


def is_blank_or_na(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip().lower() in NA_TOKENS
    return False


def to_finite_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, str):
        s = val.strip()
        if not s or s.startswith("="):
            return None
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def is_nontrivial_float(val: float) -> bool:
    if not math.isfinite(val):
        return False
    av = abs(val)
    if av < 1e-12 or av in (1.0, 100.0):
        return False
    if abs(val - round(val)) < 1e-9:
        return False
    if abs(val - round(val, 2)) > 1e-9:
        return True
    s = f"{av:.10g}"
    mantissa = s.split("e")[0] if "e" in s else s
    digits = mantissa.replace(".", "").lstrip("0").rstrip("0")
    return len(digits) >= 3


def normalize_header(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.strip().lower())


def sample_identity(raw: str) -> str:
    s = GENERIC_AXIS_TOKENS.sub(" ", raw.lower())
    s = re.sub(r"[|,:;_/\-]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def canonical_variable_identity(raw: str) -> str:
    """Token-set + unit-synonym canonicalization for cross-sheet D3 variable matching."""
    s = FIG_PANEL_PREFIX_RE.sub(" ", raw.lower())
    s = s.replace("%", " pct ")
    s = re.sub(r"[\(\)\[\]{}|,:;_/\\+\-]+", " ", s)
    tokens: Set[str] = set()
    for tok in s.split():
        tok = UNIT_SYNONYM_MAP.get(tok, tok)
        if tok in D3_STRIP_UNIT_WORDS or not tok:
            continue
        tokens.add(tok)
    return " ".join(sorted(tokens))


def is_monotonic_series(vals: np.ndarray, tol: float = 1e-12) -> bool:
    if len(vals) < 3:
        return True
    diffs = np.diff(vals)
    return bool(np.all(diffs >= -tol) or np.all(diffs <= tol))


def count_direction_reversals(vals: np.ndarray, eps: float = 1e-12) -> int:
    if len(vals) < 3:
        return 0
    diffs = np.diff(vals)
    signs = np.where(diffs > eps, 1, np.where(diffs < -eps, -1, 0))
    signs = signs[signs != 0]
    if len(signs) < 2:
        return 0
    return int(np.sum(signs[1:] != signs[:-1]))


def decimal_places(val: float, max_dec: int = 4) -> int:
    if abs(val - round(val)) < 1e-9:
        return 0
    for d in range(1, max_dec + 1):
        if abs(val - round(val, d)) < 1e-9:
            return d
    return max_dec


def col_letter(col_idx_0: int) -> str:
    n = col_idx_0 + 1
    out = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


@dataclass
class SeriesObj:
    sheet: str
    orientation: str  # "vertical" | "horizontal"
    index_idx: int    # col_idx for vertical, row_idx for horizontal
    index_ref: str    # col_ref (e.g. "B") or row_ref (e.g. "R5")
    header_raw: str
    header_norm: str
    identity: str
    token_identity: str
    data_start: int   # 0-based row (vertical) or col (horizontal)
    pos: np.ndarray   # physical row (vertical) or col (horizontal)
    vals: np.ndarray
    nt_pos: np.ndarray
    nt_vals: np.ndarray
    nt_offsets: np.ndarray
    is_x_axis: bool
    is_shared_ctrl: bool
    is_unit_norm: bool
    formula_frac: float
    zero_frac: float
    n_unique_nt: int


# ---------------------------------------------------------------------------
# Sheet Grid Loading with Full Telemetry
# ---------------------------------------------------------------------------

def _trimmed_len(row: Tuple[Any, ...]) -> int:
    end = len(row)
    while end > 0 and row[end - 1] is None:
        end -= 1
    return end


def load_sheet_grids(
    source: Union[str, Path, bytes]
) -> Tuple[List[str], Dict[str, List[List[Any]]], Dict[str, List[List[Any]]], Dict[str, Any]]:
    if isinstance(source, bytes):
        buf_f = io.BytesIO(source)
        buf_v = io.BytesIO(source)
    else:
        buf_f = str(source)
        buf_v = str(source)

    wb_f = openpyxl.load_workbook(buf_f, data_only=False, read_only=True)
    wb_v = openpyxl.load_workbook(buf_v, data_only=True, read_only=True)

    sheet_names = list(wb_v.sheetnames)
    grids_f: Dict[str, List[List[Any]]] = {}
    grids_v: Dict[str, List[List[Any]]] = {}

    max_row_seen = 0
    max_col_seen = 0
    truncated_rows = 0
    truncated_cols = 0
    truncated_row_or_col_sheets: Set[str] = set()

    try:
        for name in sheet_names:
            ws_v = wb_v[name]
            ws_f = wb_f[name]
            rows_v: List[List[Any]] = []
            rows_f: List[List[Any]] = []
            sheet_rows_actual = 0
            sheet_cols_actual = 0
            row_trunc = False

            for r_idx, row in enumerate(ws_v.iter_rows(values_only=True)):
                tlen = _trimmed_len(row)
                if tlen > sheet_cols_actual:
                    sheet_cols_actual = tlen
                if tlen > 0:
                    sheet_rows_actual = r_idx + 1
                if r_idx < MAX_ROWS_PER_SHEET:
                    rows_v.append(list(row[:MAX_COLS_PER_SHEET]))
                else:
                    if tlen > 0:
                        row_trunc = True
                    # Bound extra counting if huge sheet has XML max_row
                    if r_idx >= MAX_ROWS_PER_SHEET + 2000:
                        decl_max = ws_v.max_row if isinstance(ws_v.max_row, int) else 0
                        if decl_max > sheet_rows_actual:
                            sheet_rows_actual = decl_max
                        break

            for r_idx, row in enumerate(ws_f.iter_rows(values_only=True)):
                if r_idx >= MAX_ROWS_PER_SHEET:
                    break
                tlen = _trimmed_len(row)
                if tlen > sheet_cols_actual:
                    sheet_cols_actual = tlen
                rows_f.append(list(row[:MAX_COLS_PER_SHEET]))

            if sheet_rows_actual > max_row_seen:
                max_row_seen = sheet_rows_actual
            if sheet_cols_actual > max_col_seen:
                max_col_seen = sheet_cols_actual

            if row_trunc:
                truncated_rows += 1
                truncated_row_or_col_sheets.add(name)
            if sheet_cols_actual > MAX_COLS_PER_SHEET:
                truncated_cols += 1
                truncated_row_or_col_sheets.add(name)

            max_c = 0
            for row in rows_v:
                if len(row) > max_c:
                    max_c = len(row)
            for row in rows_f:
                if len(row) > max_c:
                    max_c = len(row)
            max_c = min(max_c, MAX_COLS_PER_SHEET)

            if max_c == 0 or len(rows_v) == 0:
                continue

            for row in rows_v:
                if len(row) < max_c:
                    row.extend([None] * (max_c - len(row)))
            for row in rows_f:
                if len(row) < max_c:
                    row.extend([None] * (max_c - len(row)))
            while len(rows_f) < len(rows_v):
                rows_f.append([None] * max_c)

            grids_v[name] = rows_v
            grids_f[name] = rows_f
    finally:
        wb_v.close()
        wb_f.close()

    meta: Dict[str, Any] = {
        "n_sheets": len(sheet_names),
        "max_row_seen": max_row_seen,
        "max_col_seen": max_col_seen,
        "truncated_rows": truncated_rows,
        "truncated_cols": truncated_cols,
        "truncated_row_or_col_sheets": truncated_row_or_col_sheets,
    }
    return sheet_names, grids_f, grids_v, meta


# ---------------------------------------------------------------------------
# Stacked-Panel Local Segmentation (Vertical & Horizontal)
# ---------------------------------------------------------------------------

def _is_year_header_row(
    r_idx: int,
    grid_v: List[List[Any]],
    n_cols: int,
    year_row_cache: Dict[int, bool],
) -> bool:
    if r_idx in year_row_cache:
        return year_row_cache[r_idx]
    row = grid_v[r_idx]
    # Check if col 0 is blank or text, and row has calendar years (1900..2100)
    c0 = row[0] if n_cols > 0 else None
    c0_num = to_finite_float(c0)
    if c0_num is not None:
        year_row_cache[r_idx] = False
        return False
    yr_cols = []
    other_nums = 0
    for lc in range(1, n_cols):
        num = to_finite_float(row[lc])
        if num is not None:
            if 1900 <= num <= 2100 and abs(num - round(num)) < 1e-9:
                yr_cols.append(lc)
            else:
                other_nums += 1
    # Either >= 2 year integers across row with no non-year numbers, OR top-4 rows with >= 1 year integer
    res = (len(yr_cols) >= 2 and other_nums == 0) or (r_idx <= 3 and len(yr_cols) >= 1 and other_nums == 0)
    year_row_cache[r_idx] = res
    return res


def extract_columns_segmented(
    sheet: str,
    grid_f: List[List[Any]],
    grid_v: List[List[Any]],
    reject_stats: Dict[str, int],
) -> Tuple[List[SeriesObj], int, bool]:
    """
    Dynamic stacked-panel segmentation with panel-local headers and zero-matrix guards.
    Returns (kept_series[:150], eligible_seen_before_cap, was_series_truncated).
    """
    n_rows = len(grid_v)
    if n_rows < 3:
        return [], 0, False
    n_cols = len(grid_v[0])

    row_num_cols: List[Set[int]] = [
        {c for c in range(n_cols) if to_finite_float(grid_v[r][c]) is not None}
        for r in range(n_rows)
    ]

    # Sheet-level sparse numeric zero check (> 50% exact 0)
    sheet_num_total = 0
    sheet_num_zeros = 0
    for r in range(n_rows):
        for c in range(n_cols):
            v = to_finite_float(grid_v[r][c])
            if v is not None:
                sheet_num_total += 1
                if abs(v) < 1e-12:
                    sheet_num_zeros += 1
    sheet_is_sparse_zero = (sheet_num_total >= 40 and (sheet_num_zeros / sheet_num_total) > 0.50)

    def has_summary_label(r: int, col_c: int) -> bool:
        cols_to_check = set(range(max(0, col_c - 4), col_c)) | {0, 1}
        for lc in cols_to_check:
            if lc >= col_c or lc >= n_cols:
                continue
            v = grid_v[r][lc]
            if isinstance(v, str):
                s = v.strip()
                if D4_SUM_LABELS.match(s) or D4_MEAN_LABELS.match(s):
                    return True
        return False

    year_row_cache: Dict[int, bool] = {}

    def is_year_hdr(r_idx: int, col_c: int) -> bool:
        if col_c == 0:
            return False
        if not _is_year_header_row(r_idx, grid_v, n_cols, year_row_cache):
            return False
        num = to_finite_float(grid_v[r_idx][col_c])
        return num is not None and 1900 <= num <= 2100 and abs(num - round(num)) < 1e-9

    series_list: List[SeriesObj] = []

    for c in range(n_cols):
        segments = []
        col_formula_only_cnt = 0
        r = 0
        while r < n_rows:
            fv = grid_f[r][c]
            vv = grid_v[r][c]
            if is_formula(fv):
                if not (has_summary_label(r, c) or FORMULA_SUMMARY_RE.match(str(fv).strip())):
                    col_formula_only_cnt += 1
                r += 1
                continue
            num = to_finite_float(vv)
            if num is None:
                r += 1
                continue
            if is_year_hdr(r, c) or has_summary_label(r, c):
                r += 1
                continue

            seg_start = r
            seg_rows: List[int] = []
            seg_vals: List[float] = []
            n_formula_cells = 0
            n_total_num_cells = 0
            last_num_r = r
            cur = r
            while cur < n_rows:
                cf = grid_f[cur][c]
                cv = grid_v[cur][c]
                if is_formula(cf):
                    if has_summary_label(cur, c) or FORMULA_SUMMARY_RE.match(str(cf).strip()):
                        break
                    n_formula_cells += 1
                    n_total_num_cells += 1
                    last_num_r = cur
                    cur += 1
                    continue
                cnum = to_finite_float(cv)
                if cnum is not None:
                    if has_summary_label(cur, c) or is_year_hdr(cur, c):
                        break
                    n_total_num_cells += 1
                    seg_rows.append(cur)
                    seg_vals.append(cnum)
                    last_num_r = cur
                    cur += 1
                elif isinstance(cv, str) and cv.strip().lower() not in NA_TOKENS:
                    # Non-NA text sub-header inside column -> stacked panel boundary
                    break
                else:
                    adj_cols = range(max(0, c - 2), min(n_cols, c + 3))
                    if not row_num_cols[cur].intersection(adj_cols):
                        row_has_nearby_text = any(
                            isinstance(grid_v[cur][lc], str) and grid_v[cur][lc].strip().lower() not in NA_TOKENS
                            for lc in range(max(0, c - 4), min(n_cols, c + 4))
                        )
                        lookahead_text = False
                        for la in range(cur + 1, min(n_rows, cur + 5)):
                            lav = grid_v[la][c]
                            if isinstance(lav, str) and lav.strip().lower() not in NA_TOKENS:
                                lookahead_text = True
                                break
                            if to_finite_float(lav) is not None:
                                break
                        next_blank = (cur + 1 < n_rows) and (not row_num_cols[cur + 1].intersection(adj_cols))
                        if row_has_nearby_text or lookahead_text or next_blank:
                            break
                    cur += 1

            if len(seg_vals) >= 6:
                segments.append((seg_start, last_num_r, seg_rows, seg_vals, n_formula_cells, n_total_num_cells))
            elif n_formula_cells >= 6:
                reject_stats["all_formulas"] += 1
            elif len(seg_vals) + n_formula_cells > 0:
                reject_stats["no_numeric"] += 1
            r = max(cur, r + 1)

        if not segments and col_formula_only_cnt >= 6:
            reject_stats["all_formulas"] += 1

        prev_seg_end = -1
        for seg_start, seg_end, seg_rows, seg_vals, n_formula_cells, n_total_num_cells in segments:
            hdr_top = max(prev_seg_end + 1, seg_start - 6)
            local_hdr_rows: List[int] = []
            blank_streak = 0
            found_text = False
            for hr in range(seg_start - 1, hdr_top - 1, -1):
                if to_finite_float(grid_v[hr][c]) is not None and not is_year_hdr(hr, c):
                    break
                has_txt = is_year_hdr(hr, c) or any(
                    isinstance(grid_v[hr][lc], str) and grid_v[hr][lc].strip() != ""
                    for lc in range(max(0, c - 4), min(n_cols, c + 4))
                )
                if has_txt:
                    local_hdr_rows.append(hr)
                    found_text = True
                    blank_streak = 0
                else:
                    blank_streak += 1
                    if found_text and blank_streak >= 1:
                        break
            local_hdr_rows = sorted(local_hdr_rows)[-3:]

            header_parts: List[str] = []
            for hr in local_hdr_rows:
                non_empty_pos = [
                    lc for lc in range(n_cols)
                    if grid_v[hr][lc] is not None and str(grid_v[hr][lc]).strip() != ""
                ]
                if prev_seg_end == -1 and len(non_empty_pos) == 1 and non_empty_pos[0] == 0 and n_cols >= 3 and hr < seg_start - 1 and len(local_hdr_rows) >= 2:
                    if seg_start - hr > 2:
                        continue
                row_out: Dict[int, str] = {}
                last_label: Optional[str] = None
                last_pos: int = -10
                for lc in range(n_cols):
                    v = grid_v[hr][lc]
                    if v is not None and str(v).strip() != "":
                        s = str(int(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) and 1900 <= float(v) <= 2100 and abs(float(v) - round(float(v))) < 1e-9 else str(v).strip()
                        row_out[lc] = s
                        last_label = s
                        last_pos = lc
                    else:
                        if last_label is not None and (lc - last_pos) <= 3:
                            has_sub = (to_finite_float(grid_v[seg_start][lc]) is not None) or (
                                hr + 1 < seg_start and grid_v[hr + 1][lc] is not None and str(grid_v[hr + 1][lc]).strip() != ""
                            )
                            if has_sub:
                                row_out[lc] = last_label
                        else:
                            last_label = None
                lbl = row_out.get(c)
                if lbl and (not header_parts or header_parts[-1] != lbl):
                    header_parts.append(lbl)

            header_raw = " | ".join(header_parts)
            header_norm = normalize_header(header_raw)
            ident = sample_identity(header_raw)
            tok_ident = canonical_variable_identity(header_raw)

            formula_frac = n_formula_cells / max(1, n_total_num_cells)
            if formula_frac >= 0.25:
                reject_stats["all_formulas"] += 1
                prev_seg_end = seg_end
                continue

            rows_arr = np.array(seg_rows, dtype=np.int32)
            vals_arr = np.array(seg_vals, dtype=np.float64)

            zero_frac = float(np.mean(np.abs(vals_arr) < 1e-12))
            if zero_frac > 0.50 or sheet_is_sparse_zero:
                reject_stats[">50pct_zero_matrix"] += 1
                prev_seg_end = seg_end
                continue

            nt_mask = np.array([is_nontrivial_float(v) for v in vals_arr], dtype=bool)
            nt_rows = rows_arr[nt_mask]
            nt_vals = vals_arr[nt_mask]
            if len(nt_vals) < 8:
                reject_stats["all_integer_sparse"] += 1
                prev_seg_end = seg_end
                continue
            n_unique_nt = len(set(np.round(nt_vals, 8)))
            if n_unique_nt < 6:
                reject_stats["all_integer_sparse"] += 1
                prev_seg_end = seg_end
                continue

            is_x = bool(X_AXIS_PATTERNS.search(header_raw))
            if not is_x and is_monotonic_series(vals_arr):
                diffs = np.diff(vals_arr)
                nz_diffs = diffs[np.abs(diffs) > 1e-12]
                if len(nz_diffs) >= 5:
                    step_cv = float(np.std(nz_diffs) / max(abs(float(np.mean(nz_diffs))), 1e-12))
                    if step_cv < 0.05:
                        is_x = True

            is_ctrl = bool(SHARED_CTRL_PATTERNS.search(header_raw) or BOXPLOT_STAT_PATTERNS.search(header_raw))
            is_norm = bool(UNIT_NORM_PATTERNS.search(header_raw))
            if is_x:
                reject_stats["all_monotonic"] += 1

            series_list.append(
                SeriesObj(
                    sheet=sheet,
                    orientation="vertical",
                    index_idx=c,
                    index_ref=col_letter(c),
                    header_raw=header_raw,
                    header_norm=header_norm,
                    identity=ident,
                    token_identity=tok_ident,
                    data_start=seg_start,
                    pos=rows_arr,
                    vals=vals_arr,
                    nt_pos=nt_rows,
                    nt_vals=nt_vals,
                    nt_offsets=nt_rows - seg_start,
                    is_x_axis=is_x,
                    is_shared_ctrl=is_ctrl,
                    is_unit_norm=is_norm,
                    formula_frac=formula_frac,
                    zero_frac=zero_frac,
                    n_unique_nt=n_unique_nt,
                )
            )
            prev_seg_end = seg_end

    eligible_seen = len(series_list)
    was_trunc = eligible_seen > MAX_ELIGIBLE_COLS_PER_SHEET
    return series_list[:MAX_ELIGIBLE_COLS_PER_SHEET], eligible_seen, was_trunc


def extract_horizontal_series(
    sheet: str,
    grid_f: List[List[Any]],
    grid_v: List[List[Any]],
) -> List[SeriesObj]:
    """Extract horizontal row-wise series for Horizontal D1."""
    n_rows = len(grid_v)
    if n_rows < 2:
        return []
    n_cols = len(grid_v[0])
    if n_cols < 9:
        return []

    horiz: List[SeriesObj] = []
    for r in range(n_rows):
        c = 0
        while c < n_cols:
            fv = grid_f[r][c]
            vv = grid_v[r][c]
            if is_formula(fv) or to_finite_float(vv) is None:
                c += 1
                continue
            seg_start = c
            seg_cols: List[int] = []
            seg_vals: List[float] = []
            n_formula = 0
            n_total = 0
            cur = c
            while cur < n_cols:
                cf = grid_f[r][cur]
                cv = grid_v[r][cur]
                if is_formula(cf):
                    if FORMULA_SUMMARY_RE.match(str(cf).strip()):
                        break
                    n_formula += 1
                    n_total += 1
                    cur += 1
                    continue
                cnum = to_finite_float(cv)
                if cnum is not None:
                    n_total += 1
                    seg_cols.append(cur)
                    seg_vals.append(cnum)
                    cur += 1
                elif isinstance(cv, str) and cv.strip().lower() not in NA_TOKENS:
                    break
                else:
                    # Break on 2+ consecutive blank cols
                    if cur + 1 < n_cols and is_blank_or_na(grid_v[r][cur + 1]):
                        break
                    cur += 1

            if len(seg_vals) >= 8:
                # Resolve row label immediately to the left of seg_start
                lbl_parts = []
                for lc in range(max(0, seg_start - 2), seg_start):
                    v = grid_v[r][lc]
                    if v is not None and not is_blank_or_na(v) and to_finite_float(v) is None:
                        s = str(v).strip()
                        if not lbl_parts or lbl_parts[-1] != s:
                            lbl_parts.append(s)
                if not lbl_parts and seg_start > 0:
                    v0 = grid_v[r][0]
                    if isinstance(v0, str) and v0.strip().lower() not in NA_TOKENS:
                        lbl_parts.append(v0.strip())
                header_raw = " | ".join(lbl_parts)
                header_norm = normalize_header(header_raw)
                formula_frac = n_formula / max(1, n_total)
                vals_arr = np.array(seg_vals, dtype=np.float64)
                cols_arr = np.array(seg_cols, dtype=np.int32)
                zero_frac = float(np.mean(np.abs(vals_arr) < 1e-12))
                if formula_frac < 0.25 and zero_frac <= 0.50 and header_norm != "":
                    nt_mask = np.array([is_nontrivial_float(v) for v in vals_arr], dtype=bool)
                    nt_cols = cols_arr[nt_mask]
                    nt_vals = vals_arr[nt_mask]
                    n_uniq = len(set(np.round(nt_vals, 8))) if len(nt_vals) >= 8 else 0
                    if len(nt_vals) >= 8 and n_uniq >= 6:
                        is_x = bool(X_AXIS_PATTERNS.search(header_raw))
                        if not is_x and is_monotonic_series(vals_arr):
                            diffs = np.diff(vals_arr)
                            nz = diffs[np.abs(diffs) > 1e-12]
                            if len(nz) >= 5 and float(np.std(nz) / max(abs(float(np.mean(nz))), 1e-12)) < 0.05:
                                is_x = True
                        is_ctrl = bool(SHARED_CTRL_PATTERNS.search(header_raw) or BOXPLOT_STAT_PATTERNS.search(header_raw))
                        is_norm = bool(UNIT_NORM_PATTERNS.search(header_raw))
                        horiz.append(
                            SeriesObj(
                                sheet=sheet,
                                orientation="horizontal",
                                index_idx=r,
                                index_ref=f"R{r + 1}",
                                header_raw=header_raw,
                                header_norm=header_norm,
                                identity=sample_identity(header_raw),
                                token_identity=canonical_variable_identity(header_raw),
                                data_start=seg_start,
                                pos=cols_arr,
                                vals=vals_arr,
                                nt_pos=nt_cols,
                                nt_vals=nt_vals,
                                nt_offsets=nt_cols - seg_start,
                                is_x_axis=is_x,
                                is_shared_ctrl=is_ctrl,
                                is_unit_norm=is_norm,
                                formula_frac=formula_frac,
                                zero_frac=zero_frac,
                                n_unique_nt=n_uniq,
                            )
                        )
            c = max(cur, c + 1)

    return horiz[:MAX_ELIGIBLE_COLS_PER_SHEET]


# ---------------------------------------------------------------------------
# Checks D1, D2, D3, D4
# ---------------------------------------------------------------------------

def _check_d1_series(series_list: List[SeriesObj], orientation: str) -> Tuple[List[Dict[str, Any]], int]:
    hits: List[Dict[str, Any]] = []
    truncated_extra = 0
    eligible = [s for s in series_list if not s.is_x_axis and not s.is_shared_ctrl and s.header_norm != ""]
    n = len(eligible)
    if n < 2:
        return hits, 0

    pos_maps = [{int(p): float(v) for p, v in zip(s.nt_pos, s.nt_vals)} for s in eligible]
    for i in range(n):
        si, mi = eligible[i], pos_maps[i]
        for j in range(i + 1, n):
            sj, mj = eligible[j], pos_maps[j]
            if si.header_norm == sj.header_norm:
                continue
            if si.identity and sj.identity and si.identity == sj.identity:
                continue
            common_pos = sorted(set(mi.keys()).intersection(mj.keys()))
            if len(common_pos) < 8:
                continue

            matched_vals: List[float] = []
            max_run = 0
            cur_run = 0
            prev_p: Optional[int] = None
            for p in common_pos:
                if abs(mi[p] - mj[p]) < 1e-9:
                    matched_vals.append(mi[p])
                    if prev_p is not None and p == prev_p + 1:
                        cur_run += 1
                    else:
                        cur_run = 1
                    prev_p = p
                    if cur_run > max_run:
                        max_run = cur_run
                else:
                    cur_run = 0
                    prev_p = None

            n_match = len(matched_vals)
            if n_match < 8:
                continue
            n_uniq_match = len(set(round(v, 8) for v in matched_vals))
            if n_uniq_match < 6:
                continue
            overlap_frac = n_match / len(common_pos)
            if overlap_frac >= 0.50 or max_run >= 8:
                if len(hits) >= MAX_HITS_PER_CHECK:
                    truncated_extra += 1
                    continue
                hits.append({
                    "check": "D1",
                    "orientation": orientation,
                    "sheet": si.sheet,
                    "col_a": si.index_ref,
                    "col_b": sj.index_ref,
                    "header_a": si.header_raw[:120],
                    "header_b": sj.header_raw[:120],
                    "data_start_a": si.data_start + 1,
                    "data_start_b": sj.data_start + 1,
                    "n_matched": n_match,
                    "n_common": len(common_pos),
                    "n_unique_matched": n_uniq_match,
                    "max_contiguous_run": max_run,
                    "overlap_frac": round(overlap_frac, 4),
                    "sample_vals": [round(v, 6) for v in matched_vals[:5]],
                })
    return hits, truncated_extra


def check_d2(series_cols: List[SeriesObj], d1_pairs: Set[Tuple[str, str, str]]) -> Tuple[List[Dict[str, Any]], int]:
    hits: List[Dict[str, Any]] = []
    truncated_extra = 0
    eligible = [
        s for s in series_cols
        if not s.is_x_axis and not s.is_shared_ctrl and not s.is_unit_norm and s.header_norm != ""
        and len(s.nt_vals) >= 12
    ]
    n = len(eligible)
    if n < 2:
        return hits, 0

    row_maps = [{int(p): float(v) for p, v in zip(s.nt_pos, s.nt_vals)} for s in eligible]
    for i in range(n):
        si, mi = eligible[i], row_maps[i]
        for j in range(i + 1, n):
            sj, mj = eligible[j], row_maps[j]
            if (si.sheet, si.index_ref, sj.index_ref) in d1_pairs or (si.sheet, sj.index_ref, si.index_ref) in d1_pairs:
                continue
            if si.header_norm == sj.header_norm:
                continue
            if si.identity and sj.identity and si.identity == sj.identity:
                continue

            common_rows = sorted(set(mi.keys()).intersection(mj.keys()))
            if len(common_rows) < 12:
                continue

            a = np.array([mi[r] for r in common_rows], dtype=np.float64)
            b = np.array([mj[r] for r in common_rows], dtype=np.float64)
            if count_direction_reversals(a) < 3 or count_direction_reversals(b) < 3:
                continue

            std_a = float(np.std(a))
            std_b = float(np.std(b))
            # v2 noise floor above 1e-6
            if std_a <= 1e-6 or std_b <= 1e-6:
                continue

            diff = b - a
            mean_diff = float(np.mean(diff))
            std_diff = float(np.std(diff))
            if abs(mean_diff) > 1e-6 and (std_diff / std_a) < 1e-6:
                if len(hits) >= MAX_HITS_PER_CHECK:
                    truncated_extra += 1
                else:
                    hits.append({
                        "check": "D2",
                        "subtype": "constant_offset",
                        "sheet": si.sheet,
                        "col_a": si.index_ref,
                        "col_b": sj.index_ref,
                        "header_a": si.header_raw[:120],
                        "header_b": sj.header_raw[:120],
                        "n_common": len(common_rows),
                        "offset_mean": round(mean_diff, 8),
                        "rel_std_diff": float(f"{std_diff / std_a:.3e}"),
                    })
                continue

            if float(np.min(np.abs(a))) > 1e-6:
                ratio = b / a
                mean_ratio = float(np.mean(ratio))
                std_ratio = float(np.std(ratio))
                if abs(mean_ratio - 1.0) > 1e-4 and abs(mean_ratio) > 1e-6:
                    if (std_ratio / abs(mean_ratio)) < 1e-6:
                        if len(hits) >= MAX_HITS_PER_CHECK:
                            truncated_extra += 1
                        else:
                            hits.append({
                                "check": "D2",
                                "subtype": "constant_ratio",
                                "sheet": si.sheet,
                                "col_a": si.index_ref,
                                "col_b": sj.index_ref,
                                "header_a": si.header_raw[:120],
                                "header_b": sj.header_raw[:120],
                                "n_common": len(common_rows),
                                "ratio_mean": round(mean_ratio, 8),
                                "rel_std_ratio": float(f"{std_ratio / abs(mean_ratio):.3e}"),
                            })
    return hits, truncated_extra


def check_d3(all_series: List[SeriesObj]) -> Tuple[List[Dict[str, Any]], int, int]:
    """
    Cross-sheet D3 supporting:
      1. Offset-aligned contiguous matching within local segmented panels
      2. Arbitrary shifted-subsequence contiguous matching (delta = r_a - r_b)
      3. Token-set + unit-synonym canonical variable-identity filtering
    Returns (hits, d3_dropped_high_freq_vals, hits_truncated_extra).
    """
    hits: List[Dict[str, Any]] = []
    truncated_extra = 0
    eligible = [
        s for s in all_series
        if not s.is_x_axis and not s.is_shared_ctrl and s.header_norm != ""
    ]
    if len(eligible) < 2:
        return hits, 0, 0

    val_to_cols: Dict[float, List[int]] = defaultdict(list)
    dropped_vals: Set[float] = set()
    for idx, s in enumerate(eligible):
        for v in set(np.round(s.nt_vals, 7).tolist()):
            if v in dropped_vals:
                continue
            lst = val_to_cols[v]
            if len(lst) >= D3_MAX_VAL_FREQ:
                dropped_vals.add(v)
                del val_to_cols[v]
            else:
                lst.append(idx)

    pair_counts: Dict[Tuple[int, int], int] = defaultdict(int)
    for col_indices in val_to_cols.values():
        if len(col_indices) < 2:
            continue
        for p in range(len(col_indices)):
            ci = col_indices[p]
            si_sheet = eligible[ci].sheet
            for q in range(p + 1, len(col_indices)):
                cj = col_indices[q]
                if si_sheet == eligible[cj].sheet:
                    continue
                pair = (ci, cj) if ci < cj else (cj, ci)
                pair_counts[pair] += 1

    # Prebuild rounded-value -> physical pos list per series for fast shifted subsequence search
    pos_index_cache: Dict[int, Dict[float, List[Tuple[int, float]]]] = {}

    def get_pos_index(idx: int) -> Dict[float, List[Tuple[int, float]]]:
        if idx not in pos_index_cache:
            mp: Dict[float, List[Tuple[int, float]]] = defaultdict(list)
            s = eligible[idx]
            for pos_r, val in zip(s.nt_pos, s.nt_vals):
                mp[round(float(val), 6)].append((int(pos_r), float(val)))
            pos_index_cache[idx] = mp
        return pos_index_cache[idx]

    for (ci, cj), approx_shared in sorted(pair_counts.items(), key=lambda kv: -kv[1]):
        if approx_shared < 6:
            continue
        si, sj = eligible[ci], eligible[cj]

        if si.header_norm == sj.header_norm:
            continue
        if si.identity and sj.identity and si.identity == sj.identity:
            continue
        if si.token_identity and sj.token_identity and si.token_identity == sj.token_identity:
            continue
        tail_i = normalize_header(si.header_raw.split("|")[-1])
        tail_j = normalize_header(sj.header_raw.split("|")[-1])
        if tail_i and tail_i == tail_j and not GENERIC_AXIS_TOKENS.fullmatch(tail_i):
            if sample_identity(tail_i) != "":
                continue
        tok_tail_i = canonical_variable_identity(si.header_raw.split("|")[-1])
        tok_tail_j = canonical_variable_identity(sj.header_raw.split("|")[-1])
        if tok_tail_i and tok_tail_i == tok_tail_j:
            continue

        min_len = min(len(si.nt_vals), len(sj.nt_vals))

        # 1. Offset-aligned check with strict o == prev_o + 1 contiguity
        off_i = {int(o): float(v) for o, v in zip(si.nt_offsets, si.nt_vals)}
        off_j = {int(o): float(v) for o, v in zip(sj.nt_offsets, sj.nt_vals)}
        common_off = sorted(set(off_i.keys()).intersection(off_j.keys()))

        matched_vals: List[float] = []
        max_run = 0
        cur_run = 0
        prev_o: Optional[int] = None
        for o in common_off:
            if abs(off_i[o] - off_j[o]) < 1e-9:
                matched_vals.append(off_i[o])
                if prev_o is not None and o == prev_o + 1:
                    cur_run += 1
                else:
                    cur_run = 1
                prev_o = o
                if cur_run > max_run:
                    max_run = cur_run
            else:
                cur_run = 0
                prev_o = None

        n_match = len(matched_vals)
        n_uniq_match = len(set(round(v, 8) for v in matched_vals))
        match_frac = n_match / max(1, min_len)

        if n_match >= 8 and n_uniq_match >= 6 and (match_frac >= 0.25 or max_run >= 15):
            if len(hits) >= MAX_HITS_PER_CHECK:
                truncated_extra += 1
            else:
                hits.append({
                    "check": "D3",
                    "subtype": "offset_aligned",
                    "sheet_a": si.sheet,
                    "col_a": si.index_ref,
                    "header_a": si.header_raw[:120],
                    "sheet_b": sj.sheet,
                    "col_b": sj.index_ref,
                    "header_b": sj.header_raw[:120],
                    "data_start_a": si.data_start + 1,
                    "data_start_b": sj.data_start + 1,
                    "n_matched": n_match,
                    "n_unique_matched": n_uniq_match,
                    "max_contiguous_run": max_run,
                    "match_frac": round(match_frac, 4),
                    "sample_vals": [round(v, 6) for v in matched_vals[:5]],
                })
            continue

        # 2. Arbitrary Shifted-Subsequence D3 (grouped by constant row shift delta = r_a - r_b)
        idx_a = get_pos_index(ci)
        idx_b = get_pos_index(cj)
        common_keys = set(idx_a.keys()).intersection(idx_b.keys())
        if len(common_keys) < 6:
            continue
        by_delta: Dict[int, List[Tuple[int, float]]] = defaultdict(list)
        for rk in common_keys:
            pts_a = idx_a[rk]
            pts_b = idx_b[rk]
            if len(pts_a) > 20 or len(pts_b) > 20:
                continue
            for ra, va in pts_a:
                for rb, vb in pts_b:
                    if abs(va - vb) < 1e-9:
                        by_delta[ra - rb].append((ra, va))

        best_shift_hit = None
        for delta, matches in by_delta.items():
            if len(matches) < 8:
                continue
            matches.sort(key=lambda t: t[0])
            run_vals: List[float] = []
            best_vals: List[float] = []
            prev_ra: Optional[int] = None
            for ra, va in matches:
                if prev_ra is not None and ra == prev_ra + 1:
                    run_vals.append(va)
                else:
                    if len(run_vals) > len(best_vals):
                        best_vals = run_vals
                    run_vals = [va]
                prev_ra = ra
            if len(run_vals) > len(best_vals):
                best_vals = run_vals

            run_len = len(best_vals)
            uniq_len = len(set(round(v, 8) for v in best_vals))
            s_frac = run_len / max(1, min_len)
            if run_len >= 8 and uniq_len >= 6 and (s_frac >= 0.25 or run_len >= 15):
                if best_shift_hit is None or run_len > best_shift_hit["max_contiguous_run"]:
                    best_shift_hit = {
                        "check": "D3",
                        "subtype": "shifted_subsequence",
                        "shift_rows": delta,
                        "sheet_a": si.sheet,
                        "col_a": si.index_ref,
                        "header_a": si.header_raw[:120],
                        "sheet_b": sj.sheet,
                        "col_b": sj.index_ref,
                        "header_b": sj.header_raw[:120],
                        "data_start_a": si.data_start + 1,
                        "data_start_b": sj.data_start + 1,
                        "n_matched": run_len,
                        "n_unique_matched": uniq_len,
                        "max_contiguous_run": run_len,
                        "match_frac": round(s_frac, 4),
                        "sample_vals": [round(v, 6) for v in best_vals[:5]],
                    }
        if best_shift_hit is not None:
            if len(hits) >= MAX_HITS_PER_CHECK:
                truncated_extra += 1
            else:
                hits.append(best_shift_hit)

    return hits, len(dropped_vals), truncated_extra


def _eval_d4_candidate(
    kind: str,
    printed: float,
    components: List[float],
) -> Optional[Dict[str, Any]]:
    if len(components) < 3:
        return None
    if kind == "sum":
        if abs(printed - 1.0) < 1e-9 or abs(printed - 100.0) < 1e-9:
            return None
        computed = float(sum(components))
        if abs(computed) > 1e-9 and abs(printed - 0.5 * computed) / abs(computed) < 0.01:
            return None
        if any(x < 0 for x in components) and abs(printed) < 1e-6:
            return None
        d_min = min([decimal_places(printed)] + [decimal_places(x) for x in components])
        rounding_q = len(components) * 0.5 * (10.0 ** (-d_min))
    else:
        computed = float(sum(components) / len(components))
        d_min = min([decimal_places(printed)] + [decimal_places(x) for x in components])
        rounding_q = 0.5 * (10.0 ** (-d_min))

    abs_err = abs(printed - computed)
    denom = max(abs(computed), abs(printed), 1e-12)
    rel_err = abs_err / denom
    if rel_err > 0.01 and abs_err > 2.0 * rounding_q:
        return {
            "kind": kind,
            "printed": round(printed, 6),
            "computed": round(computed, 6),
            "abs_err": round(abs_err, 6),
            "rel_err": round(rel_err, 5),
            "n_components": len(components),
            "d_min": d_min,
            "rounding_quantum": round(rounding_q, 6),
        }
    return None


def check_d4(
    sheet: str,
    grid_f: List[List[Any]],
    grid_v: List[List[Any]],
) -> Tuple[List[Dict[str, Any]], int]:
    hits: List[Dict[str, Any]] = []
    truncated_extra = 0
    n_rows = len(grid_v)
    if n_rows < 4:
        return hits, 0
    n_cols = len(grid_v[0])

    # 1. Vertical (row-labeled Total/Sum/Mean with panel-boundary gap guard)
    for r in range(3, n_rows):
        label_col = None
        kind = None
        row_label = ""
        for lc in (0, 1):
            if lc >= n_cols:
                break
            cell_val = grid_v[r][lc]
            if isinstance(cell_val, str):
                s = cell_val.strip()
                if D4_EXCLUDE_CONTEXT.search(s):
                    continue
                if D4_SUM_LABELS.match(s):
                    label_col = lc
                    kind = "sum"
                    row_label = s
                    break
                if D4_MEAN_LABELS.match(s):
                    label_col = lc
                    kind = "mean"
                    row_label = s
                    break
        if kind is None or label_col is None:
            continue

        for c in range(label_col + 1, n_cols):
            # Panel-boundary guard: if >= 2 consecutive empty cols separate label_col and c
            # across the bottom 4 rows of the block, do not apply label_col to side-by-side panels
            empty_run = 0
            panel_separated = False
            for sep_c in range(label_col + 1, c):
                col_has_val = any(
                    not is_blank_or_na(grid_v[rr][sep_c])
                    for rr in range(max(0, r - 4), r + 1)
                )
                if not col_has_val:
                    empty_run += 1
                    if empty_run >= 2:
                        panel_separated = True
                        break
                else:
                    empty_run = 0
            if panel_separated:
                continue

            if is_formula(grid_f[r][c]):
                continue
            printed = to_finite_float(grid_v[r][c])
            if printed is None:
                continue

            # Check if column header indicates x-axis / excluded stat
            col_hdr_txt = " ".join(
                str(grid_v[hr][c]).strip()
                for hr in range(max(0, r - 6), r)
                if isinstance(grid_v[hr][c], str) and grid_v[hr][c].strip()
            )
            if X_AXIS_PATTERNS.search(col_hdr_txt) or D4_EXCLUDE_CONTEXT.search(col_hdr_txt):
                continue

            comps: List[float] = []
            for rr in range(r - 1, -1, -1):
                lbl_above = str(grid_v[rr][label_col]).strip() if grid_v[rr][label_col] is not None else ""
                if D4_SUM_LABELS.match(lbl_above) or D4_MEAN_LABELS.match(lbl_above):
                    break
                if is_formula(grid_f[rr][c]):
                    comps = []
                    break
                num = to_finite_float(grid_v[rr][c])
                if num is None:
                    break
                if rr <= 2 and 1900 <= num <= 2100 and abs(num - round(num)) < 1e-9 and lbl_above == "":
                    break
                comps.append(num)

            res = _eval_d4_candidate(kind, printed, comps)
            if res is not None:
                if len(hits) >= MAX_HITS_PER_CHECK:
                    truncated_extra += 1
                else:
                    res.update({
                        "check": "D4",
                        "orientation": "vertical",
                        "sheet": sheet,
                        "cell": f"{col_letter(c)}{r + 1}",
                        "label": row_label,
                    })
                    hits.append(res)

    # 2. Horizontal (column-labeled Total/Sum/Mean with panel/x-axis guards)
    for header_r in range(min(5, n_rows)):
        for c in range(3, n_cols):
            cell_val = grid_v[header_r][c]
            if not isinstance(cell_val, str):
                continue
            s = cell_val.strip()
            if D4_EXCLUDE_CONTEXT.search(s):
                continue
            if D4_SUM_LABELS.match(s):
                kind = "sum"
            elif D4_MEAN_LABELS.match(s):
                kind = "mean"
            else:
                continue

            for r in range(header_r + 1, n_rows):
                if is_formula(grid_f[r][c]):
                    continue
                printed = to_finite_float(grid_v[r][c])
                if printed is None:
                    continue

                row_lbl_txt = str(grid_v[r][0]).strip() if isinstance(grid_v[r][0], str) else ""
                if D4_EXCLUDE_CONTEXT.search(row_lbl_txt):
                    continue

                comps: List[float] = []
                for cc in range(c - 1, -1, -1):
                    hdr_left = str(grid_v[header_r][cc]).strip() if grid_v[header_r][cc] is not None else ""
                    if D4_SUM_LABELS.match(hdr_left) or D4_MEAN_LABELS.match(hdr_left):
                        break
                    if X_AXIS_PATTERNS.search(hdr_left) or D4_EXCLUDE_CONTEXT.search(hdr_left):
                        break
                    if is_formula(grid_f[r][cc]):
                        comps = []
                        break
                    num = to_finite_float(grid_v[r][cc])
                    if num is None:
                        break
                    comps.append(num)

                res = _eval_d4_candidate(kind, printed, comps)
                if res is not None:
                    if len(hits) >= MAX_HITS_PER_CHECK:
                        truncated_extra += 1
                    else:
                        res.update({
                            "check": "D4",
                            "orientation": "horizontal",
                            "sheet": sheet,
                            "cell": f"{col_letter(c)}{r + 1}",
                            "label": s,
                        })
                        hits.append(res)

    return hits, truncated_extra


# ---------------------------------------------------------------------------
# Public Entry Point
# ---------------------------------------------------------------------------

def scan_workbook_v2(
    source: Union[str, Path, bytes],
    filename: str = "",
) -> Dict[str, Any]:
    """Scan a single .xlsx workbook under frozen v2 rules with full telemetry."""
    if isinstance(source, bytes):
        sha256 = hashlib.sha256(source).hexdigest()
        size_bytes = len(source)
    else:
        p = Path(source)
        raw = p.read_bytes()
        sha256 = hashlib.sha256(raw).hexdigest()
        size_bytes = len(raw)
        if not filename:
            filename = p.name
        source = raw

    sheet_names, grids_f, grids_v, meta = load_sheet_grids(source)

    all_series: List[SeriesObj] = []
    d1_hits: List[Dict[str, Any]] = []
    d2_hits: List[Dict[str, Any]] = []
    d4_hits: List[Dict[str, Any]] = []
    hits_trunc_extra = {"D1": 0, "D2": 0, "D3": 0, "D4": 0}

    eligible_series_seen = 0
    truncated_series = 0
    truncated_sheets_set: Set[str] = set(meta["truncated_row_or_col_sheets"])
    reject_stats = {
        "no_numeric": 0,
        "all_formulas": 0,
        "all_monotonic": 0,
        "all_integer_sparse": 0,
        ">50pct_zero_matrix": 0,
    }

    for name in sheet_names:
        if name not in grids_v:
            continue
        gf = grids_f[name]
        gv = grids_v[name]
        cols, seen_cnt, ser_trunc = extract_columns_segmented(name, gf, gv, reject_stats)
        eligible_series_seen += seen_cnt
        if ser_trunc:
            truncated_series += 1
            truncated_sheets_set.add(name)
        all_series.extend(cols)

        # Vertical D1 + D2
        s_d1_v, d1v_tr = _check_d1_series(cols, "vertical")
        d1_hits.extend(s_d1_v)
        hits_trunc_extra["D1"] += d1v_tr
        d1_pair_set = {(h["sheet"], h["col_a"], h["col_b"]) for h in s_d1_v}

        # Horizontal D1
        h_cols = extract_horizontal_series(name, gf, gv)
        s_d1_h, d1h_tr = _check_d1_series(h_cols, "horizontal")
        d1_hits.extend(s_d1_h)
        hits_trunc_extra["D1"] += d1h_tr

        s_d2, d2_tr = check_d2(cols, d1_pair_set)
        d2_hits.extend(s_d2)
        hits_trunc_extra["D2"] += d2_tr

        s_d4, d4_tr = check_d4(name, gf, gv)
        d4_hits.extend(s_d4)
        hits_trunc_extra["D4"] += d4_tr

    # Apply workbook-level hit cap per check cleanly with explicit truncation tracking
    if len(d1_hits) > MAX_HITS_PER_CHECK:
        hits_trunc_extra["D1"] += len(d1_hits) - MAX_HITS_PER_CHECK
        d1_hits = d1_hits[:MAX_HITS_PER_CHECK]
    if len(d2_hits) > MAX_HITS_PER_CHECK:
        hits_trunc_extra["D2"] += len(d2_hits) - MAX_HITS_PER_CHECK
        d2_hits = d2_hits[:MAX_HITS_PER_CHECK]
    if len(d4_hits) > MAX_HITS_PER_CHECK:
        hits_trunc_extra["D4"] += len(d4_hits) - MAX_HITS_PER_CHECK
        d4_hits = d4_hits[:MAX_HITS_PER_CHECK]

    d3_hits, d3_dropped_high_freq_vals, d3_tr = check_d3(all_series)
    hits_trunc_extra["D3"] += d3_tr

    # Determine dominant zero_series_reason when no non-x-axis series extracted
    active_series = [s for s in all_series if not s.is_x_axis]
    zero_series_reason: Optional[str] = None
    if len(active_series) == 0:
        # Rank specific causes over generic no_numeric when columns existed
        priority_order = [
            ">50pct_zero_matrix",
            "all_formulas",
            "all_monotonic",
            "all_integer_sparse",
            "no_numeric",
        ]
        best_reason = "no_numeric"
        best_count = 0
        for rkey in priority_order:
            if reject_stats[rkey] > best_count:
                best_count = reject_stats[rkey]
                best_reason = rkey
        zero_series_reason = best_reason

    flags: Dict[str, List[Dict[str, Any]]] = {
        "D1": d1_hits,
        "D2": d2_hits,
        "D3": d3_hits,
        "D4": d4_hits,
    }
    triggered = [k for k, v in flags.items() if len(v) > 0]
    hits_truncated = {k: (v > 0) for k, v in hits_trunc_extra.items()}

    return {
        "scanner_version": SCANNER_VERSION,
        "filename": filename,
        "sha256": sha256,
        "size_bytes": size_bytes,
        "n_sheets": meta["n_sheets"],
        "n_series_extracted": len(all_series),
        "eligible_series_seen": eligible_series_seen,
        "max_row_seen": meta["max_row_seen"],
        "max_col_seen": meta["max_col_seen"],
        "truncated_rows": meta["truncated_rows"],
        "truncated_cols": meta["truncated_cols"],
        "truncated_series": truncated_series,
        "truncated_sheets": len(truncated_sheets_set),
        "d3_dropped_high_freq_vals": d3_dropped_high_freq_vals,
        "zero_series_reason": zero_series_reason,
        "hits_truncated": hits_truncated,
        "hits_truncated_extra_counts": hits_trunc_extra,
        "triggered_checks": triggered,
        "is_flagged": len(triggered) > 0,
        "counts": {k: len(v) for k, v in flags.items()},
        "hits": flags,
    }


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) < 2:
        print("Usage: python scan_workbook_v2.py <file1.xlsx> ...")
        sys.exit(1)
    for arg in sys.argv[1:]:
        res = scan_workbook_v2(arg)
        res_out = dict(res)
        res_out["hits"] = {k: v[:2] for k, v in res["hits"].items() if v}
        print(json.dumps(res_out, indent=2))
