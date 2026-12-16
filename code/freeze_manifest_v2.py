#!/usr/bin/env python3
"""
Cryptographic Pre-Data Freeze Gate (PROTOCOL_v2_FREEZE.md Section 5.3).

Records exact UTC timestamp and SHA-256 digests of PROTOCOL_v2_FREEZE.md,
HOLDOUT_PLAN_v2.md, every v2 code/test file, exclusion_manifest_v2.json, and
control_validation_v2.json into RUN_MANIFEST.json BEFORE any holdout fetch.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("OPEN_SCIENCE_ROOT", ROOT.parent))
PROTOCOL_PATH = ROOT / "PROTOCOL_v2_FREEZE.md" if (ROOT / "PROTOCOL_v2_FREEZE.md").exists() else (BASE / "cross_publisher_census_2026" / "PROTOCOL_v2_FREEZE.md")
HOLDOUT_PATH = ROOT / "HOLDOUT_PLAN_v2.md" if (ROOT / "HOLDOUT_PLAN_v2.md").exists() else (BASE / "cross_publisher_census_2026" / "HOLDOUT_PLAN_v2.md")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ctrl_path = ROOT / "results" / "control_validation_v2.json"
    excl_path = ROOT / "private" / "exclusion_manifest_v2.json"
    assert ctrl_path.exists(), "Run tests/test_controls_v2.py first!"
    ctrl = json.loads(ctrl_path.read_text(encoding="utf-8"))
    assert ctrl.get("all_gates_passed") is True, "Control gates must pass 100% before freeze!"
    assert excl_path.exists(), "Run code/exclusion_firewall_v2.py first!"

    # Assert zero holdout files exist before freeze
    for forbidden in ("holdout_manifest_v2.jsonl", "holdout_articles_all.jsonl", "holdout_flagged.jsonl"):
        assert not (ROOT / "private" / forbidden).exists(), f"Holdout data already exists before freeze: {forbidden}"

    code_hashes = {
        str(p.relative_to(ROOT)): sha256_file(p)
        for p in sorted((ROOT / "code").glob("*.py"))
    }
    test_hashes = {
        str(p.relative_to(ROOT)): sha256_file(p)
        for p in sorted((ROOT / "tests").glob("*.py"))
    }

    manifest = {
        "freeze_status": "PRE_DATA_CRYPTOGRAPHIC_FREEZE_LOCKED",
        "freeze_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "holdout_downloads_prior_to_freeze": 0,
        "protocol_freeze": {
            "path": str(PROTOCOL_PATH),
            "sha256": sha256_file(PROTOCOL_PATH),
        },
        "holdout_plan": {
            "path": str(HOLDOUT_PATH),
            "sha256": sha256_file(HOLDOUT_PATH),
        },
        "primary_track_locked": {
            "arm": "Arm A1 - Open-Access Nature Portfolio Source Data (.xlsx)",
            "seed": 20261217,
            "target_queried": 3520,
            "target_n_scan": ">= 1000 scannable .xlsx papers",
            "max_flagged_audit": 350,
            "target_unflagged_audit": 200,
            "scanner_version": ctrl["scanner_version"],
            "battery_version": ctrl["battery_version"],
            "core_v2_locked": ctrl["medical_battery_v2"]["core_v2_locked"],
        },
        "code_sha256": code_hashes,
        "tests_sha256": test_hashes,
        "exclusion_manifest_sha256": sha256_file(excl_path),
        "control_validation_sha256": sha256_file(ctrl_path),
    }

    out_path = ROOT / "RUN_MANIFEST.json"
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
