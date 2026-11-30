#!/usr/bin/env python3
"""
Fetch TV programs for active channels from tv_channels.json
Fetches yesterday's programs and generates a consolidated JSON file
"""

import json
import os
import sys
import anthropic
import requests
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, List, Dict, Optional
from dotenv import load_dotenv
from fetch_tv_program import TVProgramFetcher
from epg_enrich import EpgEnricher
from oscars_lookup import OscarLookup
from storage import get_storage_provider

# Load environment variables from .env files (only for local development)
# In production (Cloud Run), environment variables are set via deployment script
# override=False means existing env vars (from Cloud Run) take precedence
load_dotenv(".env.local", override=False)

AI_SYSTEM_PROMPT = "You are a validation assistant. Return ONLY valid JSON arrays with no additional text."

# Used when AI_PROVIDER=anthropic and ANTHROPIC_MODEL is not set
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"

# Models that can decline a request with stop_reason "refusal" and support the
# server-side fallback, which re-runs a declined request on another Claude model.
ANTHROPIC_FALLBACK_MODELS = {
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}


class ActiveChannelFetcher:
    """Fetches TV programs for all active channels"""

    def __init__(self, channels_file: str = 'data/tv_channels.json', storage_provider: Any = None, ai_validate: bool = True):
        self.channels_file = channels_file
        self.storage = storage_provider or get_storage_provider()
        self.fetcher = TVProgramFetcher()
        self.epg_enricher = EpgEnricher()
        self.oscar_lookup = OscarLookup(storage_provider=self.storage)
        self.channels = self._load_channels()
        self.ai_validate = ai_validate
        # Token/cost usage from the most recent _call_ai_api call (OpenRouter
        # "usage" object), or None if no call has succeeded yet.
        self._last_usage: Optional[Dict] = None

    def _load_channels(self) -> List[Dict]:
        """Load channels from tv_channels.json and filter active ones"""
        data = self.storage.read_json(self.channels_file)
        if not data:
            print(f"Error: {self.channels_file} not found or invalid")
            return []

        channels = data.get('channels', [])
        # Return only active channels
        active_channels = [ch for ch in channels if ch.get('active', False)]
        return active_channels

    def fetch_all_programs(self, date_path: str = "Вчера", target_date: str = "") -> Dict:
        """
        Fetch programs for all active channels

        Args:
            date_path: Date path component ('Вчера' for yesterday, 'Днес' for today)
            target_date: ISO date string (YYYY-MM-DD) for blacklist checking

        Returns:
            Dictionary with metadata and programs grouped by channel
        """
        # Calculate target date if not provided
        if not target_date:
            today = datetime.now().date()
            if date_path == "Вчера":
                calc_date = today - timedelta(days=1)
            elif date_path == "Днес":
                calc_date = today
            elif date_path == "Утре":
                calc_date = today + timedelta(days=1)
            else:
                calc_date = today
            target_date = calc_date.isoformat()

        result = {
            'metadata': {
                'timestamp': datetime.now().isoformat(),
                'date': date_path,
                'target_date': target_date,
                'total_channels': len(self.channels),
                'channels_with_programs': 0
            },
            'programs': {}
        }

        if not self.channels:
            print(f"No active channels found in {self.channels_file}")
            return result

        print(f"Fetching programs for {len(self.channels)} active channels...")
        print(f"Date: {date_path} ({target_date})\n")

        # Track Oscar matches
        oscar_matches = []
        ambiguous_items = []

        for idx, channel in enumerate(self.channels, 1):
            channel_id = channel.get('id')
            channel_name = channel.get('name')
            channel_icon = channel.get('icon')

            print(f"[{idx}/{len(self.channels)}] Fetching {channel_name}...", end=" ")

            programs = self.fetcher.fetch_programs(channel=channel_id, date_path=date_path)

            # Best-effort: fill missing descriptions (year, country, cast) from the
            # XMLTV feed before Oscar matching. Never fails the fetch.
            epg_enriched = self.epg_enricher.enrich(channel_id, programs, target_date)

            if programs and self.oscar_lookup.enabled:
                for program in programs:
                    match_info = self.oscar_lookup.annotate_program(
                        program,
                        channel_id=channel_id,
                        date=target_date,
                        time=program.get('time', '')
                    )
                    if match_info:
                        oscar_matches.append({
                            'date': target_date,
                            'time': program.get('time', ''),
                            'channel_name': channel_name,
                            'channel_id': channel_id,
                            **match_info
                        })
                    else:
                        title = program.get("title", "")
                        description = program.get("description") or program.get("full") or ""
                        _, candidates = self.oscar_lookup.find_movie_candidates(title, description)
                        if candidates:
                            if not self.oscar_lookup._is_blacklisted(title, channel_id, target_date, program.get("time", "")):
                                ambiguous_items.append({
                                    "program": program,
                                    "channel_id": channel_id,
                                    "channel_name": channel_name,
                                    "candidates": candidates,
                                })

            if programs:
                result['programs'][channel_id] = {
                    'channel': {
                        'id': channel_id,
                        'name': channel_name,
                        'icon': channel_icon
                    },
                    'programs': programs,
                    'count': len(programs)
                }
                result['metadata']['channels_with_programs'] += 1
                epg_note = f", {epg_enriched} enriched from EPG" if epg_enriched else ""
                print(f"✓ ({len(programs)} programs{epg_note})")
            else:
                print("✗ (no programs)")

        # AI disambiguation for ambiguous titles
        if ambiguous_items and self.ai_validate:
            resolved = self._resolve_ambiguous_matches(ambiguous_items, target_date)
            oscar_matches.extend(resolved)

        # Build and output Oscar matches JSON
        if oscar_matches:
            matches_json = []

            for match in oscar_matches:
                tv_time = match.get('time', '')
                tv_channel = match.get('channel_name', '')
                tv_channel_id = match.get('channel_id', '')  # Keep channel_id for cleanup
                tv_title = match.get('program_title', '')
                tv_description = match.get('program_description', '')

                matched_title_bg = match.get('matched_title_bg', '')
                matched_title_en = match.get('matched_title_en', '')
                matched_description = match.get('movie_overview', '')
                year = match.get('year', '')

                # Format matched title
                if matched_title_bg and matched_title_en:
                    matched_title = f"{matched_title_bg} / {matched_title_en}"
                elif matched_title_en:
                    matched_title = matched_title_en
                elif matched_title_bg:
                    matched_title = matched_title_bg
                else:
                    matched_title = tv_title

                # Truncate descriptions to 100 characters
                tv_desc_truncated = tv_description[:100] if tv_description else ""
                movie_desc_truncated = matched_description[:100] if matched_description else ""

                match_entry = {
                    "time": tv_time,
                    "channel": tv_channel,
                    "description": tv_desc_truncated,
                    "title": matched_title,
                    "overview": movie_desc_truncated,
                    "year": year,
                    # Internal fields for cleanup (not part of AI prompt)
                    "channel_id": tv_channel_id,
                    "tv_title": tv_title  # Keep for cleanup matching
                }
                matches_json.append(match_entry)

            print(f"\nOSCAR MATCHES: {len(oscar_matches)}")
            print(json.dumps(matches_json, ensure_ascii=False, indent=2))
            print()

            # AI Validation if enabled
            if self.ai_validate:
                validations = self._run_ai_validation(matches_json, target_date)

                # Process validations if returned - cleans data in memory
                if validations:
                    self._process_ai_validations(matches_json, validations, target_date, result)

        return result

    def save_to_file(self, data: Dict, output_file: str = 'tv_programs_active.json'):
        """Save the fetched data to a JSON file"""
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"\nData saved to {output_file}")
            return True
        except Exception as e:
            print(f"Error saving to {output_file}: {e}")
            return False

    def _call_ai_api(self, user_prompt: str) -> Optional[str]:
        """
        Call the configured AI provider and return the response text.

        AI_PROVIDER=openrouter (default) uses an OpenAI-compatible endpoint;
        AI_PROVIDER=anthropic uses the Anthropic Messages API.
        """
        provider = (os.getenv("AI_PROVIDER") or "openrouter").strip().lower()
        if provider == "anthropic":
            return self._call_anthropic_api(user_prompt)
        if provider == "openrouter":
            return self._call_openrouter_api(user_prompt)
        print(f"ERROR: Unknown AI_PROVIDER '{provider}' (expected 'openrouter' or 'anthropic')")
        return None

    def _call_anthropic_api(self, user_prompt: str) -> Optional[str]:
        """Call the Anthropic Messages API and return the response text"""
        ai_model = os.getenv("ANTHROPIC_MODEL") or DEFAULT_ANTHROPIC_MODEL

        if not os.getenv("ANTHROPIC_API_KEY"):
            print("ERROR: ANTHROPIC_API_KEY not set in environment variables")
            return None

        print(f"\n{'='*60}")
        print(f"DEBUG: AI API Call (Anthropic)")
        print(f"{'='*60}")
        print(f"Model: {ai_model}")
        print(f"Prompt length: {len(user_prompt)} chars")
        print(f"{'='*60}\n")

        request = {
            "model": ai_model,
            "max_tokens": 16000,
            "system": AI_SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user_prompt}],
        }

        try:
            # Credentials come from ANTHROPIC_API_KEY. One retry keeps the worst
            # case inside the Cloud Run request timeout.
            client = anthropic.Anthropic(timeout=120.0, max_retries=1)

            if ai_model in ANTHROPIC_FALLBACK_MODELS:
                response = client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    **request,
                )
            else:
                response = client.messages.create(**request)

            usage = response.usage
            self._last_usage = {
                "prompt_tokens": usage.input_tokens,
                "completion_tokens": usage.output_tokens,
                "total_tokens": usage.input_tokens + usage.output_tokens,
            }
            print(f"Response model: {response.model}  stop_reason: {response.stop_reason}")
            print(f"Tokens: input={usage.input_tokens} output={usage.output_tokens}")

            if response.stop_reason == "refusal":
                print("ERROR: Anthropic API declined the request (stop_reason: refusal)")
                return None
            if response.stop_reason == "max_tokens":
                print("ERROR: Anthropic API response was cut off at max_tokens")
                return None

            ai_text = "".join(block.text for block in response.content if block.type == "text")
            if not ai_text:
                print("ERROR: No response text in Anthropic API response")
                return None

            print(f"DEBUG: Extracted AI text length: {len(ai_text)} chars")
            print(f"DEBUG: AI text preview (first 500 chars):\n{ai_text[:500]}\n")
            return ai_text

        except anthropic.AuthenticationError:
            print("ERROR: Anthropic API rejected the credentials (check ANTHROPIC_API_KEY)")
            return None
        except anthropic.RateLimitError as e:
            print(f"ERROR: Anthropic API rate limited: {e.message}")
            return None
        except anthropic.APIStatusError as e:
            print(f"ERROR: Anthropic API request failed ({e.status_code}): {e.message}")
            return None
        except anthropic.APIConnectionError as e:
            print(f"ERROR: Anthropic API connection failed: {e}")
            return None
        except Exception as e:
            # AI validation is optional — never let it fail the fetch
            print(f"ERROR: Anthropic API call failed: {e}")
            return None

    def _call_openrouter_api(self, user_prompt: str) -> Optional[str]:
        """Call the AI API (OpenRouter, OpenAI-compatible) and return the response text"""
        api_url = os.getenv("AI_API_URL", "https://openrouter.ai/api/v1/chat/completions")
        ai_model = os.getenv("AI_MODEL")
        api_key = os.getenv("OPENROUTER_API_KEY")

        if not ai_model:
            print("ERROR: AI_MODEL not set in environment variables")
            return None

        if not api_key:
            print("ERROR: OPENROUTER_API_KEY not set in environment variables")
            return None

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": ai_model,
            "messages": [
                {
                    "role": "system",
                    "content": AI_SYSTEM_PROMPT,
                },
                {"role": "user", "content": user_prompt},
            ],
            # Grok 4.x are reasoning models: reasoning tokens count toward this
            # budget before any output, so keep it generous for large batches.
            "max_tokens": 8000,
        }

        try:
            print(f"\n{'='*60}")
            print(f"DEBUG: AI API Call")
            print(f"{'='*60}")
            print(f"URL: {api_url}")
            print(f"Model: {ai_model}")
            print(f"Prompt length: {len(user_prompt)} chars")
            print(f"Max tokens: {payload['max_tokens']}")
            print(f"{'='*60}\n")

            response = requests.post(api_url, json=payload, headers=headers, timeout=60)

            print(f"Response status: {response.status_code}")
            print(f"Response headers: {dict(response.headers)}")

            response.raise_for_status()

            data = response.json()

            # Record token/cost usage so callers (e.g. tests) can report it.
            self._last_usage = data.get("usage")

            print(f"\nDEBUG: Raw API response keys: {list(data.keys())}")
            print(f"DEBUG: Full raw response:\n{json.dumps(data, ensure_ascii=False, indent=2)}\n")

            # Extract the AI response text from the OpenAI/OpenRouter chat completion shape
            ai_text = None
            choices = data.get("choices")
            if choices:
                ai_text = (choices[0].get("message") or {}).get("content")
            # Fallback for legacy proxy response shapes
            if not ai_text:
                ai_text = data.get("response") or data.get("content") or data.get("text")

            if not ai_text:
                print(f"ERROR: No response text in AI API response: {data}")
                return None

            print(f"DEBUG: Extracted AI text length: {len(ai_text)} chars")
            print(f"DEBUG: AI text preview (first 500 chars):\n{ai_text[:500]}\n")

            return ai_text

        except requests.exceptions.Timeout:
            print("ERROR: AI API request timed out")
            return None
        except requests.exceptions.RequestException as e:
            print(f"ERROR: AI API request failed: {e}")
            if hasattr(e, 'response') and e.response is not None:
                print(f"Response status: {e.response.status_code}")
                print(f"Response body: {e.response.text}")
            return None
        except json.JSONDecodeError as e:
            print(f"ERROR: Failed to parse AI API response: {e}")
            print(f"Raw response text: {response.text}")
            return None

    def _resolve_ambiguous_matches(self, ambiguous_items: List[Dict], date: str) -> List[Dict]:
        """Send ambiguous Oscar title matches to AI for disambiguation."""
        print(f"\n{'='*60}")
        print(f"AI DISAMBIGUATION ({len(ambiguous_items)} ambiguous titles)")
        print("="*60)

        prompt_template = self.storage.read_text("data/prompts/oscar_disambiguation.txt")
        if not prompt_template:
            print("ERROR: Prompt template not found at data/prompts/oscar_disambiguation.txt")
            return []

        batch = []
        for item in ambiguous_items:
            program = item["program"]
            batch.append({
                "title": program.get("title", ""),
                "description": program.get("description") or program.get("full") or "",
                "channel": item["channel_name"],
                "time": program.get("time", ""),
                "candidates": [
                    {"movie_id": c["movie_id"], "title_en": c["title_en"],
                     "title_bg": c.get("title_bg"), "year": c["year"],
                     "overview": (c.get("overview") or "")[:150]}
                    for c in item["candidates"]
                ],
            })

        json_data = json.dumps(batch, ensure_ascii=False, indent=2)
        full_prompt = prompt_template + json_data

        prompt_file = f"data/results/{date}_oscar_disambiguation_prompt.txt"
        self.storage.write_text(prompt_file, full_prompt)

        ai_response_text = self._call_ai_api(full_prompt)
        if not ai_response_text:
            print("AI disambiguation failed (see logs)")
            print("="*60 + "\n")
            return []

        try:
            ai_response_text = ai_response_text.strip()
            if ai_response_text.startswith("```"):
                lines = ai_response_text.split("\n")
                ai_response_text = "\n".join(lines[1:-1]) if len(lines) > 2 else ai_response_text

            resolutions = json.loads(ai_response_text)
            if not isinstance(resolutions, list):
                print(f"ERROR: AI response is not a JSON array: {type(resolutions)}")
                return []

            response_data = {
                "status": "ai_disambiguated",
                "date": date,
                "total_ambiguous": len(ambiguous_items),
                "resolutions": resolutions,
                "raw_response": ai_response_text,
            }
            response_file = f"data/results/{date}_oscar_disambiguation_response.json"
            self.storage.write_json(response_file, response_data)

        except json.JSONDecodeError as e:
            print(f"ERROR: Failed to parse AI disambiguation response: {e}")
            return []

        resolved_matches = []
        for item, resolution in zip(ambiguous_items, resolutions):
            movie_id = resolution.get("movie_id")
            confidence = resolution.get("confidence", "")
            if not movie_id or confidence != "high":
                title = item["program"].get("title", "")
                print(f"  ⊘ Skipped: {title} (confidence: {confidence})")
                continue

            program = item["program"]
            match_info = self.oscar_lookup.annotate_program_with_movie_id(program, movie_id)
            if match_info:
                resolved_matches.append({
                    "date": date,
                    "time": program.get("time", ""),
                    "channel_name": item["channel_name"],
                    "channel_id": item["channel_id"],
                    **match_info,
                })
                print(f"  ✓ Resolved: {program.get('title', '')} → {match_info.get('matched_title_en', '')} ({match_info.get('year', '')})")

        print(f"\n✓ Resolved {len(resolved_matches)} of {len(ambiguous_items)} ambiguous titles")
        print("="*60 + "\n")
        return resolved_matches

    def _run_ai_validation(self, matches_json: List[Dict], date: str) -> Optional[List[Dict]]:
        """Run AI validation on Oscar matches

        Returns:
            List of validation results or None if validation fails
        """
        print("\n" + "="*60)
        print("AI VALIDATION")
        print("="*60)

        # Read prompt template
        prompt_template = self.storage.read_text("data/prompts/oscar_validation.txt")
        if not prompt_template:
            print("ERROR: Prompt template not found at data/prompts/oscar_validation.txt")
            return None

        # Insert JSON data into template
        json_data = json.dumps(matches_json, ensure_ascii=False, indent=2)
        full_prompt = prompt_template + json_data

        # Save prompt to storage (date prefix in results folder)
        prompt_file = f"data/results/{date}_oscar_validation_prompt.txt"
        if self.storage.write_text(prompt_file, full_prompt):
            print(f"AI prompt saved to {prompt_file}")

        # Call real AI API
        ai_response_text = self._call_ai_api(full_prompt)

        if ai_response_text:
            # Parse AI response as JSON
            try:
                # Try to extract JSON array from response
                ai_response_text = ai_response_text.strip()

                # Handle markdown code blocks if present
                if ai_response_text.startswith("```"):
                    # Extract content between ``` markers
                    lines = ai_response_text.split("\n")
                    ai_response_text = "\n".join(lines[1:-1]) if len(lines) > 2 else ai_response_text

                validations = json.loads(ai_response_text)

                if not isinstance(validations, list):
                    print(f"ERROR: AI response is not a JSON array: {type(validations)}")
                    validations = []

                print(f"✓ AI validated {len(validations)} matches")

                # Save AI response
                response_data = {
                    "status": "ai_validated",
                    "date": date,
                    "total_matches": len(matches_json),
                    "validations": validations,
                    "raw_response": ai_response_text
                }

                response_file = f"data/results/{date}_oscar_validation_response.json"
                if self.storage.write_json(response_file, response_data):
                    print(f"AI response saved to {response_file}")

                print("="*60 + "\n")
                return validations

            except json.JSONDecodeError as e:
                print(f"ERROR: Failed to parse AI response as JSON: {e}")
                print(f"Raw response: {ai_response_text[:200]}...")

                # Save error response for debugging
                error_response = {
                    "status": "parse_error",
                    "date": date,
                    "total_matches": len(matches_json),
                    "error": str(e),
                    "raw_response": ai_response_text,
                    "validations": []
                }

                response_file = f"data/results/{date}_oscar_validation_response.json"
                self.storage.write_json(response_file, error_response)
                print("="*60 + "\n")
                return None
        else:
            # No AI response - save mock response
            mock_response = {
                "status": "api_failed",
                "date": date,
                "total_matches": len(matches_json),
                "message": "AI API call failed. Check logs for details.",
                "validations": []
            }

            response_file = f"data/results/{date}_oscar_validation_response.json"
            if self.storage.write_json(response_file, mock_response):
                print(f"Mock response saved to {response_file}")

            print("AI validation failed (see logs)")
            print("="*60 + "\n")
            return None

    def _process_ai_validations(self, matches_json: List[Dict], validations: List[Dict], date: str, result: Dict) -> None:
        """Process AI validation results and remove Oscar data from false positives in memory"""
        if not validations or len(validations) != len(matches_json):
            print("WARNING: AI validation results count doesn't match input")
            return

        print("\n" + "="*60)
        print("PROCESSING AI VALIDATION RESULTS")
        print("="*60)

        false_positives = []
        confirmed_matches = []
        uncertain_matches = []

        for idx, (match, validation) in enumerate(zip(matches_json, validations)):
            matched = validation.get("matched", True)
            confidence = validation.get("confidence", "unknown")
            response = validation.get("response", "")
            red_flags = validation.get("red_flags", [])

            # Check for year-related issues
            has_year_issue = any("year" in rf.lower() for rf in red_flags)

            # Check if it's a 1-year mismatch (production vs release year)
            is_one_year_off = False
            for rf in red_flags:
                if "year mismatch" in rf.lower():
                    # Extract years from "Year mismatch: TV shows YYYY, database shows YYYY"
                    # Non-capturing group so findall returns the full 4-digit year,
                    # not just the "19"/"20" century (which made cross-century
                    # mismatches like 2018 vs 1989 look like a 1-year difference).
                    import re
                    years = re.findall(r'\b(?:19|20)\d{2}\b', rf)
                    if len(years) == 2:
                        year_diff = abs(int(years[0]) - int(years[1]))
                        if year_diff == 1:
                            is_one_year_off = True
                            break

            # Skip year validation for Cinemax channels (they have only movies, no descriptions with years)
            channel_id = match.get("channel_id", "")
            skip_year_check = channel_id in ("cinemax", "cinemax-2") or is_one_year_off

            # Override AI verdict when the only issue is missing year on a skip-year channel
            only_year_issue = has_year_issue and not matched and len(red_flags) == 1
            if skip_year_check and only_year_issue:
                matched = True
                confidence = "medium"

            if not matched or (confidence == "medium" and has_year_issue and not skip_year_check):
                false_positives.append({
                    "match": match,
                    "validation": validation
                })
                print(f"\n❌ FALSE POSITIVE #{len(false_positives)}")
                print(f"   TV: {match.get('tv_title', match.get('title', 'Unknown'))} ({match.get('channel', 'Unknown')} @ {match.get('time', 'Unknown')})")
                print(f"   Matched as: {match['title']}")
                print(f"   Reason: {response}")
                if red_flags:
                    print(f"   Red flags: {', '.join(red_flags)}")
            elif confidence == "low":
                uncertain_matches.append({
                    "match": match,
                    "validation": validation
                })
            else:
                confirmed_matches.append({
                    "match": match,
                    "validation": validation
                })

        # Summary
        print("\n" + "-"*60)
        print(f"✓ Confirmed matches: {len(confirmed_matches)}")
        print(f"? Uncertain matches: {len(uncertain_matches)}")
        print(f"✗ False positives: {len(false_positives)}")
        print("="*60 + "\n")

        # Auto-exclude false positives
        if false_positives:
            self._auto_exclude_false_positives(false_positives, date)
            # Remove Oscar annotations from result data structure (in memory)
            self._remove_oscar_from_result(false_positives, result)

    def _auto_exclude_false_positives(self, false_positives: List[Dict], date: str) -> None:
        """Automatically add false positives to Oscar blacklist"""
        print("Adding false positives to blacklist...")

        blacklist_file = "data/oscar_blacklist.json"
        data = self.storage.read_json(blacklist_file) or {"excluded": []}

        added_count = 0
        for fp in false_positives:
            match = fp["match"]
            validation = fp["validation"]

            tv_title = match.get("tv_title", match.get("title", ""))
            tv_time = match.get("time", "")

            # Graduated scope: non-movie content gets scope:all, wrong versions get scope:broadcast
            NOT_A_MOVIE_FLAGS = {"TV show", "Talk show", "Sports", "Series", "News", "Not a movie"}
            red_flags = set(validation.get("red_flags", []))
            scope = "all" if red_flags & NOT_A_MOVIE_FLAGS else "broadcast"

            entry = {
                "title": tv_title,
                "scope": scope,
                "channel_id": match.get("channel_id", ""),
                "date": date,
                "time": tv_time,
                "reason": validation.get("response", "AI validation failed"),
                "red_flags": validation.get("red_flags", []),
                "auto_excluded_by_ai": True
            }

            # Check if already exists
            from oscars_lookup import _normalize_title
            title_normalized = _normalize_title(tv_title)

            already_exists = False
            for existing in data["excluded"]:
                existing_title = _normalize_title(existing.get("title", ""))
                if existing_title != title_normalized:
                    continue
                existing_scope = existing.get("scope", "broadcast")
                # scope:all covers everything — no need for another entry
                if existing_scope == "all":
                    already_exists = True
                    break
                # For narrower scopes, check exact match
                if (scope == "broadcast" and existing_scope == "broadcast" and
                    existing.get("channel_id") == entry["channel_id"] and
                    existing.get("date") == entry["date"] and
                    existing.get("time") == entry["time"]):
                    already_exists = True
                    break
                if (scope == "all" and existing_scope in ("broadcast", "channel")):
                    # New scope:all supersedes narrower entries — allow adding it
                    continue

            if not already_exists:
                data["excluded"].append(entry)
                added_count += 1
                print(f"  ✓ Excluded: {tv_title} ({match.get('channel', 'Unknown')} @ {tv_time})")

        # Prune broadcast entries older than 8 days
        cutoff = (datetime.strptime(date, "%Y-%m-%d") - timedelta(days=8)).strftime("%Y-%m-%d")
        before = len(data["excluded"])
        data["excluded"] = [
            e for e in data["excluded"]
            if e.get("scope") != "broadcast" or e.get("date", "") >= cutoff
        ]
        pruned = before - len(data["excluded"])

        if added_count > 0 or pruned > 0:
            self.storage.write_json(blacklist_file, data)
            parts = []
            if added_count > 0:
                parts.append(f"added {added_count} false positives")
            if pruned > 0:
                parts.append(f"pruned {pruned} stale entries")
            print(f"\n✓ Blacklist: {', '.join(parts)}")
        else:
            print("  All false positives already in blacklist")

    def _remove_oscar_from_result(self, false_positives: List[Dict], result: Dict) -> None:
        """Remove Oscar annotations from false positives in the result data structure (in memory)"""
        if not false_positives:
            return

        print("\nCleaning Oscar data from result (in memory)...")

        removed_count = 0

        # For each false positive, find and remove Oscar data from result
        for fp in false_positives:
            match = fp["match"]
            # Get internal fields used for cleanup
            channel_id = match.get("channel_id", "")
            tv_time = match.get("time", "")  # Simplified field name
            tv_title = match.get("tv_title", "")  # Internal field for matching

            # Find the program in the result data structure
            channel_programs = result.get("programs", {}).get(channel_id, {})
            programs_list = channel_programs.get("programs", [])

            for program in programs_list:
                # Program has "time" and "title"
                if (program.get("time") == tv_time and
                    program.get("title") == tv_title and
                    "oscar" in program):
                    # Remove Oscar annotation from in-memory data
                    del program["oscar"]
                    removed_count += 1
                    print(f"  ✓ Removed Oscar data: {tv_title} ({channel_id} @ {tv_time})")
                    break

        if removed_count > 0:
            print(f"\n✓ Cleaned {removed_count} programs from result data")
        else:
            print("  No Oscar data found to remove")

    def print_summary(self, data: Dict):
        """Print a summary of the fetched data"""
        meta = data['metadata']
        print("\n" + "="*60)
        print("SUMMARY")
        print("="*60)
        print(f"Timestamp: {meta['timestamp']}")
        print(f"Date: {meta['date']}")
        print(f"Total active channels: {meta['total_channels']}")
        print(f"Channels with programs: {meta['channels_with_programs']}")

        if data['programs']:
            print("\nPrograms by channel:")
            print("-" * 60)
            for channel_id, channel_data in data['programs'].items():
                channel_name = channel_data['channel']['name']
                count = channel_data['count']
                print(f"  {channel_name:<30} {count:>3} programs")


if __name__ == '__main__':
    # Parse command line arguments
    date_path = sys.argv[1] if len(sys.argv) > 1 else 'Днес'
    output_file = sys.argv[2] if len(sys.argv) > 2 else 'tv_programs_active.json'

    # Create fetcher and get programs
    fetcher = ActiveChannelFetcher()
    data = fetcher.fetch_all_programs(date_path=date_path)

    # Save to JSON
    if fetcher.save_to_file(data, output_file):
        fetcher.print_summary(data)
    else:
        sys.exit(1)
