#!/usr/bin/env python3
"""
Best-effort enrichment of scraped programs from the epgshare01 XMLTV feed.

The main schedule site lists some channels (Cinemax, Cinemax 2) with a title
only. The XMLTV feed carries genre, country, year, director and cast for the
same broadcasts, so it is used to fill in the missing description.

This is strictly optional: any download, parse or matching problem is logged
and the scraped programs are left untouched.
"""

import difflib
import gzip
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import requests

from oscars_lookup import _normalize_title

DEFAULT_EPG_URL = "https://epgshare01.online/epgshare01/epg_ripper_BG1.xml.gz"

# Our channel id -> channel id in the XMLTV feed.
# Kept here (not in tv_channels.json) because the channel manager rewrites
# that file with only id/name/icon/active.
EPG_CHANNEL_IDS = {
    "cinemax": "Cinemax.bg",
    "cinemax-2": "Cinemax.2.bg",
}

MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
MAX_START_DIFF_MINUTES = 5
MIN_TITLE_SIMILARITY = 0.75

# „Title”, genre, country, year  — the complete form of a feed title
QUOTED_RE = re.compile(r"[„\"“](?P<title>.+?)[”\"“]\s*,?\s*(?P<rest>.*)$", re.DOTALL)
COMPLETE_TITLE_RE = re.compile(r"[”\"“]\s*,.*(19|20)\d{2}\s*$", re.DOTALL)
YEAR_RE = re.compile(r"(19|20)\d{2}")
EPISODE_RE = re.compile(r",\s*\d+\s*еп\.\s*$", re.IGNORECASE)
TRAILING_YEAR_RE = re.compile(r"\s*\((19|20)\d{2}\)\s*$")


def parse_epg_entry(raw_title: str, raw_desc: str) -> Optional[Dict]:
    """
    Extract title, year and description text from one feed entry.

    The feed packs everything into the title field:
        „Беднякът милионер”, драма, Великобритания, 2008
    and sometimes cuts it at a hyphen, pushing the rest into the description:
        title: „Гравитация”, фентъзи
        desc:  драма, САЩ, 2013. реж. Алфонсо Куарон, ...

    Returns None when there is no quoted title or no year.
    """
    raw_title = (raw_title or "").strip()
    raw_desc = (raw_desc or "").strip()
    if not raw_title:
        return None

    if COMPLETE_TITLE_RE.search(raw_title):
        joined = f"{raw_title}. {raw_desc}" if raw_desc else raw_title
    else:
        # Title was cut at a hyphen upstream — put it back together
        joined = f"{raw_title} - {raw_desc}" if raw_desc else raw_title

    match = QUOTED_RE.match(joined)
    if not match:
        return None

    title = match.group("title").strip()
    rest = match.group("rest").strip()

    year_match = YEAR_RE.search(rest)
    if not year_match:
        return None

    is_episode = bool(EPISODE_RE.search(title))
    title = EPISODE_RE.sub("", title)
    title = TRAILING_YEAR_RE.sub("", title).strip()
    if not title:
        return None

    description = rest[0].upper() + rest[1:] if rest else ""

    return {
        "title": title,
        "year": year_match.group(0),
        "description": description,
        "is_episode": is_episode,
    }


def titles_agree(scraped_title: str, epg_title: str) -> bool:
    """True when both titles name the same programme."""
    a = _normalize_title(scraped_title or "")
    b = _normalize_title(epg_title or "")
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= MIN_TITLE_SIMILARITY


class EpgEnricher:
    """Fills empty program descriptions from the XMLTV feed (lazy, best-effort)."""

    def __init__(self, url: Optional[str] = None, timeout: int = 20):
        # EPG_URL="" disables enrichment entirely
        self.url = os.getenv("EPG_URL", DEFAULT_EPG_URL) if url is None else url
        self.timeout = timeout
        # None = not loaded yet; {} = loaded (or failed) with nothing usable
        self._entries: Optional[Dict[str, List[Tuple[datetime, str, str]]]] = None

    def _load(self) -> Dict[str, List[Tuple[datetime, str, str]]]:
        """Download and index the feed once per instance. Never raises."""
        if self._entries is not None:
            return self._entries

        self._entries = {}
        if not self.url:
            return self._entries

        try:
            response = requests.get(
                self.url,
                timeout=self.timeout,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            response.raise_for_status()
            if len(response.content) > MAX_DOWNLOAD_BYTES:
                print(f"EPG: feed too large ({len(response.content)} bytes), skipping enrichment")
                return self._entries

            root = ET.fromstring(gzip.decompress(response.content))
            wanted = set(EPG_CHANNEL_IDS.values())
            for programme in root.iter("programme"):
                epg_channel = programme.get("channel")
                if epg_channel not in wanted:
                    continue
                try:
                    start = datetime.strptime((programme.get("start") or "")[:12], "%Y%m%d%H%M")
                except ValueError:
                    continue
                self._entries.setdefault(epg_channel, []).append((
                    start,
                    programme.findtext("title") or "",
                    programme.findtext("desc") or "",
                ))
        except Exception as e:
            print(f"EPG: could not load feed, skipping enrichment: {e}")
            self._entries = {}

        return self._entries

    def enrich(self, channel_id: str, programs: List[Dict], target_date: str) -> int:
        """
        Fill empty descriptions for one channel's programs, in place.

        A description is added only when the feed has an entry starting within
        a few minutes of the scraped time AND its title agrees with the scraped
        title. The scraped title is never changed.

        Returns the number of programs enriched. Never raises.
        """
        try:
            epg_channel = EPG_CHANNEL_IDS.get(channel_id)
            if not epg_channel or not programs:
                return 0
            if all(p.get("description") for p in programs):
                return 0

            entries = self._load().get(epg_channel)
            if not entries:
                return 0

            day = datetime.strptime(target_date, "%Y-%m-%d")
            enriched = 0

            for program in programs:
                if program.get("description"):
                    continue
                try:
                    hours, minutes = program.get("time", "").split(":")
                    start = day.replace(hour=int(hours), minute=int(minutes))
                except ValueError:
                    continue

                closest = min(entries, key=lambda e: abs((e[0] - start).total_seconds()))
                if abs((closest[0] - start).total_seconds()) > MAX_START_DIFF_MINUTES * 60:
                    continue

                parsed = parse_epg_entry(closest[1], closest[2])
                if not parsed or parsed["is_episode"] or not parsed["description"]:
                    continue
                if not titles_agree(program.get("title", ""), parsed["title"]):
                    continue

                program["description"] = parsed["description"]
                program["full"] = f"{program.get('title', '')} {parsed['description']}".strip()
                enriched += 1

            return enriched
        except Exception as e:
            print(f"EPG: enrichment failed for {channel_id}: {e}")
            return 0
