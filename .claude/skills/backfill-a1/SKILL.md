---
name: backfill-a1
description: "Backfill missed TV program days (older than yesterday) into cloud storage from the A1 Xplore TV guide, using the user's logged-in Chrome tab. Use when the user says they missed fetching for some days, asks to backfill/fill a gap in the 7-day view, or asks to fetch programs from A1 / a1xploretv. For today or yesterday use ./scripts/fetch-to-cloud.sh instead."
---

# backfill-a1 — fill missed days from A1 Xplore TV

## When to use which source

| Need | Use |
|---|---|
| Today / yesterday | `./scripts/fetch-to-cloud.sh [today\|yesterday\|both]` (normal scraper, runs from this machine, writes to cloud storage and publishes to Cloudflare) |
| Any older day | This skill |

The normal sources cannot go back further than yesterday (checked 2026-12-11):
- The TV listing site only serves `Вчера`, today and the next 6 days. Weekday
  paths (`/tv/bnt/Вторник/`) point **forward** to next week; dated URLs 404.
- The epgshare01 XMLTV feed starts at yesterday.

A1 Xplore TV keeps roughly a week of past guide data, with year, country,
director and cast per event — enough for Oscar matching and AI validation.

## Prerequisites

- The user is logged in to `https://new.a1xploretv.bg` in Chrome (ask them to
  log in themselves; never enter credentials).
- `venv/`, `.env.cloud`, and credentials for the primary storage (same as
  `fetch-to-cloud.sh`): gcloud application-default login while
  `CLOUD_PRIMARY=gcs` (the default), or the `R2_*` keys once it is `r2`.

## Steps

1. **Open the guide** in a new Chrome tab:
   `https://new.a1xploretv.bg/tvguide?channelListId=59-6`
2. **Capture the session.** Run the `HOOK` block of
   `scripts/a1_export.js` with the Chrome javascript tool, then click the
   previous-day arrow (left of the date picker) so the page fires one GraphQL
   request. The hook keeps the request options (session headers) in
   `window.__cap` — do not print or return them.
3. **Export.** Edit `DAYS` in the `EXPORT` block and run it. It queries every
   channel directly and downloads `a1-epg-<first>_<last>.json` to
   `~/Downloads`. Check the returned counts: expect 39 channels and ~850
   events per day, and an empty `problems` list.
4. **Load into cloud storage** (from the repo root):
   ```bash
   source scripts/cloud-env.sh
   python .claude/skills/backfill-a1/scripts/backfill_a1.py \
       ~/Downloads/a1-epg-<first>_<last>.json 2026-12-08 2026-12-09
   ```
   The script feeds the export through the normal pipeline
   (`ActiveChannelFetcher.fetch_all_programs` with the scraper swapped out), so
   Oscar annotation, AI validation and auto-blacklisting all run as usual. It
   saves each day, tags it `metadata.source = "a1xploretv-backfill"`,
   rebuilds the 7-day aggregate, and publishes to the Cloudflare site (R2) when
   `R2_BUCKET_NAME` is set. Expect a final `✓ Cloudflare publish: ...` line.
5. **Verify.**
   - Bucket: `gcloud storage ls -l gs://tv-programa/data/programs/<date>.json`
   - Live: `https://7daystv.app/api/status` lists the dates immediately;
     `/api/programs/7days` is cached in memory and can lag up to 30 minutes.
   - Cloudflare copy: `python scripts/compare-cloudflare.py https://7daystv.app
     <workers.dev URL>` should report every endpoint identical.

## Things that are easy to get wrong

- **The account's channel list is not the full catalogue.** The guide list
  "Всички" (`59-6`) has ~89 channels and omits HBO, HBO 2, HBO 3, Cinemax,
  Cinemax 2, MovieStar, Nostalgia, Eurosport 2 and the FilmBox channels. They
  still answer the direct `channel(id: "...")` GraphQL query, which is what the
  export uses. Do not page through the channel list.
- **Channel mapping** lives in `a1_export.js` (`A1`). FilmBox was rebranded on
  A1: `filmbox-extra` = "FILMBOX+ emotion HD" (84), `filmbox-stars` =
  "FILMBOX+ love&crime" (155). Plain `filmbox` has no A1 equivalent, so a
  backfilled day has 39/40 channels. If a channel returns no data, find its id
  by aliasing `channel(id:"N"){id title}` over ids 1–450 in batches of 50.
- **API shape.** Endpoint `https://web.a1xploretv.bg:8443/sdsmiddleware/Mtel/graphql/4.0`
  (POST, custom `SDSEVO_*` session headers — hence the hook). Arbitrary queries
  are accepted. On `Event` the field is `metadata` (the site's own
  `getEventDetail` aliases it as `eventMetadata`). Errors carry a useful
  `debugMessage`.
- **Replaying a captured request:** drop `signal` from the captured options —
  the page has already aborted it.
- **Tool output is capped at ~1000 characters**, so data leaves the page as a
  file download, not as a return value.
- **Day window:** one `blockDurations: [86400]` block from local midnight
  (`+02:00` winter / `+03:00` summer; the export computes it). Event times are
  UTC; the loader converts to Europe/Sofia and keeps events starting on the
  target date.
- **Overwrite guard:** the loader refuses to overwrite a day that was fetched
  by the normal scraper; it only replaces days it wrote itself. Re-running
  after adding channels is safe.
- Descriptions come from A1 metadata, so a few genres/countries are
  untranslated (e.g. "Science fiction - de", "SE"). Cosmetic only.
