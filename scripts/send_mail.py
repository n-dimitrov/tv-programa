#!/usr/bin/env python3
"""Send a plain-text email through Gmail SMTP.

Used by scripts/scheduled-fetch.sh to report each run. Configured in
.env.mail in the repo root. The file is parsed here and never loaded by the
shell, so a mistake in it cannot affect the fetch:

    SMTP_USER=you@gmail.com
    SMTP_APP_PASSWORD=abcdabcdabcdabcd   # Google account > Security > App passwords
    MAIL_TO=you@gmail.com                # optional, defaults to SMTP_USER

Without SMTP_USER / SMTP_APP_PASSWORD nothing is sent and the exit code is 0,
so the fetch works the same with email switched off.

Usage: python scripts/send_mail.py "<subject>" <body-file>
"""
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

MAIL_ENV = Path(__file__).resolve().parent.parent / ".env.mail"


def load_settings() -> dict:
    settings = {}
    if MAIL_ENV.exists():
        for line in MAIL_ENV.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.strip().startswith("#"):
                settings[key.strip()] = value.strip().strip("\"'")
    return settings


def main() -> int:
    subject, body_file = sys.argv[1], sys.argv[2]
    settings = load_settings()
    user = settings.get("SMTP_USER")
    password = (settings.get("SMTP_APP_PASSWORD") or "").replace(" ", "")
    if not user or not password:
        print("Email not sent: SMTP_USER / SMTP_APP_PASSWORD not set in .env.mail")
        return 0

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = user
    message["To"] = settings.get("MAIL_TO") or user
    with open(body_file, encoding="utf-8") as f:
        message.set_content(f.read())

    try:
        with smtplib.SMTP_SSL(settings.get("SMTP_HOST", "smtp.gmail.com"), 465, timeout=30) as smtp:
            smtp.login(user, password)
            smtp.send_message(message)
    except Exception as e:
        print(f"Email not sent: {e}")
        return 1
    print(f"Email sent to {message['To']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
