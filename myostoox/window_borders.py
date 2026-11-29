# -*- coding: utf-8 -*-
"""Bordures de fenêtre et déplacement sans décorations pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gdk", "3.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk


def bind(ns):
    return []


def toggle_window_borders(app, menuitem):
    enabled = bool(menuitem.get_active())
    app.window_borders = enabled
    try:
        app.set_decorated(enabled)
    except Exception as e:
        import sys
        print("window borders:", e, file=sys.stderr)
    try:
        app._update_undecorated_move_hint()
    except Exception:
        pass
    try:
        app.save_state()
    except Exception:
        pass
    try:
        app.status_label.set_text(
            app.tr("Bordures activées") if enabled else app.tr("Bordures désactivées")
        )
    except Exception:
        pass


def _update_undecorated_move_hint(app):
    tip = None
    if not bool(getattr(app, "window_borders", True)):
        tip = app.tr("Cliquer ici pour déplacer la fenêtre (clic gauche ou droit)")
    for attr in (
        "top_bar_wrap",
        "top_bar",
        "time_label",
        "bottom_bar_wrap",
        "bottom_bar",
        "bottom_title",
        "bottom_artist",
        "bottom_album",
    ):
        w = getattr(app, attr, None)
        if w is None:
            continue
        try:
            w.set_tooltip_text(tip)
        except Exception:
            pass


def _on_chrome_press_for_move(app, widget, event):
    if bool(getattr(app, "window_borders", True)):
        return False
    try:
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
    except Exception:
        return False
    if int(getattr(event, "button", 0) or 0) not in (1, 2, 3):
        return False
    try:
        if isinstance(widget, (Gtk.Button, Gtk.Scale, Gtk.Entry, Gtk.Switch)):
            return False
    except Exception:
        pass
    try:
        app.begin_move_drag(
            int(event.button),
            int(event.x_root),
            int(event.y_root),
            int(event.time),
        )
        return True
    except Exception as e:
        import sys
        print("begin_move_drag:", e, file=sys.stderr)
        return False
