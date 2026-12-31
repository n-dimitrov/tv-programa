#!/bin/bash
# Remove the daily fetch job installed by scripts/install-scheduler.sh.
# Logs in ~/Library/Logs/7daystv/ are left in place; the scheduler's own run
# history for the job is deleted with it.

JOB="7daystv-fetch"
OLD_LABEL="app.7daystv.fetch"   # the standalone agent used before the scheduler

if [ -f "$HOME/Library/LaunchAgents/local.sched.$JOB.plist" ]; then
    schedule rm "$JOB" || exit 1
fi

launchctl bootout "gui/$(id -u)/$OLD_LABEL" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/$OLD_LABEL.plist"
echo "Removed $JOB"
