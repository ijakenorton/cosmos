"""Wake-word stripping and command phrase matching."""

import re

import yaml


# Phrases that can appear anywhere within dictated text to trigger a key
# press (via ydotool) instead of being typed out literally. Checked against
# the lowercased, punctuation-stripped dictation text.
DICTATION_KEY_PHRASES = {
    "new line": "enter",
    "new paragraph": "enter",
    "press enter": "enter",
    "enter key": "enter",
    "go back": "backspace",
    "backspace": "backspace",
    "delete that": "backspace",
    "press tab": "tab",
    "tab key": "tab",
    "press escape": "escape",
    "escape key": "escape",
}

_DICTATION_KEY_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(p) for p in sorted(DICTATION_KEY_PHRASES, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


def parse_dictation(text: str):
    """Split dictated text into typed-text and key-press segments.

    Phrases like "new line" or "go back" anywhere in the text are turned
    into key presses (enter/backspace/etc.) instead of being typed
    literally. Returns a list of {"type": "text"|"key", "value": ...}.
    """
    segments = []
    pos = 0
    for match in _DICTATION_KEY_PATTERN.finditer(text):
        before = text[pos:match.start()].strip(" ,.")
        if before:
            segments.append({"type": "text", "value": before})
        segments.append({"type": "key", "value": DICTATION_KEY_PHRASES[match.group(1).lower()]})
        pos = match.end()
    remainder = text[pos:].strip(" ,.")
    if remainder:
        segments.append({"type": "text", "value": remainder})
    return segments


# Symbols used when rendering a human-readable preview of pending dictation.
_DICTATION_KEY_LABELS = {
    "enter": "⏎",
    "backspace": "⌫",
    "tab": "⇥",
    "escape": "Esc",
}


def format_dictation_preview(text: str) -> str:
    """Render dictated-so-far text for display, showing key phrases (e.g.
    "new line") as symbols (e.g. "⏎") instead of the literal words."""
    parts = []
    for segment in parse_dictation(text):
        if segment["type"] == "text":
            parts.append(segment["value"])
        else:
            parts.append(f"[{_DICTATION_KEY_LABELS.get(segment['value'], segment['value'])}]")
    return " ".join(parts)


class CommandMatcher:
    def __init__(self, config_path="commands.yaml"):
        with open(config_path) as f:
            config = yaml.safe_load(f)
        self.wake_word = config["wake_word"].lower().strip()
        self.commands = config["commands"]

    @staticmethod
    def _normalize(text: str) -> str:
        text = text.lower().strip()
        return re.sub(r"[^a-z0-9 ]", "", text)

    @staticmethod
    def split_on_stop(text: str):
        """Split text at the first standalone "stop", if present.

        Returns (before, found) where `before` is the text up to (not
        including) "stop", and `found` is whether "stop" was present.
        """
        match = re.search(r"\bstop\b", text, re.IGNORECASE)
        if match:
            return text[:match.start()].strip(" ,."), True
        return text.strip(" ,."), False

    def match(self, transcript: str):
        """Return the matched command dict, or None if no command matched."""
        text = self._normalize(transcript)
        if not text.startswith(self.wake_word):
            return None

        rest = text[len(self.wake_word):].strip()
        if not rest:
            return None

        # "computer type <text>" -> type the rest of the sentence verbatim,
        # preserving the original casing/punctuation from the transcript.
        # If "stop" appears, the dictation is complete in this one segment;
        # otherwise dictation mode continues until a later segment says "stop".
        if rest.startswith("type ") or rest == "type":
            match = re.search(r"\btype\b", transcript, re.IGNORECASE)
            typed_text = transcript[match.end():].strip(" ,.") if match else ""
            before_stop, stopped = self.split_on_stop(typed_text)
            return {"action": "type", "text": before_stop, "final": stopped}

        # Prefer exact phrase matches, then fall back to substring matches.
        for cmd in self.commands:
            if rest in (self._normalize(p) for p in cmd["phrases"]):
                return cmd

        for cmd in self.commands:
            if any(self._normalize(p) in rest for p in cmd["phrases"]):
                return cmd

        return None
