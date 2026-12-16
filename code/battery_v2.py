#!/usr/bin/env python3
"""
Deterministic Medical Statistical & JATS XML Consistency Battery v2 (PROTOCOL_v2_FREEZE.md Section 3).

Implements all frozen v2 specifications:
  - Handles graphic-only <table-wrap> elements without KeyError (wrapper_type = "graphic_only")
  - Parses ALL <tbody> sections and ALL <table> elements per <table-wrap>
  - Full 2D (row, col) occupancy grid across <thead> rowspan/colspan cells
  - Inline sub-denominator rows (n = ... inside <tbody> section headers) parsed before column-header %
  - Locked CORE_v2 = {"M1", "M2", "M3_inline", "M4"} strictly separated from DIAG_M3_HEADER
  - Explicit telemetry: evaluate_m4_calls, broad_ci_candidates, graphic_only_wrappers,
    multi_tbody_wrappers, multi_table_wrappers, reconstruction_method, and method_coupled
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Tuple
from lxml import etree
from scipy import stats

BATTERY_VERSION = "battery_v2.0.0"

CORE_V2: FrozenSet[str] = frozenset({"M1", "M2", "M3_inline", "M4"})
DIAG_M3_HEADER = "DIAG_M3_HEADER"

MINUS_CHARS = "\u2212\u2013\u2014\u2012\u2010\u2011\ufe63\uff0d"
SPACE_RE = re.compile(r"[\s\u00a0\u2009\u200a\u202f\u2007]+")


def clean_text(text: str) -> str:
    if not text:
        return ""
    t = SPACE_RE.sub(" ", text)
    t = t.replace("\u00b7", ".").replace("\u22c5", ".")
    return t.strip()


def normalize_minus(s: str) -> str:
    for ch in MINUS_CHARS:
        s = s.replace(ch, "-")
    return s


def parse_number(s: str) -> Optional[Tuple[float, int]]:
    if not s:
        return None
    s = normalize_minus(s.strip()).replace(",", "").replace(" ", "")
    if not s:
        return None
    try:
        val = float(s)
    except ValueError:
        return None
    if math.isnan(val) or math.isinf(val):
        return None
    m = re.search(r"\.(\d+)", s)
    dec = len(m.group(1)) if m else 0
    return val, dec


def elem_text(el: Optional[etree._Element]) -> str:
    if el is None:
        return ""
    parts: List[str] = []

    def _walk(node: etree._Element) -> None:
        tag = etree.QName(node).localname if isinstance(node.tag, str) else ""
        if tag in ("xref", "fn"):
            if node.tail:
                parts.append(node.tail)
            return
        if tag == "sup":
            txt = "".join(node.itertext()).strip()
            if txt in ("2", "²") or re.match(r"^[-\u2212+]?\d+$", txt):
                parts.append("²" if txt == "2" else "^" + txt)
            if node.tail:
                parts.append(node.tail)
            return
        if node.text:
            parts.append(node.text)
        for child in node:
            _walk(child)
        if node.tail:
            parts.append(node.tail)

    _walk(el)
    return clean_text("".join(parts))


METHOD_COUPLED_RE = re.compile(
    r"\b("
    r"glm|generalized\s+linear|log[\s-]*binomial|logistic\s+regression|"
    r"poisson\s+regression|negative\s+binomial|linear\s+regression|regression\s+model|"
    r"cox\s+(?:proportional|regression|model)|proportional\s+hazards?|"
    r"gee|generalized\s+estimating|mixed[\s-]*effects?|multilevel|hierarchical|"
    r"propensity[\s-]*score|overlap[\s-]*weight(?:ed|ing)?|iptw|"
    r"inverse\s+probability(?:\s+of\s+treatment)?\s+weight(?:ed|ing)?"
    r")\b|"
    r"\b(?:[1-9]\d{2,}|\d{4,})\s*(?:bootstrap|bootstrapped|resamples?|replicates?|iterations?)\b|"
    r"\bbootstrap(?:ped)?\s*(?:\(\s*n\s*=\s*)?(?:[1-9]\d{2,}|\d{4,})\b",
    re.IGNORECASE,
)


def is_method_coupled(text: str) -> bool:
    return bool(METHOD_COUPLED_RE.search(text or ""))


@dataclass
class Hit:
    check: str             # M1, M2a, M2b, M3_inline, M3_header, M4a, M4b
    core_class: str        # "CORE_v2" or "DIAG_M3_HEADER"
    is_core: bool
    subcheck: str
    location: str
    snippet: str
    reconstruction_method: str
    method_coupled: bool
    details: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# M1: Test-Statistic vs Printed p-Value
# ---------------------------------------------------------------------------

M1_EXCLUDE_RE = re.compile(
    r"\b(adjusted|bonferroni|benjamini|hochberg|fdr|holm|sidak|šidák|tukey|"
    r"dunnett|scheff[eé]|q[\s-]*value|p[_\s-]*adj|padj|corrected|one[\s-]*sided|"
    r"one[\s-]*tailed|permut|bootstrap|exact|montecarlo|monte\s+carlo|trend|"
    r"heterogeneity|interaction|log[\s-]*rank|mantel|kruskal|friedman|wilcoxon|"
    r"mann[\s-]*whitney|fisher|welch|satterthwaite|greenhouse|huynh|geisser|"
    r"mixed[\s-]*model|likelihood[\s-]*ratio|score\s+test|shapiro|kolmogorov|"
    r"levene|bartlett|hosmer|lemeshow|schoenfeld|grambsch)\b",
    re.IGNORECASE,
)

P_PART = r"[pP]\s*([=<>≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?(?:\s*[×x]\s*10\^?[-\u2212]?\d+|[eE][-\u2212]?\d+)?)"

M1_PATTERNS = [
    ("F", re.compile(r"\bF\s*\(\s*(\d+(?:\.\d+)?)\s*[,;]\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*([-\u2212]?\d+(?:\.\d+)?)[^.;\n]{0,45}?" + P_PART)),
    ("t", re.compile(r"\bt\s*\(\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*([-\u2212+]?\d+(?:\.\d+)?)[^.;\n]{0,45}?" + P_PART)),
    ("chi2", re.compile(r"(?:χ²|χ2|chi[\s-]*square[d]?|chi2)\s*(?:\(\s*(?:df\s*=\s*)?(\d+(?:\.\d+)?)\s*(?:,\s*[nN]\s*=\s*\d+)?\s*\)|[_]?\s*(\d+))?\s*=\s*(\d+(?:\.\d+)?)[^.;\n]{0,45}?" + P_PART, re.IGNORECASE)),
    ("Z", re.compile(r"(?<![A-Za-z0-9-])Z\s*=\s*([-\u2212+]?\d+(?:\.\d+)?)[^.;\n]{0,40}?" + P_PART)),
]


def parse_p_value(s: str) -> Optional[Tuple[float, int]]:
    s = normalize_minus(s.strip())
    m = re.match(r"^(\d+(?:\.\d+)?)\s*[×x]\s*10\^?(-?\d+)$", s, re.IGNORECASE)
    if m:
        val = float(m.group(1)) * (10.0 ** int(m.group(2)))
        return (val, max(4, abs(int(m.group(2))) + 1)) if 0.0 <= val <= 1.0 else None
    parsed = parse_number(s)
    if parsed is None:
        return None
    val, dec = parsed
    return (val, dec) if 0.0 <= val <= 1.0 else None


def compute_p_interval(kind: str, stat_val: float, stat_dec: int, dfs: Tuple[float, ...]) -> Tuple[float, float, float]:
    half = 0.5 * (10.0 ** (-stat_dec))
    if kind == "F":
        df1, df2 = dfs
        p_pt = float(stats.f.sf(stat_val, df1, df2))
        p_lo = float(stats.f.sf(stat_val + half, df1, df2))
        p_hi = float(stats.f.sf(max(0.0, stat_val - half), df1, df2))
        return p_pt, min(p_lo, p_hi), max(p_lo, p_hi)
    if kind == "t":
        (df,) = dfs
        a = abs(stat_val)
        p_pt = float(2.0 * stats.t.sf(a, df))
        p_lo = float(2.0 * stats.t.sf(a + half, df))
        p_hi = float(2.0 * stats.t.sf(max(0.0, a - half), df))
        return p_pt, min(p_lo, p_hi), max(p_lo, p_hi)
    if kind == "chi2":
        (df,) = dfs
        p_pt = float(stats.chi2.sf(stat_val, df))
        p_lo = float(stats.chi2.sf(stat_val + half, df))
        p_hi = float(stats.chi2.sf(max(0.0, stat_val - half), df))
        return p_pt, min(p_lo, p_hi), max(p_lo, p_hi)
    if kind == "Z":
        a = abs(stat_val)
        p_pt = float(2.0 * stats.norm.sf(a))
        p_lo = float(2.0 * stats.norm.sf(a + half))
        p_hi = float(2.0 * stats.norm.sf(max(0.0, a - half)))
        return p_pt, min(p_lo, p_hi), max(p_lo, p_hi)
    raise ValueError(kind)


def p_discrepancy(p_op: str, p_print: float, p_dec: int, p_lo: float, p_hi: float) -> Tuple[bool, str]:
    p_half = 0.5 * (10.0 ** (-p_dec)) if p_dec > 0 else 0.005
    if p_op == "=":
        pr_lo, pr_hi = max(0.0, p_print - p_half), min(1.0, p_print + p_half)
        if not (pr_hi < p_lo or pr_lo > p_hi):
            return False, ""
        dist = (p_lo - pr_hi) if pr_hi < p_lo else (pr_lo - p_hi)
        p_near = p_lo if pr_hi < p_lo else p_hi
        ratio = max(p_print, p_near) / max(min(p_print, p_near), 1e-12)
        if (p_print < 0.045 and p_lo > 0.055) or (p_print > 0.055 and p_hi < 0.045):
            return True, "decision_flip"
        if dist > 0.05 and ratio >= 2.0:
            return True, "magnitude_mismatch"
        return False, ""
    if p_op in ("<", "≤"):
        if p_print <= 0.05 and p_lo > 0.055:
            return True, "ineq_decision_flip"
        if p_lo > p_print + 0.01 and (p_lo / max(p_print, 1e-12) >= 2.0):
            return True, "ineq_contradiction"
        return False, ""
    if p_op in (">", "≥"):
        if p_print >= 0.05 and p_hi < 0.045:
            return True, "ineq_decision_flip"
        if p_hi < p_print - 0.01 and (p_print / max(p_hi, 1e-12) >= 2.0):
            return True, "ineq_contradiction"
        return False, ""
    return False, ""


def check_m1_text(text: str, location: str) -> List[Hit]:
    hits: List[Hit] = []
    if not text or ("p" not in text and "P" not in text):
        return hits

    for kind, pat in M1_PATTERNS:
        for m in pat.finditer(text):
            start, end = m.span()
            ctx = text[max(0, start - 120):min(len(text), end + 120)]
            if M1_EXCLUDE_RE.search(ctx):
                continue

            if kind == "F":
                df1_p, df2_p = parse_number(m.group(1)), parse_number(m.group(2))
                st_p, p_op, p_p = parse_number(m.group(3)), m.group(4), parse_p_value(m.group(5))
                if not (df1_p and df2_p and st_p and p_p) or df1_p[0] <= 0 or df2_p[0] <= 0 or st_p[0] < 0:
                    continue
                dfs = (df1_p[0], df2_p[0])
            elif kind == "t":
                df_p, st_p, p_op, p_p = parse_number(m.group(1)), parse_number(m.group(2)), m.group(3), parse_p_value(m.group(4))
                if not (df_p and st_p and p_p) or df_p[0] <= 0:
                    continue
                dfs = (df_p[0],)
            elif kind == "chi2":
                df_raw = m.group(1) or m.group(2)
                if not df_raw:
                    continue
                df_p, st_p, p_op, p_p = parse_number(df_raw), parse_number(m.group(3)), m.group(4), parse_p_value(m.group(5))
                if not (df_p and st_p and p_p) or df_p[0] <= 0 or st_p[0] < 0:
                    continue
                dfs = (df_p[0],)
            else:
                pre = text[max(0, start - 30):start].lower()
                if any(w in pre for w in ("bmi", "height", "weight", "score", "baz", "haz", "waz", "bone", "bmd")):
                    continue
                st_p, p_op, p_p = parse_number(m.group(1)), m.group(2), parse_p_value(m.group(3))
                if not (st_p and p_p):
                    continue
                dfs = ()

            stat_val, stat_dec = st_p
            p_print, p_dec = p_p
            p_pt, p_lo, p_hi = compute_p_interval(kind, stat_val, stat_dec, dfs)
            is_bad, reason = p_discrepancy(p_op, p_print, p_dec, p_lo, p_hi)
            if not is_bad:
                continue

            def _alt_matches(a_lo: float, a_hi: float) -> bool:
                if p_op == "=":
                    return (a_lo - 0.02) <= p_print <= (a_hi + 0.02)
                if p_op in ("<", "≤"):
                    return a_lo <= p_print + 0.005
                if p_op in (">", "≥"):
                    return a_hi >= p_print - 0.005
                return False

            if kind == "chi2" and abs(dfs[0] - 1.0) < 1e-6:
                _, z_lo, z_hi = compute_p_interval("Z", stat_val, stat_dec, ())
                if _alt_matches(z_lo, z_hi):
                    continue
            if kind == "Z" and stat_val >= 0:
                _, c_lo, c_hi = compute_p_interval("chi2", stat_val, stat_dec, (1.0,))
                if _alt_matches(c_lo, c_hi):
                    continue

            typo_ok = False
            if kind == "F":
                df1, df2 = dfs
                for ad1, ad2 in ((df2, df1), (df1 + 1, df2), (max(1.0, df1 - 1), df2), (df1, df2 + 1), (df1, max(1.0, df2 - 1)), (df1, df2 + 2), (df1, max(1.0, df2 - 2))):
                    _, a_lo, a_hi = compute_p_interval("F", stat_val, stat_dec, (ad1, ad2))
                    if _alt_matches(a_lo, a_hi):
                        typo_ok = True
                        break
            elif kind == "t":
                (df,) = dfs
                for delta in (-2, -1, 1, 2):
                    if df + delta >= 1:
                        _, a_lo, a_hi = compute_p_interval("t", stat_val, stat_dec, (df + delta,))
                        if _alt_matches(a_lo, a_hi):
                            typo_ok = True
                            break
            elif kind == "chi2":
                (df,) = dfs
                for delta in (-1, 1):
                    if df + delta >= 1:
                        _, a_lo, a_hi = compute_p_interval("chi2", stat_val, stat_dec, (df + delta,))
                        if _alt_matches(a_lo, a_hi):
                            typo_ok = True
                            break
            if typo_ok:
                continue

            recon = {"F": "Fisher_F", "t": "Student_t", "chi2": "Pearson_chi2", "Z": "Normal_Z"}[kind]
            hits.append(
                Hit(
                    check="M1",
                    core_class="CORE_v2",
                    is_core=True,
                    subcheck=f"M1_{kind}_{reason}",
                    location=location,
                    snippet=text[max(0, start - 40):min(len(text), end + 40)],
                    reconstruction_method=recon,
                    method_coupled=is_method_coupled(ctx),
                    details={
                        "stat_type": kind,
                        "stat_val": stat_val,
                        "dfs": list(dfs),
                        "p_op": p_op,
                        "p_printed": p_print,
                        "p_calc": round(p_pt, 6),
                        "p_interval": [round(p_lo, 6), round(p_hi, 6)],
                        "reason": reason,
                    },
                )
            )
    return hits


# ---------------------------------------------------------------------------
# Repaired JATS Table Parser (graphic_only, multi-<table>, multi-<tbody>, 2D thead grid)
# ---------------------------------------------------------------------------

def _expand_section_2d(section_trs: List[etree._Element]) -> List[List[str]]:
    """Build exact 2D (row, col) occupancy grid honoring rowspan and colspan."""
    grid: List[List[Optional[str]]] = []
    for row_idx, tr in enumerate(section_trs):
        while len(grid) <= row_idx:
            grid.append([])
        col_idx = 0
        for cell in tr:
            tag = etree.QName(cell).localname if isinstance(cell.tag, str) else ""
            if tag not in ("th", "td"):
                continue
            while col_idx < len(grid[row_idx]) and grid[row_idx][col_idx] is not None:
                col_idx += 1
            try:
                cs = max(1, int(cell.get("colspan", "1")))
            except ValueError:
                cs = 1
            try:
                rs = max(1, int(cell.get("rowspan", "1")))
            except ValueError:
                rs = 1
            txt = elem_text(cell)
            for r in range(row_idx, row_idx + rs):
                while len(grid) <= r:
                    grid.append([])
                while len(grid[r]) < col_idx + cs:
                    grid[r].append(None)
                for c in range(col_idx, col_idx + cs):
                    if grid[r][c] is None:
                        grid[r][c] = txt
            col_idx += cs
    max_cols = max((len(r) for r in grid), default=0)
    return [[(cell if cell is not None else "") for cell in (r + [""] * (max_cols - len(r)))] for r in grid]


def parse_jats_table_wrap(table_wrap: etree._Element) -> List[Dict[str, Any]]:
    """
    Parse a JATS <table-wrap> into 1 or more structured table dicts.
    Handles graphic-only wrappers gracefully without KeyError.
    Parses ALL <table> elements and ALL <tbody> sections.
    """
    tid = table_wrap.get("id") or ""
    label = elem_text(table_wrap.find("label"))
    caption = elem_text(table_wrap.find("caption"))
    footnote = elem_text(table_wrap.find("table-wrap-foot"))
    base_id = tid or label or "table"

    tables = table_wrap.findall(".//table")
    if not tables:
        return [{
            "id": base_id,
            "wrapper_type": "graphic_only",
            "label": label,
            "caption": caption,
            "footnote": footnote,
            "col_headers": [],
            "headers": [],
            "rows": [],
            "n_tbodies": 0,
            "n_tables_in_wrap": 0,
        }]

    parsed_list: List[Dict[str, Any]] = []
    for t_idx, tbl in enumerate(tables):
        thead = tbl.find("thead")
        head_trs = thead.findall("tr") if thead is not None else []
        headers = _expand_section_2d(head_trs)

        tbodies = tbl.findall("tbody")
        body_trs: List[etree._Element] = []
        if tbodies:
            for tb in tbodies:
                body_trs.extend(tb.findall("tr"))
        else:
            body_trs = [tr for tr in tbl.findall("tr") if tr.getparent() is tbl]
        rows = _expand_section_2d(body_trs)

        n_cols = max(
            max((len(r) for r in headers), default=0),
            max((len(r) for r in rows), default=0),
        )
        col_headers: List[str] = []
        for c in range(n_cols):
            parts = []
            for hr in headers:
                if c < len(hr) and hr[c] and (not parts or parts[-1] != hr[c]):
                    parts.append(hr[c])
            col_headers.append(" | ".join(parts))

        sub_id = base_id if len(tables) == 1 else f"{base_id}#t{t_idx + 1}"
        parsed_list.append({
            "id": sub_id,
            "wrapper_type": "table",
            "label": label,
            "caption": caption,
            "footnote": footnote,
            "col_headers": col_headers,
            "headers": headers,
            "rows": rows,
            "n_tbodies": len(tbodies),
            "n_tables_in_wrap": len(tables),
        })
    return parsed_list


# ---------------------------------------------------------------------------
# M2: 2x2 Proportion CI-Width & p-Value Contradiction
# ---------------------------------------------------------------------------

M2_EXCLUDE_RE = re.compile(
    r"\b(adjusted|stratified|weighted|iptw|propensity|mixed|gee|cluster|"
    r"hierarchical|bayesian|credible|cri|cox|hazard|odds\s+ratio|relative\s+risk|"
    r"risk\s+ratio|rate\s+ratio|incidence|person[\s-]*year|kaplan[\s-]*meier|"
    r"rmst|non[\s-]*inferiority|90%\s*ci|99%\s*ci|97\.5%\s*ci|98%\s*ci|96%\s*ci|"
    r"bonferroni|multiplicity|mantel[\s-]*haenszel|cochran|cmh|imputed|"
    r"mean\s+difference|median\s+difference|least[\s-]*squares|ancova|anova|"
    r"survival|cumulative|competing\s+risk)\b",
    re.IGNORECASE,
)

INT_PAT = r"(?:\d{1,3}(?:[, ]\d{3})+|\d+)"
HEADER_N_RE = re.compile(rf"(?:\b[nN]\s*=\s*|\(N\s*=\s*)({INT_PAT})\b")
CELL_KN_RE = re.compile(rf"^\s*({INT_PAT})\s*/\s*({INT_PAT})\s*(?:\(\s*(\d+(?:\.\d+)?)\s*%?\s*\))?")
CELL_KPCT_RE = re.compile(rf"^\s*({INT_PAT})\s*\(\s*(\d+(?:\.\d+)?)\s*%?\s*\)\s*$")
DIFF_CI_RE = re.compile(
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*%?\s*[\(\[]\s*(?:95%\s*CI[,:\s]*)?"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*(?:to|,|;|\s[-\u2212\u2013\u2014]\s|[-\u2013\u2014](?=\s*[-\u2212+]?\d))\s*"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*%?\s*[\)\]]",
    re.IGNORECASE,
)


def newcombe_wilson_ci(k1: int, n1: int, k2: int, n2: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    def _wilson(k: int, n: int) -> Tuple[float, float]:
        p = k / n
        denom = 1.0 + z * z / n
        center = (p + z * z / (2.0 * n)) / denom
        half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
        return max(0.0, center - half), min(1.0, center + half)

    l1, u1 = _wilson(k1, n1)
    l2, u2 = _wilson(k2, n2)
    p1, p2 = k1 / n1, k2 / n2
    diff = p1 - p2
    return (diff - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)) * 100.0, (diff + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)) * 100.0


def wald_ci(k1: int, n1: int, k2: int, n2: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    p1, p2 = k1 / n1, k2 / n2
    se = math.sqrt(p1 * (1.0 - p1) / n1 + p2 * (1.0 - p2) / n2)
    diff = (p1 - p2) * 100.0
    half = z * se * 100.0
    return diff - half, diff + half


def exact_2x2_pvalues(k1: int, n1: int, k2: int, n2: int) -> Tuple[float, float]:
    table = [[k1, n1 - k1], [k2, n2 - k2]]
    _, p_fisher = stats.fisher_exact(table, alternative="two-sided")
    try:
        _, p_chi2, _, _ = stats.chi2_contingency(table, correction=False)
    except ValueError:
        p_chi2 = float(p_fisher)
    return float(p_fisher), float(p_chi2)


def evaluate_m2_pair(
    k1: int, n1: int, k2: int, n2: int,
    rd_print: Optional[float], ci_l: Optional[float], ci_u: Optional[float],
    p_op: Optional[str], p_print: Optional[float],
    location: str, snippet: str, method_coupled: bool,
) -> List[Hit]:
    hits: List[Hit] = []
    if n1 < 10 or n2 < 10 or k1 < 0 or k2 < 0 or k1 > n1 or k2 > n2:
        return hits

    rd_calc_12 = (k1 / n1 - k2 / n2) * 100.0
    rd_calc_21 = -rd_calc_12
    p_fisher, p_chi2 = exact_2x2_pvalues(k1, n1, k2, n2)
    p_min, p_max = min(p_fisher, p_chi2), max(p_fisher, p_chi2)
    w_l, w_u = wald_ci(k1, n1, k2, n2)
    nw_l, nw_u = newcombe_wilson_ci(k1, n1, k2, n2)
    w_wald, w_newc = w_u - w_l, nw_u - nw_l
    min_w = min(w_wald, w_newc)

    rd_matched = False
    if rd_print is not None and ci_l is not None and ci_u is not None and ci_u > ci_l:
        if abs(rd_print - rd_calc_12) <= 0.5 or abs(rd_print - rd_calc_21) <= 0.5:
            rd_matched = True
            w_print = ci_u - ci_l
            if min_w >= 2.0 and w_print > 0 and w_print < 0.80 * min_w:
                hits.append(Hit(
                    check="M2a", core_class="CORE_v2", is_core=True,
                    subcheck="M2a_narrow_ci_width", location=location, snippet=snippet,
                    reconstruction_method="Newcombe_Wilson" if w_newc <= w_wald else "Wald",
                    method_coupled=method_coupled,
                    details={
                        "arm1": f"{k1}/{n1}", "arm2": f"{k2}/{n2}",
                        "rd_printed": rd_print, "rd_calc": round(rd_calc_12, 2),
                        "ci_printed": [ci_l, ci_u], "width_printed": round(w_print, 2),
                        "width_wald": round(w_wald, 2), "width_newcombe": round(w_newc, 2),
                        "width_ratio": round(w_print / min_w, 3),
                    },
                ))
            if (ci_l > 0.1 or ci_u < -0.1) and p_min > 0.055:
                hits.append(Hit(
                    check="M2b", core_class="CORE_v2", is_core=True,
                    subcheck="M2b_ci_excludes_zero_but_ns", location=location, snippet=snippet,
                    reconstruction_method="Fisher_exact" if p_fisher <= p_chi2 else "Pearson_chi2",
                    method_coupled=method_coupled,
                    details={
                        "arm1": f"{k1}/{n1}", "arm2": f"{k2}/{n2}",
                        "rd_printed": rd_print, "ci_printed": [ci_l, ci_u],
                        "p_fisher": round(p_fisher, 5), "p_chi2": round(p_chi2, 5),
                    },
                ))
            elif (ci_l < -0.1 and ci_u > 0.1) and p_max < 0.045:
                hits.append(Hit(
                    check="M2b", core_class="CORE_v2", is_core=True,
                    subcheck="M2b_ci_includes_zero_but_sig", location=location, snippet=snippet,
                    reconstruction_method="Fisher_exact" if p_fisher >= p_chi2 else "Pearson_chi2",
                    method_coupled=method_coupled,
                    details={
                        "arm1": f"{k1}/{n1}", "arm2": f"{k2}/{n2}",
                        "rd_printed": rd_print, "ci_printed": [ci_l, ci_u],
                        "p_fisher": round(p_fisher, 5), "p_chi2": round(p_chi2, 5),
                    },
                ))

    if p_print is not None and rd_matched:
        if p_op in ("=", "<", "≤") and p_print < 0.04 and p_min > 0.06:
            hits.append(Hit(
                check="M2b", core_class="CORE_v2", is_core=True,
                subcheck="M2b_p_sig_but_2x2_ns", location=location, snippet=snippet,
                reconstruction_method="Fisher_exact", method_coupled=method_coupled,
                details={
                    "arm1": f"{k1}/{n1}", "arm2": f"{k2}/{n2}",
                    "p_printed": f"{p_op}{p_print}", "p_fisher": round(p_fisher, 5), "p_chi2": round(p_chi2, 5),
                },
            ))
        elif p_op in ("=", ">", "≥") and p_print > 0.06 and p_max < 0.04:
            hits.append(Hit(
                check="M2b", core_class="CORE_v2", is_core=True,
                subcheck="M2b_p_ns_but_2x2_sig", location=location, snippet=snippet,
                reconstruction_method="Pearson_chi2", method_coupled=method_coupled,
                details={
                    "arm1": f"{k1}/{n1}", "arm2": f"{k2}/{n2}",
                    "p_printed": f"{p_op}{p_print}", "p_fisher": round(p_fisher, 5), "p_chi2": round(p_chi2, 5),
                },
            ))
    return hits


def _detect_inline_subdenom_row(row: List[str], n_cols: int) -> Optional[Dict[int, int]]:
    """
    Parse explicit inline sub-denominator rows inside <tbody> section headers
    (e.g., ['Subgroup A', 'n = 112', 'n = 118'] or ['Subgroup (n=241)', '', '']).
    Returns updated column->N mapping if this row is a sub-denominator header row.
    """
    if not row:
        return None
    col_ns: Dict[int, int] = {}
    has_data_pct = any("%" in c or "/" in c for c in row[1:])
    if has_data_pct:
        return None
    for c_idx in range(1, n_cols):
        cell = row[c_idx] if c_idx < len(row) else ""
        m = re.match(rf"^\s*(?:[nN]\s*=\s*)({INT_PAT})\s*$", cell)
        if not m:
            m = HEADER_N_RE.search(cell)
        if m:
            try:
                nv = int(m.group(1).replace(",", "").replace(" ", ""))
                if nv >= 10:
                    col_ns[c_idx] = nv
            except ValueError:
                pass
    if col_ns:
        return col_ns
    # Also check single spanning section-header row where row[0] == row[1] or row[1:] empty and row[0] has "(n=...)"
    if all((c == "" or c == row[0]) for c in row[1:]):
        m0 = HEADER_N_RE.search(row[0])
        if m0 and n_cols >= 2:
            try:
                nv = int(m0.group(1).replace(",", "").replace(" ", ""))
                if nv >= 10:
                    return {c_idx: nv for c_idx in range(1, n_cols)}
            except ValueError:
                pass
    return None


def check_m2_table(tbl: Dict[str, Any]) -> List[Hit]:
    hits: List[Hit] = []
    if tbl["wrapper_type"] == "graphic_only":
        return hits
    meta_text = f"{tbl['caption']} {tbl['footnote']} {' '.join(tbl['col_headers'])}"
    if M2_EXCLUDE_RE.search(meta_text):
        return hits
    tbl_mc = is_method_coupled(meta_text)

    col_headers = tbl["col_headers"]
    header_ns: Dict[int, int] = {}
    diff_cols: List[int] = []
    p_cols: List[int] = []

    for idx, ch in enumerate(col_headers):
        chl = ch.lower()
        m = HEADER_N_RE.search(ch)
        if m:
            try:
                header_ns[idx] = int(m.group(1).replace(",", "").replace(" ", ""))
            except ValueError:
                pass
        if any(w in chl for w in ("difference", "risk diff", "absolute diff", "rd (")):
            if not any(w in chl for w in ("ratio", "relative", "rate", "hr", "or", "rr", "irr", "hazard", "odds")):
                diff_cols.append(idx)
        if re.search(r"\bp[\s-]*value\b|^p$", chl.strip()):
            p_cols.append(idx)

    if not diff_cols:
        return hits

    active_ns = dict(header_ns)
    for row in tbl["rows"]:
        sub_ns = _detect_inline_subdenom_row(row, len(col_headers))
        if sub_ns:
            active_ns.update(sub_ns)
            continue
        row_text = " ".join(row)
        if M2_EXCLUDE_RE.search(row_text):
            continue
        row_mc = tbl_mc or is_method_coupled(row_text)

        arms: List[Tuple[int, int]] = []
        for c_idx, cell in enumerate(row):
            if c_idx == 0 or c_idx in diff_cols or c_idx in p_cols:
                continue
            m_kn = CELL_KN_RE.match(cell)
            if m_kn:
                k = int(m_kn.group(1).replace(",", "").replace(" ", ""))
                n = int(m_kn.group(2).replace(",", "").replace(" ", ""))
                if n >= 10 and 0 <= k <= n:
                    arms.append((k, n))
                continue
            m_kp = CELL_KPCT_RE.match(cell)
            if m_kp and c_idx in active_ns:
                k = int(m_kp.group(1).replace(",", "").replace(" ", ""))
                n = active_ns[c_idx]
                pct = float(m_kp.group(2))
                if n >= 10 and 0 <= k <= n and abs(pct - 100.0 * k / n) <= 1.0:
                    arms.append((k, n))
        if len(arms) != 2:
            continue

        rd_val = ci_l = ci_u = None
        diff_snippet = ""
        for dc in diff_cols:
            if dc < len(row):
                m_dc = DIFF_CI_RE.search(row[dc])
                if m_dc:
                    p1, p2, p3 = parse_number(m_dc.group(1)), parse_number(m_dc.group(2)), parse_number(m_dc.group(3))
                    if p1 and p2 and p3:
                        rd_val, ci_l, ci_u = p1[0], p2[0], p3[0]
                        diff_snippet = row[dc]
                        break
        if rd_val is None:
            continue

        p_op = p_val = None
        for pc in p_cols:
            if pc < len(row):
                ct = normalize_minus(row[pc].strip())
                m_p = re.match(r"^([=<>≤≥])?\s*(0?\.\d+)$", ct)
                if m_p:
                    p_op = m_p.group(1) or "="
                    p_val = float(m_p.group(2))
                    break

        snippet = f"{row[0]} | {arms[0][0]}/{arms[0][1]} vs {arms[1][0]}/{arms[1][1]} | diff={diff_snippet}"
        if p_val is not None:
            snippet += f" | p{p_op}{p_val}"
        hits.extend(evaluate_m2_pair(
            arms[0][0], arms[0][1], arms[1][0], arms[1][1],
            rd_val, ci_l, ci_u, p_op, p_val, tbl["id"], snippet, row_mc,
        ))
    return hits


M2_PROSE_RE = re.compile(
    r"(\d[\d,]*)\s*/\s*(\d[\d,]*)\s*\(\s*\d+(?:\.\d+)?\s*%?\s*\)\s*(?:vs\.?|versus|compared\s+with)\s*"
    r"(\d[\d,]*)\s*/\s*(\d[\d,]*)\s*\(\s*\d+(?:\.\d+)?\s*%?\s*\)"
    r"[^.;\n]{0,60}?(?:difference|diff\.?|risk\s+difference)[^.;\n]{0,30}?"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*(?:%|percentage\s+points?|pp)?\s*[\(\[]\s*95%\s*CI[,:\s]*"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*(?:to|,|;|\s[-\u2212\u2013\u2014]\s|[-\u2013\u2014](?=\s*[-\u2212+]?\d))\s*"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*%?\s*[\)\]]",
    re.IGNORECASE,
)


def check_m2_prose(text: str, location: str) -> List[Hit]:
    hits: List[Hit] = []
    if "/" not in text or "95%" not in text:
        return hits
    for m in M2_PROSE_RE.finditer(text):
        start, end = m.span()
        ctx = text[max(0, start - 100):min(len(text), end + 100)]
        if M2_EXCLUDE_RE.search(ctx):
            continue
        k1, n1 = int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))
        k2, n2 = int(m.group(3).replace(",", "")), int(m.group(4).replace(",", ""))
        p_rd, p_l, p_u = parse_number(m.group(5)), parse_number(m.group(6)), parse_number(m.group(7))
        if not (p_rd and p_l and p_u):
            continue
        after = text[end:min(len(text), end + 40)]
        m_p = re.search(P_PART, after)
        p_op = p_val = None
        if m_p:
            pp = parse_p_value(m_p.group(2))
            if pp:
                p_op, p_val = m_p.group(1), pp[0]
        hits.extend(evaluate_m2_pair(
            k1, n1, k2, n2, p_rd[0], p_l[0], p_u[0], p_op, p_val,
            location, text[max(0, start - 20):min(len(text), end + 40)], is_method_coupled(ctx),
        ))
    return hits


# ---------------------------------------------------------------------------
# M3: Inline k/N (CORE_v2) vs Header-N (DIAG_M3_HEADER)
# ---------------------------------------------------------------------------

M3_EXCLUDE_TABLE_RE = re.compile(
    r"\b(weighted|survey|svy|iptw|imputed|multiple\s+imputation|gee|"
    r"generalized\s+estimating|mixed[\s-]*effects?|age[\s-]*standardized|"
    r"standardized|kaplan[\s-]*meier|cumulative\s+incidence|person[\s-]*year|"
    r"per\s+100|per\s+1000|per\s+10,000|per\s+100,000|incidence\s+rate|"
    r"hazard\s+rate|events?\s+per|adjusted\s+rate|adjusted\s+proportion|"
    r"bayesian|posterior|modeled|modelled|predicted)\b",
    re.IGNORECASE,
)

M3_EXCLUDE_ROW_RE = re.compile(
    r"\b(mean|median|iqr|interquartile|sd|standard\s+deviation|range|"
    r"min|max|rate|ratio|score|index|age|bmi|weight|height|time|duration|"
    r"follow[\s-]*up|dose|days|months|years|hours|weeks|weighted|adjusted|"
    r"imputed|missing|unknown|available|evaluable|subset|per\s+100|total\s+events)\b",
    re.IGNORECASE,
)

INLINE_KN_PCT_RE = re.compile(rf"(?<!\d)({INT_PAT})\s*/\s*({INT_PAT})\s*\(\s*(\d+(?:\.\d+)?)\s*%?\s*\)")


def is_double_rounded(k: int, n: int, pct_print: float, dec: int) -> bool:
    exact = 100.0 * k / n
    r1 = round(round(exact, dec + 1), dec)
    if abs(pct_print - r1) <= 10.0 ** (-dec) + 1e-9:
        return True
    scale = 10.0 ** dec
    fl = math.floor(exact * scale) / scale
    cl = math.ceil(exact * scale) / scale
    return abs(pct_print - fl) <= 1e-6 or abs(pct_print - cl) <= 1e-6


def check_m3_table(tbl: Dict[str, Any]) -> Tuple[List[Hit], int]:
    hits: List[Hit] = []
    sub_denom_rows_parsed = 0
    if tbl["wrapper_type"] == "graphic_only":
        return hits, 0

    meta_text = f"{tbl['caption']} {tbl['footnote']}"
    if M3_EXCLUDE_TABLE_RE.search(meta_text):
        return hits, 0
    tbl_mc = is_method_coupled(meta_text)

    col_headers = tbl["col_headers"]
    header_ns: Dict[int, int] = {}
    col_is_pct_count: Dict[int, bool] = {}

    for idx, ch in enumerate(col_headers):
        if M3_EXCLUDE_TABLE_RE.search(ch):
            continue
        m = HEADER_N_RE.search(ch)
        if m:
            try:
                nv = int(m.group(1).replace(",", "").replace(" ", ""))
                if nv >= 10:
                    header_ns[idx] = nv
            except ValueError:
                pass
        if "%" in ch or "no." in ch.lower() or "n (" in ch.lower() or "n/n" in ch.lower():
            col_is_pct_count[idx] = True

    table_has_missing = bool(re.search(
        r"\b(missing|unknown|not\s+reported|unavailable|data\s+available|denominator)\b",
        meta_text + " " + " ".join(r[0] for r in tbl["rows"] if r),
        re.IGNORECASE,
    ))

    row_count_sums: List[int] = []
    for row in tbl["rows"]:
        rsum = 0
        for c_idx in range(1, len(row)):
            m_kp = CELL_KPCT_RE.match(row[c_idx])
            if m_kp:
                rsum += int(m_kp.group(1).replace(",", "").replace(" ", ""))
        row_count_sums.append(rsum)
    grand_sum = sum(header_ns.values()) if header_ns else 0

    has_row_denom_col = any(
        re.search(r"\b(number\s+of\s+patients|no\.?\s+of\s+patients|no\.?\s+of\s+participants|total\s+patients)\b", ch, re.IGNORECASE)
        and "%" not in ch
        for ch in col_headers
    )

    active_ns = dict(header_ns)
    for r_idx, row in enumerate(tbl["rows"]):
        if not row:
            continue
        sub_ns = _detect_inline_subdenom_row(row, len(col_headers))
        if sub_ns:
            active_ns.update(sub_ns)
            sub_denom_rows_parsed += 1
            continue

        row_label = row[0]
        if M3_EXCLUDE_ROW_RE.search(row_label):
            continue
        row_mc = tbl_mc or is_method_coupled(" ".join(row))

        for c_idx in range(1, len(row)):
            cell = row[c_idx]
            if not cell:
                continue
            ch = col_headers[c_idx] if c_idx < len(col_headers) else ""
            if M3_EXCLUDE_ROW_RE.search(ch) and "%" not in ch and "no." not in ch.lower():
                continue

            # Mode 1: Inline k/N (pct%) -> CORE_v2
            m_in = INLINE_KN_PCT_RE.search(cell)
            if m_in:
                k = int(m_in.group(1).replace(",", "").replace(" ", ""))
                n = int(m_in.group(2).replace(",", "").replace(" ", ""))
                pct_parsed = parse_number(m_in.group(3))
                if not pct_parsed or n < 10:
                    continue
                pct_print, pct_dec = pct_parsed
                if "-" in cell or "to" in cell.lower():
                    continue
                if k > n and pct_print <= 100.0:
                    hits.append(Hit(
                        check="M3_inline", core_class="CORE_v2", is_core=True,
                        subcheck="M3_inline_k_gt_N", location=tbl["id"],
                        snippet=f"{row_label} | {ch} | {cell}",
                        reconstruction_method="Exact_proportion", method_coupled=row_mc,
                        details={"k": k, "n": n, "pct_printed": pct_print},
                    ))
                    continue
                if 0 <= k <= n:
                    pct_calc = 100.0 * k / n
                    tol = max(1.0, 2.0 * (0.5 * (10.0 ** (-pct_dec)) + 0.05))
                    if abs(pct_print - pct_calc) > tol and not is_double_rounded(k, n, pct_print, pct_dec):
                        hits.append(Hit(
                            check="M3_inline", core_class="CORE_v2", is_core=True,
                            subcheck="M3_inline_pct_mismatch", location=tbl["id"],
                            snippet=f"{row_label} | {ch} | {cell}",
                            reconstruction_method="Exact_proportion", method_coupled=row_mc,
                            details={
                                "k": k, "n": n, "pct_printed": pct_print,
                                "pct_calc": round(pct_calc, 2), "diff_pp": round(pct_print - pct_calc, 2),
                            },
                        ))
                continue

            # Mode 2: k (pct%) paired with active column/sub-denominator -> DIAG_M3_HEADER (strictly non-core)
            m_kp = CELL_KPCT_RE.match(cell)
            if m_kp and c_idx in active_ns and not has_row_denom_col:
                k = int(m_kp.group(1).replace(",", "").replace(" ", ""))
                n = active_ns[c_idx]
                pct_parsed = parse_number(m_kp.group(2))
                if not pct_parsed or n < 10:
                    continue
                pct_print, pct_dec = pct_parsed
                if pct_print > 100.0:
                    continue
                if "%" not in cell and not col_is_pct_count.get(c_idx, False):
                    continue
                if k > n and pct_print <= 100.0 and ("%" in cell or "no." in ch.lower() or "n (" in ch.lower()):
                    if not re.search(r"\b(event|episode|visit|dose|hospitalization|admission|cycle|lesion|biopsy|test|sample|procedure)\b", row_label, re.IGNORECASE):
                        hits.append(Hit(
                            check="M3_header", core_class=DIAG_M3_HEADER, is_core=False,
                            subcheck="M3_header_k_gt_N", location=tbl["id"],
                            snippet=f"{row_label} | {ch} | {cell}",
                            reconstruction_method="Header_proportion", method_coupled=row_mc,
                            details={"k": k, "n_header": n, "pct_printed": pct_print},
                        ))
                    continue

                if 0 <= k <= n:
                    pct_calc = 100.0 * k / n
                    tol = max(1.5, 2.0 * (0.5 * (10.0 ** (-pct_dec)) + 0.05))
                    if abs(pct_print - pct_calc) <= tol or is_double_rounded(k, n, pct_print, pct_dec):
                        continue
                    rsum = row_count_sums[r_idx]
                    if rsum > 0 and abs(pct_print - 100.0 * k / rsum) <= 1.0:
                        continue
                    if grand_sum > 0 and abs(pct_print - 100.0 * k / grand_sum) <= 1.0:
                        continue
                    if rsum > n and (rsum - k) > 0:
                        half_rsum = rsum / 2.0
                        if half_rsum >= k and abs(pct_print - 100.0 * k / half_rsum) <= 1.0:
                            continue
                    if pct_print > 0:
                        n_eff = round(100.0 * k / pct_print)
                        if 0 < n - n_eff <= 0.25 * n:
                            if table_has_missing or abs(pct_print - 100.0 * k / max(1, n_eff)) <= 0.2:
                                continue
                    if pct_print > pct_calc and table_has_missing:
                        continue

                    hits.append(Hit(
                        check="M3_header", core_class=DIAG_M3_HEADER, is_core=False,
                        subcheck="M3_header_pct_mismatch", location=tbl["id"],
                        snippet=f"{row_label} | {ch} | {cell}",
                        reconstruction_method="Header_proportion", method_coupled=row_mc,
                        details={
                            "k": k, "n_header": n, "pct_printed": pct_print,
                            "pct_calc": round(pct_calc, 2), "diff_pp": round(pct_print - pct_calc, 2),
                        },
                    ))
    return hits, sub_denom_rows_parsed


# ---------------------------------------------------------------------------
# M4: Impossible CI Ordering / Sign Contradiction + Broad Candidate Telemetry
# ---------------------------------------------------------------------------

M4_PROSE_RE = re.compile(
    r"(?<![A-Za-z0-9./-])([-\u2212+]?\d+(?:\.\d+)?)\s*%?\s*[\(\[]\s*"
    r"(?:9[05789](?:\.5)?%\s*(?:CI|CrI|confidence\s+interval|credible\s+interval)|CI)\s*[,:=]?\s*"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*(?:to|,|;|\s+[-\u2212\u2013\u2014]\s+|[-\u2013\u2014](?=[-\u2212+]?\d))\s*"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*%?\s*[\)\]]",
    re.IGNORECASE,
)

M4_CELL_RE = re.compile(
    r"^\s*([-\u2212+]?\d+(?:\.\d+)?)\s*%?\s*[\(\[]\s*"
    r"(?:9[05789](?:\.5)?%\s*CI[,:\s]*)?"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*(?:to|,|;|\s+[-\u2212\u2013\u2014]\s+|[-\u2013\u2014](?=[-\u2212+]?\d))\s*"
    r"([-\u2212+]?\d+(?:\.\d+)?)\s*%?\s*[\)\]]\s*$",
    re.IGNORECASE,
)

BROAD_CI_CANDIDATE_RE = re.compile(
    r"[-\u2212+]?\d+(?:\.\d+)?\s*%?\s*[\(\[]\s*(?:9[05789](?:\.5)?%\s*(?:CI|CrI)|CI)?[,:\s]*"
    r"[-\u2212+]?\d+(?:\.\d+)?\s*(?:to|,|;|[-\u2212\u2013\u2014])\s*[-\u2212+]?\d+(?:\.\d+)?\s*%?\s*[\)\]]",
    re.IGNORECASE,
)

M4_EXCLUDE_CTX_RE = re.compile(
    r"\b(iqr|interquartile|range|min[\s-]*max|sd|standard\s+deviation|sem|quartile|"
    r"percentile|age|year|days|months|number\s+needed\s+to|nnt|nnh)\b",
    re.IGNORECASE,
)


def evaluate_m4(
    est_s: str,
    l_s: str,
    u_s: str,
    location: str,
    snippet: str,
    method_coupled: bool,
) -> Optional[Hit]:
    p_est, p_l, p_u = parse_number(est_s), parse_number(l_s), parse_number(u_s)
    if not (p_est and p_l and p_u):
        return None
    est, d_est = p_est
    lo, d_lo = p_l
    hi, d_hi = p_u

    if lo > hi + 1e-6:
        if 1900 <= lo <= 2030 and 1900 <= hi <= 2030:
            return None
        return Hit(
            check="M4", core_class="CORE_v2", is_core=True,
            subcheck="M4a_reversed_ci_bounds", location=location, snippet=snippet,
            reconstruction_method="CI_bounds_order", method_coupled=False,  # L > U is self-contradictory regardless of model
            details={"est": est, "ci_low": lo, "ci_high": hi},
        )

    min_d = min(d_est, d_lo, d_hi)
    tol = max(0.02, 1.5 * (10.0 ** (-min_d)))
    if est < lo - tol or est > hi + tol:
        if d_est == 0 and est >= 10 and (d_lo > 0 or d_hi > 0) and (hi <= 1.0 or (abs(est - lo) > 20 and hi - lo < 50)):
            return None
        if 0 <= est <= 1.0 and 1.0 < lo <= 100.0 and abs(est * 100.0 - (lo + hi) / 2.0) <= (hi - lo):
            return None
        return Hit(
            check="M4", core_class="CORE_v2", is_core=True,
            subcheck="M4b_est_outside_ci", location=location, snippet=snippet,
            reconstruction_method="CI_containment", method_coupled=False,  # Est outside own CI is internally self-contradictory
            details={"est": est, "ci_low": lo, "ci_high": hi, "tol": round(tol, 4)},
        )
    return None


def check_m4_prose(text: str, location: str, telemetry: Dict[str, int]) -> List[Hit]:
    hits: List[Hit] = []
    if not text:
        return hits
    telemetry["broad_ci_candidates"] += len(BROAD_CI_CANDIDATE_RE.findall(text))
    if "CI" not in text and "ci" not in text and "interval" not in text.lower():
        return hits
    for m in M4_PROSE_RE.finditer(text):
        start, end = m.span()
        pre = text[max(0, start - 50):start]
        if M4_EXCLUDE_CTX_RE.search(pre):
            continue
        if re.search(r"(?:\bof|\bper|\bper\s+\d+|\^|[£$€¥]|/|\bn\s*=|\bpatients|\bevents|\bcases|\bdeaths|\bsubjects|\bparticipants)\s*$", pre, re.IGNORECASE):
            continue
        if re.search(r"\d\s+$", pre):
            continue
        telemetry["evaluate_m4_calls"] += 1
        ctx = text[max(0, start - 100):min(len(text), end + 100)]
        hit = evaluate_m4(
            m.group(1), m.group(2), m.group(3), location,
            text[max(0, start - 30):min(len(text), end + 30)], is_method_coupled(ctx),
        )
        if hit:
            hits.append(hit)
    return hits


def check_m4_table(tbl: Dict[str, Any], telemetry: Dict[str, int]) -> List[Hit]:
    hits: List[Hit] = []
    if tbl["wrapper_type"] == "graphic_only":
        return hits
    col_headers = tbl["col_headers"]
    ci_cols = [
        i for i, ch in enumerate(col_headers)
        if re.search(r"\b(9[05789](?:\.5)?%\s*ci|ci|confidence\s+interval|cri)\b", ch, re.IGNORECASE)
        and not re.search(r"\b(iqr|range|sd)\b", ch, re.IGNORECASE)
    ]
    tbl_mc = is_method_coupled(f"{tbl['caption']} {tbl['footnote']}")
    for row in tbl["rows"]:
        if not row:
            continue
        row_label = row[0]
        row_mc = tbl_mc or is_method_coupled(" ".join(row))
        for c_idx, cell in enumerate(row):
            if cell:
                telemetry["broad_ci_candidates"] += len(BROAD_CI_CANDIDATE_RE.findall(cell))
        if not ci_cols or M4_EXCLUDE_CTX_RE.search(row_label):
            continue
        for c_idx in ci_cols:
            if c_idx >= len(row):
                continue
            cell = row[c_idx]
            if not cell:
                continue
            m = M4_CELL_RE.match(cell)
            if not m:
                continue
            telemetry["evaluate_m4_calls"] += 1
            hit = evaluate_m4(
                m.group(1), m.group(2), m.group(3), tbl["id"],
                f"{row_label} | {col_headers[c_idx]} | {cell}", row_mc,
            )
            if hit:
                hits.append(hit)
    return hits


# ---------------------------------------------------------------------------
# Full JATS XML Article Scanner v2
# ---------------------------------------------------------------------------

def scan_jats_xml_v2(xml_bytes: bytes) -> Dict[str, Any]:
    parser = etree.XMLParser(recover=True, huge_tree=True)
    root = etree.fromstring(xml_bytes, parser=parser)
    if root is None:
        return {
            "battery_version": BATTERY_VERSION,
            "ok": False,
            "error": "xml_parse_failed",
            "n_tables": 0,
            "n_paragraphs": 0,
            "hits": [],
            "core_hits": [],
            "diag_m3_header_hits": [],
            "telemetry": {},
        }

    hits: List[Hit] = []
    telemetry = {
        "evaluate_m4_calls": 0,
        "broad_ci_candidates": 0,
        "graphic_only_wrappers": 0,
        "multi_tbody_wrappers": 0,
        "multi_table_wrappers": 0,
        "sub_denom_rows_parsed": 0,
    }

    n_paragraphs = 0
    for p_el in root.xpath(".//abstract//p | .//body//p"):
        if p_el.xpath("ancestor::table-wrap"):
            continue
        n_paragraphs += 1
        txt = elem_text(p_el)
        if not txt:
            continue
        hits.extend(check_m1_text(txt, "prose"))
        hits.extend(check_m2_prose(txt, "prose"))
        hits.extend(check_m4_prose(txt, "prose", telemetry))

    table_wraps = root.xpath(".//table-wrap")
    n_tables = len(table_wraps)
    for tw in table_wraps:
        parsed_tables = parse_jats_table_wrap(tw)
        if parsed_tables[0]["wrapper_type"] == "graphic_only":
            telemetry["graphic_only_wrappers"] += 1
            continue
        if parsed_tables[0]["n_tables_in_wrap"] > 1:
            telemetry["multi_table_wrappers"] += 1
        if any(t["n_tbodies"] > 1 for t in parsed_tables):
            telemetry["multi_tbody_wrappers"] += 1

        for tbl in parsed_tables:
            hits.extend(check_m2_table(tbl))
            m3_hits, sd_rows = check_m3_table(tbl)
            telemetry["sub_denom_rows_parsed"] += sd_rows
            hits.extend(m3_hits)
            hits.extend(check_m4_table(tbl, telemetry))
            if tbl["caption"]:
                hits.extend(check_m1_text(tbl["caption"], f"{tbl['id']}:caption"))

    seen = set()
    uniq_hits: List[Dict[str, Any]] = []
    for h in hits:
        key = (h.check, h.subcheck, h.location, h.snippet)
        if key not in seen:
            seen.add(key)
            uniq_hits.append(h.to_dict())

    core_hits = [h for h in uniq_hits if h["is_core"]]
    diag_hits = [h for h in uniq_hits if not h["is_core"]]

    return {
        "battery_version": BATTERY_VERSION,
        "ok": True,
        "n_tables": n_tables,
        "n_paragraphs": n_paragraphs,
        "hits": uniq_hits,
        "core_hits": core_hits,
        "diag_m3_header_hits": diag_hits,
        "is_core_flagged": len(core_hits) > 0,
        "is_diag_header_only_flagged": len(core_hits) == 0 and len(diag_hits) > 0,
        "telemetry": telemetry,
    }
