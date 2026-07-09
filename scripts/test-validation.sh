#!/bin/bash
# Run the AI Oscar-match validation regression test against the curated fixture.
# Usage: ./scripts/test-validation.sh [path/to/fixture.json]

set -e

cd "$(dirname "$0")/.."

if [ -f .env.local ]; then
    export $(grep -v '^#' .env.local | xargs)
fi

source venv/bin/activate

ENVIRONMENT=local python test/test_oscar_validation.py "$@"
