"""Always-listening voice command pipeline — modal edition.

Modes (say the word to activate, "dismiss/release/disengage" to exit):
  cosmos  — OS/system commands (windows, workspaces, apps)
  pilot   — navigation (window focus, scroll, tabs)
  draft   — dictation; "dismiss" types buffer, "scratch that" discards
  paste   — like draft but "dismiss" copies to clipboard instead of typing
  chisel  — Neovim editor (go to line N, search for X, open file Y, ...)
  note    — multi-segment note; "dismiss" saves to todos
"""

import json
import os
import re
import time

from voice_control.actions import execute, stop_continuous_scroll
from voice_control.audio import SpeechSegmenter
from voice_control.commands import (
    ModeRouter,
    DICTATION_KEY_PHRASES,
    format_dictation_preview,
    parse_dictation,
    parse_number_words,
)
from voice_control.transcribe import Transcriber

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DICTATION_STATE_PATH = os.path.join(BASE_DIR, "dictation_state.json")
MODE_STATE_PATH      = os.path.join(BASE_DIR, "mode_state.json")
NOTE_PATH            = os.path.join(BASE_DIR, "general", "todos")
INBOX_PATH           = os.path.join(BASE_DIR, "general", "inbox")

MODE_TIMEOUT = 30.0
ARM_TIMEOUT = 4.0

# Mode activation: word-boundary match so "drafting" doesn't trigger "draft"
_MODE_PATTERNS = {
    "cosmos": re.compile(r"\bcosmos\b",  re.IGNORECASE),
    "pilot":  re.compile(r"\bpilot\b",   re.IGNORECASE),
    "draft":  re.compile(r"\bdraft\b",   re.IGNORECASE),
    "paste":  re.compile(r"\bpaste\b",   re.IGNORECASE),
    "chisel": re.compile(r"\bchisel\b",  re.IGNORECASE),
    # "note" alone (nothing else) → note-accumulation mode; "note: text" is caught
    # earlier by _NOTE_PATTERN before this check, so no conflict.
    "note":   re.compile(r'^\s*note\s*[.,!?]?\s*$', re.IGNORECASE),
}

# Chisel: argument-extracting patterns (checked before fixed command matching)
_CHISEL_LINE   = re.compile(r'\bline\s+([\w\s]+)',                 re.IGNORECASE)
_CHISEL_SEARCH = re.compile(r'\bsearch\s+(?:for\s+)?(.+)',         re.IGNORECASE)
_CHISEL_OPEN   = re.compile(r'\b(?:open|find)\s+(?:file\s+)?(.+)', re.IGNORECASE)

_DISMISS      = re.compile(r"\b(dismiss|release|disengage|christmas|tismis)\b", re.IGNORECASE)
_SCRATCH_THAT = re.compile(r"\bscratch\s+that\b", re.IGNORECASE)
_SCRATCH_LAST = re.compile(r"\bscratch\s+last\b",  re.IGNORECASE)
_NOTE_PATTERN = re.compile(r'^\s*(?:jot|note|remember)\W+(\w.+)', re.IGNORECASE)


def write_dictation_state(active: bool, text: str = "") -> None:
    state = {"active": active, "text": text, "preview": format_dictation_preview(text) if active else ""}
    with open(DICTATION_STATE_PATH, "w") as f:
        json.dump(state, f)


_GLOBAL_COMMANDS = [
    "note <text>  →  quick note to todos",
    "note (alone) →  note mode (multi-segment, dismiss to save)",
]


