# -*- coding: utf-8 -*-
"""Crossfade (fondu de volume) pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import math
import time

import gi
for _ns, _ver in (("GLib", "2.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import GLib


CROSSFADE_MAX_S = None
is_stream = None

_MAIN_NAMES = (
    "CROSSFADE_MAX_S",
    "is_stream",
)


def bind(ns):
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


def set_crossfade_seconds(app, seconds):
    try:
        seconds = float(seconds)
    except Exception:
        seconds = 0.0
    seconds = max(0.0, min(CROSSFADE_MAX_S or 12.0, seconds))
    app.crossfade_seconds = seconds
    if seconds < 0.15:
        try:
            _fade_cancel(app)
        except Exception:
            pass
    try:
        app.save_state()
    except Exception:
        pass
    try:
        if seconds <= 0.01:
            app.status_label.set_text(app.tr("Crossfade désactivé"))
        else:
            app.status_label.set_text(
                app.tr("Crossfade") + " : %.1f s" % seconds
            )
    except Exception:
        pass


def _apply_current_volume(app):
    try:
        if getattr(app, "is_muted", False):
            app._set_playback_volume(0.0)
        else:
            app._set_playback_volume(app.volume_scale.get_value())
    except Exception:
        pass


def _crossfade_half(app):
    try:
        cf = float(getattr(app, "crossfade_seconds", 0.0) or 0.0)
    except Exception:
        cf = 0.0
    return cf / 2.0 if cf >= 0.15 else 0.0


def _fade_cancel(app):
    tid = getattr(app, "_fade_in_tid", 0) or 0
    if tid:
        try:
            GLib.source_remove(tid)
        except Exception:
            pass
        app._fade_in_tid = 0
    app._fade_out_active = False
    was = float(getattr(app, "_fade_gain", 1.0))
    app._fade_gain = 1.0
    if abs(was - 1.0) > 0.0005:
        _apply_current_volume(app)


def _fade_in_start(app):
    half = _crossfade_half(app)
    path = getattr(app, "current_path", None)
    if (
        half <= 0.0
        or not path
        or is_stream(path)
        or bool(getattr(app, "current_is_video", False))
    ):
        _fade_cancel(app)
        return
    tid = getattr(app, "_fade_in_tid", 0) or 0
    if tid:
        try:
            GLib.source_remove(tid)
        except Exception:
            pass
        app._fade_in_tid = 0
    app._fade_out_active = False
    app._fade_gain = 0.0
    _apply_current_volume(app)
    t0 = time.monotonic()
    gen = app._playback_generation
    state = {"id": 0}

    def _tick():
        if (
            gen != app._playback_generation
            or getattr(app, "_app_closing", False)
        ):
            return False
        frac = (time.monotonic() - t0) / half
        if frac >= 1.0 or not app.is_playing:
            app._fade_gain = 1.0
            _apply_current_volume(app)
            if app._fade_in_tid == state["id"]:
                app._fade_in_tid = 0
            return False
        app._fade_gain = math.sin(max(0.0, frac) * math.pi / 2.0)
        _apply_current_volume(app)
        return True

    state["id"] = app._fade_in_tid = GLib.timeout_add(40, _tick)


def _crossfade_update_out(app, position):
    half = _crossfade_half(app)
    path = getattr(app, "current_path", None)
    try:
        dur = float(getattr(app, "current_duration", 0) or 0)
    except Exception:
        dur = 0.0
    if (
        half > 0.0
        and path
        and dur > (2.0 * half + 1.0)
        and not is_stream(path)
        and not bool(getattr(app, "current_is_video", False))
    ):
        remaining = dur - float(position)
        if remaining < half:
            frac = max(0.0, min(1.0, remaining / half))
            gain = math.sin(frac * math.pi / 2.0)
            app._fade_out_active = True
            if abs(gain - float(getattr(app, "_fade_gain", 1.0))) > 0.004:
                app._fade_gain = gain
                _apply_current_volume(app)
            return
    if getattr(app, "_fade_out_active", False):
        app._fade_out_active = False
        if not (getattr(app, "_fade_in_tid", 0) or 0):
            app._fade_gain = 1.0
            _apply_current_volume(app)


def _auto_next_with_fade(app):
    app._fade_in_pending = bool(_crossfade_half(app) > 0.0)
    try:
        app.next(auto=True)
    finally:
        if getattr(app, "_fade_in_pending", False):
            app._fade_in_pending = False
            _fade_cancel(app)


def _transition_tick(app, position_seconds):
    try:
        app._gapless_refresh_next()
    except Exception:
        pass
    _crossfade_update_out(app, position_seconds)
