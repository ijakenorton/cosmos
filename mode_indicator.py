#!/usr/bin/env python3
"""Voice-control mode indicator — anchored to top-right via gtk-layer-shell."""

import json
import math
import os
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, Gdk, GtkLayerShell, GLib

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mode_state.json")

# (bg as 0-1 RGB tuple, fg hex)
MODE_COLORS = {
    "passive": ((0.17, 0.17, 0.17), (0.53, 0.53, 0.53)),
    "cosmos":  ((0.05, 0.23, 0.48), (0.49, 0.72, 0.97)),
    "pilot":   ((0.04, 0.24, 0.12), (0.43, 0.81, 0.55)),
    "draft":   ((0.48, 0.22, 0.0),  (1.0,  0.70, 0.28)),
    "chisel":  ((0.23, 0.06, 0.42), (0.78, 0.57, 0.92)),
    "raw":     ((0.48, 0.06, 0.06), (1.0,  0.50, 0.50)),
    "spell":   ((0.0,  0.30, 0.32), (0.37, 0.83, 0.86)),
    "note":    ((0.18, 0.10, 0.06), (0.78, 0.67, 0.51)),
}
PADDING_X = 14
PADDING_Y = 5
RADIUS    = 8
FONT_SIZE = 12


def read_mode() -> str:
    try:
        return json.loads(open(STATE_FILE).read()).get("mode") or "passive"
    except Exception:
        return "passive"


class Pill(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self._mode = "passive"
        self._text = "PASSIVE"
        self.connect("draw", self._on_draw)
        self._resize()

    def set_mode(self, mode: str):
        self._mode = mode
        self._text = mode.upper()
        self._resize()
        self.queue_draw()

    def _resize(self):
        import cairo
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)
        cr   = cairo.Context(surf)
        cr.select_font_face("monospace", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(FONT_SIZE)
        ext  = cr.text_extents(self._text)
        w = int(ext.width  + PADDING_X * 2)
        h = int(FONT_SIZE  + PADDING_Y * 2 + 4)
        self.set_size_request(w, h)

    def _on_draw(self, _widget, cr):
        w = self.get_allocated_width()
        h = self.get_allocated_height()

        bg, fg = MODE_COLORS.get(self._mode, MODE_COLORS["passive"])

        # Rounded rect
        cr.new_sub_path()
        cr.arc(w - RADIUS, RADIUS,     RADIUS, -math.pi/2,  0)
        cr.arc(w - RADIUS, h - RADIUS, RADIUS,  0,           math.pi/2)
        cr.arc(RADIUS,     h - RADIUS, RADIUS,  math.pi/2,   math.pi)
        cr.arc(RADIUS,     RADIUS,     RADIUS,  math.pi,     3*math.pi/2)
        cr.close_path()
        cr.set_source_rgb(*bg)
        cr.fill()

        # Text
        cr.select_font_face("monospace", 0, 1)  # normal, bold
        cr.set_font_size(FONT_SIZE)
        ext = cr.text_extents(self._text)
        cr.move_to((w - ext.width) / 2 - ext.x_bearing,
                   (h - ext.height) / 2 - ext.y_bearing)
        cr.set_source_rgb(*fg)
        cr.show_text(self._text)


class ModeIndicator(Gtk.Window):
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
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, 7)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.RIGHT, 14)

        self._pill = Pill()
        self.add(self._pill)

        self._mode = None
        self._apply(read_mode())
        self.show_all()

        t = threading.Thread(target=self._watch, daemon=True)
        t.start()

    def _watch(self):
        while True:
            mode = read_mode()
            if mode != self._mode:
                self._mode = mode
                GLib.idle_add(self._pill.set_mode, mode)
            time.sleep(0.2)

    def _apply(self, mode: str):
        self._mode = mode
        self._pill.set_mode(mode)


def main():
    win = ModeIndicator()
    win.connect("destroy", Gtk.main_quit)
    Gtk.main()


if __name__ == "__main__":
    main()
