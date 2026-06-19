"""Dispatch matched commands as OS actions via ydotool / subprocess."""

import glob
import os
import subprocess
import threading

from evdev import UInput, ecodes

# ---------------------------------------------------------------------------
# Key / modifier lookup tables
# ---------------------------------------------------------------------------

_KEY_MAP = {
    # special keys
    "enter": ecodes.KEY_ENTER,
    "return": ecodes.KEY_ENTER,
    "space": ecodes.KEY_SPACE,
    "escape": ecodes.KEY_ESC,
    "esc": ecodes.KEY_ESC,
    "tab": ecodes.KEY_TAB,
    "backspace": ecodes.KEY_BACKSPACE,
    "delete": ecodes.KEY_DELETE,
    "up": ecodes.KEY_UP,
    "down": ecodes.KEY_DOWN,
    "left": ecodes.KEY_LEFT,
    "right": ecodes.KEY_RIGHT,
    "prior": ecodes.KEY_PAGEUP,
    "next": ecodes.KEY_PAGEDOWN,
    "home": ecodes.KEY_HOME,
    "end": ecodes.KEY_END,
    # letters
    **{c: getattr(ecodes, f"KEY_{c.upper()}") for c in "abcdefghijklmnopqrstuvwxyz"},
    # digits
    **{str(d): getattr(ecodes, f"KEY_{d}") for d in range(10)},
}

_MOD_MAP = {
    "ctrl": ecodes.KEY_LEFTCTRL,
    "control": ecodes.KEY_LEFTCTRL,
    "shift": ecodes.KEY_LEFTSHIFT,
    "super": ecodes.KEY_LEFTMETA,
    "meta": ecodes.KEY_LEFTMETA,
    "alt": ecodes.KEY_LEFTALT,
}

# ---------------------------------------------------------------------------
# Persistent virtual devices
# ---------------------------------------------------------------------------

_KBD_CAPS = list(set(_KEY_MAP.values()) | set(_MOD_MAP.values()))

_kbd_ui = UInput(
    {ecodes.EV_KEY: _KBD_CAPS},
    name="voice-keyboard",
)

# Persistent virtual pointer device for scroll wheel events.
# REL_WHEEL events are routed by the compositor to the window under the
# cursor (not the keyboard-focused window), so scroll goes wherever the
# mouse is pointing regardless of which app has keyboard focus.
_scroll_ui = UInput(
    {ecodes.EV_REL: [ecodes.REL_WHEEL],
     ecodes.EV_KEY: [ecodes.BTN_LEFT]},
    name="voice-scroll",
)

_scroll_stop = threading.Event()
_scroll_thread: threading.Thread | None = None


# ---------------------------------------------------------------------------
# Key combo dispatch
# ---------------------------------------------------------------------------

def _send_key_combo(combo: str) -> None:
    parts = combo.lower().split("+")
    mods = []
    for part in parts[:-1]:
        code = _MOD_MAP.get(part)
        if code is None:
            print(f"key: unknown modifier {part!r} in {combo!r}")
            return
        mods.append(code)

    last = parts[-1]
    key = _KEY_MAP.get(last) or _MOD_MAP.get(last)
    if key is None:
        print(f"key: unknown key {last!r} in {combo!r}")
        return

    for mod in mods:
        _kbd_ui.write(ecodes.EV_KEY, mod, 1)
    _kbd_ui.write(ecodes.EV_KEY, key, 1)
    _kbd_ui.syn()
    _kbd_ui.write(ecodes.EV_KEY, key, 0)
    for mod in reversed(mods):
        _kbd_ui.write(ecodes.EV_KEY, mod, 0)
    _kbd_ui.syn()


# ---------------------------------------------------------------------------
# Scroll helpers
# ---------------------------------------------------------------------------

def start_continuous_scroll(direction: str, interval: float = 0.08) -> None:
    global _scroll_thread
    stop_continuous_scroll()
    _scroll_stop.clear()
    tick = 1 if direction == "up" else -1

    def _loop():
        while not _scroll_stop.wait(interval):
            _scroll_ui.write(ecodes.EV_REL, ecodes.REL_WHEEL, tick)
            _scroll_ui.syn()

    _scroll_thread = threading.Thread(target=_loop, daemon=True)
    _scroll_thread.start()


def stop_continuous_scroll() -> None:
    global _scroll_thread
    _scroll_stop.set()
    if _scroll_thread:
        _scroll_thread.join(timeout=0.3)
        _scroll_thread = None


def is_scrolling() -> bool:
    return _scroll_thread is not None and _scroll_thread.is_alive()


# ---------------------------------------------------------------------------
# Nvim helpers
# ---------------------------------------------------------------------------

def find_nvim_socket():
    """Return the most recently created nvim socket, or None."""
    pattern = f"/run/user/{os.getuid()}/nvim.*.0"
    sockets = glob.glob(pattern)
    if not sockets:
        return None
    return max(sockets, key=os.path.getctime)


# ---------------------------------------------------------------------------
# Main dispatch
# ---------------------------------------------------------------------------

def execute(command: dict) -> None:
    action = command["action"]

    if action == "key":
        _send_key_combo(command["combo"])
    elif action == "launch":
        subprocess.Popen(command["command"])
    elif action == "type":
        if command["text"]:
            subprocess.run(
                ["ydotool", "type", "--key-delay", "50", command["text"]],
                check=False,
            )
    elif action == "type_sequence":
        for segment in command["segments"]:
            if segment["type"] == "text":
                if segment["value"]:
                    subprocess.run(
                        ["ydotool", "type", "--key-delay", "50", segment["value"]],
                        check=False,
                    )
            elif segment["type"] == "key":
                _send_key_combo(segment["value"])
    elif action == "scroll":
        direction = 1 if command.get("direction") == "up" else -1
        amount = command.get("amount", 5)
        _scroll_ui.write(ecodes.EV_REL, ecodes.REL_WHEEL, direction * amount)
        _scroll_ui.syn()
    elif action == "scroll_continuous":
        start_continuous_scroll(command.get("direction", "down"))
    elif action == "clipboard":
        subprocess.run(["wl-copy", command["text"]], check=False)
    elif action == "append_file":
        with open(command["path"], "a") as f:
            f.write(command["text"] + "\n")
    elif action == "shell":
        subprocess.run(command["command"], shell=True, check=False)
    elif action == "nvim_send":
        socket = find_nvim_socket()
        if socket:
            subprocess.run(["nvim", "--server", socket, "--remote-send", command["keys"]], check=False)
        else:
            print("chisel: no running nvim instance found")
    else:
        raise ValueError(f"Unknown action type: {action!r}")
