#!/usr/bin/env python3
"""Send the daily "Oscar films on TV today" email.

Lists today's Oscar-annotated films from storage, where each can be streamed,
and whether it is in the OscarEight list and already watched. Sent by
scripts/scheduled-fetch.sh after a successful fetch, through the same Gmail
settings as scripts/send_mail.py (.env.mail).

Watched status comes from the OscarEight command-line helper (the oscareight
skill, linked once with its `login` command). When it is missing or not
linked, the email is still sent, as one list without watched status.

Usage: python scripts/oscar_mail.py [--date YYYY-MM-DD] [--out FILE]
  --out FILE   write the HTML to FILE and send nothing

Run with the cloud environment loaded (source scripts/cloud-env.sh) to read
the published data.
"""
import argparse
import html
import json
import os
import re
import smtplib
import subprocess
import sys
import unicodedata
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Dict, List, Optional

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

from send_mail import load_settings  # noqa: E402

SITE_URL = "https://7daystv.app"
OSCARS_URL = f"{SITE_URL}/oscars"
OSCAREIGHT_URL = "https://oscareight.app"
POSTER_BASE = "https://image.tmdb.org/t/p/w154"
OSCAREIGHT_CLI = Path(
    os.environ.get("OSCAREIGHT_CLI", "~/.claude/skills/oscareight/scripts/oscareight.py")
).expanduser()

PROVIDER_NAMES = {"Apple TV Store": "Apple TV", "Amazon Prime Video": "Prime Video"}
CATEGORY_NAMES = {
    "Music (Original Song)": "Original Song",
    "Music (Original Score)": "Original Score",
    "Makeup and Hairstyling": "Makeup",
    "Animated Feature Film": "Animated Feature",
}

FONT = "font-family:Helvetica,Arial,sans-serif;"
INK, MUTED, TEAL, ORANGE, LINE = "#1B1D22", "#5A606B", "#0B5F58", "#B4420A", "#E1E4E8"


