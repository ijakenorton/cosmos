#!/bin/bash
# Starts the on-screen Wayland overlays (mode indicator + dictation buffer).
# These use the SYSTEM python3 (gi / GtkLayerShell live in dist-packages,
# not the venv) and are independent of the pipeline — like the webview.
cd "$(dirname "$0")"

pkill -f mode_indicator.py 2>/dev/null
pkill -f buffer_overlay.py 2>/dev/null
pkill -f commands_overlay.py 2>/dev/null
pkill -f last_heard_overlay.py 2>/dev/null
sleep 0.3

setsid nohup python3 mode_indicator.py </dev/null >/dev/null 2>&1 &
disown
setsid nohup python3 buffer_overlay.py </dev/null >/dev/null 2>&1 &
disown
setsid nohup python3 commands_overlay.py </dev/null >/dev/null 2>&1 &
disown
setsid nohup python3 last_heard_overlay.py </dev/null >/dev/null 2>&1 &
disown
