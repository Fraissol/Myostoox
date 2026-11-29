# -*- coding: utf-8 -*-
"""Placement et calque de fenêtre pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les constantes du module principal sont injectées par bind(globals()).
"""

import os
import sys

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gdk", "3.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
WINDOW_PLACEMENTS = None
WINDOW_PLACEMENT_MARGIN = None

_MAIN_NAMES = (
    "WINDOW_PLACEMENTS",
    "WINDOW_PLACEMENT_MARGIN",
)


def bind(ns):
    """Reçoit les globales du module principal (appeler avec globals())."""
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


def _apply_window_placement(app, placement=None):
    """Place la fenêtre selon le réglage mémorisé (marges aux coins)."""
    if placement is None:
        placement = str(getattr(app, "window_placement", "center") or "center")
    try:
        if not WINDOW_PLACEMENTS or placement not in WINDOW_PLACEMENTS:
            placement = "center"
    except Exception:
        placement = "center"
    try:
        if getattr(app, "is_fullscreen", False):
            return False
    except Exception:
        pass
    try:
        if app.is_maximized():
            return False
    except Exception:
        pass
    try:
        screen = app.get_screen()
        win = app.get_window()
        mon = 0
        if screen is not None and win is not None:
            mon = screen.get_monitor_at_window(win)
        if screen is None:
            return False
        try:
            geo = screen.get_monitor_workarea(mon)
        except Exception:
            geo = screen.get_monitor_geometry(mon)
        try:
            ww, wh = app.get_size()
        except Exception:
            ww, wh = app._ui_s(950), app._ui_s(620)
        margin = int(WINDOW_PLACEMENT_MARGIN)
        mx, my = int(geo.x), int(geo.y)
        mw, mh = int(geo.width), int(geo.height)
        if placement == "top-left":
            x, y = mx + margin, my + margin
        elif placement == "top-right":
            x, y = mx + max(margin, mw - ww - margin), my + margin
        elif placement == "bottom-left":
            x, y = mx + margin, my + max(margin, mh - wh - margin)
        elif placement == "bottom-right":
            x = mx + max(margin, mw - ww - margin)
            y = my + max(margin, mh - wh - margin)
        else:
            x = mx + max(0, (mw - ww) // 2)
            y = my + max(0, (mh - wh) // 2)
        app.move(int(x), int(y))
    except Exception as e:
        print("window placement:", e, file=sys.stderr)
    return False



def set_window_layer(app, layer):
    layer = str(layer or "normal").lower()
    if layer not in ("normal", "above", "below"):
        layer = "normal"
    app.window_layer = layer
    try: app._apply_window_layer()
    except Exception: pass
    try: app.save_state()
    except Exception: pass
    try:
        labels = {
            "above": app.tr("Toujours au premier plan"),
            "below": app.tr("Toujours en arrière-plan"),
            "normal": app.tr("Plan normal"),
        }
        app.status_label.set_text(labels.get(layer, labels["normal"]))
    except Exception: pass


def _apply_window_layer(app):
    layer = str(getattr(app, "window_layer", "normal") or "normal").lower()
    try:
        if layer == "above":
            app.set_keep_below(False)
            app.set_keep_above(True)
        elif layer == "below":
            app.set_keep_above(False)
            app.set_keep_below(True)
        else:
            app.set_keep_above(False)
            app.set_keep_below(False)
    except Exception as e:
        print("window layer:", e, file=sys.stderr)
    return False

