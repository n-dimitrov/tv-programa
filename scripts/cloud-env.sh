# Source this from a script to work against the cloud data:
#   source "$(dirname "$0")/cloud-env.sh"
#
# Moves to the repo root, loads .env.cloud, activates the venv and selects the
# primary storage (the master copy of the data):
#   CLOUD_PRIMARY=gcs (default)  Google Cloud Storage; R2 gets a copy after each change
#   CLOUD_PRIMARY=r2             Cloudflare R2 directly (needs the R2_* keys and boto3)
# Set CLOUD_PRIMARY in .env.cloud.

cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.."

if [ ! -f .env.cloud ]; then
    echo "Error: .env.cloud not found"
    exit 1
fi

set -a
source .env.cloud
set +a

case "${CLOUD_PRIMARY:-gcs}" in
    gcs) export ENVIRONMENT=cloud ;;
    r2)  export ENVIRONMENT=r2 ;;
    *)   echo "Error: CLOUD_PRIMARY must be gcs or r2 (got '${CLOUD_PRIMARY}')"; exit 1 ;;
esac

source venv/bin/activate
