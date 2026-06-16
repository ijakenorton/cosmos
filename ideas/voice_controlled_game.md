# Voice Controlled Game — Ideas

## Context
We already have a working speech pipeline (mic -> Silero VAD -> faster-whisper (small.en,
CUDA) -> command matcher), see `STATUS.md`. No need for a separate speech recognition
framework (Vosk, Whisper from scratch, Picovoice, etc.) — the game should just be another
"command set" that plugs into the existing matcher/dispatch in `voice_control/commands.py`
and `commands.yaml`, the same way window/workspace commands and dictation already do.

Requirement: **programmatic and non-visual** — this is about the *development workflow*,
not (only) gameplay. Everything must be buildable/editable as plain code/text files, with
no visual editor, GUI scene builder, drag-and-drop, or mouse-driven tooling required.
That naturally also tends to produce a game that's playable by voice with audio/log
output, but the driving constraint is: can this be built entirely from a text editor and
CLI?

## Game Engine / Library — Dev Workflow Comparison
- **Pygame** — pure code. You define everything (sprites, positions, game loop) in
  Python. No required GUI editor at all. Good fit.
- **Godot** — by default built around the editor's visual scene tree (nodes dragged
  together in the GUI), with GDScript attached to those nodes. You *can* build scenes
  purely from code (`Node.new()`, `add_child()`, etc., or even instancing scripts
  without `.tscn` scene files), and Godot has a `--headless` CLI mode for running/
  exporting without the editor UI — but the standard, well-documented workflow assumes
  the visual editor. Doable code-only, but fights the grain of the tool.
