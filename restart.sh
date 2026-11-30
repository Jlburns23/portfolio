#!/bin/zsh
# Restart the background server (after editing .env or updating files).
launchctl kickstart -k "gui/$(id -u)/com.portfolioterminal.server" && echo "Server restarted."
