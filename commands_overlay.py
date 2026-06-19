#!/usr/bin/env python3
"""Voice-control commands overlay — right edge, layer-shell.

Reads mode_state.json and, when `commands_visible` is true, shows the
available commands for the current mode (phrases + templates + globals).
Toggled by voice ("show commands" / "hide commands" / "toggle commands").

Same pattern as the other overlays: Cairo drawing + background-thread
polling + GLib.idle_add.
"""

import json
import math
import os
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, GtkLayerShell, GLib

import cairo

_DIR = os.path.dirname(os.path.abspath(__file__))
MODE_FILE = os.path.join(_DIR, "mode_state.json")

WIDTH    = 330
PADDING  = 16
RADIUS   = 12
GAP      = 6

SZ_HEADER = 16
SZ_CMD    = 14
SZ_HINT   = 12

BG      = (0.10, 0.10, 0.12)
FG      = (0.92, 0.92, 0.92)
HINT_FG = (0.55, 0.55, 0.60)
TMPL_FG = (0.55, 0.78, 0.98)
HEAD_FG = (1.0, 0.78, 0.40)


def read_state():
    """(visible, lines): lines is a list of (text, color, size)."""
    try:
        d = json.loads(open(MODE_FILE).read())
    except Exception:
        return False, []

    if not d.get("commands_visible"):
        return False, []

    mode = d.get("mode")
    lines = []
    lines.append((f"{(mode or 'passive').upper()} — commands", HEAD_FG, SZ_HEADER))

    for c in d.get("commands", []):
        phrases = c.get("phrases", [])
        if not phrases:
            continue
        primary = phrases[0]
        hint = c.get("combo") or c.get("command") or c.get("action") or ""
        if isinstance(hint, list):
            hint = " ".join(hint)
        text = primary if not hint else f"{primary}   ·   {hint}"
        lines.append((text, FG, SZ_CMD))

    for t in d.get("templates", []):
        lines.append((t, TMPL_FG, SZ_HINT))

    # Global commands are always available, so only show them in passive
    # rather than repeating on every mode's list.
    if not mode:
        for g in d.get("global_commands", []):
            lines.append((g, HINT_FG, SZ_HINT))

    if len(lines) == 1:  # header only
        lines.append(("(no commands in this mode)", HINT_FG, SZ_HINT))

    return True, lines


class CommandsArea(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self._lines = []
        self.connect("draw", self._on_draw)
        self.set_size_request(WIDTH, 60)

    def set_lines(self, lines):
        self._lines = lines
        self.queue_draw()

    def _truncate(self, cr, text, size, max_w):
        cr.set_font_size(size)
        if cr.text_extents(text).x_advance <= max_w:
            return text
        while text and cr.text_extents(text + "…").x_advance > max_w:
            text = text[:-1]
        return text + "…"

    def reflow(self):
        h = PADDING * 2
        for _text, _color, size in self._lines:
            h += size + GAP
        self.set_size_request(WIDTH, max(int(h), 56))

    def _on_draw(self, _w, cr):
        w = self.get_allocated_width()
        h = self.get_allocated_height()
        max_w = WIDTH - PADDING * 2

        cr.new_sub_path()
        cr.arc(w - RADIUS, RADIUS,     RADIUS, -math.pi/2, 0)
        cr.arc(w - RADIUS, h - RADIUS, RADIUS,  0,          math.pi/2)
        cr.arc(RADIUS,     h - RADIUS, RADIUS,  math.pi/2,  math.pi)
        cr.arc(RADIUS,     RADIUS,     RADIUS,  math.pi,    3*math.pi/2)
        cr.close_path()
        cr.set_source_rgba(*BG, 0.95)
        cr.fill()

        cr.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        y = PADDING
        for text, color, size in self._lines:
            cr.set_font_size(size)
            y += size
            cr.move_to(PADDING, y)
            cr.set_source_rgb(*color)
            cr.show_text(self._truncate(cr, text, size, max_w))
            y += GAP


class CommandsOverlay(Gtk.Window):
    def __init__(self):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_app_paintable(True)
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual:
            self.set_visual(visual)

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.RIGHT, True)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, 52)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.RIGHT, 14)

        self._area = CommandsArea()
        self.add(self._area)

        self._sig = None
        self._render(*read_state())

        t = threading.Thread(target=self._watch, daemon=True)
        t.start()

    def _watch(self):
        while True:
            visible, lines = read_state()
            sig = (visible, tuple(lines))
            if sig != self._sig:
                self._sig = sig
                GLib.idle_add(self._render, visible, lines)
            time.sleep(0.2)

    def _render(self, visible, lines):
        if visible:
            self._area.set_lines(lines)
            self._area.reflow()
            self.show_all()
        else:
            self.hide()
        return False


def main():
    win = CommandsOverlay()
    win.connect("destroy", Gtk.main_quit)
    Gtk.main()


if __name__ == "__main__":
    main()
