#!/bin/bash
# Generate the Oscar monthly summary from the daily program files in cloud
# storage, then republish the Cloudflare site. Overwrites an existing summary.
#
# Usage: ./scripts/generate-monthly-summary.sh [YEAR] [MONTH]
# Example: ./scripts/generate-monthly-summary.sh 2026 3

set -e

source "$(dirname "$0")/cloud-env.sh"

YEAR=${1:-$(date +%Y)}
MONTH=${2:-$((10#$(date +%m)))}

if [ "$MONTH" -lt 1 ] || [ "$MONTH" -gt 12 ]; then
    echo "Error: Invalid month $MONTH (must be 1-12)"
    exit 1
fi

python scripts/generate_monthly_summary.py "$YEAR" "$MONTH"