def write_mode_state(mode, router=None, buffer: str = "") -> None:
    state: dict = {"mode": mode, "commands": [], "templates": [], "global_commands": _GLOBAL_COMMANDS}
    if mode and router:
        cmds = [c for c in router.modes.get(mode, []) if c.get("action") != "list"]
        state["commands"] = cmds
        if mode == "chisel":
            state["templates"] = [
                "line <N> / go to line <N>  →  jump to line",
                "search for <word>          →  / search",
                "open [file] <name>         →  Telescope find_files",
            ]
    if mode == "draft":
        state["templates"] = [
            "dismiss      →  type buffer",
            "scratch that →  discard all",
            "scratch last →  remove last segment",
        ]
        state["buffer"] = buffer or "(speak — dismiss to type, scratch that to discard)"
    elif mode == "paste":
        state["templates"] = [
            "dismiss      →  copy to clipboard",
            "scratch that →  discard all",
            "scratch last →  remove last segment",
        ]
        state["buffer"] = buffer or "(speak — dismiss to copy to clipboard, scratch that to discard)"
    elif mode == "note":
        state["templates"] = [
            "dismiss      →  save to todos",
            "scratch that →  discard all",
            "scratch last →  remove last segment",
        ]
        state["buffer"] = buffer or "(speak — dismiss to save, scratch that to discard)"
    with open(MODE_STATE_PATH, "w") as f:
        json.dump(state, f)


def dispatch_dictation(text: str) -> None:
    execute({"action": "type_sequence", "segments": parse_dictation(text)})
    write_dictation_state(False)


