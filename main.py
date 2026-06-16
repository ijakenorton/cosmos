"""Always-listening voice command pipeline — modal edition.

Modes (say the word to activate, "dismiss" to exit any mode):
  cosmos  — OS/system commands (windows, workspaces, apps)
  pilot   — navigation (window focus, etc.)
  draft   — dictation; "dismiss" commits + types, "scratch that" discards
  chisel  — Neovim editor (go to line N, search for X, open file Y, ...)

Legacy: "computer <command>" still works from passive during transition.
"""

import json
import os
import re
import time

from voice_control.actions import execute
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
MODE_STATE_PATH = os.path.join(BASE_DIR, "mode_state.json")

MODE_TIMEOUT = 30.0
ARM_TIMEOUT = 4.0

# Mode activation: word-boundary match so "drafting" doesn't trigger "draft"
_MODE_PATTERNS = {
    "cosmos": re.compile(r"\bcosmos\b",  re.IGNORECASE),
    "pilot":  re.compile(r"\bpilot\b",   re.IGNORECASE),
    "draft":  re.compile(r"\bdraft\b",   re.IGNORECASE),
    "chisel": re.compile(r"\bchisel\b",  re.IGNORECASE),
}

# Chisel: argument-extracting patterns (checked before fixed command matching)
_CHISEL_LINE   = re.compile(r'\bline\s+([\w\s]+)',                 re.IGNORECASE)
_CHISEL_SEARCH = re.compile(r'\bsearch\s+(?:for\s+)?(.+)',         re.IGNORECASE)
_CHISEL_OPEN   = re.compile(r'\b(?:open|find)\s+(?:file\s+)?(.+)', re.IGNORECASE)

_DISMISS     = re.compile(r"\bdismiss\b",       re.IGNORECASE)
_SCRATCH_THAT = re.compile(r"\bscratch\s+that\b", re.IGNORECASE)


def write_dictation_state(active: bool, text: str = "") -> None:
    state = {"active": active, "text": text, "preview": format_dictation_preview(text) if active else ""}
    with open(DICTATION_STATE_PATH, "w") as f:
        json.dump(state, f)


def write_mode_state(mode, router=None) -> None:
    state: dict = {"mode": mode, "commands": [], "templates": []}
    if mode and router:
        cmds = [c for c in router.modes.get(mode, []) if c.get("action") != "list"]
        state["commands"] = cmds
        if mode == "chisel":
            state["templates"] = [
                "line <N> / go to line <N>  →  jump to line",
                "search for <word>          →  / search",
                "open [file] <name>         →  Telescope find_files",
            ]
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

    mode = None          # None | "cosmos" | "pilot" | "draft" | "chisel"
    mode_entered_at = 0.0
    draft_parts = []
    armed_until = 0.0    # legacy armed state

    write_dictation_state(False)
    write_mode_state(None)
    print("Ready. Modes (say the word to activate, 'dismiss' to exit):")
    print("  cosmos  — OS/window/app commands")
    print("  pilot   — window focus navigation")
    print("  draft   — dictation; 'dismiss' commits, 'scratch that' discards")
    print("  chisel  — Neovim editor (go to line N, search for X, open file Y, ...)")
    if router.wake_word:
        print(f"Legacy: '{router.wake_word} <command>' also works during transition.")

    for segment in segmenter.segments():
        start = time.time()
        text = transcriber.transcribe(segment)
        elapsed = time.time() - start
        if not text:
            continue

        # Cosmos/pilot time out after 30s of silence; draft and chisel never time out.
        if mode is not None and mode not in ("draft", "chisel") and (start - mode_entered_at) > MODE_TIMEOUT:
            print(f"{mode} mode timed out -> passive")
            mode = None
            write_mode_state(None)

        # --- Transition words (checked before mode-specific handling) ---

        if mode == "draft" and _SCRATCH_THAT.search(text):
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> scratch that, draft discarded")
            draft_parts = []
            mode = None
            write_dictation_state(False)
            write_mode_state(None)
            continue

        if _DISMISS.search(text):
            if mode == "draft" and draft_parts:
                full = " ".join(draft_parts)
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> dismiss, committing: {full!r}")
                dispatch_dictation(full)
                draft_parts = []
            else:
                print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> dismiss (was: {mode or 'passive'})")
            mode = None
            write_dictation_state(False)
            write_mode_state(None)
            continue

        activated = next((m for m, p in _MODE_PATTERNS.items() if p.search(text)), None)
        if activated:
            if mode == "draft" and draft_parts:
                print(f"heard: {text!r} -> mode switch mid-draft, discarding buffer")
                draft_parts = []
                write_dictation_state(False)
            mode = activated
            mode_entered_at = start
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [{mode}] mode active")
            write_mode_state(mode, router)
            continue

        # --- Draft accumulation ---

        if mode == "draft":
            draft_parts.append(text)
            write_dictation_state(True, " ".join(draft_parts))
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [draft] +segment ({len(draft_parts)} total)")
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
                execute({"action": "nvim_send", "keys": f"<Esc>/{query}<CR>"})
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

        # --- Passive: legacy computer wake word ---

        normalized = router._normalize(text)

        if normalized == router.wake_word:
            armed_until = start + ARM_TIMEOUT
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> armed (legacy), listening...")
            continue

        if start < armed_until:
            cmd = router.match_legacy(f"{router.wake_word} {text}")
        else:
            cmd = router.match_legacy(text)
        armed_until = 0.0

        if cmd:
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> [legacy] {cmd}")
            if cmd["action"] == "list":
                router.print_commands()
            elif cmd["action"] == "type":
                if cmd["final"]:
                    dispatch_dictation(cmd["text"])
                else:
                    mode = "draft"
                    mode_entered_at = start
                    draft_parts = [cmd["text"]] if cmd["text"] else []
                    write_mode_state("draft", router)
                    write_dictation_state(True, " ".join(draft_parts))
                    print("  entered draft mode via legacy 'computer type' — say 'dismiss' to commit")
            else:
                execute(cmd)
        else:
            print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> ignored")


if __name__ == "__main__":
    main()
