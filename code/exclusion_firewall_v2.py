#!/usr/bin/env python3
"""
Cryptographic & Identifier Exclusion Firewall (v2).

Collects every DOI, PMCID, PMID, OpenAlex ID, and workbook SHA-256 hash
from all v1 census lanes, retained flagged workbooks, exploratory S3 recoveries,
high-citation supplements, and positive-control workbooks into a frozen
exclusion manifest (`private/exclusion_manifest_v2.json`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, Set

BASE_DIR = Path(os.environ.get("OPEN_SCIENCE_ROOT", Path(__file__).resolve().parent.parent))
V1_NATURE = BASE_DIR / "nature_sourcedata_census_2026"
V1_CROSS = BASE_DIR / "cross_publisher_census_2026"
OUT_ROOT = Path(__file__).resolve().parent.parent

# Optional positive-control paper DOIs loaded from OPEN_SCIENCE_CONTROL_DOIS (comma-separated)
# or private/control_dois.json (scrubbed from public release bundle)
KNOWN_CONTROL_DOIS = {
    d.strip().lower()
    for d in os.environ.get("OPEN_SCIENCE_CONTROL_DOIS", "").split(",")
    if d.strip()
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_doi(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    s = raw.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s.strip()


def norm_pmcid(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    m = re.search(r"PMC(\d+)", raw.strip(), re.IGNORECASE)
    return f"PMC{m.group(1)}" if m else ""


def norm_pmid(raw: Any) -> str:
    if raw is None:
        return ""
    s = str(raw).strip()
    if "/" in s:
        s = s.rstrip("/").rsplit("/", 1)[-1]
    return s if s.isdigit() and len(s) >= 5 else ""


def norm_openalex(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    s = raw.strip()
    m = re.search(r"(W\d{5,})", s, re.IGNORECASE)
    return m.group(1).upper() if m else ""


def _harvest_obj(
    obj: Any,
    dois: Set[str],
    pmcids: Set[str],
    pmids: Set[str],
    openalex_ids: Set[str],
    wb_sha256s: Set[str],
) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = k.lower()
            if kl == "doi":
                d = norm_doi(v)
                if d.startswith("10."):
                    dois.add(d)
            elif kl == "pmcid":
                p = norm_pmcid(v)
                if p:
                    pmcids.add(p)
            elif kl == "pmid":
                pm = norm_pmid(v)
                if pm:
                    pmids.add(pm)
            elif kl == "openalex_id":
                oa = norm_openalex(v)
                if oa:
                    openalex_ids.add(oa)
            elif kl in ("sha256", "wb_sha256") and isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v.strip().lower()):
                wb_sha256s.add(v.strip().lower())
            else:
                _harvest_obj(v, dois, pmcids, pmids, openalex_ids, wb_sha256s)
    elif isinstance(obj, list):
        for item in obj:
            _harvest_obj(item, dois, pmcids, pmids, openalex_ids, wb_sha256s)


def _iter_json_files(patterns: Iterable[Path]) -> Iterable[Path]:
    seen: Set[Path] = set()
    for p in patterns:
        if p.is_file() and p not in seen:
            seen.add(p)
            yield p


def build_exclusion_manifest(out_path: Path | None = None) -> Dict[str, Any]:
    """Build and write private/exclusion_manifest_v2.json strictly from read-only v1 files."""
    if out_path is None:
        out_path = OUT_ROOT / "private" / "exclusion_manifest_v2.json"

    dois: Set[str] = set(KNOWN_CONTROL_DOIS)
    pmcids: Set[str] = set()
    pmids: Set[str] = set()
    openalex_ids: Set[str] = set()
    wb_sha256s: Set[str] = set()
    source_files = []

    json_candidates = [
        V1_NATURE / "private" / "manifest.jsonl",
        V1_NATURE / "private" / "census_articles_all.jsonl",
        V1_NATURE / "private" / "flagged_papers.jsonl",
        V1_NATURE / "private" / "calibration_sample_40.json",
        V1_NATURE / "private" / "high_cite_500plus_candidates.json",
        V1_CROSS / "lane2_cell" / "data" / "cohort.jsonl",
        V1_CROSS / "lane2_cell" / "data" / "scan_results.jsonl",
        V1_CROSS / "lane2_cell" / "private" / "flagged.jsonl",
        V1_CROSS / "lane3_science_pnas" / "data" / "cohort.jsonl",
        V1_CROSS / "lane3_science_pnas" / "data" / "scanner_b_results.jsonl",
        V1_CROSS / "lane3_science_pnas" / "data" / "scanner_a_results.jsonl",
        V1_CROSS / "lane3_science_pnas" / "data" / "xlsx_candidates.jsonl",
        V1_CROSS / "lane3_science_pnas" / "private" / "flagged.jsonl",
        V1_CROSS / "lane4_premier_medical" / "data" / "cohort_pre_xml.json",
        V1_CROSS / "lane4_premier_medical" / "data" / "cohort.json",
        V1_CROSS / "lane4_premier_medical" / "private" / "all_articles.jsonl",
        V1_CROSS / "lane4_premier_medical" / "private" / "flagged.jsonl",
        V1_CROSS / "lane5_elife_plos" / "private" / "manifest.jsonl",
        V1_CROSS / "lane5_elife_plos" / "private" / "flagged.jsonl",
        V1_CROSS / "lane5_elife_plos" / "private" / "high_cite_flagged.jsonl",
        V1_CROSS / "lane5_elife_plos" / "results" / "scanned_workbooks_anon.jsonl",
        V1_CROSS / "RECOVERY_L3_CODEX_1216" / "private" / "manifest.jsonl",
        V1_CROSS / "verification_agy" / "private" / "p3_s3_listings_483.json",
        V1_CROSS / "verification_agy" / "private" / "p3_exploratory_results_priv.json",
        V1_CROSS / "agy_response_v2_work" / "private" / "l3_s3_fresh80.json",
    ]

    for jp in _iter_json_files(json_candidates):
        source_files.append(str(jp))
        if jp.suffix == ".jsonl":
            with jp.open("r", encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if s:
                        _harvest_obj(json.loads(s), dois, pmcids, pmids, openalex_ids, wb_sha256s)
        else:
            _harvest_obj(json.loads(jp.read_text(encoding="utf-8")), dois, pmcids, pmids, openalex_ids, wb_sha256s)

    # Hash all retained flagged workbooks & positive-control workbooks directly on disk
    wb_globs = [
        V1_NATURE / "controls",
        V1_NATURE / "private" / "flagged_workbooks",
        V1_CROSS / "lane5_elife_plos" / "private" / "flagged_workbooks",
        V1_CROSS / "verification_agy" / "private" / "p3_exploratory_wbs",
    ]
    control_hashes = {}
    for folder in wb_globs:
        if not folder.exists():
            continue
        for xp in sorted(folder.glob("*.xlsx")):
            digest = sha256_file(xp)
            wb_sha256s.add(digest)
            if folder == V1_NATURE / "controls":
                control_hashes[xp.name] = digest

    manifest = {
        "counts": {
            "dois": len(dois),
            "pmcids": len(pmcids),
            "pmids": len(pmids),
            "openalex_ids": len(openalex_ids),
            "wb_sha256s": len(wb_sha256s),
            "source_json_files": len(source_files),
        },
        "control_hashes": control_hashes,
        "dois": sorted(dois),
        "pmcids": sorted(pmcids),
        "pmids": sorted(pmids),
        "openalex_ids": sorted(openalex_ids),
        "wb_sha256s": sorted(wb_sha256s),
        "source_files": source_files,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


class ExclusionFirewall:
    """Fast O(1) lookup wrapper for pre-fetch and post-download firewall checks."""

    def __init__(self, manifest: Dict[str, Any]):
        self.dois: Set[str] = set(manifest.get("dois", []))
        self.pmcids: Set[str] = set(manifest.get("pmcids", []))
        self.pmids: Set[str] = set(manifest.get("pmids", []))
        self.openalex_ids: Set[str] = set(manifest.get("openalex_ids", []))
        self.wb_sha256s: Set[str] = set(manifest.get("wb_sha256s", []))

    @classmethod
    def from_file(cls, path: Path) -> "ExclusionFirewall":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def is_article_excluded(
        self,
        doi: str = "",
        pmcid: str = "",
        pmid: str = "",
        openalex_id: str = "",
    ) -> str | None:
        d = norm_doi(doi)
        if d and d in self.dois:
            return "doi_overlap"
        p = norm_pmcid(pmcid)
        if p and p in self.pmcids:
            return "pmcid_overlap"
        pm = norm_pmid(pmid)
        if pm and pm in self.pmids:
            return "pmid_overlap"
        oa = norm_openalex(openalex_id)
        if oa and oa in self.openalex_ids:
            return "openalex_id_overlap"
        return None

    def is_workbook_hash_excluded(self, wb_sha256: str) -> bool:
        return wb_sha256.strip().lower() in self.wb_sha256s


if __name__ == "__main__":
    m = build_exclusion_manifest()
    print(json.dumps(m["counts"], indent=2))
    print("Controls:", json.dumps(m["control_hashes"], indent=2))
