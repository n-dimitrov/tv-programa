#!/usr/bin/env python3
"""Compare the read API of two deployments (e.g. Cloud Run vs Cloudflare).

Usage: python scripts/compare-cloudflare.py <reference-url> <candidate-url>
Example:
    python scripts/compare-cloudflare.py https://7daystv.app https://7daystv.<account>.workers.dev

Each endpoint is fetched from both and compared as parsed JSON. /api/status is
a snapshot on Cloudflare (written at publish time), so only its date list and
channel counts are compared. Exit code is non-zero if anything differs.
"""
import sys
from datetime import datetime

import requests

ENDPOINTS = [
    "/api/config",
    "/api/channels",
    "/api/channels/active",
    "/api/programs/7days",
    "/api/oscars",
    "/api/oscars/catalog",
    "/api/oscars/blacklist",
    "/api/oscars/monthly/available",
    "/api/status",
    f"/api/programs?date={datetime.now().date().isoformat()}",
    "/api/oscars/monthly?year=2000&month=1",  # expected 404 on both
]
STATUS_KEYS = ["available_dates", "total_channels", "active_channels", "loaded_files_count"]


def get(base, path):
    r = requests.get(base.rstrip("/") + path, timeout=60)
    try:
        body = r.json()
    except ValueError:
        body = r.text[:200]
    return r.status_code, body


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    reference, candidate = sys.argv[1], sys.argv[2]

    # Monthly summaries: compare every month the reference lists.
    _, months = get(reference, "/api/oscars/monthly/available")
    endpoints = list(ENDPOINTS)
    for ym in (months.get("months", []) if isinstance(months, dict) else []):
        year, month = ym.split("-")
        endpoints.append(f"/api/oscars/monthly?year={year}&month={int(month)}")

    differences = 0
    for path in endpoints:
        ref_status, ref_body = get(reference, path)
        cand_status, cand_body = get(candidate, path)
        if path == "/api/status" and isinstance(ref_body, dict) and isinstance(cand_body, dict):
            ref_body = {k: ref_body.get(k) for k in STATUS_KEYS}
            cand_body = {k: cand_body.get(k) for k in STATUS_KEYS}
        same = ref_status == cand_status and ref_body == cand_body
        differences += 0 if same else 1
        note = "" if same else f"  (status {ref_status} vs {cand_status})"
        print(f"{'✓' if same else '✗'} {path}{note}")

    print(f"\n{len(endpoints) - differences}/{len(endpoints)} endpoints identical")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
