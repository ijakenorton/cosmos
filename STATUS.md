# Voice control — status

## What works

### Core pipeline
Always-listening: mic → Silero VAD → faster-whisper (small.en, CUDA, ~100-300ms) → command matcher → ydotool/subprocess/nvim RPC.

### Modal system
Say a trigger word to activate a mode, say **"dismiss"** / "release" / "disengage" to return to passive.

Mode trigger words are configured in `commands.yaml` under `mode_triggers` (not hardcoded) — add aliases per preference/accent without touching Python.

| Canonical | Triggers | Timeout | Purpose |
|-----------|----------|---------|---------|
| `cosmos` | cosmos | 30s | OS/system: windows, workspaces, apps, lock, restart |
| `pilot` | pilot | 30s | Navigation: window focus, scroll, tabs |
| `draft` | draft | never | Dictation — accumulate buffer → type or clipboard |
| `chisel` | chisel, edit | never | Neovim editor via RPC socket |
| `raw` | stroke | 30s | Raw key presses: enter, arrows, paste, undo, find… |
| `spell` | spell | never | NATO phonetic spelling → characters |
| `note` | note (alone) | never | Multi-segment note saved to todos |

### Draft mode details
- Segments accumulate into a buffer shown in the sidebar.
- **"dismiss"** — types buffer via ydotool, exits.
- **"copy"** — snapshots current buffer to clipboard, **stays in draft** (non-destructive — can keep speaking).
- **"scratch that"** — discards buffer, exits.
- **"scratch last"** — removes last segment, stays in draft.
- Key phrases inline: "new line" → Enter, "go back"/"backspace" → Backspace, "delete word"/"word back" → ctrl+Backspace (word delete), "press tab" → Tab, "press escape" → Escape.
- The overlay/webview show a **WYSIWYG render** of the buffer (`render_dictation` in `commands.py`): deletes actually remove chars, "new line" is a real line break — not symbol tokens.

### Spell mode details
- Say "spell" to activate.
- Speak NATO words: alpha→a, bravo→b, charlie→c … zulu→z.
- "capital alpha" → A (uppercase prefix).
- Numbers: zero–nine. Symbols: dot, dash, underscore, at, space, slash, colon, etc.
- "dismiss" types the spelled buffer; "copy" snapshots to clipboard (non-destructive); "scratch last" removes last character group.

### Raw mode details
- Say "stroke" to activate ("press" was removed — too common in natural speech).
- Commands: enter, space, escape, tab, back tab, backspace, delete, arrow keys, page up/down, home, end, paste (ctrl+v), copy (ctrl+c), cut (ctrl+x), undo (ctrl+z), redo (ctrl+shift+z), select all (ctrl+a), find (ctrl+f).
- Times out after 30s.

### Note system
Two tiers, both write to `general/todos` (permanent) and `general/inbox` (temporary Claude queue):
- **Quick**: "note/jot/remember \<text\>" — single utterance, works from any mode except draft/spell/note.
- **Mode**: say "note" alone → accumulates segments → "dismiss" saves → exits.

`UserPromptSubmit` hook (`general/inbox_hook.sh`) injects inbox into Claude context on every message, then clears it.

