#!/usr/bin/env python3
"""Archive one month of daily program files.

Zips the month's data/programs/YYYY-MM-DD.json files into
data/archive/YYYY-MM.zip in the primary cloud storage, optionally regenerates
the Oscar monthly summary first, and optionally removes the originals. When
the Cloudflare R2 bucket is a copy rather than the primary storage, the same
changes are applied there.

Run through scripts/archive-month.sh, which selects the storage.
"""
import asyncio
import io
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import app  # noqa: E402
import publish_cloudflare  # noqa: E402


def ask(prompt: str, default: str = "") -> str:
    answer = input(prompt).strip()
    return answer or default


def main() -> int:
    today = datetime.now().date()
    prev_year, prev_month = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)

    year = int(ask(f"Year to archive [{prev_year}]: ", str(prev_year)))
    month = int(ask(f"Month to archive (1-12) [{prev_month}]: ", str(prev_month)))
    if not 1 <= month <= 12:
        print(f"Error: invalid month {month}")
        return 1
    if (year, month) == (today.year, today.month):
        print("Error: cannot archive the current month (files still being written)")
        return 1

    storage = app.storage
    mirror = publish_cloudflare.get_mirror(storage)
    prefix = f"{year:04d}-{month:02d}-"
    archive_key = f"data/archive/{year:04d}-{month:02d}.zip"

    if storage.file_exists(archive_key):
        if ask(f"Archive {archive_key} already exists. Overwrite? [y/N]: ").lower() != "y":
            print("Aborted.")
            return 0

    names = sorted(n for n in storage.list_files("data/programs") if n.startswith(prefix))
    if not names:
        print(f"No files found for {prefix[:-1]}. Nothing to archive.")
        return 0
    print(f"Found {len(names)} files.")

    if ask("Regenerate Oscar monthly summary before archiving? [Y/n]: ").lower() != "n":
        summary = asyncio.run(app.generate_oscar_monthly_summary(year, month))
        print(f"Oscar summary regenerated ({summary['unique_movies']} movies).")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            text = storage.read_text(f"data/programs/{name}")
            if text is None:
                print(f"Error: could not read data/programs/{name} - nothing archived")
                return 1
            archive.writestr(name, text)
    data = buffer.getvalue()
    print(f"Zip created: {len(data) / 1024 / 1024:.1f} MB")

    if not storage.write_bytes(archive_key, data, "application/zip"):
        print("Error: archive upload failed - originals untouched")
        return 1
    print(f"Archive uploaded: {archive_key}")
    if mirror and not mirror.write_bytes(archive_key, data, "application/zip"):
        print("Error: archive upload to the R2 copy failed - originals untouched")
        return 1

    if ask(f"Delete the {len(names)} original daily files from data/programs/? [y/N]: ").lower() == "y":
        failed = 0
        for name in names:
            key = f"data/programs/{name}"
            ok = storage.delete_file(key)
            if mirror:
                ok = mirror.delete_file(key) and ok
            failed += 0 if ok else 1
        print(f"{len(names) - failed} files removed from data/programs/." + (f" {failed} failed." if failed else ""))
    else:
        print("Original files kept in data/programs/.")

    # Summaries and the list of available months may have changed.
    if publish_cloudflare.publish_if_configured() is False:
        return 1
    print(f"Done. Archive: {archive_key}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
