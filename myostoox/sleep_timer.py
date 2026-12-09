# -*- coding: utf-8 -*-
"""Minuteur d'arrêt pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys
import time

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gst", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
try:
    from gi.repository import GLib, Gst
except Exception:
    from gi.repository import GLib
    Gst = None


def bind(ns):
    return []


def cancel_sleep_timer(app):
    if getattr(app, "sleep_timer_id", 0):
        try: GLib.source_remove(app.sleep_timer_id)
        except Exception: pass
    app.sleep_timer_id = 0
    app.sleep_timer_end = 0.0
    app.sleep_timer_minutes = 0
    app.sleep_end_of_track = False
    try: app.status_label.set_text(app.tr("Minuteur annulé"))
    except Exception: pass

def set_sleep_timer(app, minutes=0, end_of_track=False):
    app.cancel_sleep_timer()
    app.sleep_end_of_track = bool(end_of_track)
    if end_of_track:
        app.sleep_timer_minutes = 0
        try: app.status_label.set_text(app.tr("Arrêt à la fin du titre"))
        except Exception: pass
        return
    try:
        minutes = int(minutes)
    except Exception:
        minutes = 0
    if minutes <= 0: return
    app.sleep_timer_minutes = minutes
    app.sleep_timer_end = time.monotonic() + minutes * 60.0
    def _fire():
        app.sleep_timer_id = 0
        app.sleep_timer_end = 0.0
        app.sleep_timer_minutes = 0
        if app.is_playing and not app.is_paused:
            try:
                app.toggle_pause()
            except Exception:
                try:
                    app._active_pipeline().set_state(Gst.State.PAUSED)
                    app.is_paused = True
                    app.play_button.set_label("▶")
                except Exception: pass
            try: app.status_label.set_text(app.tr("Minuteur : arrêt"))
            except Exception: pass
        return False
    app.sleep_timer_id = GLib.timeout_add_seconds(minutes * 60, _fire)
    try:
        app.status_label.set_text(
            app.tr("Minuteur") + " : %d min" % minutes
        )
    except Exception: pass

