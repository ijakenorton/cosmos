"""Always-listening voice command pipeline.

Say the wake word (default "computer") followed by a command phrase, e.g.
"computer next window". Everything else is ignored.
"""

import json
import os
import time

from voice_control.actions import execute
from voice_control.audio import SpeechSegmenter
from voice_control.commands import (
    CommandMatcher,
    DICTATION_KEY_PHRASES,
    format_dictation_preview,
    parse_dictation,
)
from voice_control.transcribe import Transcriber

# Written on every dictation update so the web viewer can show a live
# preview of what's about to be typed.
DICTATION_STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dictation_state.json")


def write_dictation_state(active: bool, text: str = "") -> None:
    state = {"active": active, "text": text, "preview": format_dictation_preview(text) if active else ""}
    with open(DICTATION_STATE_PATH, "w") as f:
        json.dump(state, f)


def dispatch_dictation(text: str) -> None:
    execute({"action": "type_sequence", "segments": parse_dictation(text)})
    write_dictation_state(False)


def print_commands(matcher: CommandMatcher) -> None:
    print(f"Wake word: {matcher.wake_word!r}")
    print("Available commands:")
    for command in matcher.commands:
        phrases = ", ".join(f"'{matcher.wake_word} {p}'" for p in command["phrases"])
        action = command["action"]
        if action == "key":
            detail = f"key: {command['combo']}"
        elif action == "launch":
            detail = f"launch: {' '.join(command['command'])}"
        elif action == "shell":
            detail = f"shell: {command['command']}"
        elif action == "list":
            detail = "list commands"
        else:
            detail = action
        print(f"  {phrases} -> {detail}")
    print(f"  '{matcher.wake_word} type <text>' -> type <text> verbatim into the focused window")
    print(f"     (say 'stop' to finish dictation if it spans multiple pauses)")
    print("     within dictation, these phrases trigger key presses instead of being typed:")
    for phrase, key in DICTATION_KEY_PHRASES.items():
        print(f"       '{phrase}' -> {key}")


def main():
    print("Loading models...")
    transcriber = Transcriber()
    matcher = CommandMatcher("commands.yaml")
    segmenter = SpeechSegmenter()

    print(f"Ready. Say '{matcher.wake_word} <command>' (Ctrl+C to stop).")
    write_dictation_state(False)

    # When set, we're in the middle of a "computer type ... stop" dictation:
    # every subsequent segment is appended (without needing the wake word)
    # until one contains "stop".
    dictation_parts = None

    # If the wake word is said on its own (a pause before the command),
    # "arm" the listener so the *next* segment is treated as if it had the
    # wake word prefix. Expires after a few seconds so stray speech later
    # doesn't get misinterpreted as a command.
    armed_until = 0.0
    ARM_TIMEOUT = 4.0

    for segment in segmenter.segments():
        start = time.time()
        text = transcriber.transcribe(segment)
        elapsed = time.time() - start
        if not text:
            continue

        if dictation_parts is not None:
            before_stop, stopped = CommandMatcher.split_on_stop(text)
            if before_stop:
                dictation_parts.append(before_stop)
            if stopped:
                full_text = " ".join(dictation_parts)
                print(f"heard: {text!r} ({elapsed * 1000:.0f}ms) -> dictation done: {full_text!r}")
                dispatch_dictation(full_text)
                dictation_parts = None
            else:
                print(f"heard: {text!r} ({elapsed * 1000:.0f}ms) -> dictation continues...")
                write_dictation_state(True, " ".join(dictation_parts))
            continue

        normalized = CommandMatcher._normalize(text)

        if normalized == matcher.wake_word:
            armed_until = start + ARM_TIMEOUT
            print(f"heard: {text!r} ({elapsed * 1000:.0f}ms) -> armed, listening for command...")
            continue

        if start < armed_until:
            command = matcher.match(f"{matcher.wake_word} {text}")
        else:
            command = matcher.match(text)
        armed_until = 0.0

        if command:
            print(f"heard: {text!r} ({elapsed * 1000:.0f}ms) -> action: {command}")
            if command["action"] == "list":
                print_commands(matcher)
            elif command["action"] == "type":
                if command["final"]:
                    dispatch_dictation(command["text"])
                else:
                    dictation_parts = [command["text"]] if command["text"] else []
                    print("dictation started, say 'stop' to finish")
                    write_dictation_state(True, " ".join(dictation_parts))
            else:
                execute(command)
        else:
            print(f"heard: {text!r} ({elapsed * 1000:.0f}ms) -> ignored")


if __name__ == "__main__":
    main()
