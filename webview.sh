#!/bin/bash
# Starts the log viewer web server (stdlib only, no CUDA libs needed).
# Meant to be left running independently of main.py - restart.sh only
# restarts the voice pipeline, not this.
cd "$(dirname "$0")"
exec ./venv/bin/python -u webview.py
