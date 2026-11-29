# -*- coding: utf-8 -*-
"""Vitesse de lecture pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import gi
for _ns, _ver in (("Gst", "1.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst


PLAYBACK_RATES = None
is_stream = None
is_video_file = None
is_dvd = None
is_bluray = None

_MAIN_NAMES = (
    "PLAYBACK_RATES",
    "is_stream",
    "is_video_file",
    "is_dvd",
    "is_bluray",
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


def _is_speed_media(app, path=None):
    path = path if path is not None else getattr(app, "current_path", None)
    if not isinstance(path, str) or not path:
        return False
    try:
        if is_stream(path):
            return False
    except Exception:
        pass
    try:
        if is_video_file(path) or is_dvd(path) or is_bluray(path):
            return True
    except Exception:
        pass
    return False


def _seek_with_rate(app, pipe, flags, ns):
    rate = 1.0
    try:
        if app._is_speed_media():
            rate = float(getattr(app, "playback_rate", 1.0) or 1.0)
    except Exception:
        rate = 1.0
    if rate <= 0.01:
        rate = 1.0
    return bool(
        pipe.seek(
            rate,
            Gst.Format.TIME,
            flags,
            Gst.SeekType.SET,
            int(ns),
            Gst.SeekType.NONE,
            -1,
        )
    )


def _apply_playback_rate_idle(app):
    try:
        app._apply_playback_rate()
    except Exception as e:
        import sys
        print("playback rate idle:", e, file=sys.stderr)
    return False


def _apply_playback_rate(app):
    rate = float(getattr(app, "playback_rate", 1.0) or 1.0)
    if rate <= 0.01:
        rate = 1.0
        app.playback_rate = rate
    pipe = None
    try:
        pipe = app._active_pipeline()
    except Exception:
        pipe = None
    if pipe is None:
        return False
    pos_ns = 0
    try:
        ok, pos = pipe.query_position(Gst.Format.TIME)
        if ok and pos is not None and pos >= 0:
            pos_ns = int(pos)
        else:
            pos_ns = int(float(getattr(app, "_last_known_position", 0.0) or 0.0) * Gst.SECOND)
    except Exception:
        try:
            pos_ns = int(float(getattr(app, "_last_known_position", 0.0) or 0.0) * Gst.SECOND)
        except Exception:
            pos_ns = 0
    flags = Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE
    try:
        success = bool(
            pipe.seek(
                rate,
                Gst.Format.TIME,
                flags,
                Gst.SeekType.SET,
                int(pos_ns),
                Gst.SeekType.NONE,
                -1,
            )
        )
    except Exception as e:
        import sys
        print("playback rate seek:", e, file=sys.stderr)
        success = False
    if success and app.is_playing and not app.is_paused:
        try:
            pipe.set_state(Gst.State.PLAYING)
        except Exception:
            pass
    return success


def set_playback_rate(app, rate):
    try:
        rate = float(rate)
    except Exception:
        rate = 1.0
    allowed = PLAYBACK_RATES
    rate = min(allowed, key=lambda x: abs(x - rate))
    app.playback_rate = rate
    if app._is_speed_media():
        try:
            app._apply_playback_rate()
        except Exception as e:
            import sys
            print("set_playback_rate:", e, file=sys.stderr)
    try:
        app.status_label.set_text(
            app.tr("Vitesse") + " : " + ("x " + ("%.2f" % rate).rstrip("0").rstrip("."))
        )
    except Exception:
        pass
    try:
        app.save_state()
    except Exception:
        pass