- **Unity** — similar to Godot but more so: scenes/prefabs are typically GUI-authored
  (`.unity`/`.prefab` YAML files aren't meant for hand-editing), C# scripts attach to
  GameObjects via the Inspector. Heavily GUI-centric workflow.
- **Bevy** (Rust) / **raylib** (C, with Python bindings) — pure code, ECS or immediate-
  mode, no editor required. Similar "pure code" fit to Pygame if a different language
  is wanted.
- **Text-based / no rendering at all** (plain Python state machine, as in the
  "Suggested Starting Point" below) — trivially code-only, since there's no visual
  layer to author in the first place.

**Bottom line:** Pygame (or going fully text/audio with plain Python) fits the
non-visual-dev-workflow requirement cleanly. Godot/Unity are possible to drive
code-first but require working against their normal tooling.

## Framework / Approach Options (game logic + output, not speech input)

### Pure Python, text/audio output, no GUI
- **Plain Python game loop** — game state is just a Python object/class; the existing
  pipeline calls into a `game.py` module's functions (e.g. `handle_command(cmd)`) the
  same way `actions.py` dispatches other commands. Output via:
  - **TTS** (e.g. `pyttsx3`, or piping to `espeak`/`spd-say`) for spoken feedback —
    keeps everything audio-only, no screen needed.
  - Plain `print`/logging to `voice_control.log` + the existing web viewer, for anyone
    who *wants* to glance at a screen but doesn't need to.
- **Text adventure / interactive fiction engines**:
  - **Inform7 / Glulx** or **TADS** — classic IF engines, naturally turn-based and
    text-driven, but adding a Python bridge is extra friction.
  - **Custom lightweight IF in Python** — simplest path: a dict-based room/state graph,
    voice commands like "go north", "take key", "inventory" map directly to existing
    command-matching infrastructure.

### Audio-only "twitch" games (no text needed at all)
- Simple reaction/rhythm games driven entirely by spoken commands + sound effects
  (e.g. `playsound`/`simpleaudio` for cues, voice commands for responses) — good fit
  since the pipeline is already always-listening and low-latency.

## Architecture Pattern (fits existing pipeline)
1. Add a new command category in `commands.yaml` (or a dedicated `game_commands.py`)
   for game verbs: "north"/"south"/"attack"/"inventory"/"start game"/"quit game", etc.
2. While "in game mode" (toggled by "computer start game"), route recognized speech to
   the game's command handler instead of (or in addition to) normal commands — similar
   to how dictation mode already takes over routing in `main.py`.
3. Game state lives in memory (or a small JSON save file); each voice command advances
   state and produces a response.
4. Feedback to the player via TTS (primary, since non-visual) and optionally mirrored to
   `voice_control.log` / web viewer for debugging.

## Suggested Starting Point
1. Small Python module `voice_control/game.py` with a simple text-adventure state
   machine (rooms, inventory, a couple of puzzles).
2. Add a "game mode" toggle to `main.py`'s routing, parallel to dictation mode.
3. Use `espeak`/`spd-say` (likely already available on Linux, no extra Python deps) for
   spoken responses — confirm CLI works before reaching for a Python TTS lib.
4. Add game verbs to `commands.yaml` so "computer list commands" stays accurate.

## Possible Integration: Roundtable as Audio Backend
[Roundtable](../../Roundtable) (P2P VoIP app, `~/personal/Roundtable`, currently on the
`gui` branch). Confirmed architecture from `cmd/roundtable` and `cmd/gui`:
- `cmd/roundtable/main.go` runs the actual backend — audio I/O (`internal/audioapi`),
  WebRTC P2P connections (`internal/networking`, `internal/peer`), and a local
  **WebSocket server** (`wsServer.go`) at `ws://127.0.0.1:42069/ws` (configurable via
  `ipcaddress`).
- `cmd/gui/main.go` (Fyne GUI) is just **one client** of that WebSocket API — it connects,
  sends JSON messages (`ipc.Incoming{Type, Data}`) like `join`, `input`/`output` device
  select, `channel`, `gain`, `username`, `test`, `disconnect`, `close`, and receives
  events (`ipc.Outgoing{Type, Data}`) like `init` (devices/username on connect) and
  `room_joined` (peer list updates).
- The GUI can even spawn the server itself via `-serverBin`/`-serverConfigFilePath` flags,
  or just connect to an already-running server via `-serverAddr`.

This means a **voice-controlled game frontend is just another WebSocket client** — no
GUI framework needed at all. A Python (or Go) script could:
1. Connect to `ws://127.0.0.1:42069/ws` (spawning the server if needed, like the GUI does).
2. Send `join`/`disconnect`/`username` etc. via voice commands ("computer join room
   dungeon", "computer set name Jake").
3. Receive `room_joined` events to know who else is in the voice room — e.g. drive a
   game where other connected peers are players/opponents.

Good fits:
- A lightweight CLI/voice "room manager" — join/leave rooms, switch input/output
  devices, set gain — entirely by voice, replacing/augmenting the Fyne GUI.
- A shared voice-controlled party game layered on top of an active Roundtable voice
  session — game logic lives in the new client, using `room_joined` peer info to know
  who's "in the game," while actual voice chat continues normally through Roundtable.

Checked `internal/ipc/messages.go` — it's small and confirmed simple: `Incoming`/
`Outgoing` envelopes (`{type, data}`), plus `InitData`, `PeerInfo`, `RoomJoinedData`,
`ErrorData`, `UsernameData`. Only a subset of message types is used by the GUI today, but
the protocol itself is trivial to extend or build a second client against. Still worth
confirming whether `main` (post-merge) retains this WebSocket layer, since the user
mentioned `gui` may not be merged yet.

## Existing Voice-Controlled Games (prior art / inspiration)
Full-voice games are niche but do exist — closest matches to the "wizard shouts spells"
idea:
- **Mage Arena** (Steam, ~$3, early access) — 4v4 / 1v1 PvP wizard combat; spells
  (Fireball, Freeze, Magic Missile) are cast by speaking them into the mic. Probably the
  best modern reference for "what does a fun voice-only mechanic feel like."
- **In Verbis Virtus** — speaking Latin-ish incantations casts spells to fight enemies
  and solve puzzles.
- **The Broken Seal** — open-world RPG, spells cast by voice.
- **Heavy on the Magick** (1980s classic) — early voice-controlled spellcasting game.
- **There Came An Echo** — fully voice-command-driven tactical game; you direct your
  squad by speaking orders (closer to "whole game via voice" than spellcasting per se).
- **Hey You, Pikachu!** (N64, 2000) — early fully voice-driven game using a mic
  peripheral to command a Pikachu.

Takeaway: most successful examples use a **small, fixed vocabulary** (spell names,
unit orders) rather than open-ended speech — reinforcing the "fixed command grammar"
approach already planned above.

## Game Ideas (non-visual)
- **Audio text adventure** — "go north", "look", "take lantern", "open door" — fully
  voice-driven exploration/puzzle game, TTS narrates rooms and results.
- **Voice trivia/quiz game** — game reads questions via TTS, player answers by voice;
  good fit for the existing recognition pipeline's strengths (short utterances).
- **"Simon says" / command-recall game** — game speaks a sequence of directions/words,
  player must repeat them back; tests latency and recognition accuracy in a fun way.
- **Audio battle/RPG** — turn-based combat resolved via spoken commands ("attack",
  "defend", "use potion"), TTS narrates outcomes — no screen needed at all.