### Cosmos commands of note
- "show voice log" — opens webview (http://127.0.0.1:8765) in Chrome app mode (no browser chrome).
- "open files" / "file explorer" — launches cosmic-files.
- "open terminal" — launches cosmic-term.
- "open browser" — super+b.
- Full workspace switching, move-window-to-workspace, move-and-follow-window.
- **Monitor/display focus**: "display left/right/up/down", "next monitor", "other monitor" → `super+alt+<dir>` (COSMIC's built-in SwitchOutput). "move to display right" etc. → `super+shift+alt+<dir>` (MoveToOutput). COSMIC distinguishes outputs by direction, not number.
- "restart" — runs `restart.sh` (setsid-detached, only restarts pipeline, not webview).

### Commands overlay toggle (global)
- "show commands" / "list commands" → reveal the commands overlay; "hide commands" → dismiss; "toggle commands" → flip.
- State persists across mode changes (module-level `_commands_visible` in `main.py`, written into `mode_state.json`).

### Webview (http://127.0.0.1:8765)
Two-column, full-viewport-height layout:
- **Top bar**: mode indicator + dictation preview, never scrolls.
- **Left** (flex:1): live log stream via SSE, scrolls independently.
- **Right** (300px sidebar): commands for current mode, templates, global commands, buffer (draft/spell/note).
Polls `/mode` every 400ms. Detects log truncation on pipeline restart, sends reload event.

### On-screen overlays (Wayland layer-shell)
Native always-on-top widgets that don't need the browser. Each is a small
stdlib + Cairo + `gtk-layer-shell` script using the **system** `python3` (the
`gi`/`GtkLayerShell` bindings live in dist-packages, not the venv). All poll a
JSON state file in a background thread and push updates via `GLib.idle_add`.

| Script | Anchor | Reads | Shows |
|--------|--------|-------|-------|
| `mode_indicator.py` | top-right | `mode_state.json` | coloured mode pill (PASSIVE/DRAFT/…) |
| `buffer_overlay.py` | top-center | `dictation_state.json` | live speech buffer; last segment highlighted |
| `commands_overlay.py` | right edge | `mode_state.json` | command list for current mode (toggled by voice) |
| `last_heard_overlay.py` | bottom-center | `last_heard.json` | last transcription + interpretation, fades after 6s |

- Launched together by `./overlays.sh` (kills + restarts all four). Wired into
  `restart_all.sh` (start) and `stop.sh` (kill).
- `buffer_overlay` works for draft/spell/note. Spell is rendered literally
  (`apply_keys=False`, no-space join) so spelled "t a b" stays "tab".
- The buffer highlight = the chars the most recent segment added; computed in
  `write_dictation_state` via common-prefix against the everything-but-last
  render, so word/char deletes correctly show an empty highlight.

## Key gotchas
- **Key presses now use evdev `UInput`, not ydotool** (`_send_key_combo` in `actions.py`). ydotool's `key` action sent X11/XKB key *names* (e.g. `Return`) which aren't valid evdev names and silently fell through to typing 'r'. `_send_key_combo` parses `mod+mod+key` strings against `_KEY_MAP`/`_MOD_MAP` (lowercase: `enter`, `backspace`, `space`, arrows, ctrl/shift/super/alt) and writes real evdev events. `combo` values in `commands.yaml` are case-insensitive. `ydotool type` is still used for free text (works fine).
- **gtk-layer-shell**: overlays need `libgtk-layer-shell0` + `gir1.2-gtklayershell-0.1` (apt). Wayland-only (needs `wlr-layer-shell`); COSMIC supports it. Runs on system `python3`, not the venv.
- **ydotool key syntax** (v0.1.8): single `mod+mod+key` arg — `ydotool key super+tab`. NOT the `:1`/`:0` token sequence used in older docs. (Still relevant for any remaining shell-action `ydotool key` calls.)
- **ydotool type char-doubling**: default 12ms key-delay drops/doubles chars. Fixed with `--key-delay 50` in `actions.py`. **Do not remove.**
- **CUDA libs**: faster-whisper needs CUDA 12; `pip install torch` pulls CUDA 13. Fixed with `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` + `LD_LIBRARY_PATH` in `run.sh`.
- **ydotool packages**: Ubuntu splits into `ydotool` (CLI) + `ydotoold` (daemon) — both needed. `setup.sh` handles install + udev rule + systemd service.
- **Mode trigger words**: word-boundary regex, case-insensitive. "cosmos"/"pilot"/etc. in natural speech could accidentally activate modes — tune `mode_triggers` in `commands.yaml` if needed.

## Running
```bash
./run.sh           # start pipeline (tees to voice_control.log)
./webview.sh       # start log viewer (leave running, survives pipeline restarts)
./overlays.sh      # start/restart the 4 layer-shell overlays (system python3)
./restart_all.sh   # stop everything, start fresh pipeline + webview + overlays (detached)
./stop.sh          # kill pipeline, webview, and all overlays
```
Prefer `./restart_all.sh` for a clean restart — launching `overlays.sh` piecemeal
mid-session has been flaky.

## Known issues / next steps
- Draft/spell mode preview shows finalized buffer-so-far; no live partial transcription mid-segment (would need streaming Whisper).
- Pilot mode is thin (focus L/R/U/D, scroll, tabs). Obvious extensions: cursor movement by word/line.
- **Required-input commands** (TODO): e.g. "go to line" in chisel should prompt/wait for a number rather than needing it in one phrase.
- **Standby/activate mode** (TODO, requested 2026-06-19): a "deactivate" state that keeps listening but ignores all command/mode triggers until "activate" is said — a sleep word, distinct from passive (which still matches triggers).
- Autostart blocked by mic setup: the current mic needs EasyEffects running, so a systemd autostart of the pipeline won't work until EasyEffects is also auto-started.
- Overlays are spike-quality (Cairo toy-font rendering, a bit ugly). Fine for now; could move to Pango/real applet later.