def main():
    print("Loading models...")
    transcriber = Transcriber()
    router = ModeRouter("commands.yaml")
    segmenter = SpeechSegmenter()

    mode = None          # None | "cosmos" | "pilot" | "draft" | "paste" | "chisel" | "note"
    mode_entered_at = 0.0
    draft_parts = []
    paste_parts = []
    note_parts  = []

    write_dictation_state(False)
    write_mode_state(None)
    print("Ready. Modes (say the word to activate, 'release'/'disengage' to exit):")
    print("  cosmos   — OS/window/app commands")
    print("  pilot    — window focus, scroll, tabs")
    print("  draft    — dictation; 'dismiss' types buffer, 'scratch that' discards")
    print("  paste    — like draft but 'dismiss' copies to clipboard")
    print("  chisel   — Neovim editor (go to line N, search for X, open file Y, ...)")
    print("  note     — multi-segment note; 'dismiss' saves to todos")
    print("Global: 'note <text>' / 'jot <text>' / 'remember <text>'  — quick note")

    for segment in segmenter.segments():
        start = time.time()
        text = transcriber.transcribe(segment)
        elapsed = time.time() - start
        if not text:
            continue

        # Any speech stops continuous scroll immediately.
        stop_continuous_scroll()

        # Cosmos/pilot time out after 30s of silence; accumulation modes never time out.
        if mode is not None and mode not in ("draft", "paste", "chisel", "note") and (start - mode_entered_at) > MODE_TIMEOUT:
            print(f"{mode} mode timed out -> passive")
            mode = None
            write_mode_state(None)

        # --- Transition words (checked before mode-specific handling) ---

        if _SCRATCH_LAST.search(text):
            if mode == "draft" and draft_parts:
                draft_parts.pop()
                buf = " ".join(draft_parts)
                write_dictation_state(bool(draft_parts), buf)
                write_mode_state("draft", buffer=buf)
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch last, {len(draft_parts)} segments remain")
            elif mode == "paste" and paste_parts:
                paste_parts.pop()
                write_mode_state("paste", buffer=" ".join(paste_parts))
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch last, {len(paste_parts)} segments remain")
            elif mode == "note" and note_parts:
                note_parts.pop()
                write_mode_state("note", buffer=" ".join(note_parts))
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch last, {len(note_parts)} segments remain")
            else:
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch last (nothing to remove)")
            continue

        if _SCRATCH_THAT.search(text):
            if mode == "draft":
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch that, draft discarded")
                draft_parts = []
                write_dictation_state(False)
            elif mode == "paste":
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch that, paste buffer discarded")
                paste_parts = []
            elif mode == "note":
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch that, note discarded")
                note_parts = []
            else:
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch that (was: {mode or 'passive'})")
            mode = None
            write_mode_state(None)
            continue

        if _DISMISS.search(text):
            if mode == "draft" and draft_parts:
                full = " ".join(draft_parts)
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> dismiss, committing: {full!r}")
                dispatch_dictation(full)
                draft_parts = []
                write_dictation_state(False)
            elif mode == "paste" and paste_parts:
                full = " ".join(paste_parts)
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> dismiss, copying to clipboard: {full!r}")
                execute({"action": "clipboard", "text": full})
                paste_parts = []
            elif mode == "note" and note_parts:
                full = " ".join(note_parts)
                note_text = full.strip().rstrip(".,!?")
                line = f"[{time.strftime('%Y-%m-%d')}] {note_text}"
                execute({"action": "append_file", "path": NOTE_PATH,  "text": line})
                execute({"action": "append_file", "path": INBOX_PATH, "text": line})
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> dismiss, saving note: {note_text!r}")
                note_parts = []
            else:
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> dismiss (was: {mode or 'passive'})")
            mode = None
            write_dictation_state(False)
            write_mode_state(None)
            continue

        # Quick single-segment note — works from any mode except draft/note.
        if mode not in ("draft", "note"):
            nm = _NOTE_PATTERN.search(text)
            if nm:
                note_text = nm.group(1).strip().rstrip(".,!?")
                line = f"[{time.strftime('%Y-%m-%d')}] {note_text}"
                execute({"action": "append_file", "path": NOTE_PATH,  "text": line})
                execute({"action": "append_file", "path": INBOX_PATH, "text": line})
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [note] {note_text!r}")
                continue

        activated = None if mode in ("draft", "paste", "note") else \
            next((m for m, p in _MODE_PATTERNS.items() if p.search(text)), None)
        if activated:
            mode = activated
            mode_entered_at = start
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [{mode}] mode active")
            write_mode_state(mode, router)
            continue

        # --- Draft accumulation ---

        if mode == "draft":
            draft_parts.append(text)
            buf = " ".join(draft_parts)
            write_dictation_state(True, buf)
            write_mode_state("draft", buffer=buf)
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [draft] +segment ({len(draft_parts)} total)")
            continue

        # --- Paste accumulation (like draft but commits to clipboard) ---

        if mode == "paste":
            paste_parts.append(text)
            write_mode_state("paste", buffer=" ".join(paste_parts))
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [paste] +segment ({len(paste_parts)} total)")
            continue

        # --- Note accumulation ---

        if mode == "note":
            note_parts.append(text)
            write_mode_state("note", buffer=" ".join(note_parts))
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [note] +segment ({len(note_parts)} total)")
            continue

        # --- Chisel (Neovim editor) mode ---

        if mode == "chisel":
            handled = False

            m = _CHISEL_LINE.search(text)
            if m and not handled:
                n = parse_number_words(m.group(1))
                if n is not None:
                    print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [chisel] go to line {n}")
                    execute({"action": "nvim_send", "keys": f"<Esc>:{n}<CR>"})
                    handled = True

            m = _CHISEL_SEARCH.search(text)
            if m and not handled:
                query = m.group(1).strip().rstrip(".,!?")
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [chisel] search: {query!r}")
                execute({"action": "nvim_send", "keys": f"<Esc>/{query}\\c<CR>"})
                handled = True

            m = _CHISEL_OPEN.search(text)
            if m and not handled:
                name = re.sub(r"['\"]", "", m.group(1).strip().rstrip(".,!?"))
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [chisel] open file: {name!r}")
                execute({"action": "nvim_send",
                         "keys": f"<Esc>:lua require('telescope.builtin').find_files({{default_text='{name}'}})<CR>"})
                handled = True

            if not handled:
                cmd = router.match_in_mode("chisel", text)
                if cmd:
                    print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [chisel] {cmd}")
                    if cmd["action"] == "list":
                        router.print_commands()
                    else:
                        execute(cmd)
                else:
                    print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [chisel] no match")
            continue

        # --- Active mode commands (cosmos / pilot) ---

        if mode in ("cosmos", "pilot"):
            cmd = router.match_in_mode(mode, text)
            if cmd:
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [{mode}] {cmd}")
                if cmd["action"] == "list":
                    router.print_commands()
                else:
                    execute(cmd)
            else:
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [{mode}] no match")
            continue

        print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> ignored")


if __name__ == "__main__":
    main()
