#!/usr/bin/env python3
"""Voice-control dictation buffer overlay — top-center, layer-shell.

Reads dictation_state.json and shows the accumulating speech buffer while
a draft-like mode is active. The most recent segment is highlighted so it's
clear what "scratch last" will remove. Hides itself when inactive.

Same proven pattern as mode_indicator.py: Cairo drawing + background-thread
polling + GLib.idle_add.
"""

import json
import math
import os
import re
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, GtkLayerShell, GLib

import cairo

_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(_DIR, "dictation_state.json")
MODE_FILE  = os.path.join(_DIR, "mode_state.json")

# Modes that maintain a speech buffer worth showing.
BUFFER_MODES = {"draft", "spell", "note"}

WIDTH     = 680          # fixed window width
PADDING   = 18
RADIUS    = 12
FONT_SIZE = 18
LINE_GAP  = 8
MAX_LINES = 14          # show the tail if longer
LINE_H    = FONT_SIZE + LINE_GAP

BG       = (0.10, 0.10, 0.12)
FG       = (0.92, 0.92, 0.92)
HL       = (0.20, 0.34, 0.52)   # last-segment highlight background


def read_mode():
    try:
        return json.loads(open(MODE_FILE).read()).get("mode") or "passive"
    except Exception:
        return "passive"


def read_state():
    """(visible, rendered, hl_start): visible if in a buffer mode or active.

    `rendered` is the WYSIWYG buffer (deletes/newlines applied); `hl_start`
    is the char index where the most recent segment's text begins.
    """
    try:
        d = json.loads(open(STATE_FILE).read())
        rendered = d.get("rendered") or d.get("text") or ""
        hl_start = d.get("hl_start", len(rendered))
        active = bool(d.get("active"))
    except Exception:
        rendered, hl_start, active = "", 0, False
    visible = active or read_mode() in BUFFER_MODES
    return visible, rendered, hl_start


class BufferArea(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self._text = ""
        self._hl_start = 0
        self.connect("draw", self._on_draw)
        self.set_size_request(WIDTH, 56)

    def set_content(self, text, hl_start):
        self._text = text
        self._hl_start = hl_start
        self.queue_draw()

    def _layout(self, cr):
        """Word-level layout of the rendered string. Returns (placements, n_lines).

        placements: list of (x, line, word, advance, is_hl). is_hl marks words
        whose char offset falls within the most-recent segment.
        """
        cr.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(FONT_SIZE)
        max_w = WIDTH - PADDING * 2
        space_adv = cr.text_extents(" ").x_advance

        placements = []
        x = PADDING
        line = 0
        offset = 0  # global char offset into self._text
        paragraphs = self._text.split("\n")
        for li, para in enumerate(paragraphs):
            if li > 0:
                line += 1
                x = PADDING
                offset += 1  # the "\n" itself
            for m in re.finditer(r"\S+", para):
                word = m.group(0)
                wstart = offset + m.start()
                adv = cr.text_extents(word).x_advance
                if x > PADDING and x + adv > PADDING + max_w:
                    line += 1
                    x = PADDING
                placements.append((x, line, word, adv, wstart >= self._hl_start))
                x += adv + space_adv
            offset += len(para)
        n_lines = (max(p[1] for p in placements) + 1) if placements else 1
        return placements, n_lines

    def reflow(self):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)
        cr = cairo.Context(surf)
        _, n_lines = self._layout(cr)
        n_lines = min(n_lines, MAX_LINES)
        h = int(PADDING * 2 + n_lines * FONT_SIZE + (n_lines - 1) * LINE_GAP)
        self.set_size_request(WIDTH, max(h, 56))

    def _on_draw(self, _w, cr):
        w = self.get_allocated_width()
        h = self.get_allocated_height()

        # rounded rect background
        cr.new_sub_path()
        cr.arc(w - RADIUS, RADIUS,     RADIUS, -math.pi/2, 0)
        cr.arc(w - RADIUS, h - RADIUS, RADIUS,  0,          math.pi/2)
        cr.arc(RADIUS,     h - RADIUS, RADIUS,  math.pi/2,  math.pi)
        cr.arc(RADIUS,     RADIUS,     RADIUS,  math.pi,    3*math.pi/2)
        cr.close_path()
        cr.set_source_rgba(*BG, 0.95)
        cr.fill()

        placements, n_lines = self._layout(cr)

        # Tail-truncate: if too many lines, drop the oldest.
        offset = max(0, n_lines - MAX_LINES)

        def baseline(line):
            return PADDING + FONT_SIZE + (line - offset) * LINE_H

        cr.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(FONT_SIZE)

        # Pass 1: highlight rects behind the most-recent segment's words.
        for x, line, _word, adv, is_hl in placements:
            if line < offset or not is_hl:
                continue
            top = baseline(line) - FONT_SIZE
            cr.rectangle(x - 3, top - 1, adv + 6, FONT_SIZE + 6)
            cr.set_source_rgba(*HL, 0.85)
            cr.fill()

        # Pass 2: text.
        cr.set_source_rgb(*FG)
        for x, line, word, _adv, _is_hl in placements:
            if line < offset:
                continue
            cr.move_to(x, baseline(line))
            cr.show_text(word)


class BufferOverlay(Gtk.Window):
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
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, 48)

        self._area = BufferArea()
        self.add(self._area)

        self._sig = None
        self._render(*read_state())

        t = threading.Thread(target=self._watch, daemon=True)
        t.start()

    def _watch(self):
        while True:
            visible, rendered, hl_start = read_state()
            sig = (visible, rendered, hl_start)
            if sig != self._sig:
                self._sig = sig
                GLib.idle_add(self._render, visible, rendered, hl_start)
            time.sleep(0.15)

    def _render(self, visible, rendered, hl_start):
        if visible:
            self._area.set_content(rendered, hl_start)
            self._area.reflow()
            self.show_all()
        else:
            self.hide()
        return False


def main():
    win = BufferOverlay()
    win.connect("destroy", Gtk.main_quit)
    Gtk.main()


if __name__ == "__main__":
    main()
