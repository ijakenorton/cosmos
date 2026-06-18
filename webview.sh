#!/bin/bash
# Starts the log viewer web server (if not already running) and opens it as
# a Chrome app window.  The server stays alive independently of main.py;
# the browser auto-reloads when the pipeline restarts.
cd "$(dirname "$0")"

if ! curl -sf http://127.0.0.1:8765 >/dev/null 2>&1; then
    ./venv/bin/python -u webview.py &
    until curl -sf http://127.0.0.1:8765 >/dev/null 2>&1; do sleep 0.1; done
fi

google-chrome --app=http://127.0.0.1:8765 &
