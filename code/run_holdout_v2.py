#!/usr/bin/env python3
"""
Pre-Registered Fresh Holdout Runner v2 — Primary Single-KPI Track (Arm A1: Nature Portfolio Source Data).

Executes under frozen PROTOCOL_v2_FREEZE.md & HOLDOUT_PLAN_v2.md:
  - Excludes ALL v1 cohort DOIs/PMCIDs/PMIDs/OpenAlex IDs and workbook SHA-256s + positive controls
  - Captures verbatim publisher-side article-type metadata (<meta name="citation_article_type">)
  - Discovers public Source Data .xlsx links, enforces 20 MB cap and post-download SHA-256 firewall
  - Scans via frozen scan_workbook_v2.py with full cap/truncation/zero-series telemetry
  - Archives gzipped raw .xlsx and extracted OA HTML captions/Methods in private/
  - Logs a durable outcome row for 100% of sampled records
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import random
import re
import secrets
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "code"))

from exclusion_firewall_v2 import ExclusionFirewall, norm_doi, norm_openalex  # noqa: E402
from scan_workbook_v2 import SCANNER_VERSION, scan_workbook_v2  # noqa: E402

HOLDOUT_SEED = 20261217
YEARS = list(range(2018, 2026))
PER_YEAR_TARGET = 55
PER_JOURNAL_TARGET = 440  # 8 * 440 = 3,520 OA articles -> expected ~1,000+ scannable .xlsx papers
MAX_WORKERS = 10
MAX_XLSX_BYTES = 20 * 1024 * 1024
USER_AGENT = "CrossPublisherCensusV2/2.0 (OpenAccess-Integrity-Audit; mailto:research@example.org)"

JOURNALS: Dict[str, str] = {
    "Nature": "0028-0836",
    "Nature Medicine": "1078-8956",
    "Nature Biotechnology": "1087-0156",
    "Nature Cell Biology": "1465-7392",
    "Nature Genetics": "1061-4036",
    "Nature Energy": "2058-7546",
    "Nature Materials": "1476-1122",
    "Nature Communications": "2041-1723",
}

NON_RESEARCH_TYPES = {
    "news", "news & views", "news and views", "news feature", "news & comment",
    "comment", "commentary", "comment & opinion", "correspondence", "editorial",
    "career feature", "career column", "career q&a", "career news",
    "research highlight", "research briefing", "book review", "books & arts",
    "books and arts", "world view", "obituary", "correction", "author correction",
    "publisher correction", "erratum", "retraction", "retraction note",
    "matters arising", "q&a", "outlook", "where i work", "technology feature",
    "nature index", "podcast", "video", "index", "review", "perspective",
    "primer", "meeting report", "author profile", "features", "opinion",
    "editorial material", "addendum",
}

_thread_local = threading.local()
_write_lock = threading.Lock()


def get_session() -> requests.Session:
    if not hasattr(_thread_local, "session"):
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT})
        retry = Retry(
            total=3,
            backoff_factor=0.8,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "HEAD"],
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=16, pool_maxsize=16)
        s.mount("https://", adapter)
        s.mount("http://", adapter)
        _thread_local.session = s
    return _thread_local.session


def get_or_create_hmac_key(key_path: Path) -> bytes:
    if key_path.exists():
        return bytes.fromhex(key_path.read_text(encoding="utf-8").strip())
    key = secrets.token_bytes(32)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_text(key.hex(), encoding="utf-8")
    return key


def hmac_key(secret: bytes, value: str) -> str:
    return hmac.new(secret, value.lower().strip().encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def citation_tier(cites: int) -> str:
    if cites < 50:
        return "< 50"
    if cites < 200:
        return "50-199"
    if cites < 1000:
        return "200-999"
    return ">= 1,000"


# ---------------------------------------------------------------------------
# Stage 1: Disjoint Stratified OpenAlex Holdout Manifest
# ---------------------------------------------------------------------------

def _query_openalex_cell(sess: requests.Session, issn: str, yr: int, sample_n: int = 160) -> Tuple[int, List[Dict[str, Any]]]:
    flt = f"primary_location.source.issn:{issn},is_oa:true,is_retracted:false,type:article,publication_year:{yr}"
    params: Dict[str, Any] = {
        "filter": flt,
        "sample": sample_n,
        "seed": HOLDOUT_SEED + yr,
        "per-page": min(200, sample_n),
        "select": "id,doi,ids,title,publication_year,cited_by_count",
    }
    resp = sess.get("https://api.openalex.org/works", params=params, timeout=25)
    if resp.status_code == 400:
        # Pool size < sample_n: fetch all available pages
        all_res = []
        cursor = "*"
        total_avail = 0
        while True:
            p2 = {
                "filter": flt,
                "per-page": 200,
                "cursor": cursor,
                "select": "id,doi,ids,title,publication_year,cited_by_count",
            }
            r2 = sess.get("https://api.openalex.org/works", params=p2, timeout=25)
            r2.raise_for_status()
            d2 = r2.json()
            if total_avail == 0:
                total_avail = int(d2.get("meta", {}).get("count", 0))
            res2 = d2.get("results", [])
            if not res2:
                break
            all_res.extend(res2)
            nc = d2.get("meta", {}).get("next_cursor")
            if not nc or len(res2) < 200:
                break
            cursor = nc
            time.sleep(0.08)
        return total_avail, all_res
    resp.raise_for_status()
    d = resp.json()
    return int(d.get("meta", {}).get("count", 0)), d.get("results", [])


def build_holdout_manifest(
    manifest_path: Path,
    accounting_path: Path,
    firewall: ExclusionFirewall,
    secret_key: bytes,
) -> List[Dict[str, Any]]:
    if manifest_path.exists() and manifest_path.stat().st_size > 1000:
        rows = [json.loads(line) for line in manifest_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        print(f"[Manifest] Loaded existing holdout manifest: {len(rows)} articles", flush=True)
        return rows

    sess = get_session()
    rng = random.Random(HOLDOUT_SEED)
    manifest: List[Dict[str, Any]] = []
    seen_dois: set[str] = set()
    acct_log: Dict[str, Any] = {
        "seed": HOLDOUT_SEED,
        "per_year_target": PER_YEAR_TARGET,
        "per_journal_target": PER_JOURNAL_TARGET,
        "by_journal": {},
        "total_openalex_candidates_seen": 0,
        "excluded_v1_overlap_prefilter": 0,
        "excluded_non_1038_or_dup": 0,
    }

    for journal, issn in JOURNALS.items():
        per_year_disjoint: Dict[int, List[Dict[str, Any]]] = {}
        j_avail_total = 0
        j_v1_overlap = 0

        for yr in YEARS:
            avail, works = _query_openalex_cell(sess, issn, yr, sample_n=160)
            j_avail_total += avail
            cell_clean: List[Dict[str, Any]] = []

            for w in works:
                acct_log["total_openalex_candidates_seen"] += 1
                doi = norm_doi(w.get("doi") or (w.get("ids") or {}).get("doi") or "")
                oa_id = norm_openalex(w.get("id") or "")
                pmcid = (w.get("ids") or {}).get("pmcid") or ""
                pmid = (w.get("ids") or {}).get("pmid") or ""
                if not doi.startswith("10.1038/") or doi in seen_dois:
                    acct_log["excluded_non_1038_or_dup"] += 1
                    continue
                excl_reason = firewall.is_article_excluded(doi=doi, pmcid=pmcid, pmid=pmid, openalex_id=oa_id)
                if excl_reason is not None:
                    j_v1_overlap += 1
                    acct_log["excluded_v1_overlap_prefilter"] += 1
                    continue
                seen_dois.add(doi)
                suffix = doi.split("10.1038/", 1)[1]
                cites = int(w.get("cited_by_count") or 0)
                cell_clean.append({
                    "paper_key": hmac_key(secret_key, doi),
                    "openalex_id": oa_id,
                    "doi": doi,
                    "doi_suffix": suffix,
                    "pmcid_oa": pmcid,
                    "pmid_oa": pmid,
                    "journal": journal,
                    "year": int(w.get("publication_year") or yr),
                    "cited_by_count": cites,
                    "citation_tier": citation_tier(cites),
                    "title": (w.get("title") or "")[:300],
                })
            cell_clean.sort(key=lambda r: r["doi"])
            rng.shuffle(cell_clean)
            per_year_disjoint[yr] = cell_clean
            time.sleep(0.08)

        # Stratified allocation: up to PER_YEAR_TARGET per year, then deterministic within-journal backfill
        j_selected: List[Dict[str, Any]] = []
        leftovers: List[Dict[str, Any]] = []
        for yr in YEARS:
            pool = per_year_disjoint[yr]
            j_selected.extend(pool[:PER_YEAR_TARGET])
            leftovers.extend(pool[PER_YEAR_TARGET:])

        if len(j_selected) < PER_JOURNAL_TARGET and leftovers:
            rng.shuffle(leftovers)
            need = PER_JOURNAL_TARGET - len(j_selected)
            j_selected.extend(leftovers[:need])

        j_selected.sort(key=lambda r: (r["year"], r["doi"]))
        manifest.extend(j_selected)
        acct_log["by_journal"][journal] = {
            "openalex_total_avail_sum": j_avail_total,
            "excluded_v1_overlap": j_v1_overlap,
            "sampled_count": len(j_selected),
            "by_year": {str(yr): sum(1 for r in j_selected if r["year"] == yr) for yr in YEARS},
        }
        print(f"[Manifest] {journal:24s}: sampled={len(j_selected)} (excluded v1 overlap={j_v1_overlap})", flush=True)

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8") as f:
        for row in manifest:
            f.write(json.dumps(row) + "\n")
    accounting_path.write_text(json.dumps(acct_log, indent=2), encoding="utf-8")
    print(f"[Manifest] Saved {len(manifest)} disjoint holdout articles -> {manifest_path}", flush=True)
    return manifest


# ---------------------------------------------------------------------------
# Stage 2: HTML Metadata, Source Data Discovery, Download & Scan
# ---------------------------------------------------------------------------

def fetch_with_retry(url: str, timeout: int = 25, stream: bool = False) -> Tuple[Optional[requests.Response], Optional[str]]:
    sess = get_session()
    last_err = None
    for attempt in range(3):
        try:
            r = sess.get(url, timeout=timeout, stream=stream)
            if r.status_code == 200:
                return r, None
            if r.status_code in (403, 404):
                r.close()
                return None, "http_403_404"
            if r.status_code in (429, 500, 502, 503, 504):
                last_err = f"http_{r.status_code}"
                r.close()
                time.sleep(1.0 * (attempt + 1))
                continue
            last_err = f"http_{r.status_code}"
            r.close()
            return None, last_err
        except Exception as exc:
            last_err = type(exc).__name__
            time.sleep(0.8 * (attempt + 1))
    return None, last_err or "not_retrievable"


def _extract_publisher_metadata_and_text(soup: BeautifulSoup) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    meta_info: Dict[str, Any] = {
        "citation_article_type": "",
        "prism_section": "",
        "dc_type": "",
        "jsonld_section": "",
    }
    for m in soup.find_all("meta"):
        name = (m.get("name") or "").strip().lower()
        content = (m.get("content") or "").strip()
        if not content:
            continue
        if name == "citation_article_type" and not meta_info["citation_article_type"]:
            meta_info["citation_article_type"] = content
        elif name == "prism.section" and not meta_info["prism_section"]:
            meta_info["prism_section"] = content
        elif name == "dc.type" and not meta_info["dc_type"]:
            meta_info["dc_type"] = content

    for sc in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = sc.string or ""
        if "articleSection" in raw or "ScholarlyArticle" in raw:
            try:
                jd = json.loads(raw)
                if isinstance(jd, dict):
                    sec = jd.get("articleSection") or jd.get("@type") or ""
                    if isinstance(sec, list):
                        sec = ", ".join(str(x) for x in sec)
                    meta_info["jsonld_section"] = str(sec)[:120]
                    break
            except Exception:
                pass

    raw_type = (
        meta_info["citation_article_type"]
        or meta_info["prism_section"]
        or meta_info["dc_type"]
        or meta_info["jsonld_section"]
    ).strip()
    is_non_research = raw_type.lower() in NON_RESEARCH_TYPES

    # Extract abstract, figure captions, and Methods text for blind adjudication
    sections_text: Dict[str, Any] = {
        "publisher_meta": meta_info,
        "abstract": "",
        "figure_captions": [],
        "methods": "",
        "supplementary_info": [],
    }
    abs_el = soup.find(id="Abs1-content") or soup.find("section", attrs={"data-title": "Abstract"})
    if abs_el:
        sections_text["abstract"] = abs_el.get_text(" ", strip=True)[:4000]

    for fig in soup.find_all(["figure", "div"], class_=re.compile(r"c-article-figure|figure", re.I)):
        cap = fig.get_text(" ", strip=True)
        if cap and len(cap) > 20:
            sections_text["figure_captions"].append(cap[:2500])
    # Also grab Extended Data figure descriptions / captions if present in modal/section
    for sec in soup.find_all("section"):
        dt = (sec.get("data-title") or "").strip().lower()
        txt = sec.get_text(" ", strip=True)
        if not txt:
            continue
        if "method" in dt:
            sections_text["methods"] = txt[:25000]
        elif "extended data" in dt or "supplementary information" in dt or "source data" in dt:
            sections_text["supplementary_info"].append(txt[:8000])

    return {**meta_info, "raw_type": raw_type, "is_non_research": is_non_research}, sections_text


def process_article(
    article: Dict[str, Any],
    firewall: ExclusionFirewall,
    wb_archive_dir: Path,
    text_archive_dir: Path,
) -> Dict[str, Any]:
    url = f"https://www.nature.com/articles/{article['doi_suffix']}"
    resp, err = fetch_with_retry(url, timeout=25, stream=False)
    if err or resp is None:
        return {
            **article,
            "article_status": err or "not_retrievable",
            "publisher_meta": {},
            "is_non_research": False,
            "n_sd_links": 0,
            "workbooks": [],
            "triggered_checks": [],
            "is_flagged": False,
        }

    html = resp.text
    resp.close()
    soup = BeautifulSoup(html, "lxml")
    pub_meta, sections_text = _extract_publisher_metadata_and_text(soup)

    if pub_meta["is_non_research"]:
        return {
            **article,
            "article_status": "excluded_non_research",
            "publisher_meta": pub_meta,
            "is_non_research": True,
            "n_sd_links": 0,
            "workbooks": [],
            "triggered_checks": [],
            "is_flagged": False,
        }

    # Discover Source Data .xlsx links
    found_links: List[Dict[str, str]] = []
    seen_urls: set[str] = set()
    if "static-content.springer.com/esm/" in html and ".xlsx" in html.lower():
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if "static-content.springer.com/esm/" not in href or not href.lower().endswith(".xlsx"):
                continue
            text = a.get_text(" ", strip=True)
            if "source data" not in text.lower():
                continue
            if href not in seen_urls:
                seen_urls.add(href)
                found_links.append({
                    "url": href,
                    "label": text[:120],
                    "filename": href.split("/")[-1],
                })

    if not found_links:
        return {
            **article,
            "article_status": "ok_no_sd",
            "publisher_meta": pub_meta,
            "is_non_research": False,
            "n_sd_links": 0,
            "workbooks": [],
            "triggered_checks": [],
            "is_flagged": False,
        }

    # Download and scan all Source Data .xlsx links
    wb_results: List[Dict[str, Any]] = []
    downloaded_blobs: List[Tuple[str, bytes]] = []
    hash_overlap = False

    for item in found_links:
        dl_url = item["url"]
        fname = item["filename"]
        r_wb, w_err = fetch_with_retry(dl_url, timeout=30, stream=True)
        if w_err or r_wb is None:
            wb_results.append({
                "filename": fname, "url": dl_url, "label": item["label"],
                "status": w_err if w_err == "http_403_404" else "not_retrievable",
                "error": w_err, "is_flagged": False, "triggered_checks": [],
            })
            continue

        try:
            cl = r_wb.headers.get("Content-Length")
            if cl is not None and cl.isdigit() and int(cl) > MAX_XLSX_BYTES:
                r_wb.close()
                wb_results.append({
                    "filename": fname, "url": dl_url, "label": item["label"],
                    "status": "size_skip", "size_bytes": int(cl),
                    "is_flagged": False, "triggered_checks": [],
                })
                continue
            chunks = []
            tot = 0
            too_big = False
            for ch in r_wb.iter_content(chunk_size=65536):
                if not ch:
                    continue
                tot += len(ch)
                if tot > MAX_XLSX_BYTES:
                    too_big = True
                    break
                chunks.append(ch)
            r_wb.close()
            if too_big:
                wb_results.append({
                    "filename": fname, "url": dl_url, "label": item["label"],
                    "status": "size_skip", "size_bytes": tot,
                    "is_flagged": False, "triggered_checks": [],
                })
                continue
            raw = b"".join(chunks)
        except Exception as exc:
            r_wb.close()
            wb_results.append({
                "filename": fname, "url": dl_url, "label": item["label"],
                "status": "not_retrievable", "error": type(exc).__name__,
                "is_flagged": False, "triggered_checks": [],
            })
            continue

        wb_sha = hashlib.sha256(raw).hexdigest()
        if firewall.is_workbook_hash_excluded(wb_sha):
            hash_overlap = True
            break

        try:
            scan_res = scan_workbook_v2(raw, filename=fname)
        except Exception as exc:
            wb_results.append({
                "filename": fname, "url": dl_url, "label": item["label"],
                "status": "parse_err", "error": f"{type(exc).__name__}: {str(exc)[:120]}",
                "sha256": wb_sha, "size_bytes": len(raw),
                "is_flagged": False, "triggered_checks": [],
            })
            continue

        downloaded_blobs.append((fname, raw))
        wb_results.append({
            "filename": fname,
            "url": dl_url,
            "label": item["label"],
            "status": "ok",
            **scan_res,
        })

    if hash_overlap:
        return {
            **article,
            "article_status": "excluded_post_download_hash_overlap",
            "publisher_meta": pub_meta,
            "is_non_research": False,
            "n_sd_links": len(found_links),
            "workbooks": [],
            "triggered_checks": [],
            "is_flagged": False,
        }

    # Archive compressed raw .xlsx + HTML captions/Methods for ALL papers with scanned workbooks
    scanned_wbs = [w for w in wb_results if w.get("status") == "ok"]
    if scanned_wbs:
        txt_dest = text_archive_dir / f"{article['paper_key']}.json.gz"
        txt_dest.write_bytes(gzip.compress(json.dumps(sections_text).encode("utf-8")))
        for fname, blob in downloaded_blobs:
            safe_fn = re.sub(r"[^A-Za-z0-9._-]+", "_", fname)[:80]
            gz_dest = wb_archive_dir / f"{article['paper_key']}__{safe_fn}.gz"
            gz_dest.write_bytes(gzip.compress(blob))
            for w in wb_results:
                if w.get("filename") == fname and w.get("status") == "ok":
                    w["archive_gz"] = str(gz_dest)
                    w["text_archive_gz"] = str(txt_dest)

    paper_checks = sorted({chk for w in scanned_wbs for chk in w.get("triggered_checks", [])})
    if scanned_wbs:
        art_status = "ok"
    elif any(w.get("status") == "size_skip" for w in wb_results):
        art_status = "all_wb_size_skip"
    elif any(w.get("status") == "parse_err" for w in wb_results):
        art_status = "all_wb_parse_err"
    else:
        art_status = "not_retrievable"

    return {
        **article,
        "article_status": art_status,
        "publisher_meta": pub_meta,
        "is_non_research": False,
        "n_sd_links": len(found_links),
        "workbooks": wb_results,
        "triggered_checks": paper_checks,
        "is_flagged": len(paper_checks) > 0,
    }


def main() -> None:
    priv = ROOT / "private"
    wb_arch = priv / "archive_wbs_gz"
    txt_arch = priv / "archive_text_gz"
    wb_arch.mkdir(parents=True, exist_ok=True)
    txt_arch.mkdir(parents=True, exist_ok=True)

    # Mandatory pre-data freeze verification
    run_manifest_path = ROOT / "RUN_MANIFEST.json"
    if not run_manifest_path.exists():
        raise RuntimeError("RUN_MANIFEST.json missing! Freeze hashes BEFORE running holdout.")

    firewall = ExclusionFirewall.from_file(priv / "exclusion_manifest_v2.json")
    secret_key = get_or_create_hmac_key(priv / "hmac_secret.key")

    manifest_path = priv / "holdout_manifest_v2.jsonl"
    acct_path = priv / "manifest_accounting_v2.json"
    manifest = build_holdout_manifest(manifest_path, acct_path, firewall, secret_key)

    all_articles_path = priv / "holdout_articles_all.jsonl"
    all_wbs_path = priv / "holdout_workbooks_all.jsonl"
    flagged_path = priv / "holdout_flagged.jsonl"

    done_dois: Dict[str, Dict[str, Any]] = {}
    if all_articles_path.exists():
        for line in all_articles_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                done_dois[rec["doi"]] = rec
        print(f"[Resume] Found {len(done_dois)} already-processed articles", flush=True)

    todo = [a for a in manifest if a["doi"] not in done_dois]
    print(f"[Holdout] Scanning {len(todo)} remaining articles with {MAX_WORKERS} workers ({SCANNER_VERSION})...", flush=True)

    t0 = time.time()
    completed = len(done_dois)
    total_n = len(manifest)

    with (
        all_articles_path.open("a", encoding="utf-8") as f_art,
        all_wbs_path.open("a", encoding="utf-8") as f_wb,
        flagged_path.open("a", encoding="utf-8") as f_flg,
    ):
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futs = {ex.submit(process_article, art, firewall, wb_arch, txt_arch): art for art in todo}
            for fut in as_completed(futs):
                rec = fut.result()
                done_dois[rec["doi"]] = rec
                with _write_lock:
                    compact = {
                        **rec,
                        "workbooks": [{k: v for k, v in w.items() if k != "hits"} for w in rec["workbooks"]],
                    }
                    f_art.write(json.dumps(compact) + "\n")
                    for w in rec["workbooks"]:
                        wb_row = {
                            "paper_key": rec["paper_key"],
                            "journal": rec["journal"],
                            "year": rec["year"],
                            "citation_tier": rec["citation_tier"],
                            **{k: v for k, v in w.items() if k != "hits"},
                        }
                        f_wb.write(json.dumps(wb_row) + "\n")
                    if rec["is_flagged"]:
                        f_flg.write(json.dumps(rec) + "\n")

                    completed += 1
                    if completed % 150 == 0 or completed == total_n:
                        f_art.flush()
                        f_wb.flush()
                        f_flg.flush()
                        elapsed = time.time() - t0
                        n_ok = sum(1 for r in done_dois.values() if r["article_status"] == "ok")
                        n_fl = sum(1 for r in done_dois.values() if r["is_flagged"])
                        n_nr = sum(1 for r in done_dois.values() if r["publisher_meta"].get("is_non_research"))
                        print(
                            f"[Progress] {completed}/{total_n} ({elapsed:.0f}s) | non_research={n_nr} | "
                            f"scanned_papers={n_ok} | raw_flagged={n_fl}",
                            flush=True,
                        )

    # Write sorted deduplicated flagged_path
    flagged_recs = [r for r in done_dois.values() if r["is_flagged"]]
    flagged_recs.sort(key=lambda r: r["paper_key"])
    with flagged_path.open("w", encoding="utf-8") as f:
        for r in flagged_recs:
            f.write(json.dumps(r) + "\n")

    status_counts = Counter(r["article_status"] for r in done_dois.values())
    print("[Holdout COMPLETE] Article status breakdown:", dict(status_counts), flush=True)


if __name__ == "__main__":
    main()
