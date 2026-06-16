"""Dispatch matched commands as OS actions via ydotool / subprocess."""

import glob
import os
import subprocess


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
        # ydotool's `key` subcommand takes a single "mod+mod+key" sequence,
        # e.g. `ydotool key super+tab`.
        subprocess.run(["ydotool", "key", command["combo"]], check=False)
    elif action == "launch":
        subprocess.Popen(command["command"])
    elif action == "type":
        if command["text"]:
            # A higher key-delay than the 12ms default avoids dropped
            # characters (especially spaces) when typing longer text.
            subprocess.run(
                ["ydotool", "type", "--key-delay", "50", command["text"]],
                check=False,
            )
    elif action == "type_sequence":
        # A mix of literal text and key presses (e.g. "new line" -> enter),
        # executed in order.
        for segment in command["segments"]:
            if segment["type"] == "text":
                if segment["value"]:
                    subprocess.run(
                        ["ydotool", "type", "--key-delay", "50", segment["value"]],
                        check=False,
                    )
            elif segment["type"] == "key":
                subprocess.run(["ydotool", "key", segment["value"]], check=False)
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
