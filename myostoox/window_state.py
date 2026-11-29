# -*- coding: utf-8 -*-
"""Événements de fenêtre pour Myostoox
(focus, map, state, dessin transparent).

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gdk", "3.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk, GLib
import cairo


def bind(ns):
    return []


def on_window_focus_in(app, widget, event):
    if app.current_is_video:
        GLib.timeout_add(50, app._refresh_video_surface)
    return False


def on_window_map(app, widget, event):
    if app.current_is_video:
        GLib.timeout_add(50, app._refresh_video_surface)
    return False


def on_window_state_event(app, widget, event):
    if event.changed_mask & Gdk.WindowState.FULLSCREEN:
        is_fs = bool(event.new_window_state & Gdk.WindowState.FULLSCREEN)
        app.is_fullscreen = is_fs
        try:
            app._update_screensaver_inhibit()
        except Exception:
            pass
        if not is_fs:
            try:
                app._fs_on_fullscreen_left()
            except Exception:
                pass
        else:
            try:
                app._fs_popup_geom = None
                app._hide_fs_controls(immediate=True, force=True)
            except Exception:
                pass
            app._fs_suppress_until = 0.0
        if not is_fs and app._fullscreen_ui_state is not None:
            app._restore_ui_after_fullscreen()
        elif is_fs and (
            app.current_is_video or getattr(app, "lyrics_mode", False)
        ):
            app._apply_fullscreen_ui_layout()
            if app.current_is_video:
                app._nudge_video_redraw()
            elif app.video_area is not None:
                app.video_area.queue_draw()
    if event.changed_mask & (
        Gdk.WindowState.ICONIFIED | Gdk.WindowState.WITHDRAWN
    ):
        now_hidden = bool(
            event.new_window_state
            & (Gdk.WindowState.ICONIFIED | Gdk.WindowState.WITHDRAWN)
        )
        app._window_obscured = now_hidden
        try:
            if now_hidden:
                app._hide_fs_controls(immediate=True, force=True)
            else:
                GLib.timeout_add(200, app._fs_ensure_idle_osd)
        except Exception:
            pass
        try: app._sync_spectrum_activity()
        except Exception: pass
        if not now_hidden and app.current_is_video:
            GLib.timeout_add(50, app._refresh_video_surface)
    return False


def _on_window_draw_transparent(app, widget, cr):
    if not getattr(app, "playlist_transparency", False): return False
    try:
        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
        cr.paint()
        cr.restore()
    except Exception: pass
    return False

