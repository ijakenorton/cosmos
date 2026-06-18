"""Mode-aware command routing and dictation helpers."""

import re

import yaml

# Maps word-form numbers to integers for "go to line forty two" → 42.
_NUMBER_WORDS = {
    'zero': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4,
    'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9,
    'ten': 10, 'eleven': 11, 'twelve': 12, 'thirteen': 13,
    'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17,
    'eighteen': 18, 'nineteen': 19, 'twenty': 20, 'thirty': 30,
    'forty': 40, 'fifty': 50, 'sixty': 60, 'seventy': 70,
    'eighty': 80, 'ninety': 90,
}


def parse_number_words(text: str):
    """Parse an integer from digit-form or word-form text. Returns int or None."""
    text = text.strip().lower().replace(',', '').replace('-', ' ')
    if re.fullmatch(r'\d+', text):
        return int(text)
    words = [w for w in text.split() if w != 'and']
    total, current, found = 0, 0, False
    for word in words:
        if re.fullmatch(r'\d+', word):
            current += int(word)
            found = True
        elif word in _NUMBER_WORDS:
            current += _NUMBER_WORDS[word]
            found = True
        elif word == 'hundred':
            current = (current or 1) * 100
            found = True
        elif word == 'thousand':
            total += (current or 1) * 1000
            current = 0
            found = True
    total += current
    return total if found else None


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

_DICTATION_KEY_LABELS = {
    "enter": "⏎",
    "backspace": "⌫",
    "tab": "⇥",
    "escape": "Esc",
}


def parse_dictation(text: str):
    """Split dictated text into typed-text and key-press segments."""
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


def format_dictation_preview(text: str) -> str:
    """Render dictated-so-far text with key phrases shown as symbols."""
    parts = []
    for segment in parse_dictation(text):
        if segment["type"] == "text":
            parts.append(segment["value"])
        else:
            parts.append(f"[{_DICTATION_KEY_LABELS.get(segment['value'], segment['value'])}]")
    return " ".join(parts)


class ModeRouter:
    def __init__(self, config_path="commands.yaml"):
        with open(config_path) as f:
            config = yaml.safe_load(f)
        self.wake_word = config.get("wake_word", "").lower().strip()
        self.modes = {
            name: data.get("commands", [])
            for name, data in config.get("modes", {}).items()
        }

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"[^a-z0-9 ]", "", text.lower().strip())

    @staticmethod
    def _match_commands(commands, normalized_text):
        for cmd in commands:
            if normalized_text in (ModeRouter._normalize(p) for p in cmd["phrases"]):
                return cmd
        # Prefer the longest matching phrase so specific commands beat subsets.
        # Use word boundaries so "up" doesn't match inside "support" etc.
        best_cmd, best_len = None, 0
        for cmd in commands:
            for p in cmd["phrases"]:
                np = ModeRouter._normalize(p)
                if re.search(r'\b' + re.escape(np) + r'\b', normalized_text) and len(np) > best_len:
                    best_cmd, best_len = cmd, len(np)
        return best_cmd

    def match_in_mode(self, mode: str, transcript: str):
        """Return the matched command for the given mode, or None."""
        commands = self.modes.get(mode, [])
        return self._match_commands(commands, self._normalize(transcript))

    def match_legacy(self, transcript: str):
        """Match using the legacy computer wake-word prefix (transition period)."""
        if not self.wake_word:
            return None
        text = self._normalize(transcript)
        if not text.startswith(self.wake_word):
            return None
        rest = text[len(self.wake_word):].strip()
        if not rest:
            return None

        if rest.startswith("type ") or rest == "type":
            m = re.search(r"\btype\b", transcript, re.IGNORECASE)
            typed = transcript[m.end():].strip(" ,.") if m else ""
            before, stopped = self._split_on_stop(typed)
            return {"action": "type", "text": before, "final": stopped}

        all_cmds = [cmd for cmds in self.modes.values() for cmd in cmds]
        return self._match_commands(all_cmds, rest)

    @staticmethod
    def _split_on_stop(text: str):
        match = re.search(r"\bstop\b", text, re.IGNORECASE)
        if match:
            return text[:match.start()].strip(" ,."), True
        return text.strip(" ,."), False

    def print_commands(self):
        print("Modes:")
        for mode_name, commands in self.modes.items():
            print(f"\n  [{mode_name}] — say '{mode_name}' to activate, 'dismiss' to exit")
            if mode_name == "chisel":
                print("    'line <N>' / 'go to line <N>' -> jump to line number")
                print("    'search for <word>'           -> /word forward search")
                print("    'open [file] <name>'          -> Telescope find_files pre-filled")
            for cmd in commands:
                phrases = ", ".join(f"'{p}'" for p in cmd["phrases"])
                action = cmd["action"]
                if action == "key":
                    detail = f"key: {cmd['combo']}"
                elif action == "launch":
                    detail = f"launch: {' '.join(cmd['command'])}"
                elif action == "shell":
                    detail = f"shell: {cmd['command']}"
                elif action == "list":
                    detail = "list commands"
                else:
                    detail = action
                print(f"    {phrases} -> {detail}")
        if self.wake_word:
            print(f"\n  [legacy] — '{self.wake_word} <command>' also works during transition")
        print("\n  [draft] — say 'draft' to start dictation")
        print("    'dismiss'     -> type buffer and exit")
        print("    'scratch that' -> discard buffer and exit")
        for phrase, key in DICTATION_KEY_PHRASES.items():
            print(f"    '{phrase}' -> {key}")
