#!/bin/bash
# Daily unattended fetch, started by launchd (see scripts/install-scheduler.sh).
#
# Runs scripts/fetch-to-cloud.sh for today, and for yesterday too when
# yesterday's file is missing in storage. Retries on failure, keeps a log per
# run. A good run sends the daily Oscar email; a failed one sends the fetch
# report by email and shows a macOS notification.
#
# Usage: ./scripts/scheduled-fetch.sh [--force]
#   --force   run even if today's fetch already succeeded or it is before 07:00
#
# Logs:  ~/Library/Logs/7daystv/fetch-YYYY-MM-DD.log (30 days kept)
# Email: sent after the fetch, when SMTP_USER and SMTP_APP_PASSWORD are set in
#        .env.mail (see scripts/oscar_mail.py and scripts/send_mail.py). It can
#        never fail the fetch.

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO" || exit 1

# launchd starts jobs with no locale; the fetch prints Cyrillic and symbols.
export LANG=en_US.UTF-8 PYTHONUTF8=1 PYTHONUNBUFFERED=1

START_HOUR=7
ATTEMPTS=3
RETRY_WAIT=600

LOG_DIR="$HOME/Library/Logs/7daystv"
mkdir -p "$LOG_DIR"
TODAY="$(date +%F)"
LOG="$LOG_DIR/fetch-$TODAY.log"
STAMP="$LOG_DIR/last-success"
LOCK="$LOG_DIR/fetch.lock"

FORCE=0
[ "$1" = "--force" ] && FORCE=1

log() { echo "[$(date '+%F %T')] $*" >> "$LOG"; }

if [ "$FORCE" = 0 ]; then
    # Already done today (the login trigger and the 07:00 trigger can both fire).
    [ "$(cat "$STAMP" 2>/dev/null)" = "$TODAY" ] && exit 0
    # A login before 07:00 waits for the scheduled run.
    [ "$((10#$(date +%H)))" -lt "$START_HOUR" ] && exit 0
fi

# One run at a time. A lock left by a dead process is taken over.
if ! mkdir "$LOCK" 2>/dev/null; then
    if kill -0 "$(cat "$LOCK/pid" 2>/dev/null)" 2>/dev/null; then
        log "Another fetch is running - skipping"
        exit 0
    fi
    rm -rf "$LOCK"
    mkdir "$LOCK" || exit 1
fi
echo $$ > "$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT

log "=== Scheduled fetch started ==="

# After a restart the network can take a moment.
for _ in $(seq 1 30); do
    curl -s -o /dev/null --max-time 10 https://www.cloudflare.com && break
    sleep 10
done

# "both" when yesterday's file is missing in storage, otherwise "today".
pick_days() {
    (
        source scripts/cloud-env.sh
        python - <<'PY' 2>/dev/null
from datetime import datetime, timedelta
import app
yesterday = (datetime.now().date() - timedelta(days=1)).isoformat()
print("today" if app.storage.file_exists(str(app.get_program_file_path(yesterday))) else "both")
PY
    ) | tail -1
}

STATUS=1
for attempt in $(seq 1 "$ATTEMPTS"); do
    DAYS="$(pick_days)"
    case "$DAYS" in today|both) ;; *) DAYS=today ;; esac
    log "Attempt $attempt/$ATTEMPTS: fetch-to-cloud.sh $DAYS"
    ./scripts/fetch-to-cloud.sh "$DAYS" >> "$LOG" 2>&1
    STATUS=$?
    [ "$STATUS" = 0 ] && break
    log "Attempt $attempt failed (exit $STATUS)"
    [ "$attempt" -lt "$ATTEMPTS" ] && sleep "$RETRY_WAIT"
done

if [ "$STATUS" = 0 ]; then
    echo "$TODAY" > "$STAMP"
    log "=== Scheduled fetch finished OK ==="
else
    log "=== Scheduled fetch FAILED after $ATTEMPTS attempts ==="
    osascript -e "display notification \"Fetch failed. Log: $LOG\" with title \"7DaysTV\" sound name \"Basso\"" 2>/dev/null
fi

# Email. A good run sends the daily Oscar email (scripts/oscar_mail.py). The
# fetch report is sent only when the fetch failed, or when the Oscar email
# could not be built or sent. Whatever happens here, the exit code stays the
# fetch result.
send_report() {
    local body
    body="$(mktemp)"
    {
        echo "7DaysTV scheduled fetch $TODAY: $1"
        echo "https://7daystv.app"
        echo
        grep -E '^(✓|✗) ([0-9]{4}-|cloudflare)' "$LOG" | tail -6
        echo
        echo "--- end of $LOG ---"
        tail -40 "$LOG"
    } > "$body"
    venv/bin/python scripts/send_mail.py "7DaysTV fetch $1 - $TODAY" "$body" >> "$LOG" 2>&1 || true
    rm -f "$body"
}

if [ "$STATUS" = 0 ]; then
    if ! (source scripts/cloud-env.sh && python scripts/oscar_mail.py) >> "$LOG" 2>&1; then
        log "Oscar email failed - sending the fetch report instead"
        send_report "OK, Oscar email failed"
    fi
else
    send_report "FAILED"
fi

find "$LOG_DIR" -name 'fetch-*.log' -mtime +30 -delete 2>/dev/null

exit "$STATUS"
