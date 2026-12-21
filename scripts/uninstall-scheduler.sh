#!/bin/bash
# Remove the daily fetch launchd agent installed by scripts/install-scheduler.sh.
# Logs in ~/Library/Logs/7daystv/ are left in place.

LABEL="app.7daystv.fetch"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
rm -f "$PLIST"
echo "Removed $LABEL"
