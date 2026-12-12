#!/usr/bin/env python3
"""Generate one Oscar monthly summary in the primary storage and republish.

Run through scripts/generate-monthly-summary.sh, which selects the storage.
Usage: python scripts/generate_monthly_summary.py <YEAR> <MONTH>
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import app  # noqa: E402
import publish_cloudflare  # noqa: E402

year, month = int(sys.argv[1]), int(sys.argv[2])
summary = asyncio.run(app.generate_oscar_monthly_summary(year, month))
print(f"✓ {summary['month']}: {summary['days_with_data']} days, "
      f"{summary['unique_movies']} movies, {summary['total_broadcasts']} broadcasts")
print(f"✓ Saved data/summaries/{summary['month']}_oscar_monthly.json")
if publish_cloudflare.publish_if_configured() is False:
    sys.exit(1)
