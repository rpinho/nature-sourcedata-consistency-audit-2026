#!/usr/bin/env python3
"""
PMC OA S3 ListObjectsV2 & Same-Version XML <media> Matcher (PROTOCOL_v2_FREEZE.md Section 4.3).

Enumerates {PMCID}.* keys on public NLM `pmc-oa-opendata` S3 bucket, selects the latest
same-version XML key, extracts <media> .xlsx basenames from that exact version's XML,
and classifies retrieval outcomes across the frozen outcome taxonomy:
  ok, no_body, no_table, not_in_s3, size_skip, http_403_404, parse_err, not_retrievable.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

import requests
from lxml import etree

S3_BASE = "https://pmc-oa-opendata.s3.amazonaws.com/"
S3_NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
VALID_STATUSES = frozenset({
    "ok", "no_body", "no_table", "not_in_s3", "size_skip",
    "http_403_404", "parse_err", "not_retrievable",
})


def parse_s3_listobjects_xml(xml_bytes: bytes) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Parse an S3 ListObjectsV2 XML response into (objects, next_continuation_token)."""
    root = etree.fromstring(xml_bytes)
    trunc_el = root.find("s3:IsTruncated", S3_NS)
    is_trunc = (trunc_el is not None and trunc_el.text and trunc_el.text.strip().lower() == "true")
    token_el = root.find("s3:NextContinuationToken", S3_NS)
    next_token = token_el.text.strip() if (is_trunc and token_el is not None and token_el.text) else None

    objs: List[Dict[str, Any]] = []
    for c_el in root.findall("s3:Contents", S3_NS):
        k_el = c_el.find("s3:Key", S3_NS)
        s_el = c_el.find("s3:Size", S3_NS)
        if k_el is not None and k_el.text:
            objs.append({
                "key": k_el.text.strip(),
                "size": int(s_el.text.strip()) if (s_el is not None and s_el.text and s_el.text.strip().isdigit()) else 0,
            })
    return objs, next_token


def list_pmc_s3_objects(pmcid: str, session: requests.Session, timeout: int = 20) -> Tuple[str, List[Dict[str, Any]]]:
    """List all public S3 objects under prefix `{PMCID}.` handling pagination."""
    prefix = f"{pmcid.strip().upper()}."
    all_objs: List[Dict[str, Any]] = []
    token: Optional[str] = None
    while True:
        params = {"list-type": "2", "prefix": prefix}
        if token:
            params["continuation-token"] = token
        try:
            r = session.get(S3_BASE, params=params, timeout=timeout)
        except Exception:
            return "not_retrievable", []
        if r.status_code in (403, 404):
            return "http_403_404", []
        if r.status_code != 200:
            return "not_retrievable", []
        try:
            objs, next_token = parse_s3_listobjects_xml(r.content)
        except Exception:
            return "parse_err", []
        all_objs.extend(objs)
        if not next_token:
            break
        token = next_token
    if not all_objs:
        return "not_in_s3", []
    return "ok", all_objs


def select_latest_version_xml(pmcid: str, s3_objs: List[Dict[str, Any]]) -> Optional[str]:
    """Pick the highest versioned `{PMCID}.{v}/{PMCID}.{v}.xml` or `{PMCID}.{v}.xml` key."""
    pat = re.compile(rf"^{re.escape(pmcid)}\.(\d+)/.*\.xml$|^{re.escape(pmcid)}\.(\d+)\.xml$", re.IGNORECASE)
    best: Tuple[int, str] | None = None
    for obj in s3_objs:
        k = obj["key"]
        m = pat.match(k)
        if m:
            ver = int(m.group(1) or m.group(2))
            if best is None or ver > best[0]:
                best = (ver, k)
    if best is not None:
        return best[1]
    xmls = [o["key"] for o in s3_objs if o["key"].lower().endswith(".xml")]
    return sorted(xmls)[-1] if xmls else None


def extract_xlsx_media_basenames(xml_bytes: bytes) -> Tuple[str, List[str]]:
    """Verify XML has <body> and extract unique .xlsx <media>/<supplementary-material> basenames."""
    try:
        root = etree.fromstring(xml_bytes, parser=etree.XMLParser(recover=True, huge_tree=True))
    except Exception:
        return "parse_err", []
    if root is None:
        return "parse_err", []
    if root.find(".//body") is None:
        return "no_body", []

    basenames: List[str] = []
    seen = set()
    for el in root.xpath(".//media | .//supplementary-material"):
        for attr_k, attr_v in el.attrib.items():
            if attr_k.endswith("href") and attr_v and ".xlsx" in attr_v.lower():
                bname = unquote(attr_v.strip().split("/")[-1].split("?")[0])
                if bname.lower().endswith(".xlsx") and bname.lower() not in seen:
                    seen.add(bname.lower())
                    basenames.append(bname)
    return "ok", basenames


def match_same_version_xlsx(
    xml_key: str,
    media_basenames: List[str],
    s3_objs: List[Dict[str, Any]],
    max_bytes: int = 20 * 1024 * 1024,
) -> List[Dict[str, Any]]:
    """Match XML <media> .xlsx basenames strictly within the same version prefix on S3."""
    version_prefix = xml_key.rsplit("/", 1)[0] + "/" if "/" in xml_key else ""
    same_ver_xlsx: Dict[str, Dict[str, Any]] = {}
    for obj in s3_objs:
        k = obj["key"]
        if version_prefix and not k.startswith(version_prefix):
            continue
        if k.lower().endswith(".xlsx"):
            b = unquote(k.rsplit("/", 1)[-1]).lower()
            same_ver_xlsx[b] = obj

    out: List[Dict[str, Any]] = []
    for mb in media_basenames:
        obj = same_ver_xlsx.get(mb.lower())
        if obj is None:
            out.append({"basename": mb, "status": "not_in_s3", "key": None, "size": 0})
        elif obj["size"] > max_bytes:
            out.append({"basename": mb, "status": "size_skip", "key": obj["key"], "size": obj["size"]})
        else:
            out.append({"basename": mb, "status": "ok", "key": obj["key"], "size": obj["size"]})
    return out
