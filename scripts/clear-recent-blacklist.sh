#!/bin/bash
# Clear Oscar blacklist entries from the last N days
# Works with both local filesystem and the Cloudflare R2 bucket

DAYS=${1:-2}

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

# Run Python script with storage abstraction
cd "$PROJECT_DIR"
python3 scripts/clear-recent-blacklist.py "$DAYS"
