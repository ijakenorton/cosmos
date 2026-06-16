# Voice control — status

## What works
- Always-listening pipeline: mic -> Silero VAD -> faster-whisper (small.en, CUDA) -> command matcher -> ydotool/subprocess.
- **Modal system** (new): say a mode word to activate it, then speak commands without
  any prefix. Say "stand down" to exit any mode back to passive.
  - `cosmos` — OS/system commands: window/workspace switching, app launching, lock, restart
  - `pilot`  — Navigation: window focus (left/right/up/down). Thin for now, expand later.
  - `draft`  — Dictation: every segment accumulated into a buffer.
                "stand down" commits the buffer (types it) and exits.
                "scratch that" discards the buffer and exits.
                Key phrases (new line/go back/etc.) still work inside draft.
  - Modes auto-expire after 30s of silence (next utterance after the timeout finds it passive).
  - Web viewer (http://127.0.0.1:8765) shows a coloured mode indicator (passive/cosmos/pilot/draft).
- **Legacy (transition period)**: "computer <command>" still works from passive, including
  "computer type <text>" (which now enters draft mode rather than its own dictation state).
  Remove the `wake_word` field from `commands.yaml` once modes are confirmed.
- "computer restart" / "reload" / "rebuild and restart" runs `restart.sh` (works in cosmos mode
  as "restart", or via legacy prefix). Note: `restart.sh` uses `setsid` so the new process is
  detached — it keeps logging to `voice_control.log` but Ctrl+C won't stop it; say "restart"
  in cosmos mode or `pkill -f "venv/bin/python -u main.py"` to stop it.

## Key fixes / gotchas found along the way
- `ydotool key` syntax for this version (0.1.8) is a single `mod+mod+key` argument, e.g.
  `ydotool key super+tab` — NOT the `:1`/`:0` press/release token sequence used by other
  ydotool docs/versions.
- `ydotool type` with the default 12ms key-delay drops/doubles characters (esp. spaces,
  capitals). **`--key-delay 50` fixed it** — confirmed working for both lowercase and
  capitalized text. This is set in `voice_control/actions.py`.
- ctranslate2/faster-whisper needs CUDA 12 cublas/cudnn, but `pip install torch` pulled
  CUDA 13 libs. Fixed by also `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` and
  setting `LD_LIBRARY_PATH` to those dirs — done in `run.sh`.
- Ubuntu splits `ydotool` (CLI) and `ydotoold` (daemon) into separate apt packages; both
  needed. `setup.sh` installs both, sets up the uinput udev rule, adds user to `input`
  group, and creates/enables the `ydotoold` user systemd service.

## Running it
- `./run.sh` — runs the pipeline and also tees output to `voice_control.log` (so logs can
  be read from a file instead of copy-pasted).
- One-time system setup (if not already done): `sudo ./setup.sh`, then log out/in.
- `./webview.sh` — starts a small stdlib-only web server at http://127.0.0.1:8765 that
  live-streams `voice_control.log` (via SSE) to a browser page. Run this once, separately
  from `run.sh`/`restart.sh`, and leave the tab open — it survives "computer restart"
  (which only kills/restarts `main.py`), so you always have a window showing what the
  pipeline is hearing/doing even after a detached restart. Handles log truncation when
  the pipeline restarts.
  - The page also shows a sticky "about to type:" preview box while in dictation mode,
    polling `/dictation` every 300ms. `main.py` writes the current dictation buffer to
    `dictation_state.json` on every segment; key phrases (new line/go back/etc.) are
    rendered as symbols (⏎/⌫/⇥/Esc) in the preview.
- `./stop.sh` — kills *all* running instances of both `main.py` and `webview.py`
  (handles duplicates from leftover/crashed runs).
- `./restart_all.sh` — runs `stop.sh`, then starts fresh detached instances of both
  `run.sh` and `webview.sh`. Use this for a full clean restart of everything (vs.
  "computer restart", which only restarts the pipeline and leaves the viewer running).

## Known issues / ideas for next steps
- Typed dictation output interleaves visually with `run.sh`'s own log lines if the
  terminal running `run.sh` has focus. Use the web viewer instead.
- Draft mode preview shows the finalized buffer-so-far, not live partial transcription
  while speaking mid-segment — streaming would need partial Whisper results.
- Mode trigger words ("pilot", "cosmos", "draft") are detected anywhere in the transcript
  with word-boundary matching. If those words appear naturally in speech in an unintended
  context they could accidentally switch mode — tune trigger words in `_MODE_PATTERNS`
  in `main.py` if this becomes a problem.
- Pilot mode is thin (focus left/right/up/down only). Obvious extensions: scroll,
  page up/down, tab switching, cursor movement by line/word.
- cosmos and pilot modes don't have a "list commands" equivalent yet — "stand down" then
  say "cosmos" again and it just goes back to cosmos mode; need to add "list" action.
  Actually "list commands" IS in cosmos commands, so "list commands" in cosmos mode works.
- Not yet running as a systemd service / autostart.
- Legacy "computer" wake word still present — remove `wake_word` from `commands.yaml`
  once modal system is confirmed working.

## Next: voice-driven file editing/navigation
Jake wants to research how to extend this toward editing and navigating files by voice
(e.g. commands for moving around in an editor, selecting text, running editor commands) —
not yet started. Likely builds on the existing `key`/`shell` command actions in
`commands.yaml` plus the new dictation key-phrase mechanism, but may need a distinct
"command mode" vs. "dictation mode" (see point above) to avoid ambiguity between
spoken text and spoken editor commands.