def load_oscareight() -> Optional[List[Dict]]:
    """The whole OscarEight catalogue with watched flags, or None when unavailable."""
    if not OSCAREIGHT_CLI.exists():
        print(f"OscarEight helper not found at {OSCAREIGHT_CLI}")
        return None
    try:
        result = subprocess.run(
            [sys.executable, str(OSCAREIGHT_CLI), "movies", "--json", "--limit", "1000"],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            print(f"OscarEight helper failed (exit {result.returncode}): {result.stderr.strip()[:200]}")
            return None
        return json.loads(result.stdout).get("movies") or []
    except Exception as e:
        print(f"OscarEight helper failed: {e}")
        return None


def normalize(title: str) -> str:
    text = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", re.sub(r"^(the|a|an) ", "", text))


def match_oscareight(program: Dict, catalogue: List[Dict]) -> Optional[Dict]:
    """The OscarEight movie for a TV film: by TMDB id, else by a unique title and year."""
    link = (program.get("watch") or {}).get("link") or ""
    tmdb = re.search(r"/movie/(\d+)", link)
    if tmdb:
        for movie in catalogue:
            if movie.get("tmdb_id") == int(tmdb.group(1)):
                return movie
    try:
        year = int(program.get("year"))
    except (TypeError, ValueError):
        return None
    key = normalize(program.get("title_en"))
    found = [m for m in catalogue if normalize(m.get("title")) == key and abs(m.get("oscar_year", 0) - year) <= 1]
    return found[0] if len(found) == 1 else None


def provider_names(providers: List[Dict]) -> str:
    names = [PROVIDER_NAMES.get(p.get("provider_name"), p.get("provider_name")) for p in providers]
    return ", ".join(dict.fromkeys(n for n in names if n))


def where_to_watch(program: Dict) -> str:
    watch = program.get("watch") or {}
    if watch.get("flatrate"):
        return provider_names(watch["flatrate"])
    if watch.get("rent") or watch.get("buy"):
        return "Rent: " + provider_names(watch.get("rent") or watch["buy"])
    return "Not on streaming"


def oscar_count(program: Dict) -> str:
    def plural(count: int, word: str) -> str:
        return f"{count} {word}{'' if count == 1 else 's'}"
    wins, nominations = program.get("winner") or 0, program.get("nominee") or 0
    return (plural(wins, "win") + ", " if wins else "") + plural(nominations, "nomination")


def oscar_categories(program: Dict) -> str:
    won_raw = program.get("winner_categories") or []
    won = [CATEGORY_NAMES.get(c, c) for c in won_raw]
    nominated = [CATEGORY_NAMES.get(c, c) for c in program.get("nominee_categories") or [] if c not in won_raw]
    parts = []
    if won:
        parts.append("Won: " + ", ".join(won))
    if nominated:
        parts.append("Nominated: " + ", ".join(nominated))
    return " · ".join(parts) or oscar_count(program)


def render_row(program: Dict, second_line: str, right: str) -> str:
    e = html.escape
    poster = ""
    if program.get("poster_path"):
        poster = (f'<img src="{POSTER_BASE}{e(program["poster_path"])}" width="44" height="66" alt="" '
                  'style="display:block;border-radius:4px;">')
    return f'''<tr><td style="border-top:1px solid {LINE};padding:10px 0;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
<td width="44" valign="middle" style="width:44px;">{poster}</td>
<td valign="middle" style="padding:0 14px;{FONT}">
<div style="font-size:15px;line-height:1.35;font-weight:bold;color:{INK};">{e(program.get("title_en") or program.get("title") or "")} <span style="font-weight:normal;color:{MUTED};">{e(str(program.get("year") or ""))}</span></div>
<div style="font-size:13px;line-height:1.4;color:{INK};">{e(second_line)}</div>
<div style="font-size:13px;line-height:1.4;color:{MUTED};">{e(where_to_watch(program))}</div>
</td>
<td valign="middle" align="right">{right}</td>
</tr></table></td></tr>'''


def render_card(title: str, color: str, note: str, rows: str) -> str:
    note_html = f'<div style="{FONT}font-size:13px;color:{MUTED};padding-top:4px;">{note}</div>' if note else ""
    return f'''<tr><td style="padding:0 0 16px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#FFFFFF;border-radius:10px;"><tr><td style="padding:24px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">
<tr><td style="padding-bottom:12px;"><div style="{FONT}font-size:12px;letter-spacing:2px;text-transform:uppercase;font-weight:bold;color:{color};">{title}</div>{note_html}</td></tr>
{rows}
</table></td></tr></table></td></tr>'''


def build(date: str) -> Dict[str, str]:
    """The email for one date: subject, html and plain text."""
    import app  # reads storage; needs the environment that selects it

    programs = [p for p in app.build_oscar_programs().get("programs", [])
                if any(b.get("date") == date for b in p.get("broadcasts", []))]
    catalogue = load_oscareight()

    unwatched, watched, others = [], [], []
    for program in programs:
        movie = match_oscareight(program, catalogue) if catalogue else None
        (others if not movie else watched if movie.get("watched") else unwatched).append(program)
    by_awards = lambda p: (-(p.get("winner") or 0), -(p.get("nominee") or 0), p.get("title_en") or "")
    unwatched.sort(key=by_awards)
    watched.sort(key=by_awards)
    others.sort(key=lambda p: (-(p.get("winner") or 0), p.get("title_en") or ""))

    tick = (f'<span style="{FONT}font-size:12px;color:{MUTED};white-space:nowrap;">'
            f'<span style="color:{TEAL};font-weight:bold;">&#10003;</span> Watched</span>')
    pill = (f'<span style="{FONT}font-size:12px;font-weight:bold;color:#FFFFFF;background:{ORANGE};'
            'padding:5px 10px;border-radius:999px;white-space:nowrap;">Not watched</span>')

    total = len(programs)
    films = f"{total} Oscar film{'' if total == 1 else 's'}"
    cards = ""
    if catalogue is None:
        subject = f"Oscar films on TV today: {films}"
        summary = f"{films} air today. OscarEight was not reachable, so watched status is missing."
        if total == 0:
            summary = "No Oscar films air today."
        if others:
            cards += render_card(f"Oscar films · {total}", MUTED, "",
                                 "".join(render_row(p, oscar_categories(p), "") for p in others))
    else:
        tracked = len(unwatched) + len(watched)
        subject = f"Oscar films on TV today: {films}, {len(unwatched)} not watched"
        if total == 0:
            summary = "No Oscar films air today."
        elif tracked == 0:
            summary = f"{films} air today. None of them are in your OscarEight list."
        elif unwatched:
            summary = (f"{films} air today. {tracked} in your OscarEight list, and "
                       f'<b style="color:{INK};">{len(unwatched)} not watched yet.</b>')
        else:
            summary = (f"{films} air today. {tracked} in your OscarEight list, "
                       f'<b style="color:{INK};">all watched.</b>')
        if unwatched:
            cards += render_card(f"Not watched yet · {len(unwatched)}", ORANGE, "",
                                 "".join(render_row(p, oscar_count(p), pill) for p in unwatched))
        if watched:
            cards += render_card(f"Already watched · {len(watched)}", MUTED, "",
                                 "".join(render_row(p, oscar_count(p), tick) for p in watched))
        if others:
            cards += render_card(f"Other Oscar films · {len(others)}", MUTED,
                                 "Technical, music and animation categories. Not tracked in OscarEight.",
                                 "".join(render_row(p, oscar_categories(p), "") for p in others))

    day = datetime.strptime(date, "%Y-%m-%d")
    day_text = f"{day:%A}, {day.day} {day:%B}"
    document = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Oscar films on TV</title></head>
<body style="margin:0;padding:0;background:#F1F2F4;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F1F2F4;"><tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;">
<tr><td style="padding:8px 4px 24px;">
<div style="{FONT}font-size:12px;letter-spacing:2px;text-transform:uppercase;font-weight:bold;"><a href="{SITE_URL}" style="color:{TEAL};text-decoration:none;">7DaysTV</a> <span style="color:{TEAL};">· Oscar films on TV</span></div>
<div style="font-family:Georgia,'Times New Roman',serif;font-size:34px;line-height:1.15;color:{INK};padding:8px 0;">{day_text}</div>
<div style="{FONT}font-size:15px;line-height:1.5;color:#4A4F59;">{summary}</div>
<div style="padding-top:16px;"><a href="{OSCARS_URL}" style="{FONT}display:inline-block;background:{TEAL};color:#FFFFFF;font-size:14px;font-weight:bold;text-decoration:none;padding:12px 18px;border-radius:6px;">Times and channels on 7DaysTV</a></div>
</td></tr>
{cards}
<tr><td style="padding:0 4px;{FONT}font-size:12px;line-height:1.6;color:{MUTED};">Streaming availability is for Bulgaria, from TMDB. <a href="{SITE_URL}" style="color:{TEAL};">7DaysTV</a> · <a href="{OSCAREIGHT_URL}" style="color:{TEAL};">OscarEight</a></td></tr>
</table></td></tr></table></body></html>'''

    text = [f"Oscar films on TV, {day_text}", f"Times and channels: {OSCARS_URL}", ""]
    for name, group, count in (("Not watched yet", unwatched, True), ("Already watched", watched, True),
                               ("Other Oscar films", others, False)):
        if group:
            text.append(f"{name} ({len(group)})")
            text += [f"- {p.get('title_en') or p.get('title')} ({p.get('year')}): "
                     f"{oscar_count(p) if count else oscar_categories(p)}. {where_to_watch(p)}" for p in group]
            text.append("")
    return {"subject": subject, "html": document, "text": "\n".join(text)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", default=datetime.now().date().isoformat())
    parser.add_argument("--out", help="write the HTML here and send nothing")
    args = parser.parse_args()

    mail = build(args.date)
    if args.out:
        Path(args.out).write_text(mail["html"], encoding="utf-8")
        print(f"Wrote {args.out}: {mail['subject']}")
        return 0

    settings = load_settings()
    user = settings.get("SMTP_USER")
    password = (settings.get("SMTP_APP_PASSWORD") or "").replace(" ", "")
    if not user or not password:
        print("Email not sent: SMTP_USER / SMTP_APP_PASSWORD not set in .env.mail")
        return 0

    message = EmailMessage()
    message["Subject"] = mail["subject"]
    message["From"] = user
    message["To"] = settings.get("MAIL_TO") or user
    message.set_content(mail["text"])
    message.add_alternative(mail["html"], subtype="html")
    try:
        with smtplib.SMTP_SSL(settings.get("SMTP_HOST", "smtp.gmail.com"), 465, timeout=30) as smtp:
            smtp.login(user, password)
            smtp.send_message(message)
    except Exception as e:
        print(f"Email not sent: {e}")
        return 1
    print(f"Oscar email sent to {message['To']}: {mail['subject']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
