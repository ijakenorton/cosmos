# Voice control — status

## What works
- Always-listening pipeline: mic -> Silero VAD -> faster-whisper (small.en, CUDA) -> command matcher -> ydotool/subprocess.
- Wake word "computer" (configurable in `commands.yaml`). If you say "computer" on its own
  (pause before the command), the next segment within 4s is treated as if it had the wake
  word prefix — handles the common case where VAD splits the wake word from the rest.
- Fixed commands (window/workspace switching, launching apps, lock screen, etc.) — see
  `commands.yaml`. Say "computer list commands" to print the full table.
- Dictation: "computer type <text>" types <text> verbatim via `ydotool type` into the
  focused window. If you pause mid-sentence, it enters dictation mode and keeps appending
  segments (no wake word needed) until a segment contains "stop", then types the whole
  thing. Caveat: if your dictated text legitimately contains the word "stop", it'll cut
  off there — known tradeoff, not yet fixed.
- "computer restart" (also "rebuild and restart", "reload") runs `restart.sh`, which
  starts a fresh detached `run.sh` (picking up code changes) and then kills the
  currently running `main.py`. Use this after Claude makes code changes instead of
  manually re-running `run.sh`. Note: since `restart.sh` uses `setsid`, the new
  process is detached from any terminal — it keeps logging to `voice_control.log`
  but Ctrl+C from a terminal won't stop it; say "computer restart" again or
  `pkill -f "venv/bin/python -u main.py"` to stop it.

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
  terminal running `run.sh` has focus. Run `run.sh` in one terminal and keep focus on a
  *different* window (e.g. a Claude Code terminal) when dictating into it. The web
  viewer (see above) is now the preferred way to watch what's happening without
  stealing focus.
- The dictation preview (web viewer) shows the *finalized* buffer-so-far, not live
  partial transcription while speaking mid-segment — that would need streaming partial
  transcription, not yet implemented.
- "computer type ... stop" treats everything as one mode (verbatim dictation). User wants
  to eventually distinguish "dictation" (typed as natural English) from "command" input
  (e.g. spoken instructions that should map to actions) — deferred until plain dictation
  is solid.
- Command set in `commands.yaml` is minimal (window/workspace nav, terminal/browser
  launch, launcher, lock, restart). Easy to extend — add phrases + action
  (`key`/`launch`/`shell`).
- Not yet running as a systemd service / autostart — currently run manually via `run.sh`
  / `restart_all.sh`.
- Dictation key phrases so far: "new line"/"new paragraph"/"press enter"/"enter key" ->
  Enter; "go back"/"backspace"/"delete that" -> Backspace; "press tab"/"tab key" -> Tab;
  "press escape"/"escape key" -> Escape. Defined in `voice_control/commands.py`
  (`DICTATION_KEY_PHRASES`). Easy to extend with more (e.g. arrow keys, ctrl+z) if needed.

## Next: voice-driven file editing/navigation
Jake wants to research how to extend this toward editing and navigating files by voice
(e.g. commands for moving around in an editor, selecting text, running editor commands) —
not yet started. Likely builds on the existing `key`/`shell` command actions in
`commands.yaml` plus the new dictation key-phrase mechanism, but may need a distinct
"command mode" vs. "dictation mode" (see point above) to avoid ambiguity between
spoken text and spoken editor commands.
