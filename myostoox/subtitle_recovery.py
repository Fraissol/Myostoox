# -*- coding: utf-8 -*-
"""Récupération après erreur de sous-titres pour Myostoox.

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


path_to_uri = None

_MAIN_NAMES = (
    "path_to_uri",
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


def _is_subtitle_error_source(app, src):
    """True si l'erreur vient d'un parseur / d'une branche de sous-titres
    (et pas du décodage vidéo ou audio)."""
    obj = src
    for depth in range(6):
        if obj is None: break
        try: name = (obj.get_name() or "").lower()
        except Exception: name = ""
        if "suburi" in name:
            return True
        if depth == 0:
            try:
                fac = obj.get_factory()
                fname = (fac.get_name() if fac is not None else "").lower()
            except Exception:
                fname = ""
            for key in app._SUB_ERROR_KEYS:
                if key in name or key == fname:
                    return True
        try: obj = obj.get_parent()
        except Exception: break
    return False

def _handle_subtitle_error(app, error, debug=None):
    print("Sous-titres (erreur non fatale) :", error, file=sys.stderr)
    if debug:
        print("Sous-titres debug:", debug, file=sys.stderr)
    if getattr(app, "_sub_recover_pending", False):
        return
    app._sub_recover_pending = True
    GLib.idle_add(app._recover_after_subtitle_error, app._playback_generation)

def _recover_after_subtitle_error(app, gen):
    app._sub_recover_pending = False
    if gen != app._playback_generation or getattr(app, "_app_closing", False):
        return False
    try:
        if app._custom_pipeline is not None:
            app._unlink_custom_text_sink()
            app._active_external_sub_path = None
            ov = getattr(app, "_custom_sub_overlay", None)
            if ov is not None:
                try: ov.set_property("silent", True)
                except Exception: pass
            app._custom_subtitle_index = -1
        else:
            app._recover_playbin_without_subtitles()
        app.current_subtitle_index = -1
        app.status_label.set_text(app.tr("Sous-titre illisible"))
    except Exception as exc:
        print("recover subtitle error:", exc, file=sys.stderr)
    return False

def _recover_playbin_without_subtitles(app):
    """Relance playbin au même endroit, sans sous-titre externe."""
    path = getattr(app, "current_path", None)
    if not path: return
    pos = float(getattr(app, "_last_known_position", 0.0) or 0.0)
    was_paused = bool(app.is_paused)
    app.player.set_state(Gst.State.READY)
    app.player.get_state(int(2 * Gst.SECOND))
    app._clear_external_suburi()
    try: app.player.set_property("current-text", -1)
    except Exception: pass
    app.player.set_property("uri", path_to_uri(path))
    app.player.set_state(Gst.State.PAUSED)
    app.player.get_state(int(3 * Gst.SECOND))
    if pos > 0.5:
        try:
            app.player.seek_simple(
                Gst.Format.TIME,
                Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                int(pos * Gst.SECOND),
            )
        except Exception: pass
    app.is_playing = True
    if was_paused:
        app.is_paused = True
        try: app.play_button.set_label("▶")
        except Exception: pass
    else:
        app.player.set_state(Gst.State.PLAYING)
        app.is_paused = False
        try: app.play_button.set_label("❚❚")
        except Exception: pass
        try:
            if (
                abs(float(getattr(app, "playback_rate", 1.0) or 1.0) - 1.0) > 0.001
                and app._is_speed_media(path)
            ):
                GLib.timeout_add(350, app._apply_playback_rate_idle)
        except Exception: pass

def _replay_keeping_state(app, path):
    """Relance path (replis HW→SW / HDR) sans perdre position, audio, ST."""
    pend = getattr(app, "_seek_pending_target", None)
    pos = float(pend if pend is not None else (app._last_known_position or 0.0))
    snap = None
    try:
        snap = app._resume_track_snapshot()
    except Exception:
        snap = None
    audio = -1
    if isinstance(snap, dict):
        try:
            audio = int(snap.get("audio", -1))
        except Exception:
            audio = -1
    if audio >= 0:
        app._preferred_custom_audio_index = audio
        app._keep_preferred_audio_once = True
    try:
        app.play_file(path, resume=False)
    except Exception:
        app._keep_preferred_audio_once = False
        raise
    if getattr(app, "current_path", None) != path:
        return
    if isinstance(snap, dict) and not snap.get("sub_off", True):
        try:
            app._resume_store_pending_tracks(snap)
            app._resume_schedule_tracks()
        except Exception as e:
            print("replay tracks:", e, file=sys.stderr)
    if pos > 1.0:
        try:
            app._resume_schedule_seek(pos)
        except Exception as e:
            print("replay seek:", e, file=sys.stderr)

