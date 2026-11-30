#!/bin/zsh
# Stops and removes the background server and scheduled fetch.
for job in server fetch; do
  launchctl bootout "gui/$(id -u)/com.portfolioterminal.$job" 2>/dev/null || true
  rm -f "$HOME/Library/LaunchAgents/com.portfolioterminal.$job.plist"
done
echo "Removed. You can still run python server.py / fetch.py by hand."
