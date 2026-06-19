#!/bin/bash
# Kills all running instances of the voice control pipeline and log viewer.
pkill -f "venv/bin/python -u main.py" 2>/dev/null
pkill -f "venv/bin/python -u webview.py" 2>/dev/null
pkill -f mode_indicator.py 2>/dev/null
pkill -f buffer_overlay.py 2>/dev/null
pkill -f commands_overlay.py 2>/dev/null
pkill -f last_heard_overlay.py 2>/dev/null
true
