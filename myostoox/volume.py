# -*- coding: utf-8 -*-
"""Module extrait pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import sys

import gi
for _ns, _ver in (("Gst", "1.0"), ("GLib", "2.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst, GLib


def bind(ns):
    return []


def volume_changed(app, scale):
    value = scale.get_value()
    if not app.is_muted:
        app._set_playback_volume(value)
        app._volume_before_mute = value
    else:
        if value > 0.001:
            app.is_muted = False
            app._set_playback_volume(value)
            app._volume_before_mute = value
            app._update_mute_button()
    app._mpris_properties_changed(
        {"Volume": GLib.Variant("d", float(value))}
    )
    if getattr(app, "is_playing", False):
        try:
            app._show_fs_toast(
                "tr", f"♪  {int(round(value * 100))} %", 1000
            )
        except Exception:
            pass
    app.show_osd(f"♪  {int(round(value * 100))} %")
    try:
        app._fs_sync_volume_ui()
    except Exception:
        pass

def adjust_volume(app, delta):
    try:
        current = app.volume_scale.get_value()
        if app.is_muted and delta > 0:
            app.is_muted = False
            app._update_mute_button()
        new_val = max(0.0, min(1.0, current + float(delta)))
        app.volume_scale.set_value(new_val)
    except Exception: pass

def toggle_mute(app, *args):
    try:
        if not app.is_muted:
            app._volume_before_mute = max(
                0.01, app.volume_scale.get_value()
            )
            app.is_muted = True
            app._set_playback_volume(0.0)
            app.show_osd("⌀  " + app.tr("Muet"))
        else:
            app.is_muted = False
            vol = app._volume_before_mute or 0.75
            app._set_playback_volume(vol)
            app.volume_scale.handler_block_by_func(app.volume_changed)
            app.volume_scale.set_value(vol)
            app.volume_scale.handler_unblock_by_func(app.volume_changed)
            app.show_osd("♪  " + app.tr("Son activé"))
        app._update_mute_button()
        app._mpris_properties_changed(
            {"Volume": GLib.Variant("d", 0.0 if app.is_muted else float(app.volume_scale.get_value()))}
        )
    except Exception as e:
        print("toggle_mute:", e, file=sys.stderr)

def _update_mute_button(app):
    try:
        app._fs_sync_volume_ui()
    except Exception:
        pass
    if not hasattr(app, "mute_button") or app.mute_button is None:
        return
    if app.is_muted:
        app.mute_button.set_label("⌀")
        app.mute_button.set_tooltip_text(app.tr("Son activé") + " (M)")
    else:
        app.mute_button.set_label("♪")
        app.mute_button.set_tooltip_text(app.tr("Muet") + " (M)")

