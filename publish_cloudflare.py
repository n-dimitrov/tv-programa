#!/usr/bin/env python3
"""Publish the read-only site data to Cloudflare R2.

The public Cloudflare site only serves files: a small Worker returns objects
from an R2 bucket without computing anything. This script produces them from
the primary storage (whatever ENVIRONMENT selects):

  api/...   precomputed responses for the read endpoints, built with the same
            functions the FastAPI endpoints use
  data/...  a mirror of the raw data files (daily programs, summaries,
            channels, blacklist), so R2 holds a complete copy

Publishing is switched on by R2_BUCKET_NAME. Uploads go through the R2 S3 API
when R2_ACCOUNT_ID / R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY are also set, and
otherwise through the wrangler CLI in cloudflare/ (uses `wrangler login`, no
keys to store, a little slower).

Usage (from repo root, with the primary storage env + R2_BUCKET_NAME loaded):
    python publish_cloudflare.py              # API files + last 7 days of data
    python publish_cloudflare.py --full       # API files + every data file
    python publish_cloudflare.py --out-dir D  # write to a local folder instead of R2
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from storage import LocalStorageProvider, R2StorageProvider, StorageProvider, get_r2_provider, r2_configured

API_PREFIX = "api"
PROMPT_FILES = ["data/prompts/oscar_disambiguation.txt", "data/prompts/oscar_validation.txt"]
REFERENCE_FILES = ["data/movies-min.json", "data/oscars-min.json"]


class _FolderTarget(LocalStorageProvider):
    """Writes published files under a local folder (for testing without R2)."""

    def __init__(self, root: str):
        self.root = root

    def write_text(self, file_path: str, content: str) -> bool:
        return super().write_text(os.path.join(self.root, file_path), content)


class _WranglerTarget:
    """Uploads to R2 with the wrangler CLI, authenticated by `wrangler login`."""

    def __init__(self, bucket_name: str):
        self.bucket_name = bucket_name
        self.cwd = Path(__file__).resolve().parent / "cloudflare"

    def _wrangler(self, action: str, file_path: str, *args: str) -> bool:
        try:
            result = subprocess.run(
                ["npx", "wrangler", "r2", "object", action, f"{self.bucket_name}/{file_path}", *args, "--remote"],
                cwd=self.cwd, capture_output=True, text=True, timeout=180,
            )
            if result.returncode != 0:
                lines = (result.stderr or result.stdout).strip().splitlines()
                print(f"Error on {action} {file_path} in R2 via wrangler: {lines[-1] if lines else 'unknown error'}")
                return False
            return True
        except Exception as e:
            print(f"Error on {action} {file_path} in R2 via wrangler: {e}")
            return False

    def write_text(self, file_path: str, content: str) -> bool:
        suffix = Path(file_path).suffix.lower()
        content_type = R2StorageProvider.CONTENT_TYPES.get(suffix, "text/plain; charset=utf-8")
        return self.write_bytes(file_path, content.encode("utf-8"), content_type)

    def write_bytes(self, file_path: str, data: bytes, content_type: str = "application/octet-stream") -> bool:
        tmp = tempfile.NamedTemporaryFile("wb", suffix=Path(file_path).suffix, delete=False)
        try:
            with tmp:
                tmp.write(data)
            return self._wrangler("put", file_path, "--file", tmp.name, "--content-type", content_type)
        finally:
            os.unlink(tmp.name)

    def delete_file(self, file_path: str) -> bool:
        return self._wrangler("delete", file_path)


def get_mirror(source: StorageProvider):
    """The R2 copy to keep in step when the primary storage is something else.

    Returns None when publishing is off or the primary storage already is that
    R2 bucket.
    """
    if not publish_enabled():
        return None
    if isinstance(source, R2StorageProvider) and source.bucket_name == os.getenv("R2_BUCKET_NAME"):
        return None
    return get_target()


def publish_enabled() -> bool:
    """Publishing is on whenever a target bucket is named."""
    return bool(os.getenv("R2_BUCKET_NAME"))


def get_target():
    """S3 API when R2 keys are set, otherwise the wrangler CLI."""
    if r2_configured():
        return get_r2_provider()
    bucket_name = os.getenv("R2_BUCKET_NAME")
    if not bucket_name:
        raise ValueError("R2_BUCKET_NAME environment variable not set")
    return _WranglerTarget(bucket_name)


def build_api_files() -> Dict[str, object]:
    """Build every read-endpoint response, keyed by its path under /api/."""
    import app

    # Serve exactly what the live endpoint would: the stored aggregate if there
    # is one, otherwise a fresh build. Prime the cache so the Oscar list is
    # derived from the same data.
    seven_days = app.load_7days_aggregate() or app.build_7days_data()
    if seven_days:
        app.set_cached_7days(seven_days)

    channels = app.load_channels()
    files: Dict[str, object] = {
        "config": {"logo_base_url": app.BASE_URL},
        "channels": {"channels": channels},
        "channels/active": {"channels": [ch for ch in channels if ch.get("active", False)]},
        "status": app.build_status(),
        "oscars": app.build_oscar_programs(),
        "oscars/catalog": app.build_oscar_catalog(),
        "oscars/blacklist": app.build_oscar_blacklist(),
        "oscars/monthly/available": app.build_available_monthly_summaries(),
    }
    if seven_days:
        files["programs/7days"] = seven_days
    return files


def data_files_to_mirror(source: StorageProvider, full: bool) -> List[str]:
    """Raw data files to copy to R2. Missing ones are skipped at copy time."""
    import app

    files = [app.CHANNELS_FILE, "data/oscar_blacklist.json", app.AGGREGATE_7DAYS_FILE]
    files += [f"data/summaries/{name}" for name in sorted(source.list_files("data/summaries"))]
    if full:
        files += [f"data/programs/{name}" for name in sorted(source.list_files("data/programs"))]
        files += REFERENCE_FILES + PROMPT_FILES
    else:
        files += [str(app.get_program_file_path(day)) for day in app.get_last_7_days()]
    # AI validation logs: all of them on a full run, otherwise the recent days.
    result_days = None if full else set(app.get_last_7_days())
    for name in sorted(source.list_files("data/results")):
        if result_days is None or name[:10] in result_days:
            files.append(f"data/results/{name}")
            # Each response has a prompt next to it, which list_files (JSON only) does not return.
            files.append(f"data/results/{name.replace('_response.json', '_prompt.txt')}")
    return list(dict.fromkeys(files))


def publish(full: bool = False, target: Optional[StorageProvider] = None) -> bool:
    """Publish API files and mirror data files. Returns True if every write succeeded."""
    import app

    source = app.storage
    target = target or get_target()
    uploads: List[Tuple[str, str]] = []

    api_files = build_api_files()
    for path, payload in api_files.items():
        key = f"{API_PREFIX}/{path}.json"
        uploads.append((key, json.dumps(payload, ensure_ascii=False, separators=(",", ":"))))

    mirrored = 0
    same_bucket = (
        isinstance(source, R2StorageProvider)
        and isinstance(target, R2StorageProvider)
        and source.bucket_name == target.bucket_name
    )
    if not same_bucket:
        for key in data_files_to_mirror(source, full):
            text = source.read_text(key)
            if text is None:
                continue
            uploads.append((key, text))
            mirrored += 1

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda item: target.write_text(*item), uploads))
    failed = [key for (key, _), ok in zip(uploads, results) if not ok]

    where = getattr(target, "bucket_name", None) or getattr(target, "root", "target")
    print(f"✓ Cloudflare publish: {len(api_files)} API files, {mirrored} data files -> {where}")
    for key in failed:
        print(f"✗ Cloudflare publish failed for {key}")
    return not failed


def publish_if_configured(full: bool = False) -> Optional[bool]:
    """Publish when R2 credentials are set; otherwise say so and return None."""
    if not publish_enabled():
        print("Cloudflare publish skipped (R2_BUCKET_NAME not set)")
        return None
    try:
        return publish(full=full)
    except Exception as e:
        print(f"✗ Cloudflare publish failed: {e}")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Publish read-only site data to Cloudflare R2")
    parser.add_argument("--full", action="store_true", help="mirror every data file, not just the last 7 days")
    parser.add_argument("--out-dir", help="write to this local folder instead of R2")
    args = parser.parse_args()

    if args.out_dir:
        ok = publish(full=args.full, target=_FolderTarget(args.out_dir))
    else:
        ok = publish(full=args.full)
    sys.exit(0 if ok else 1)
