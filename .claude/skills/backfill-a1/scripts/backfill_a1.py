"""Backfill past days into storage from an A1 Xplore TV guide export.

The export comes from a1_export.js (see ../SKILL.md). Runs the normal pipeline
(Oscar annotation, AI validation, blacklist) with the scraper swapped out.

Usage (from repo root, ENVIRONMENT=cloud + .env.cloud loaded):
    python .claude/skills/backfill-a1/scripts/backfill_a1.py <export.json> <YYYY-MM-DD> [...]
"""
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, ".")
import app  # noqa: E402
from fetch_active_programs import ActiveChannelFetcher  # noqa: E402

TZ = ZoneInfo("Europe/Sofia")
COUNTRIES = {
    "US": "САЩ", "GB": "Великобритания", "UK": "Великобритания", "BG": "България",
    "FR": "Франция", "DE": "Германия", "IT": "Италия", "ES": "Испания",
    "CA": "Канада", "AU": "Австралия", "TR": "Турция", "RU": "Русия",
    "JP": "Япония", "CN": "Китай", "IN": "Индия", "KR": "Южна Корея",
}


def describe(m):
    if not m:
        return None
    head = [x for x in (m.get("g"), COUNTRIES.get(m.get("c"), m.get("c")), str(m.get("y") or "")) if x]
    text = ", ".join(head) + "." if head else ""
    if m.get("sn") and m.get("ep"):
        text = f"сез.{m['sn']}, еп.{m['ep']} - {text}".rstrip(" -")
    if m.get("r"):
        text += f" Режисьор: {', '.join(m['r'][:2])}."
    if m.get("a"):
        text += f" В ролите: {', '.join(m['a'][:4])}."
    return text.strip() or None


def programs_for(export_day, channel_id, day):
    ch = export_day.get(channel_id)
    if not ch:
        return []
    out = []
    for e in ch["ev"]:
        start = datetime.fromisoformat(e["s"].replace("Z", "+00:00")).astimezone(TZ)
        if start.date().isoformat() != day:
            continue
        title = (e.get("t") or "").strip()
        if not title:
            continue
        desc = describe(e.get("m"))
        out.append({
            "time": start.strftime("%H:%M"),
            "title": title,
            "description": desc,
            "full": title + (" " + desc if desc else ""),
        })
    out.sort(key=lambda p: p["time"])
    return out


export = json.load(open(sys.argv[1], encoding="utf-8"))
failed = []
for day in sys.argv[2:]:
    existing = app.load_programs_for_date(day)
    if existing and existing.get("metadata", {}).get("source") != "a1xploretv-backfill":
        print(f"✗ {day}: already exists in storage - NOT overwritten")
        failed.append(day)
        continue
    fetcher = ActiveChannelFetcher(app.CHANNELS_FILE, storage_provider=app.storage, ai_validate=True)
    fetcher.fetcher.fetch_programs = lambda channel="bnt", date_path="", _d=day: programs_for(export[_d], channel, _d)
    data = fetcher.fetch_all_programs(date_path=day, target_date=day)
    data["metadata"]["source"] = "a1xploretv-backfill"
    got = data["metadata"]["channels_with_programs"]
    if got == 0 or not app.save_programs_for_date(data, day):
        failed.append(day)
        continue
    oscars = sum(1 for ch in data["programs"].values() for p in ch["programs"] if p.get("oscar"))
    print(f"✓ {day}: {got}/{data['metadata']['total_channels']} channels, {oscars} Oscar broadcasts")

app.refresh_7days_aggregate()
print("Rebuilt 7-day aggregate")
# Keep the Cloudflare site (R2) in step with the primary storage.
import publish_cloudflare  # noqa: E402
if publish_cloudflare.publish_if_configured() is False:
    failed.append("cloudflare-publish")
sys.exit(1 if failed else 0)
