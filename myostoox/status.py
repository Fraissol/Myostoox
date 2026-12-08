# -*- coding: utf-8 -*-
"""Mise à jour du titre et de la position pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys
import time

import gi
for _ns, _ver in (("Gst", "1.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst, GLib


is_stream = None
is_cdda = None
format_time = None
get_cdda_track_number = None

_MAIN_NAMES = (
    "is_stream",
    "is_cdda",
    "format_time",
    "get_cdda_track_number",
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


def update_information(app, filename):
    gen = int(getattr(app, "_info_generation", 0))
    def _after_info():
        try: app._update_mini_title()
        except Exception: pass
        return False
    GLib.idle_add(_after_info)
    if is_stream(filename):
        radio_name = app.current_radio_name or app.find_radio_name(filename)
        tv_name = app.current_tv_name or app.find_tv_name(filename)
        if tv_name:
            app.bottom_title.set_text(tv_name)
            if app.icy_title:
                if app.icy_artist:
                    app.bottom_artist.set_text(
                        f"{app.icy_artist} – {app.icy_title}"
                    )
                else:
                    app.bottom_artist.set_text(app.icy_title)
            else:
                app.bottom_artist.set_text(app.tr("En direct"))
            app.bottom_album.set_text(app.tr("TV"))
        elif radio_name:
            app.bottom_title.set_text(radio_name)
            if app.icy_title:
                if app.icy_artist:
                    app.bottom_artist.set_text(f"{app.icy_artist} – {app.icy_title}")
                else:
                    app.bottom_artist.set_text(app.icy_title)
            else:
                app.bottom_artist.set_text(app.tr("En direct"))
            app.bottom_album.set_text(app.tr("Radio"))
        else:
            display = filename
            if len(display) > 70:
                display = display[:67] + "…"
            app.bottom_title.set_text(display)
            if app.icy_title:
                if app.icy_artist:
                    app.bottom_artist.set_text(f"{app.icy_artist} – {app.icy_title}")
                else:
                    app.bottom_artist.set_text(app.icy_title)
            else:
                app.bottom_artist.set_text(app.tr("Flux en direct"))
            app.bottom_album.set_text("")
        if gen == int(getattr(app, "_info_generation", 0)):
            app.set_default_cover()
        if filename == app.current_path and app.is_playing and not app.is_paused:
            try:
                app._notify_track_change(
                    app.bottom_title.get_text(),
                    app.bottom_artist.get_text(),
                    app.bottom_album.get_text(),
                )
            except Exception: pass
        try: app._update_nano_tooltip()
        except Exception: pass
        return
    try:
        cache = getattr(app, "_cover_pixbuf_cache", None) or {}
        if filename in cache and gen == int(getattr(app, "_info_generation", 0)):
            app.cover.set_from_pixbuf(cache[filename])
    except Exception: pass
    title, artist, album, year, duration, cover, technical = \
        app.get_metadata(filename, load_cover=True)
    if gen != int(getattr(app, "_info_generation", 0)): return
    if is_cdda(filename):
        track = get_cdda_track_number(filename) or 0
        title = app.tr("Piste ") + f"{track:02d}"
        artist = app.tr("CD Audio")
        album = app.tr("CD Audio")
    app.bottom_title.set_text(title)
    app.bottom_artist.set_text(artist)
    if album and year:
        app.bottom_album.set_text(f"{album} • {year}")
    else:
        app.bottom_album.set_text(album or year)
    if filename == app.current_path and app.is_playing and not app.is_paused:
        try: app._notify_track_change(title, artist, album)
        except Exception: pass
    if cover:
        app.set_cover(cover, for_path=filename)
    else:
        app.set_default_cover()
    try: app._update_nano_tooltip()
    except Exception: pass

def update_position(app):
    if getattr(app, "_app_closing", False): return False
    if not app.is_playing: return True
    paused_display_only = bool(app.is_paused) and not (
        getattr(app, "lyrics_mode", False)
        and getattr(app, "lyrics_data", None)
        and app.lyrics_data.get("timed")
    )
    if paused_display_only:
        # Ne rien faire de coûteux, mais garder le timer (fenêtre + OSD) juste.
        try:
            if getattr(app, "_seek_pending_target", None) is not None:
                return True
            if getattr(app, "user_seeking", False):
                return True
            ok, position = app._active_pipeline().query_position(Gst.Format.TIME)
            if ok and position >= 0:
                position_seconds = position / Gst.SECOND
                app._last_known_position = position_seconds
                display_position = position_seconds
                if app.current_duration > 0:
                    value = min(max(0.0, display_position), app.current_duration)
                    app._updating_position_scale = True
                    try:
                        app.position_scale.set_value(value)
                    finally:
                        app._updating_position_scale = False
                    app.time_label.set_text(
                        f"{format_time(display_position)} • {format_time(app.current_duration)}"
                    )
                else:
                    app.time_label.set_text(format_time(display_position))
            try:
                app._sync_fs_transport_ui()
            except Exception:
                pass
        except Exception:
            pass
        return True
    if getattr(app, "_seek_pending_target", None) is not None:
        return True
    try:
        ok, position = app._active_pipeline().query_position(Gst.Format.TIME)
        if not ok or position < 0:
            app._try_update_duration()
            return True
        position_seconds = position / Gst.SECOND
        guard = getattr(app, "_seek_guard", None)
        if guard is not None:
            try:
                g_target, g_until, g_t0 = guard
                now_m = time.monotonic()
                if now_m >= g_until:
                    app._seek_guard = None
                elif (g_target - 1.0) <= position_seconds <= (
                    g_target + (now_m - g_t0) * 2.0 + 2.0
                ):
                    app._seek_guard = None   # le seek a bien abouti
                else:
                    return True               # position périmée / aberrante
            except Exception:
                app._seek_guard = None
        if getattr(app, "_gapless_pending", None):
            try: app._gapless_check_transition(position_seconds)
            except Exception as exc: print("gapless:", exc, file=sys.stderr)
        if not app._seek_in_progress:
            if position_seconds > 0.05 or app._last_known_position <= 0.05:
                app._last_known_position = position_seconds
            try:
                if app.is_playing and not app.is_paused:
                    app._resume_save_current(force=False)
            except Exception:
                pass
        if getattr(app, "lyrics_mode", False) and getattr(app, "lyrics_data", None):
            try:
                app._update_lyrics_index(app._last_known_position)
                if not app.lyrics_data.get("timed") and app.video_area is not None:
                    app.video_area.queue_draw()
            except Exception: pass
        app._try_update_duration()
        try: app._transition_tick(position_seconds)
        except Exception as exc: print("transition:", exc, file=sys.stderr)
        try: app._playlist_countdown_tick()
        except Exception: pass
        display_position = app._last_known_position
        if not app.user_seeking and app.current_duration > 0:
            value = min(max(0.0, display_position), app.current_duration)
            app._updating_position_scale = True
            try:
                app.position_scale.set_value(value)
            finally:
                app._updating_position_scale = False
        if app.user_seeking:
            pass
        elif app.current_duration <= 0 and is_stream(app.current_path):
            app.time_label.set_text(f"{format_time(display_position)} • ∞")
        else:
            app.time_label.set_text(
                f"{format_time(display_position)} • {format_time(app.current_duration)}"
            )
        app._sync_fs_transport_ui()
        try:
            app._scrobble_maybe_submit(
                getattr(app, "current_path", None),
                display_position,
                getattr(app, "current_duration", 0) or 0,
            )
        except Exception: pass
    except Exception: pass
    return True

