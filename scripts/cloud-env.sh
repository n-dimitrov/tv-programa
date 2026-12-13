# Source this from a script to work against the cloud data:
#   source "$(dirname "$0")/cloud-env.sh"
#
# Moves to the repo root, loads .env.cloud, activates the venv and selects the
# Cloudflare R2 bucket as storage (needs the R2_* keys in .env.cloud and boto3).

cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.."

if [ ! -f .env.cloud ]; then
    echo "Error: .env.cloud not found"
    exit 1
fi

set -a
source .env.cloud
set +a

export ENVIRONMENT=r2

source venv/bin/activate
