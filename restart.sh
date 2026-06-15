#!/bin/bash
# Restarts the voice control pipeline: starts a fresh detached instance
# (picking up any code changes) and then kills the currently-running one.
# Designed to be triggered by the "restart" voice command itself, so the
# new instance must be fully independent before the old one (which is
# running this script) goes away.
set -e
cd "$(dirname "$0")"

# Capture old PID(s) *before* starting the new instance, so we don't
# accidentally kill the new process too (pkill -f would match both).
OLD_PIDS=$(pgrep -f "venv/bin/python -u main.py" || true)

setsid nohup ./run.sh </dev/null >/dev/null 2>&1 &
disown

if [ -n "$OLD_PIDS" ]; then
    kill $OLD_PIDS || true
fi
