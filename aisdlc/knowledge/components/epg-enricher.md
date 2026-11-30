# EPG Enricher

**Location**: `epg_enrich.py`
**Status**: Active

## Purpose

Fills in missing program descriptions (genre, country, year, director, cast) from the epgshare01 XMLTV feed for channels the main schedule site lists with a title only. Currently Cinemax and Cinemax 2. The year in the added description is what the AI year check relies on.

## Public interface

- `EpgEnricher(url=None, timeout=20)` — constructor; `url` defaults to env `EPG_URL`, then the built-in feed URL
- `EpgEnricher.enrich(channel_id, programs, target_date) -> int` — fills empty descriptions in place, returns how many were enriched
- `parse_epg_entry(raw_title, raw_desc) -> Optional[Dict]` — extracts `title`, `year`, `description`, `is_episode` from one feed entry
- `titles_agree(scraped_title, epg_title) -> bool` — guard used before enriching
- `EPG_CHANNEL_IDS` — our channel id → feed channel id

## Dependencies

**Depends on:**
- `oscars_lookup.py` — `_normalize_title`
- External: `https://epgshare01.online/epgshare01/epg_ripper_BG1.xml.gz` (regenerated daily, covers yesterday to two days ahead)

**Depended on by:**
- `fetch_active_programs.py` — called per channel right after scraping, before Oscar matching

## Key implementation notes

- Strictly best-effort: a failed download, bad gzip/XML, missing channel or bad date logs one `EPG:` line and returns 0; the fetch never fails because of it
- The feed is downloaded lazily, once per `EpgEnricher` instance, and only when a mapped channel has a program without a description
- A program is enriched only if the feed entry starts within 5 minutes of the scraped time AND the titles agree; the scraped title is never changed
- Feed titles look like `„Title”, genre, country, year`; the title is only the text inside the quotes. The upstream source sometimes cuts the text at a hyphen and pushes the remainder into the description, so title and description are joined before parsing
- Episodes (`„Title, 5 еп.”`) are skipped so a series is not given a film-like description
- The channel map lives in the module, not in `tv_channels.json`, because `PUT /api/channels` rewrites that file with only `id/name/icon/active`
- Set `EPG_URL=""` to disable enrichment
