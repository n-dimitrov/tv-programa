#!/bin/bash
# Clear Oscar blacklist entries from the last N days in the cloud storage,
# then republish the Cloudflare site.

DAYS=${1:-2}

source "$(dirname "$0")/cloud-env.sh"

python scripts/clear-recent-blacklist.py "$DAYS" cloud && python publish_cloudflare.py
