"""Slider rows whose label column depends on the interface language.

English names such as "Motor Emulation" need a wider label column than the
Chinese ones.  Widening the label for both languages made the right half of
the settings window wider than the left.  A registered row instead takes its
label width from the current language and gives the extra width back by
shortening its slider, so every row keeps the width of a base row:
``base_chars`` characters of label plus a ``base_length`` pixel slider.

The character counts fit Microsoft JhengHei UI.  An English Windows uses Segoe
UI, whose narrower "0" makes the same count too small for the text, so a row
grows to the text it really shows.
"""
import math
import tkinter as tk
import tkinter.font as tkfont


def _char_width():
    try:
        return max(1, tkfont.nametofont("TkDefaultFont").measure("0"))
    except (tk.TclError, RuntimeError):
        return 7


def _chars_for_text(label_widget, char_width):
    try:
        text = str(label_widget.cget("text"))
        width = tkfont.nametofont("TkDefaultFont").measure(text)
        return math.ceil(width / char_width)
    except (tk.TclError, RuntimeError, TypeError):
        return 0


def _apply_row(language, char_width, row):
    label_widget, scale, label_chars, base_chars, base_length = row
    chars = max(
        label_chars.get(language, label_chars["zh"]),
        _chars_for_text(label_widget, char_width),
    )
    length = max(100, base_length - (chars - base_chars) * char_width)
    try:
        label_widget.configure(width=chars)
        scale.configure(length=length)
    except tk.TclError:
        pass


def register_language_sized_row(
    gui, label_widget, scale, label_chars, *, base_chars, base_length
):
    """Size one label/slider pair now and again on every language switch."""
    row = (label_widget, scale, dict(label_chars), base_chars, base_length)
    rows = gui.__dict__.setdefault("_language_sized_rows", [])
    rows.append(row)
    _apply_row(gui.language, _char_width(), row)


def apply_language_sized_rows(gui):
    """Resize every registered row for ``gui.language``."""
    rows = getattr(gui, "_language_sized_rows", ())
    if not rows:
        return
    char_width = _char_width()
    for row in rows:
        _apply_row(gui.language, char_width, row)
