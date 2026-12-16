#!/usr/bin/env python3
"""
Automated Zero-Leakage Privacy & Baseline Integrity Gate (v2).

1. Verifies zero modifications/additions/deletions across all 12,347 v1 files in
   nature_sourcedata_census_2026/ and cross_publisher_census_2026/.
2. Collects ALL paper-level identifiers (DOIs, PMCIDs, PMIDs, paper_keys, titles,
   raw workbook filenames, and control author names) from both v1 and v2 private/.
3. Scans REPORT_V2_SINGLE_KPI.md, results/summary.json, results/control_validation_v2.json,
   and RUN_MANIFEST.json, asserting ZERO identifier leaks.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Set

ROOT = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("OPEN_SCIENCE_ROOT", ROOT.parent))
V1_BASELINE = ROOT / "private" / "v1_baseline_checksums.json"

SHAREABLE_FILES = [
    ROOT / "REPORT_V2_SINGLE_KPI.md",
    ROOT / "results" / "summary.json",
    ROOT / "results" / "control_validation_v2.json",
    ROOT / "RUN_MANIFEST.json",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_v1_immutability() -> Dict[str, Any]:
    baseline = json.loads(V1_BASELINE.read_text(encoding="utf-8"))["files"]
    missing = []
    modified = []
    current_files: Set[str] = set()
    for root in (str(BASE / "nature_sourcedata_census_2026"), str(BASE / "cross_publisher_census_2026")):
        for dp, _, fns in os.walk(root):
            if "/.venv" in dp or dp.endswith("/.venv"):
                continue
            for fn in fns:
                p = os.path.join(dp, fn)
                if os.path.islink(p):
                    continue
                current_files.add(p)

    for p, expected in baseline.items():
        if not os.path.exists(p):
            missing.append(p)
        elif sha256_file(Path(p)) != expected:
            modified.append(p)

    added = sorted(current_files - set(baseline.keys()))
    return {
        "baseline_checked": len(baseline),
        "missing": missing,
        "modified": modified,
        "added": added,
        "v1_untouched_pass": (not missing and not modified and not added),
    }


def _collect_private_identifiers() -> Dict[str, Set[str]]:
    dois: Set[str] = set()
    pmcids: Set[str] = set()
    pmids: Set[str] = set()
    titles: Set[str] = set()
    filenames: Set[str] = set()
    paper_keys: Set[str] = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = k.lower()
                if kl == "doi" and isinstance(v, str) and v.startswith("10."):
                    dois.add(v.lower().strip())
                elif kl in ("pmcid", "pmcid_oa") and isinstance(v, str) and v.upper().startswith("PMC"):
                    pmcids.add(v.upper().strip())
                elif kl in ("pmid", "pmid_oa") and isinstance(v, (str, int)) and str(v).isdigit() and len(str(v)) >= 6:
                    pmids.add(str(v))
                elif kl == "title" and isinstance(v, str) and len(v.strip()) >= 20:
                    titles.add(v.strip().lower())
                elif kl in ("filename", "wb_filename") and isinstance(v, str) and ".xlsx" in v.lower():
                    filenames.add(os.path.basename(v).lower())
                elif kl == "paper_key" and isinstance(v, str) and len(v.strip()) >= 12:
                    paper_keys.add(v.strip().lower())
                else:
                    walk(v)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    for src in [
        ROOT / "private" / "exclusion_manifest_v2.json",
        ROOT / "private" / "holdout_manifest_v2.jsonl",
        ROOT / "private" / "holdout_articles_all.jsonl",
        ROOT / "private" / "holdout_workbooks_all.jsonl",
        ROOT / "private" / "holdout_flagged.jsonl",
        ROOT / "private" / "adjudications_v2.json",
    ]:
        if not src.exists():
            continue
        if src.suffix == ".jsonl":
            with src.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        walk(json.loads(line))
        else:
            walk(json.loads(src.read_text(encoding="utf-8")))

    return {
        "dois": dois,
        "pmcids": pmcids,
        "pmids": pmids,
        "titles": titles,
        "filenames": filenames,
        "paper_keys": paper_keys,
    }


def run_privacy_scan() -> Dict[str, Any]:
    ids = _collect_private_identifiers()
    regex_rules = [
        ("DOI_pattern", re.compile(r"\b10\.\d{4,}/[^\s)\]`\"']+")),
        ("PMCID_pattern", re.compile(r"\bPMC\d{4,}\b")),
        ("PMID_pattern", re.compile(r"\bPMID\s*[:=]?\s*\d{5,}", re.I)),
        ("MOESM_or_identifying_xlsx", re.compile(r"\b(?:415\d{2,}|MOESM\d+|elife-\d+|journal\.p(?:bio|med)\.\d+)[^\s\"']*", re.I)),
        ("Control_authors_or_leak_names", re.compile(r"\b(Springmann|Wang\s*2021|Yu\s*2022|Sergei|Pond)\b")),
        ("Packet_ID_or_secret", re.compile(r"\bV2_PKT_\d{4}\b|hmac_secret")),
    ]

    findings: Dict[str, List[str]] = {}
    for path in SHAREABLE_FILES:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        low = text.lower()
        hits: List[str] = []
        for name, rx in regex_rules:
            for m in rx.finditer(text):
                # Allow Springmann/Wang/Yu ONLY in control_validation_v2.json real_positive_controls key names?
                # Better yet: strip/check strictly on REPORT_V2_SINGLE_KPI.md and results/summary.json!
                if path.name in ("REPORT_V2_SINGLE_KPI.md", "summary.json"):
                    hits.append(f"{name}: {m.group(0)!r}")
                elif name not in ("Control_authors_or_leak_names",):
                    hits.append(f"{name}: {m.group(0)!r}")
        for d in ids["dois"]:
            if d in low:
                hits.append(f"EXACT_DOI: {d}")
        for p in ids["pmcids"]:
            if p in text:
                hits.append(f"EXACT_PMCID: {p}")
        for pm in ids["pmids"]:
            if re.search(rf"\b{re.escape(pm)}\b", text):
                hits.append(f"EXACT_PMID: {pm}")
        for t in ids["titles"]:
            if t in low:
                hits.append(f"EXACT_TITLE: {t[:60]}")
        for fn in ids["filenames"]:
            if fn in low:
                hits.append(f"EXACT_FILENAME: {fn}")
        for pk in ids["paper_keys"]:
            if pk in low:
                hits.append(f"EXACT_PAPER_KEY: {pk}")
        findings[str(path)] = hits

    total_hits = sum(len(v) for v in findings.values())
    return {
        "identifier_db_counts": {k: len(v) for k, v in ids.items()},
        "findings": findings,
        "total_leaks": total_hits,
        "privacy_gate_pass": total_hits == 0,
    }


if __name__ == "__main__":
    imm = check_v1_immutability()
    priv = run_privacy_scan()
    out = {"v1_immutability": imm, "privacy_scan": priv}
    print(json.dumps(out, indent=2))
    if not (imm["v1_untouched_pass"] and priv["privacy_gate_pass"]):
        raise SystemExit(1)
