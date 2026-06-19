#!/bin/bash
# Kills all running instances of the pipeline and log viewer, then starts
# fresh detached instances of both (picking up any code changes).
set -e
cd "$(dirname "$0")"

./stop.sh
sleep 1

setsid nohup ./run.sh </dev/null >/dev/null 2>&1 &
disown
setsid nohup ./webview.sh </dev/null >webview.log 2>&1 &
disown
./overlays.sh
