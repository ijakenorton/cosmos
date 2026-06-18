#!/bin/bash
# Kills the pipeline, webview server, and the Chrome app window.
./stop.sh
pkill -f "google-chrome.*8765" 2>/dev/null
true
