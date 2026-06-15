#!/bin/bash
# Runs main.py with the CUDA libraries (cublas/cudnn) installed via pip
# available on the loader path, since faster-whisper/ctranslate2 needs
# CUDA 12 libs that aren't on the system path by default.
set -e
cd "$(dirname "$0")"

CUBLAS_DIR=$(find ./venv/lib/python3.12/site-packages/nvidia/cublas -name lib -type d)
CUDNN_DIR=$(find ./venv/lib/python3.12/site-packages/nvidia/cudnn -name lib -type d)

export LD_LIBRARY_PATH="$CUBLAS_DIR:$CUDNN_DIR:$LD_LIBRARY_PATH"
# Mirror output to a log file so it can be inspected without copy/pasting
# from the terminal.
exec ./venv/bin/python -u main.py 2>&1 | tee voice_control.log
