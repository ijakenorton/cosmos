#!/bin/bash
# Injected into Claude context on every UserPromptSubmit if inbox has content.
INBOX="$(dirname "$(readlink -f "$0")")/inbox"
if [ -s "$INBOX" ]; then
    echo "Voice inbox — notes queued since last session:"
    cat "$INBOX"
    > "$INBOX"
fi
