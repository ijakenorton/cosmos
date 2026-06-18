"""Dispatch matched commands as OS actions via ydotool / subprocess."""

import glob
import os
import subprocess
import threading

from evdev import UInput, ecodes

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


def find_nvim_socket():
    """Return the most recently created nvim socket, or None."""
    pattern = f"/run/user/{os.getuid()}/nvim.*.0"
    sockets = glob.glob(pattern)
    if not sockets:
        return None
    return max(sockets, key=os.path.getctime)


def execute(command: dict) -> None:
    action = command["action"]

    if action == "key":
        subprocess.run(["ydotool", "key", command["combo"]], check=False)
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
                subprocess.run(["ydotool", "key", segment["value"]], check=False)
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
