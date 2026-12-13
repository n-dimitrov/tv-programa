#!/bin/bash
# Run the full app locally against the cloud data, for admin work.
#
# The public Cloudflare site is read-only. Channel management, Oscar
# exclusions and monthly summaries are done here instead; every change is
# saved to the R2 bucket and republished to the public site.
#
#   Channels:  http://localhost:8000/channels
#   Oscars:    http://localhost:8000/oscars?admin=true
#
# Usage: ./scripts/run-admin.sh
# Requires: a normal frontend build (cd frontend && npm run build).

set -e

source "$(dirname "$0")/cloud-env.sh"

if [ ! -f frontend/build/index.html ]; then
    echo "Error: frontend/build not found. Run: cd frontend && npm run build"
    exit 1
fi

echo "Admin app on http://localhost:8000 (storage: R2 bucket ${R2_BUCKET_NAME})"
PORT=8000 python app.py
