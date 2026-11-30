#!/usr/bin/env python3
"""
Regression test for AI Oscar-match validation.

Feeds a curated fixture of REAL broadcast matches (known false positives +
known true matches) through the live validation path
(ActiveChannelFetcher._run_ai_validation -> _call_ai_api / OpenRouter) and
asserts each verdict against the fixture's expected outcome.

Exercises the AI validation step ONLY (no scraping, no Oscar annotation).

Usage:
    ./scripts/test-validation.sh
    ./scripts/test-validation.sh --model openai/gpt-4o-mini
    # or directly:
    ENVIRONMENT=local python test/test_oscar_validation.py [--model MODEL] [--fixture PATH]

Exit code: 0 if every verdict matches expectations, 1 otherwise.
"""

import argparse
import json
import os
import sys
from pathlib import Path

# Make repo root importable when run as `python test/test_oscar_validation.py`
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv  # noqa: E402

# Local dev config (OPENROUTER_API_KEY, AI_MODEL, AI_API_URL). override=False so
# real env vars (e.g. in CI) win over the file.
load_dotenv(REPO_ROOT / ".env.local", override=False)
os.environ.setdefault("ENVIRONMENT", "local")

from fetch_active_programs import ActiveChannelFetcher  # noqa: E402

# Mirror the truncation the live pipeline applies before sending to the AI
# (fetch_active_programs.py: tv_desc_truncated / movie_desc_truncated).
DESC_TRUNCATE = 100

DEFAULT_FIXTURE = REPO_ROOT / "test" / "fixtures" / "oscar_validation_cases.json"


def load_cases(fixture_path: Path) -> list:
    data = json.loads(fixture_path.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    if not cases:
        print(f"ERROR: no cases found in {fixture_path}")
        sys.exit(2)
    return cases


def build_matches_json(cases: list) -> list:
    """Convert fixture cases into the match shape _run_ai_validation expects."""
    matches = []
    for c in cases:
        matches.append({
            "time": c.get("time", ""),
            "channel": c.get("channel", ""),
            "description": (c.get("description") or "")[:DESC_TRUNCATE],
            "title": c.get("title", ""),
            "overview": (c.get("overview") or "")[:DESC_TRUNCATE],
            "year": c.get("year", ""),
            "channel_id": c.get("channel_id", ""),
            "tv_title": c.get("tv_title", ""),
        })
    return matches


def parse_args(argv: list) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="AI Oscar-match validation regression test."
    )
    parser.add_argument(
        "-m", "--model",
        help="Override AI_MODEL for this run (e.g. x-ai/grok-4.3, openai/gpt-4o-mini). "
             "Defaults to AI_MODEL from the environment / .env.local.",
    )
    parser.add_argument(
        "-f", "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE,
        help=f"Path to the fixture JSON (default: {DEFAULT_FIXTURE}).",
    )
    return parser.parse_args(argv)


def main(argv: list) -> int:
    args = parse_args(argv)

    # A --model flag wins over AI_MODEL from the environment. _call_ai_api reads
    # AI_MODEL at call time, so setting it here is enough to switch models.
    if args.model:
        if (os.getenv("AI_PROVIDER") or "openrouter").strip().lower() == "anthropic":
            os.environ["ANTHROPIC_MODEL"] = args.model
        else:
            os.environ["AI_MODEL"] = args.model

    fixture_path = args.fixture
    if not fixture_path.exists():
        print(f"ERROR: fixture not found: {fixture_path}")
        return 2

    cases = load_cases(fixture_path)
    matches_json = build_matches_json(cases)

    print(f"Loaded {len(cases)} cases from {fixture_path}")
    provider = (os.getenv("AI_PROVIDER") or "openrouter").strip().lower()
    if provider == "anthropic":
        print(f"Provider: anthropic  Model: {os.getenv('ANTHROPIC_MODEL') or 'claude-opus-5-5'}")
        if not os.getenv("ANTHROPIC_API_KEY"):
            print("ERROR: ANTHROPIC_API_KEY not set (check .env.local)")
            return 2
    else:
        print(f"Provider: openrouter  Model: {os.getenv('AI_MODEL')}  Endpoint: {os.getenv('AI_API_URL')}")
        if not os.getenv("OPENROUTER_API_KEY"):
            print("ERROR: OPENROUTER_API_KEY not set (check .env.local)")
            return 2

    fetcher = ActiveChannelFetcher(ai_validate=True)
    validations = fetcher._run_ai_validation(matches_json, "VALIDATION-TEST")

    if not validations:
        print("\nFAIL: AI validation returned no results (API failure). See logs above.")
        return 1

    if len(validations) != len(cases):
        print(f"\nFAIL: got {len(validations)} verdicts for {len(cases)} cases (count mismatch).")
        return 1

    print("\n" + "=" * 78)
    print("RESULTS")
    print("=" * 78)

    passed = 0
    failures = []
    for case, verdict in zip(cases, validations):
        expected = bool(case["expected_matched"])
        actual = bool(verdict.get("matched"))
        ok = expected == actual
        passed += ok
        status = "PASS" if ok else "FAIL"
        exp_label = "MATCH" if expected else "REJECT"
        act_label = "MATCH" if actual else "REJECT"
        print(f"[{status}] {case['tv_title']!r} -> {case['title']} ({case['year']})")
        print(f"        expected={exp_label} actual={act_label} | {verdict.get('response', '')[:90]}")
        if not ok:
            failures.append(case)

    print("=" * 78)

    usage = fetcher._last_usage or {}
    if usage:
        reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
        cost = usage.get("cost")
        line = (
            f"Tokens: prompt={usage.get('prompt_tokens', '?')} "
            f"completion={usage.get('completion_tokens', '?')} "
            f"total={usage.get('total_tokens', '?')}"
        )
        if reasoning is not None:
            line += f" (reasoning={reasoning})"
        if cost is not None:
            line += f" | cost=${cost:.6f}"
        print(line)

    print(f"{passed}/{len(cases)} passed")

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(f"  - {f['tv_title']!r} ({f['note']})")
        return 1

    print("All verdicts matched expectations.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
