# -*- coding: utf-8 -*-
"""Restauration de session (préchargement en pause) pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys

import gi
for _ns, _ver in (("Gst", "1.0"), ("GLib", "2.0"), ("Gtk", "3.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst, GLib, Gtk


is_cdda = None
is_stream = None
is_dvd = None
is_bluray = None
is_video_file = None

_MAIN_NAMES = (
    "is_cdda",
    "is_stream",
    "is_dvd",
    "is_bluray",
    "is_video_file",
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


def cancel_pending_session_restore(app):
    app._pending_restore_path = None
    app._restore_handle_tries = 0

def _deferred_restore_paused(app):
    path = getattr(app, "_pending_restore_path", None)
    if not path: return False
    try:
        if not app.get_realized(): return True
        if not app.get_window(): return True
    except Exception: pass
    try:
        if (
            is_video_file(path)
            or is_dvd(path)
            or is_bluray(path)
        ):
            try: app.show_video_area(True)
            except Exception: pass
            try: app._ensure_video_sink()
            except Exception: pass
            try:
                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
            except Exception: pass
            try:
                app._cache_video_window_handle()
                app._apply_video_overlay_handle()
            except Exception: pass
            if not getattr(app, "_video_window_handle", None):
                if not hasattr(app, "_restore_handle_tries"):
                    app._restore_handle_tries = 0
                app._restore_handle_tries += 1
                if app._restore_handle_tries < 25:
                    return True
    except Exception: pass
    app._pending_restore_path = None
    app._restore_handle_tries = 0
    try:
        if app._should_use_custom_pipeline(path):
            # Pas de préchargement playbin : Lecture relancera via play_file
            app.select_filename(path)
            app.update_information(path)
            return False
    except Exception: pass
    try:
        app.load_file_paused(path)
    except Exception as e:
        print("restauration différée:", e, file=sys.stderr)
    return False

def load_file_paused(app, filename):
    """Restauration de session : précharge en pause avec sink vidéo réel."""
    if not filename:
        return
    try:
        if is_cdda(filename) or is_stream(filename) or is_dvd(filename) or is_bluray(filename):
            uri = filename
        else:
            if not os.path.isfile(filename):
                return
            uri = GLib.filename_to_uri(os.path.abspath(filename), None)
        app._playback_generation += 1
        gen = app._playback_generation
        try:
            app._destroy_custom_pipeline()
        except Exception:
            pass
        try:
            app.player.set_state(Gst.State.NULL)
            app.player.get_state(100 * Gst.MSECOND)
        except Exception:
            pass
        if gen != app._playback_generation:
            return
        app.current_path = filename
        app.current_duration = 0
        app.current_is_cdda = is_cdda(filename)
        app.icy_title = ""
        app.icy_artist = ""
        if is_stream(filename):
            app.current_radio_name = app.find_radio_name(filename)
            if not getattr(app, "current_tv_name", None):
                app.current_tv_name = app.find_tv_name(filename)
        else:
            app.current_radio_name = None
            app.current_tv_name = None
        try:
            app.position_scale.set_range(0, 1)
            app.position_scale.set_value(0)
        except Exception:
            pass
        app._last_known_position = 0.0
        app._pending_seek_delta = 0.0
        app._seek_in_progress = False
        try:
            app.reset_spectrum()
        except Exception:
            pass
        is_vid = bool(
            is_video_file(filename)
            or is_dvd(filename)
            or is_bluray(filename)
        )
        if is_vid:
            try:
                app.show_video_area(True)
            except Exception:
                pass
            try:
                info = app._probe_video_info(filename)
                app._current_video_hdr = bool(info and info.get("hdr"))
                app._configure_playbin_buffers(audio_only=False)
            except Exception:
                app._current_video_hdr = False
            try:
                app._ensure_video_sink()
            except Exception as e:
                print("restore ensure sink:", e, file=sys.stderr)
            try:
                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
            except Exception:
                pass
            try:
                app._cache_video_window_handle()
                app._apply_video_overlay_handle()
            except Exception:
                pass
        else:
            try:
                app.show_video_area(False)
            except Exception:
                pass
            try:
                app._release_real_video_sink()
            except Exception:
                pass
        try:
            app.rebuild_audio_filter(force=True, restart=False)
        except Exception:
            pass
        try:
            app.set_subtitles_enabled(app.subtitles_enabled)
        except Exception:
            pass
        app.subtitle_tracks = []
        app.current_subtitle_index = -1
        app.audio_tracks = []
        app.current_audio_index = -1
        try:
            app._prepare_external_subtitles_for(filename)
        except Exception:
            pass
        try:
            app._register_external_subtitle_tracks()
        except Exception:
            pass
        try:
            app.player.set_property("current-text", -1)
        except Exception:
            pass
        if not is_vid:
            try:
                app._refresh_lyrics_for_current()
            except Exception as e:
                print("restore lyrics:", e, file=sys.stderr)
        try:
            app.player.set_property("uri", uri)
        except Exception as e:
            print("restore uri:", e, file=sys.stderr)
            return
        if is_vid:
            try:
                app._ensure_video_sink()
                app._apply_video_overlay_handle()
            except Exception:
                pass
        try:
            ret = app.player.set_state(Gst.State.PAUSED)
        except Exception as e:
            print("restore PAUSED:", e, file=sys.stderr)
            ret = Gst.StateChangeReturn.FAILURE
        if ret == Gst.StateChangeReturn.FAILURE:
            try:
                app.status_label.set_text(app.tr("Impossible de restaurer la session"))
            except Exception:
                pass
            app.is_playing = False
            app.is_paused = False
            return
        app.is_playing = True
        app.is_paused = True
        try:
            app.play_button.set_label("▶")
        except Exception:
            pass
        try:
            app.status_label.set_text(app.tr("Session restaurée (en pause)"))
        except Exception:
            pass
        def _after_preroll():
            if gen != app._playback_generation:
                return False
            if getattr(app, "current_path", None) != filename:
                return False
            try:
                app._try_update_duration()
            except Exception:
                pass
            if is_vid:
                try:
                    app._cache_video_window_handle()
                    app._apply_video_overlay_handle()
                    app._nudge_video_redraw()
                except Exception:
                    pass
            try:
                rate = float(getattr(app, "playback_rate", 1.0) or 1.0)
                if abs(rate - 1.0) > 0.001 and app._is_speed_media(filename):
                    app._apply_playback_rate()
            except Exception:
                pass
            return False
        try:
            GLib.timeout_add(400, _after_preroll)
        except Exception:
            _after_preroll()
        try:
            app.update_information(filename)
        except Exception:
            pass
        try:
            app.select_filename(filename)
        except Exception:
            pass
        try:
            app._update_pitch_menu_sensitivity()
            app._update_colorimetry_menu_sensitivity()
        except Exception:
            pass
    except Exception as e:
        try:
            app.status_label.set_text(app.tr("Erreur : ") + str(e))
        except Exception:
            pass
        print("Erreur restauration de session:", e, file=sys.stderr)
        app.is_playing = False
        app.is_paused = False

