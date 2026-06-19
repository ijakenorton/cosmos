# Voice Control

An always-listening, modal voice-control system for **COSMIC / Wayland**
(Pop!_OS). Built because [Talon](https://talonvoice.com/) doesn't support
Wayland — and because hands-free control shouldn't depend on a specific
desktop's accessibility story.

Speak a trigger word to enter a mode, then issue commands without any prefix.
Say **"dismiss"** to return to passive listening.

```
mic → Silero VAD → faster-whisper (small.en, CUDA) → command matcher → evdev / subprocess / nvim RPC
```

## Modes

| Mode | Trigger | Purpose |
|------|---------|---------|
| `cosmos` | "cosmos" | OS/system: windows, workspaces, monitors, apps |
| `pilot`  | "pilot"  | Navigation: window focus, scroll, tabs |
| `draft`  | "draft"  | Dictation — accumulate a buffer, then type or copy |
| `chisel` | "chisel" / "edit" | Neovim editor over RPC |
| `raw`    | "stroke" | Raw key presses: enter, arrows, paste, undo… |
| `spell`  | "spell"  | NATO phonetic spelling → characters |
| `note`   | "note" (alone) | Multi-segment note saved to a file |

Commands are all declared in [`commands.yaml`](commands.yaml) and grouped by
mode — add or re-alias commands there without touching Python.

## On-screen feedback

Four lightweight Wayland overlays (gtk-layer-shell) show what's happening
without needing a browser: a coloured **mode pill** (top-right), the live
**dictation buffer** (top-center), a toggleable **commands list**, and a
**last-heard** readout that fades after a few seconds. There's also a
stdlib SSE log viewer at <http://127.0.0.1:8765>.

## Requirements

- A Wayland compositor with `wlr-layer-shell` support (COSMIC works).
- An NVIDIA GPU with CUDA 12 for fast Whisper inference (CPU works, slower).
- `ydotool` + `ydotoold` (text injection), and `evdev` access via `uinput`.

### Install

```bash
# System packages (Ubuntu/Pop!_OS)
sudo apt install ydotool ydotoold libgtk-layer-shell0 gir1.2-gtklayershell-0.1

# One-time uinput / ydotoold setup (udev rule, input group, systemd service)
sudo ./setup.sh        # then log out / back in

# Python deps
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
# faster-whisper needs CUDA 12 libs:
./venv/bin/pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```

### Run

```bash
./restart_all.sh   # pipeline + log viewer + overlays (detached)
./stop.sh          # stop everything
```

See [`STATUS.md`](STATUS.md) and [`CLAUDE.md`](CLAUDE.md) for the full
architecture, gotchas, and developer notes.

## License

[MIT](LICENSE) © 2026 Jake Norton
