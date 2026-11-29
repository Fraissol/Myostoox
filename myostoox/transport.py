# -*- coding: utf-8 -*-
"""Transport de lecture et enchaînement gapless pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys
import time
import random

import gi
for _ns, _ver in (("Gst", "1.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst, GLib


is_pure_audio_file = None
is_cdda = None
format_time = None
get_cdda_track_number = None
path_to_uri = None

_MAIN_NAMES = (
    "is_pure_audio_file",
    "is_cdda",
    "format_time",
    "get_cdda_track_number",
    "path_to_uri",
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


def _gapless_cancel(app):
    app._gapless_pending = None
    app._gapless_next = None
    app._gapless_next_for = None


def _gapless_peek_next(app):
    cur = getattr(app, "current_path", None)
    if not cur or getattr(app, "_custom_pipeline", None) is not None:
        return None
    if getattr(app, "sleep_end_of_track", False):
        return None
    if bool(getattr(app, "current_is_video", False)) or not is_pure_audio_file(cur):
        return None
    paths = app.get_paths()
    if not paths or cur not in paths:
        return None
    # Répéter morceau est prioritaire sur Lire ensuite.
    if getattr(app, "repeat_track_path", None):
        rt = app.repeat_track_path
        def _norm(p):
            if not isinstance(p, str): return p
            if p.startswith(("http://", "https://", "cdda://", "dvd://", "bluray://")): return p
            try: return os.path.abspath(p)
            except Exception: return p
        rt_n = _norm(rt)
        cur_n = _norm(cur) if cur else None
        in_paths = rt in paths or any(_norm(x) == rt_n for x in paths)
        if in_paths or rt_n == cur_n:
            # Ne pas précharger le même URI : laisser EOS relancer le morceau.
            if rt == cur or rt_n == cur_n:
                return None
            cand = rt
    else:
        q = getattr(app, "play_next_queue", None) or []
        if q:
            cand = q[0] if q[0] in paths else None
        elif app.shuffle_mode and len(paths) > 1:
            avail = set(p for p in paths if p != cur)
            sq = [p for p in app.shuffle_queue if p in avail]
            if not sq:
                sq = [p for p in paths if p != cur]
                random.shuffle(sq)
            app.shuffle_queue = sq
            cand = sq[0]
        else:
            idx = paths.index(cur) + 1
            if idx >= len(paths):
                if not app.repeat_mode:
                    return None
                idx = 0
            cand = paths[idx]
    if not cand or not is_pure_audio_file(cand):
        return None
    return cand


def _gapless_refresh_next(app):
    if not getattr(app, "gapless_enabled", False):
        app._gapless_next = None
        app._gapless_next_for = None
        return
    pending = getattr(app, "_gapless_pending", None)
    if pending:
        try:
            if app.player.get_property("uri") != path_to_uri(pending):
                app._gapless_pending = None
            else:
                return
        except Exception:
            return
    cur = getattr(app, "current_path", None)
    now = time.monotonic()
    if (
        cur == getattr(app, "_gapless_next_for", None)
        and (now - float(getattr(app, "_gapless_refresh_t", 0.0))) < 1.0
    ):
        return
    app._gapless_refresh_t = now
    try:
        nxt = app._gapless_peek_next()
    except Exception as exc:
        print("gapless peek:", exc, file=sys.stderr)
        nxt = None
    app._gapless_next = nxt
    app._gapless_next_for = cur


def _gapless_check_transition(app, position_seconds):
    """Détecte le passage effectif à la piste suivante (retour de la position à ~0)."""
    pending = getattr(app, "_gapless_pending", None)
    if not pending or app._seek_in_progress:
        return False
    last = float(getattr(app, "_last_known_position", 0.0) or 0.0)
    if position_seconds + 1.0 >= last:
        return False
    try:
        same = (app.player.get_property("uri") == path_to_uri(pending))
    except Exception:
        same = False
    if not same:
        app._gapless_pending = None
        return False
    return app._gapless_commit()


def _gapless_commit(app):
    path = getattr(app, "_gapless_pending", None)
    app._gapless_pending = None
    app._gapless_next = None
    app._gapless_next_for = None
    if not path:
        return False
    try:
        q = getattr(app, "play_next_queue", None)
        if q and q[0] == path:
            q.pop(0)
        sq = getattr(app, "shuffle_queue", None)
        if sq and sq[0] == path:
            sq.pop(0)
    except Exception: pass
    app._playback_generation += 1
    try: app._cancel_seek_release_timeout()
    except Exception: pass
    app._seek_in_progress = False
    app._pending_seek_delta = 0.0
    app.current_path = path
    app.current_is_cdda = False
    app.icy_title = ""
    app.icy_artist = ""
    app.current_radio_name = None
    app.current_tv_name = None
    app.current_duration = 0
    try: app._refresh_playlist_current_style()
    except Exception: pass
    try:
        _t, _a, _al, _y, meta_duration, _c, _tech = app.get_metadata(
            path, load_cover=False
        )
        if meta_duration and float(meta_duration) > 0:
            app.current_duration = float(meta_duration)
            app.position_scale.set_range(0, app.current_duration)
        else:
            app.position_scale.set_range(0, 1)
    except Exception:
        try: app.position_scale.set_range(0, 1)
        except Exception: pass
    app._updating_position_scale = True
    try:
        app.position_scale.set_value(0)
    except Exception: pass
    finally:
        app._updating_position_scale = False
    app._last_known_position = 0.0
    try:
        app.time_label.set_text(
            "0:00 • " + format_time(app.current_duration)
        )
    except Exception: pass
    try: app.reset_spectrum()
    except Exception: pass
    try: app._clear_chapters()
    except Exception: pass
    try: app._scrobble_on_track_start(path)
    except Exception: pass
    try: app._refresh_lyrics_for_current()
    except Exception: pass
    try: app._announce_track_change(path)
    except Exception: pass
    try: app._push_recent_file(path)
    except Exception: pass
    try: app.update_information(path)
    except Exception: pass
    try: app.select_filename(path)
    except Exception: pass
    try: app._mpris_notify_playback()
    except Exception: pass
    try:
        app.status_label.set_text(app.tr("Lecture"))
    except Exception: pass
    if app._crossfade_half() > 0.0:
        try: app._fade_in_start()
        except Exception as exc: print("fade in:", exc, file=sys.stderr)
    return True

def next(app, *args, auto=False):
    paths = app.get_paths()
    if not paths:
        return
    # PRIORITÉ ABSOLUE : répétition du morceau courant
    if auto and getattr(app, "repeat_track_path", None):
        rt = app.repeat_track_path
        cur = getattr(app, "current_path", None)
        def _norm(p):
            if not isinstance(p, str):
                return p
            if p.startswith(("http://", "https://", "cdda://",
                             "dvd://", "bluray://")):
                return p
            try:
                return os.path.abspath(p)
            except Exception:
                return p
        if _norm(rt) == _norm(cur):
            try:
                app._gapless_cancel()
            except Exception:
                pass
            app.play_file(cur, resume=False)
            return
        if rt in paths or _norm(rt) in [_norm(p) for p in paths]:
            try:
                app._gapless_cancel()
            except Exception:
                pass
            app.play_file(rt, resume=False)
            return
    # Ensuite seulement : file Lire ensuite
    try:
        if app._next_with_play_next_queue(auto=auto):
            return
    except Exception:
        pass
    if app.current_path not in paths:
        next_path = paths[0]
    elif app.shuffle_mode and len(paths) > 1:
        available = [path for path in paths if path != app.current_path]
        app.shuffle_queue = [
            path for path in app.shuffle_queue
            if path in available
        ]
        if not app.shuffle_queue:
            if app.repeat_mode:
                app.shuffle_queue = available[:]
                random.shuffle(app.shuffle_queue)
            else:
                app.stop()
                app.status_label.set_text(app.tr("Fin de la playlist"))
                return
        next_path = app.shuffle_queue.pop(0)
    else:
        index = paths.index(app.current_path)
        next_index = index + 1
        if next_index >= len(paths):
            if app.repeat_mode:
                next_index = 0
            else:
                app.stop()
                app.status_label.set_text(app.tr("Fin de la playlist"))
                return
        next_path = paths[next_index]
    if (app.current_is_cdda
            and is_cdda(next_path)
            and app.current_path.startswith("cdda://")
            and next_path.startswith("cdda://")):
        track = get_cdda_track_number(next_path)
        if track is not None and app.seek_to_cdda_track(track):
            app.current_path = next_path
            app.current_duration = 0
            app.reset_spectrum()
            app.update_information(next_path)
            app.select_filename(next_path)
            app.status_label.set_text(app.tr("Lecture"))
            return
    app.play_file(next_path, resume=not auto)


def previous(app, *args):
    paths = app.get_paths()
    if not paths: return
    if app.current_path not in paths:
        app.play_file(paths[0])
        return
    index = paths.index(app.current_path)
    previous_index = index - 1
    if previous_index < 0:
        previous_index = len(paths) - 1
    prev_path = paths[previous_index]
    if (app.current_is_cdda
            and is_cdda(prev_path)
            and app.current_path.startswith("cdda://")
            and prev_path.startswith("cdda://")):
        track = get_cdda_track_number(prev_path)
        if track is not None and app.seek_to_cdda_track(track):
            app.current_path = prev_path
            app.current_duration = 0
            app.reset_spectrum()
            app.update_information(prev_path)
            app.select_filename(prev_path)
            app.status_label.set_text(app.tr("Lecture"))
            return
    app.play_file(prev_path)


def toggle_play(app, *args):
    path = getattr(app, "current_path", None)
    if path and (
        bool(getattr(app, "is_playing", False))
        or bool(getattr(app, "is_paused", False))
    ):
        app.toggle_pause()
        return
    if path and (
        bool(getattr(app, "playlist_only_mode", False))
        or bool(getattr(app, "hide_playlist_mode", False))
    ):
        app.toggle_pause()
        return
    selection = app.tree.get_selection()
    model, paths = selection.get_selected_rows()
    selected_path = None
    if paths:
        try:
            cursor_path, _ = app.tree.get_cursor()
        except Exception:
            cursor_path = None
        pth = cursor_path if cursor_path is not None else paths[0]
        try:
            iterator = model.get_iter(pth)
            if iterator is not None:
                selected_path = model[iterator][app.COL_PATH]
        except Exception:
            selected_path = None
    if selected_path is not None:
        app.play_file(selected_path)
        return
    if path is not None:
        app.toggle_pause()
        return
    iterator = app.playlist.get_iter_first()
    if iterator is not None:
        app.play_file(app.playlist[iterator][app.COL_PATH])


