#!/bin/bash
# Install (or reinstall) the daily 07:00 fetch on this Mac as a job in the
# local scheduler (the `schedule` command, ~/d/develop/sched, which runs jobs
# through launchd).
#
# The job runs scripts/scheduled-fetch.sh every day at 07:00 (when the Mac is
# asleep at 07:00 it runs on wake; when it is switched off, that day is
# skipped). It runs as the logged-in user and needs no sudo.
#
# Usage:   ./scripts/install-scheduler.sh
# Remove:  ./scripts/uninstall-scheduler.sh
# Status:  schedule            (or `schedule ui` for the web page)
# Run now: schedule run 7daystv-fetch
# Logs:    ~/Library/Logs/7daystv/   (console output: schedule logs 7daystv-fetch)

set -e

JOB="7daystv-fetch"
WHEN="0 7 * * *"
OLD_LABEL="app.7daystv.fetch"   # the agent this script installed before the scheduler
REPO="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="$REPO/scripts/scheduled-fetch.sh"

if ! command -v schedule >/dev/null; then
    echo "The 'schedule' command is not on PATH. Install the scheduler first:" >&2
    echo "  ~/d/develop/sched/install.sh" >&2
    exit 1
fi

mkdir -p "$HOME/Library/Logs/7daystv"

# Remove the old standalone agent, so the fetch is not scheduled twice.
launchctl bootout "gui/$(id -u)/$OLD_LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$OLD_LABEL.plist"

if [ -f "$HOME/Library/LaunchAgents/local.sched.$JOB.plist" ]; then
    # Update in place: this keeps the job's run history.
    schedule edit "$JOB" --schedule "$WHEN" --cwd "$REPO" --no-at-load \
        --command "$(printf '/bin/bash %q' "$SCRIPT")"
else
    schedule add "$JOB" "$WHEN" --cwd "$REPO" -- /bin/bash "$SCRIPT"
fi

echo "Installed $JOB: runs daily at 07:00"
echo "Logs: $HOME/Library/Logs/7daystv"
