#!/bin/bash
# Fetch TV programs on this machine and save them to cloud storage.
#
# The scrape runs from this machine's IP; the results (daily file, blacklist,
# 7-day aggregate) are written to the primary cloud storage selected by
# CLOUD_PRIMARY in .env.cloud (see scripts/cloud-env.sh), and then published
# to the Cloudflare site.
#
# Usage: ./scripts/fetch-to-cloud.sh [today|yesterday|both]
# Examples:
#   ./scripts/fetch-to-cloud.sh              # today
#   ./scripts/fetch-to-cloud.sh yesterday    # yesterday
#   ./scripts/fetch-to-cloud.sh both         # yesterday, then today
#
# A day is NOT saved when the scrape returns no channels, so a failed run
# never overwrites good data. Exit code is non-zero if any day failed.
#
# Requires: venv/, .env.cloud, and credentials for the primary storage
# (gcloud application-default login for GCS, or the R2_* keys for R2).

set -e

source "$(dirname "$0")/cloud-env.sh"

python - "${1:-today}" <<'PY'
import sys
from datetime import datetime, timedelta

import app  # picks up ENVIRONMENT=cloud -> GCS storage
from fetch_active_programs import ActiveChannelFetcher

DAYS = {
    "today": [("Днес", 0)],
    "yesterday": [("Вчера", 1)],
    "both": [("Вчера", 1), ("Днес", 0)],
}

which = sys.argv[1].lower()
if which not in DAYS:
    print(f"Unknown argument '{which}'. Use: today | yesterday | both")
    sys.exit(2)

today = datetime.now().date()
failed = []
summary = []

for date_path, days_back in DAYS[which]:
    target_date = (today - timedelta(days=days_back)).isoformat()
    print(f"\n{'=' * 60}\nFETCH {target_date} ({date_path}) -> {getattr(app.storage, 'bucket_name', 'cloud')}\n{'=' * 60}")

    fetcher = ActiveChannelFetcher(app.CHANNELS_FILE, storage_provider=app.storage, ai_validate=True)
    data = fetcher.fetch_all_programs(date_path=date_path, target_date=target_date)

    meta = data.get("metadata", {})
    got = meta.get("channels_with_programs", 0)
    total = meta.get("total_channels", 0)

    if got == 0:
        print(f"\n✗ {target_date}: no channels returned programs - NOT saved")
        failed.append(target_date)
        continue

    if not app.save_programs_for_date(data, target_date):
        print(f"\n✗ {target_date}: saving to storage failed")
        failed.append(target_date)
        continue

    oscars = {
        (p.get("title") or "").strip().lower()
        for ch in data.get("programs", {}).values()
        for p in ch.get("programs", [])
        if p.get("oscar")
    }
    summary.append(f"✓ {target_date}: {got}/{total} channels, {len(oscars)} Oscar titles")

if summary:
    app.refresh_7days_aggregate()
    print("\nRebuilt 7-day aggregate (the live site picks it up within 30 minutes)")
    # Keep the Cloudflare site (R2) in step with GCS. A failure here is
    # reported but the day stays saved in the primary storage.
    import publish_cloudflare
    if publish_cloudflare.publish_if_configured() is False:
        failed.append("cloudflare-publish")

print()
for line in summary:
    print(line)
for date in failed:
    print(f"✗ {date}: FAILED")

sys.exit(1 if failed else 0)
PY
