#!/bin/bash
# Install (or reinstall) the daily 07:00 fetch on this Mac as a launchd agent.
#
# The agent runs scripts/scheduled-fetch.sh every day at 07:00 and at login
# (a login after 07:00 catches up; a second run on the same day is skipped).
# It runs as the logged-in user and needs no sudo.
#
# Usage:  ./scripts/install-scheduler.sh
# Remove: ./scripts/uninstall-scheduler.sh
# Run now: launchctl kickstart gui/$(id -u)/app.7daystv.fetch
# Logs:   ~/Library/Logs/7daystv/

set -e

LABEL="app.7daystv.fetch"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs/7daystv"

mkdir -p "$HOME/Library/LaunchAgents" "$LOG_DIR"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>$REPO/scripts/scheduled-fetch.sh</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$REPO</string>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>7</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>StandardOutPath</key>
    <string>$LOG_DIR/launchd.log</string>
    <key>StandardErrorPath</key>
    <string>$LOG_DIR/launchd.log</string>
</dict>
</plist>
EOF

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo "Installed $LABEL: runs daily at 07:00 and at login"
echo "Logs: $LOG_DIR"
