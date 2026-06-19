#!/usr/bin/env python3
"""Voice-control last-heard overlay — bottom-center, layer-shell.

Reads last_heard.json ({text, result, ts}) and shows the most recent
transcription and how it was interpreted. Fades out after a few seconds
of silence so it's not permanent clutter.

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
STATE_FILE = os.path.join(_DIR, "last_heard.json")

WIDTH    = 620
PADDING  = 14
RADIUS   = 10
GAP      = 4
SZ_TEXT  = 16
SZ_RESULT = 13
LINGER   = 6.0      # seconds to stay visible after the last utterance

BG        = (0.10, 0.10, 0.12)
TEXT_FG   = (0.94, 0.94, 0.94)
RESULT_FG = (0.55, 0.78, 0.98)


def read_state():
    """(visible, heard_text, result)."""
    try:
        d = json.loads(open(STATE_FILE).read())
        ts = d.get("ts", 0)
        if time.time() - ts > LINGER:
            return False, "", ""
        return True, d.get("text") or "", d.get("result") or ""
    except Exception:
        return False, "", ""


class HeardArea(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self._text = ""
        self._result = ""
        self.connect("draw", self._on_draw)
        self.set_size_request(WIDTH, 48)

    def set_content(self, text, result):
        self._text = text
        self._result = result
        self.queue_draw()

    def _truncate(self, cr, text, size, max_w):
        cr.set_font_size(size)
        if cr.text_extents(text).x_advance <= max_w:
            return text
        while text and cr.text_extents(text + "…").x_advance > max_w:
            text = text[:-1]
        return text + "…"

    def reflow(self):
        h = PADDING * 2 + SZ_TEXT + GAP + SZ_RESULT
        self.set_size_request(WIDTH, int(h))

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

        y = PADDING + SZ_TEXT
        cr.set_font_size(SZ_TEXT)
        cr.move_to(PADDING, y)
        cr.set_source_rgb(*TEXT_FG)
        cr.show_text(self._truncate(cr, f"“{self._text}”", SZ_TEXT, max_w))

        y += GAP + SZ_RESULT
        cr.set_font_size(SZ_RESULT)
        cr.move_to(PADDING, y)
        cr.set_source_rgb(*RESULT_FG)
        cr.show_text(self._truncate(cr, f"→ {self._result}", SZ_RESULT, max_w))


class LastHeardOverlay(Gtk.Window):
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
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.BOTTOM, True)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, 40)

        self._area = HeardArea()
        self.add(self._area)

        self._sig = None
        self._render(*read_state())

        t = threading.Thread(target=self._watch, daemon=True)
        t.start()

    def _watch(self):
        while True:
            visible, text, result = read_state()
            sig = (visible, text, result)
            if sig != self._sig:
                self._sig = sig
                GLib.idle_add(self._render, visible, text, result)
            time.sleep(0.2)

    def _render(self, visible, text, result):
        if visible:
            self._area.set_content(text, result)
            self._area.reflow()
            self.show_all()
        else:
            self.hide()
        return False


def main():
    win = LastHeardOverlay()
    win.connect("destroy", Gtk.main_quit)
    Gtk.main()


if __name__ == "__main__":
    main()
