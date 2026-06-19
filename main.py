"""Always-listening voice command pipeline — modal edition.

Each mode has a canonical name and one or more spoken trigger words (configured
in commands.yaml under mode_triggers). Say a trigger word to activate a mode,
then "dismiss" / "release" / "disengage" to return to passive.

  cosmos  — OS/system (windows, workspaces, apps)        triggers: cosmos
  pilot   — navigation (window focus, scroll, tabs)       triggers: pilot
  draft   — dictation → type or copy to clipboard         triggers: draft
  chisel  — Neovim editor (line N, search, open file)     triggers: chisel, edit
  raw     — raw key presses (enter, arrows, paste, undo…) triggers: stroke, press
  note    — multi-segment note saved to todos             triggers: note (alone)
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
    render_dictation,
    parse_dictation,
    parse_number_words,
    parse_spell,
)
from voice_control.transcribe import Transcriber

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DICTATION_STATE_PATH = os.path.join(BASE_DIR, "dictation_state.json")
MODE_STATE_PATH      = os.path.join(BASE_DIR, "mode_state.json")
LAST_HEARD_PATH      = os.path.join(BASE_DIR, "last_heard.json")
NOTE_PATH            = os.path.join(BASE_DIR, "general", "todos")
INBOX_PATH           = os.path.join(BASE_DIR, "general", "inbox")

MODE_TIMEOUT = 30.0
ARM_TIMEOUT = 4.0

# "note" alone (nothing else) → note-accumulation mode. Handled separately from
# mode_triggers because it requires the full utterance to be just "note".
_NOTE_ALONE = re.compile(r'^\s*note\s*[.,!?]?\s*$', re.IGNORECASE)

# Chisel: argument-extracting patterns (checked before fixed command matching)
_CHISEL_LINE   = re.compile(r'\bline\s+([\w\s]+)',                 re.IGNORECASE)
_CHISEL_SEARCH = re.compile(r'\bsearch\s+(?:for\s+)?(.+)',         re.IGNORECASE)
_CHISEL_OPEN   = re.compile(r'\b(?:open|find)\s+(?:file\s+)?(.+)', re.IGNORECASE)

_DISMISS      = re.compile(r"\b(dismiss|release|disengage|christmas|tismis)\b", re.IGNORECASE)
_COPY_DISMISS = re.compile(r"\bcopy\b", re.IGNORECASE)
_SCRATCH_THAT = re.compile(r"\bscratch\s+that\b", re.IGNORECASE)
_SCRATCH_LAST = re.compile(r"\bscratch\s+last\b",  re.IGNORECASE)
_NOTE_PATTERN = re.compile(r'^\s*(?:jot|note|remember)\W+(\w.+)', re.IGNORECASE)
_SHOW_COMMANDS = re.compile(r"\b(show|list)\s+commands\b", re.IGNORECASE)
_HIDE_COMMANDS = re.compile(r"\bhide\s+commands\b", re.IGNORECASE)
_TOGGLE_COMMANDS = re.compile(r"\btoggle\s+commands\b", re.IGNORECASE)


def write_dictation_state(active: bool, text: str = "", segments=None,
                          joiner: str = " ", apply_keys: bool = True) -> None:
    """Publish the speech buffer for the overlay / webview.

    apply_keys: run key-phrase rendering (backspace/newline) — draft & note.
                Off for spell, whose buffer is literal characters.
    joiner:     how segments concatenate — " " for words, "" for spelled chars.
    """
    def render(s):
        return render_dictation(s) if apply_keys else s

    rendered = render(text) if active else ""
    # Highlight range = chars the last segment contributed to the final
    # rendered buffer. Computed by rendering everything-but-the-last and
    # taking the common-prefix length; deletions naturally yield an empty
    # highlight (nothing added) while text yields the trailing chunk.
    hl_start = len(rendered)
    if active and segments:
        if len(segments) <= 1:
            hl_start = 0
        else:
            prev = render(joiner.join(segments[:-1]))
            hl_start = 0
            for a, b in zip(prev, rendered):
                if a != b:
                    break
                hl_start += 1
    state = {
        "active": active,
        "text": text,
        "preview": (format_dictation_preview(text) if apply_keys else text) if active else "",
        "rendered": rendered,
        "hl_start": hl_start,
    }
    with open(DICTATION_STATE_PATH, "w") as f:
        json.dump(state, f)


def heard(text: str, elapsed: float, result: str) -> None:
    """Log a transcription + its interpretation, and publish it for the
    last-heard overlay."""
    print(f"heard: {text!r} ({elapsed*1000:.0f}ms) -> {result}")
    try:
        with open(LAST_HEARD_PATH, "w") as f:
            json.dump({"text": text, "result": result, "ts": time.time()}, f)
    except Exception:
        pass


_GLOBAL_COMMANDS = [
    "note <text>  →  quick note to todos",
    "note (alone) →  note mode (multi-segment, dismiss to save)",
]

# Toggled by "show/hide/toggle commands"; persists across mode changes so the
# commands overlay stays as the user set it.
_commands_visible = False


def write_mode_state(mode, router=None, buffer: str = "") -> None:
    state: dict = {
        "mode": mode,
        "commands": [],
        "templates": [],
        "global_commands": _GLOBAL_COMMANDS,
        "commands_visible": _commands_visible,
    }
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
            "copy         →  snapshot to clipboard (stays in draft)",
            "scratch that →  discard all",
            "scratch last →  remove last segment",
        ]
        state["buffer"] = buffer or "(speak — dismiss to type, copy to snapshot, scratch that to discard)"
    elif mode == "spell":
        state["templates"] = [
            "dismiss      →  type spelled buffer",
            "copy         →  snapshot to clipboard (stays in spell)",
            "scratch that →  discard all",
            "scratch last →  remove last character group",
            "— NATO: alpha bravo charlie …",
            "— capital <letter> for uppercase",
        ]
        state["buffer"] = buffer or "(spell NATO letters — dismiss to type)"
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
    global _commands_visible
    print("Loading models...")
    transcriber = Transcriber()
    router = ModeRouter("commands.yaml")
    segmenter = SpeechSegmenter()

    # Build activation patterns from YAML mode_triggers. Word-boundary match so
    # "drafting" doesn't trigger "draft", "pressing" doesn't trigger "press", etc.
    mode_patterns: dict[str, re.Pattern] = {}
    for mode_name, words in router.triggers.items():
        alts = "|".join(re.escape(w) for w in words)
        mode_patterns[mode_name] = re.compile(rf"\b({alts})\b", re.IGNORECASE)

    mode = None          # None | "cosmos" | "pilot" | "draft" | "spell" | "chisel" | "raw" | "note"
    mode_entered_at = 0.0
    draft_parts = []
    spell_parts = []  # list of character strings, joined without spaces on commit
    note_parts  = []

    write_dictation_state(False)
    write_mode_state(None)
    print("Ready. Modes (trigger → canonical):")
    for name, words in router.triggers.items():
        print(f"  {' / '.join(words):<18} → {name}")
    print("  note (alone)       → note")
    print("Global: 'note <text>' / 'jot <text>' / 'remember <text>'  — quick note")

    for segment in segmenter.segments():
        start = time.time()
        text = transcriber.transcribe(segment)
        elapsed = time.time() - start
        if not text:
            continue

        # Any speech stops continuous scroll immediately.
        stop_continuous_scroll()

        # Accumulation modes never time out; others exit after 30s.
        if mode is not None and mode not in ("draft", "spell", "chisel", "note") and (start - mode_entered_at) > MODE_TIMEOUT:
            print(f"{mode} mode timed out -> passive")
            mode = None
            write_mode_state(None)

        # --- Transition words (checked before mode-specific handling) ---

        if _SHOW_COMMANDS.search(text) or _HIDE_COMMANDS.search(text) or _TOGGLE_COMMANDS.search(text):
            if _HIDE_COMMANDS.search(text):
                _commands_visible = False
            elif _SHOW_COMMANDS.search(text):
                _commands_visible = True
            else:
                _commands_visible = not _commands_visible
            write_mode_state(mode, router, " ".join(draft_parts) if mode == "draft" else "")
            heard(text, elapsed, f"commands overlay {'shown' if _commands_visible else 'hidden'}")
            continue

        if _SCRATCH_LAST.search(text):
            if mode == "draft" and draft_parts:
                draft_parts.pop()
                buf = " ".join(draft_parts)
                write_dictation_state(bool(draft_parts), buf, draft_parts)
                write_mode_state("draft", buffer=buf)
                heard(text, elapsed, f"scratch last, {len(draft_parts)} segments remain")
            elif mode == "spell" and spell_parts:
                spell_parts.pop()
                buf = "".join(spell_parts)
                write_dictation_state(bool(spell_parts), buf, spell_parts, joiner="", apply_keys=False)
                write_mode_state("spell", buffer=buf)
                heard(text, elapsed, f"scratch last, spelled so far: {buf!r}")
            elif mode == "note" and note_parts:
                note_parts.pop()
                buf = " ".join(note_parts)
                write_dictation_state(bool(note_parts), buf, note_parts)
                write_mode_state("note", buffer=buf)
                heard(text, elapsed, f"scratch last, {len(note_parts)} segments remain")
            else:
                heard(text, elapsed, f"scratch last (nothing to remove)")
            continue

        if _SCRATCH_THAT.search(text):
            if mode == "draft":
                heard(text, elapsed, f"scratch that, draft discarded")
                draft_parts = []
                write_dictation_state(False)
            elif mode == "spell":
                heard(text, elapsed, f"scratch that, spell buffer discarded")
                spell_parts = []
                write_dictation_state(False)
            elif mode == "note":
                heard(text, elapsed, f"scratch that, note discarded")
                note_parts = []
                write_dictation_state(False)
            else:
                heard(text, elapsed, f"scratch that (was: {mode or 'passive'})")
            mode = None
            write_mode_state(None)
            continue

        if _COPY_DISMISS.search(text) and mode in ("draft", "spell"):
            if mode == "draft":
                full = " ".join(draft_parts) if draft_parts else ""
            else:
                full = "".join(spell_parts) if spell_parts else ""
            if full:
                execute({"action": "clipboard", "text": full})
                heard(text, elapsed, f"copy to clipboard (staying in {mode}): {full!r}")
            else:
                heard(text, elapsed, f"copy (buffer empty)")
            continue

        if _DISMISS.search(text):
            if mode == "draft" and draft_parts:
                full = " ".join(draft_parts)
                heard(text, elapsed, f"dismiss, committing: {full!r}")
                dispatch_dictation(full)
                draft_parts = []
                write_dictation_state(False)
            elif mode == "spell" and spell_parts:
                full = "".join(spell_parts)
                heard(text, elapsed, f"dismiss, typing spelled: {full!r}")
                execute({"action": "type", "text": full})
                spell_parts = []
            elif mode == "note" and note_parts:
                full = " ".join(note_parts)
                note_text = full.strip().rstrip(".,!?")
                line = f"[{time.strftime('%Y-%m-%d')}] {note_text}"
                execute({"action": "append_file", "path": NOTE_PATH,  "text": line})
                execute({"action": "append_file", "path": INBOX_PATH, "text": line})
                heard(text, elapsed, f"dismiss, saving note: {note_text!r}")
                note_parts = []
            else:
                heard(text, elapsed, f"dismiss (was: {mode or 'passive'})")
            mode = None
            write_dictation_state(False)
            write_mode_state(None)
            continue

        # Quick single-segment note — works from any mode except accumulation modes.
        if mode not in ("draft", "spell", "note"):
            nm = _NOTE_PATTERN.search(text)
            if nm:
                note_text = nm.group(1).strip().rstrip(".,!?")
                line = f"[{time.strftime('%Y-%m-%d')}] {note_text}"
                execute({"action": "append_file", "path": NOTE_PATH,  "text": line})
                execute({"action": "append_file", "path": INBOX_PATH, "text": line})
                heard(text, elapsed, f"[note] {note_text!r}")
                continue

        # Check for "note" alone before general trigger matching.
        if mode not in ("draft", "note") and _NOTE_ALONE.match(text):
            mode = "note"
            mode_entered_at = start
            heard(text, elapsed, f"[note] mode active")
            write_dictation_state(False)  # clear any stale buffer
            write_mode_state("note", router)
            continue

        activated = None if mode in ("draft", "spell", "note") else \
            next((m for m, p in mode_patterns.items() if p.search(text)), None)
        if activated:
            mode = activated
            mode_entered_at = start
            heard(text, elapsed, f"[{mode}] mode active")
            if mode in ("draft", "spell"):
                write_dictation_state(False)  # clear any stale buffer
            write_mode_state(mode, router)
            continue

        # --- Draft accumulation ---

        if mode == "draft":
            draft_parts.append(text)
            buf = " ".join(draft_parts)
            write_dictation_state(True, buf, draft_parts)
            write_mode_state("draft", buffer=buf)
            heard(text, elapsed, f"[draft] +segment ({len(draft_parts)} total)")
            continue

        # --- Spell accumulation (NATO phonetic → characters) ---

        if mode == "spell":
            chars = parse_spell(text)
            if chars:
                spell_parts.append(chars)
                buf = "".join(spell_parts)
                write_dictation_state(True, buf, spell_parts, joiner="", apply_keys=False)
                write_mode_state("spell", buffer=buf)
                heard(text, elapsed, f"[spell] +{chars!r} → {buf!r}")
            else:
                heard(text, elapsed, f"[spell] no match (try NATO: alpha, bravo, …)")
            continue

        # --- Note accumulation ---

        if mode == "note":
            note_parts.append(text)
            buf = " ".join(note_parts)
            write_dictation_state(True, buf, note_parts)
            write_mode_state("note", buffer=buf)
            heard(text, elapsed, f"[note] +segment ({len(note_parts)} total)")
            continue

        # --- Chisel (Neovim editor) mode ---

        if mode == "chisel":
            handled = False

            m = _CHISEL_LINE.search(text)
            if m and not handled:
                n = parse_number_words(m.group(1))
                if n is not None:
                    heard(text, elapsed, f"[chisel] go to line {n}")
                    execute({"action": "nvim_send", "keys": f"<Esc>:{n}<CR>"})
                    handled = True

            m = _CHISEL_SEARCH.search(text)
            if m and not handled:
                query = m.group(1).strip().rstrip(".,!?")
                heard(text, elapsed, f"[chisel] search: {query!r}")
                execute({"action": "nvim_send", "keys": f"<Esc>/{query}\\c<CR>"})
                handled = True

            m = _CHISEL_OPEN.search(text)
            if m and not handled:
                name = re.sub(r"['\"]", "", m.group(1).strip().rstrip(".,!?"))
                heard(text, elapsed, f"[chisel] open file: {name!r}")
                execute({"action": "nvim_send",
                         "keys": f"<Esc>:lua require('telescope.builtin').find_files({{default_text='{name}'}})<CR>"})
                handled = True

            if not handled:
                cmd = router.match_in_mode("chisel", text)
                if cmd:
                    heard(text, elapsed, f"[chisel] {cmd}")
                    if cmd["action"] == "list":
                        router.print_commands()
                    else:
                        execute(cmd)
                else:
                    heard(text, elapsed, f"[chisel] no match")
            continue

        # --- Raw key-press mode ---

        if mode == "raw":
            cmd = router.match_in_mode("raw", text)
            if cmd:
                heard(text, elapsed, f"[raw] {cmd}")
                if cmd["action"] == "list":
                    router.print_commands()
                else:
                    execute(cmd)
            else:
                heard(text, elapsed, f"[raw] no match")
            continue

        # --- Active mode commands (cosmos / pilot) ---

        if mode in ("cosmos", "pilot"):
            cmd = router.match_in_mode(mode, text)
            if cmd:
                heard(text, elapsed, f"[{mode}] {cmd}")
                if cmd["action"] == "list":
                    router.print_commands()
                else:
                    execute(cmd)
            else:
                heard(text, elapsed, f"[{mode}] no match")
            continue

        heard(text, elapsed, f"ignored")


if __name__ == "__main__":
    main()
