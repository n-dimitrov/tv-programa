#!/bin/bash
# Copy EVERYTHING in the GCS bucket to the Cloudflare R2 bucket.
#
# publish_cloudflare.py only publishes what the public site needs plus the
# daily data files. This script copies the rest as well: monthly archives
# (data/archive/*.zip), AI validation logs (data/results/), prompts and
# reference data. Nothing is deleted on either side; files already in R2 are
# overwritten with the GCS version.
#
# Usage: ./scripts/sync-gcs-to-r2.sh [prefix]
# Examples:
#   ./scripts/sync-gcs-to-r2.sh                 # whole bucket
#   ./scripts/sync-gcs-to-r2.sh data/archive    # only the archives
#
# Requires: .env.cloud (GCS_BUCKET_NAME, R2_BUCKET_NAME), gcloud credentials,
# and a Cloudflare login (cd cloudflare && npx wrangler login).

set -e

cd "$(dirname "$0")/.."
ROOT="$(pwd)"

set -a
source .env.cloud
set +a

if [ -z "$GCS_BUCKET_NAME" ] || [ -z "$R2_BUCKET_NAME" ]; then
    echo "Error: GCS_BUCKET_NAME and R2_BUCKET_NAME must be set in .env.cloud"
    exit 1
fi

PREFIX="${1%/}"
TMP_DIR=$(mktemp -d)
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Downloading gs://${GCS_BUCKET_NAME}/${PREFIX} ..."
mkdir -p "$TMP_DIR/files/$PREFIX"
gcloud storage rsync -r "gs://${GCS_BUCKET_NAME}/${PREFIX}" "$TMP_DIR/files/$PREFIX" >/dev/null 2>&1

cd "$TMP_DIR/files"
find . -type f | sed 's|^\./||' | sort > "$TMP_DIR/keys.txt"
TOTAL=$(wc -l < "$TMP_DIR/keys.txt" | tr -d ' ')
echo "Uploading $TOTAL files to R2 bucket ${R2_BUCKET_NAME} ..."

upload() {
    key="$1"
    case "$key" in
        *.json) type="application/json; charset=utf-8" ;;
        *.txt)  type="text/plain; charset=utf-8" ;;
        *.zip)  type="application/zip" ;;
        *)      type="application/octet-stream" ;;
    esac
    for attempt in 1 2 3; do
        if (cd "$ROOT/cloudflare" && npx wrangler r2 object put "${R2_BUCKET_NAME}/${key}" \
                --file "$TMP_DIR/files/${key}" --content-type "$type" --remote >/dev/null 2>&1); then
            echo "ok $key"
            return
        fi
    done
    echo "FAILED $key"
}
export -f upload
export ROOT TMP_DIR R2_BUCKET_NAME

xargs -P 6 -I{} bash -c 'upload "$@"' _ {} < "$TMP_DIR/keys.txt" > "$TMP_DIR/result.txt"

OK=$(grep -c '^ok ' "$TMP_DIR/result.txt" || true)
echo ""
echo "✓ $OK/$TOTAL files copied"
if grep -q '^FAILED ' "$TMP_DIR/result.txt"; then
    grep '^FAILED ' "$TMP_DIR/result.txt"
    exit 1
fi
