#!/bin/bash
# Deploy the read-only public site to Cloudflare (Worker + static assets).
#
# Builds the React app with admin features left out and deploys it together
# with the Worker in cloudflare/. Data is NOT part of the deploy: it lives in
# the R2 bucket and is published by publish_cloudflare.py (run automatically
# after every fetch).
#
# Usage: ./scripts/deploy-cloudflare.sh
#
# Requires: Node, and a Cloudflare login (cd cloudflare && npx wrangler login).

set -e

cd "$(dirname "$0")/.."

echo "Building read-only frontend..."
(cd frontend && REACT_APP_READ_ONLY=true BUILD_PATH=../cloudflare/dist npm run build)

cd cloudflare
[ -d node_modules ] || npm install

echo "Deploying Worker..."
npx wrangler deploy
