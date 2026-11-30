#!/bin/zsh
# Makes the dashboard run by itself on this Mac:
#   - server.py starts at login and restarts if it crashes
#   - fetch.py runs every 15 min (every run during market hours, every 6h otherwise)
# Undo anytime with: ./uninstall_autostart.sh
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/.venv/bin/python"
LA="$HOME/Library/LaunchAgents"
mkdir -p "$LA" "$DIR/data"
[ -x "$PY" ] || { echo "No .venv found in $DIR. Run setup (Part 1) first."; exit 1; }

cat > "$LA/com.portfolioterminal.server.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.portfolioterminal.server</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DIR/server.py</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/data/server.log</string>
  <key>StandardErrorPath</key><string>$DIR/data/server.log</string>
</dict></plist>
PLIST

cat > "$LA/com.portfolioterminal.fetch.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.portfolioterminal.fetch</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DIR/fetch.py</string><string>--auto</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>900</integer>
  <key>StandardOutPath</key><string>$DIR/data/fetch.log</string>
  <key>StandardErrorPath</key><string>$DIR/data/fetch.log</string>
</dict></plist>
PLIST

for job in server fetch; do
  launchctl bootout "gui/$(id -u)/com.portfolioterminal.$job" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$LA/com.portfolioterminal.$job.plist"
done
echo "Installed. Dashboard: http://localhost:8000/dashboard.html"
echo "Logs: $DIR/data/server.log and $DIR/data/fetch.log"
