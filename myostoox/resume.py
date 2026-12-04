# -*- coding: utf-8 -*-
"""Reprise de lecture pour Myostoox (position, pistes audio/sous-titres).

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les constantes du module principal sont injectées par bind(globals()).
"""

import os
import sys
import shutil
import json
import time

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gst", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import GLib, Gst


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
RESUME_FILE = None
RESUME_MIN_POS_S = None
RESUME_END_MARGIN_S = None
RESUME_MAX_ENTRIES = None
RESUME_SAVE_INTERVAL_S = None
RESUME_SEEK_MAX_TRIES = None
is_special_source = None
is_stream = None
is_video_file = None
atomic_write_json = None
format_time = None

_MAIN_NAMES = (
    "RESUME_FILE",
    "RESUME_MIN_POS_S",
    "RESUME_END_MARGIN_S",
    "RESUME_MAX_ENTRIES",
    "RESUME_SAVE_INTERVAL_S",
    "RESUME_SEEK_MAX_TRIES",
    "is_special_source",
    "is_stream",
    "is_video_file",
    "atomic_write_json",
    "format_time",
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


def _resume_path_key(app, path):
    if not isinstance(path, str) or not path:
        return None
    if is_special_source(path) or is_stream(path):
        return None
    try:
        if not os.path.isfile(path):
            return None
        return os.path.abspath(path)
    except Exception:
        return None


def _resume_load_map(app):
    app._resume_map = {}
    try:
        if not os.path.isfile(RESUME_FILE):
            return
        with open(RESUME_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            return
        clean = {}
        for k, v in data.items():
            if not isinstance(k, str) or not isinstance(v, dict):
                continue
            try:
                pos = float(v.get("pos", 0))
                dur = float(v.get("dur", 0) or 0)
            except Exception:
                continue
            if pos < RESUME_MIN_POS_S:
                continue
            entry = {"pos": pos, "dur": max(0.0, dur)}
            for fld in ("audio", "sub_off", "sub_kind", "sub_index", "sub_path", "ts"):
                if fld in v:
                    entry[fld] = v[fld]
            clean[k] = entry
        app._resume_map = clean
    except Exception as e:
        print("resume load:", e, file=sys.stderr)
        app._resume_map = {}


def _resume_write_map(app):
    try:
        data = app._resume_map if isinstance(app._resume_map, dict) else {}
        if len(data) > RESUME_MAX_ENTRIES:
            items = list(data.items())
            items.sort(key=lambda kv: float(kv[1].get("ts", 0) or 0), reverse=True)
            data = dict(items[:RESUME_MAX_ENTRIES])
            app._resume_map = data
        atomic_write_json(RESUME_FILE, data)
    except Exception as e:
        print("resume write:", e, file=sys.stderr)


def _resume_lookup(app, path):
    key = app._resume_path_key(path)
    if not key:
        return None
    rec = (app._resume_map or {}).get(key)
    if not isinstance(rec, dict):
        return None
    try:
        pos = float(rec.get("pos", 0))
    except Exception:
        return None
    if pos < RESUME_MIN_POS_S:
        return None
    try:
        dur = float(rec.get("dur", 0) or 0)
    except Exception:
        dur = 0.0
    if dur > 0 and (dur - pos) < RESUME_END_MARGIN_S:
        return None
    return pos


def _resume_clear(app, path):
    key = app._resume_path_key(path)
    if not key:
        return
    if key in (app._resume_map or {}):
        try:
            del app._resume_map[key]
            app._resume_write_map()
        except Exception:
            pass


def _resume_save_current(app, force=False):
    """Enregistre la position courante si éligible (fichiers locaux uniquement)."""
    if not bool(getattr(app, "resume_enabled", False)):
        return
    path = getattr(app, "current_path", None)
    if not is_video_file(path or ""):
        return
    key = app._resume_path_key(path)
    if not key:
        return
    try:
        pos = float(getattr(app, "_last_known_position", 0) or 0)
    except Exception:
        pos = 0.0
    if pos < RESUME_MIN_POS_S:
        return
    try:
        dur = float(getattr(app, "current_duration", 0) or 0)
    except Exception:
        dur = 0.0
    if dur > 0 and (dur - pos) < RESUME_END_MARGIN_S:
        app._resume_clear(path)
        return
    now = time.monotonic()
    if not force:
        last = float(getattr(app, "_resume_last_save_mono", 0) or 0)
        if (now - last) < RESUME_SAVE_INTERVAL_S:
            return
    app._resume_last_save_mono = now
    try:
        rec = {
            "pos": round(pos, 2),
            "dur": round(dur, 2) if dur > 0 else 0.0,
            "ts": time.time(),
        }
        try:
            snap = app._resume_track_snapshot()
            # Tant que la restauration des pistes n'est pas terminée, l'état
            # courant (audio -1, sous-titres coupés) n'est PAS fiable : le
            # sauvegarder écraserait la sélection de l'utilisateur par les
            # valeurs par défaut. L'état à restaurer fait alors foi.
            pend = getattr(app, "_resume_pending_tracks", None)
            guard = float(getattr(app, "_resume_track_guard_until", 0) or 0)
            if isinstance(pend, dict) and time.monotonic() < guard:
                snap = dict(pend)
            if isinstance(snap, dict):
                rec.update(snap)
        except Exception:
            pass
        app._resume_map[key] = rec
        app._resume_write_map()
    except Exception as e:
        print("resume save:", e, file=sys.stderr)


def _resume_ask(app, path, pos):
    """Le dialogue est affiché par le main (dialogs). Ici, simple repli."""
    return False


def _resume_schedule_seek(app, pos):
    """Planifie un seek unique après stabilisation du pipeline."""
    try:
        app._resume_pending_pos = float(pos)
        app._resume_seek_tries = 0
        GLib.timeout_add(350, app._resume_try_seek)
    except Exception as e:
        print("resume schedule:", e, file=sys.stderr)


def _resume_try_seek(app):
    """Seek KEY_UNIT de reprise, sans triple PLAYING ni FLUSH agressif en plein preroll.

    Attend que le pipeline ait fini son preroll (démarrage à froid d'un 4K HDR :
    plusieurs secondes), et réessaie si le seek échoue, au lieu d'abandonner en
    silence (la lecture repartait alors du début)."""
    pos = getattr(app, "_resume_pending_pos", None)
    if pos is None:
        return False
    path = getattr(app, "current_path", None)
    if not path:
        app._resume_pending_pos = None
        return False
    pipe = None
    try:
        pipe = app._active_pipeline()
    except Exception:
        pipe = None
    if pipe is None:
        app._resume_pending_pos = None
        return False
    # ~10 s de patience (timer de 350 ms) au lieu de RESUME_SEEK_MAX_TRIES * 0,35 s
    limit = max(int(RESUME_SEEK_MAX_TRIES or 10), 30)
    tries = int(getattr(app, "_resume_seek_tries", 0) or 0)
    try:
        ok, state, pending = pipe.get_state(int(200 * Gst.MSECOND))
    except Exception:
        ok, state, pending = Gst.StateChangeReturn.FAILURE, Gst.State.NULL, Gst.State.VOID_PENDING
    settled = ok in (Gst.StateChangeReturn.SUCCESS, Gst.StateChangeReturn.NO_PREROLL)
    # Preroll terminé de préférence ; sur les dernières tentatives, on seek dès
    # que l'état est PAUSED/PLAYING (comportement d'origine) plutôt que d'abandonner.
    ready = state in (Gst.State.PAUSED, Gst.State.PLAYING) and (
        settled or tries >= limit - 3
    )
    if not ready:
        app._resume_seek_tries = tries + 1
        if app._resume_seek_tries < limit:
            return True
        app._resume_pending_pos = None
        return False
    # Seek KEY_UNIT unique (évite blocages type SRT/SDH)
    target = max(0.0, float(pos))
    ns = int(target * Gst.SECOND)
    flags = (
        Gst.SeekFlags.FLUSH
        | Gst.SeekFlags.KEY_UNIT
        | Gst.SeekFlags.SNAP_NEAREST
    )
    success = False
    try:
        if app._custom_pipeline is not None:
            was_playing = bool(app.is_playing) and not bool(app.is_paused)
            try:
                pipe.set_state(Gst.State.PAUSED)
                pipe.get_state(int(500 * Gst.MSECOND))
            except Exception:
                pass
            try:
                success = bool(app._seek_with_rate(pipe, flags, ns))
            except Exception as e:
                print("resume seek custom:", e, file=sys.stderr)
                success = False
            if was_playing:
                try:
                    pipe.set_state(Gst.State.PLAYING)
                except Exception:
                    pass
        else:
            try:
                success = bool(app._seek_with_rate(pipe, flags, ns))
            except Exception as e:
                print("resume seek playbin:", e, file=sys.stderr)
                success = False
    except Exception as e:
        print("resume seek:", e, file=sys.stderr)
        success = False
    if not success:
        # Seek refusé (pas encore seekable, flush en cours…) : on réessaie.
        app._resume_seek_tries = tries + 1
        if app._resume_seek_tries < limit:
            return True
        print("resume: position non restaurée après %d essais" % limit,
              file=sys.stderr)
        app._resume_pending_pos = None
        app._resume_seek_tries = 0
        return False
    try:
        app._last_known_position = target
        app._playlist_countdown_tick()
        app._updating_position_scale = True
        try:
            app.position_scale.set_value(target)
        finally:
            app._updating_position_scale = False
        if app.current_duration > 0:
            app.time_label.set_text(
                format_time(target) + " • " + format_time(app.current_duration)
            )
    except Exception:
        pass
    app._resume_pending_pos = None
    app._resume_seek_tries = 0
    return False


def _resume_track_snapshot(app):
    """État audio / sous-titres courant (fichiers locaux)."""
    out = {
        "audio": -1,
        "sub_off": True,
        "sub_kind": None,
        "sub_index": -1,
        "sub_path": None,
    }
    try:
        ai = int(getattr(app, "current_audio_index", -1))
        out["audio"] = ai
    except Exception:
        out["audio"] = -1
    try:
        sub_on = bool(getattr(app, "subtitles_enabled", False))
        csi = int(getattr(app, "current_subtitle_index", -1))
        if (not sub_on) or csi < 0:
            out["sub_off"] = True
            return out
        tracks = list(getattr(app, "subtitle_tracks", None) or [])
        if csi >= len(tracks):
            out["sub_off"] = True
            return out
        track = tracks[csi]
        if not isinstance(track, dict):
            out["sub_off"] = True
            return out
        out["sub_off"] = False
        kind = track.get("kind") or "embedded"
        out["sub_kind"] = kind
        if kind == "external":
            out["sub_path"] = track.get("path")
            out["sub_index"] = -1
        else:
            try:
                out["sub_index"] = int(track.get("index", csi))
            except Exception:
                out["sub_index"] = csi
            out["sub_path"] = None
    except Exception:
        pass
    return out


def _resume_lookup_record(app, path):
    key = app._resume_path_key(path)
    if not key:
        return None
    rec = (app._resume_map or {}).get(key)
    return rec if isinstance(rec, dict) else None


def _resume_store_pending_tracks(app, rec):
    """Mémorise les pistes à restaurer après stabilisation."""
    app._resume_pending_tracks = None
    if not isinstance(rec, dict):
        return
    try:
        audio = int(rec.get("audio", -1))
    except Exception:
        audio = -1
    sub_off = bool(rec.get("sub_off", True))
    sub_kind = rec.get("sub_kind")
    try:
        sub_index = int(rec.get("sub_index", -1))
    except Exception:
        sub_index = -1
    sub_path = rec.get("sub_path")
    if isinstance(sub_path, str) and sub_path.strip():
        sub_path = sub_path.strip()
    else:
        sub_path = None
    app._resume_pending_tracks = {
        "audio": audio,
        "sub_off": sub_off,
        "sub_kind": sub_kind,
        "sub_index": sub_index,
        "sub_path": sub_path,
    }

    try:
        if audio >= 0:
            app._preferred_custom_audio_index = audio
        if sub_off:
            app._preferred_custom_sub_index = -1
            app._preferred_ext_sub_path = None
        elif sub_kind == "external" and sub_path:
            app._preferred_ext_sub_path = sub_path
            app._preferred_custom_sub_index = -1
        elif sub_kind == "embedded" and sub_index >= 0:
            app._preferred_custom_sub_index = sub_index
            app._preferred_ext_sub_path = None
    except Exception:
        pass


def _tracks_retry(app):
    """Compte un essai ; True = réessayer. Au bout de ~14 s on abandonne
    proprement (état « pending » et garde levés, sinon la sauvegarde resterait
    figée sur l'ancien état)."""
    app._resume_track_tries = int(getattr(app, "_resume_track_tries", 0) or 0) + 1
    if app._resume_track_tries < max(int(RESUME_SEEK_MAX_TRIES or 10), 20):
        return True
    app._resume_pending_tracks = None
    app._resume_track_guard_until = 0.0
    return False


def _resume_schedule_tracks(app):
    try:
        app._resume_track_tries = 0
        # Pendant ce délai l'état courant n'est pas fiable (voir _resume_save_current).
        app._resume_track_guard_until = time.monotonic() + 20.0
        GLib.timeout_add(700, app._resume_try_apply_tracks)
    except Exception as e:
        print("resume tracks schedule:", e, file=sys.stderr)


def _resume_try_apply_tracks(app):
    """Applique audio/ST une fois les pistes listées — sans seek FLUSH extra."""
    prefs = getattr(app, "_resume_pending_tracks", None)
    if not isinstance(prefs, dict):
        return False
    path = getattr(app, "current_path", None)
    if not path:
        app._resume_pending_tracks = None
        return False
    try:
        pipe = app._active_pipeline()
        ok, state, pending = pipe.get_state(int(150 * Gst.MSECOND))
        ready = state in (Gst.State.PAUSED, Gst.State.PLAYING)
    except Exception:
        ready = False
    if not ready:
        return _tracks_retry(app)

    audio = int(prefs.get("audio", -1))
    sub_off = bool(prefs.get("sub_off", True))
    sub_kind = prefs.get("sub_kind")
    sub_index = int(prefs.get("sub_index", -1))
    sub_path = prefs.get("sub_path")

    try:
        if audio >= 0:
            if app._custom_pipeline is not None:
                pads = getattr(app, "_custom_audio_pads", None) or []
                if not pads:
                    return _tracks_retry(app)
                if audio < len(pads):
            
                    try:
                        app._resume_apply_custom_audio_quiet(audio)
                    except Exception:
                        try:
                            app.set_audio_track(audio)
                        except Exception:
                            pass
            else:
                try:
                    n = int(app.player.get_property("n-audio") or 0)
                except Exception:
                    n = 0
                if n <= 0:
                    try:
                        app.refresh_audio_tracks()
                    except Exception:
                        pass
                    try:
                        n = int(app.player.get_property("n-audio") or 0)
                    except Exception:
                        n = 0
                if n <= 0:
                    return _tracks_retry(app)
                if audio < n:
                    try:
                        app.player.set_property("current-audio", int(audio))
                        app.current_audio_index = int(audio)
                    except Exception as e:
                        print("resume audio playbin:", e, file=sys.stderr)
    except Exception as e:
        print("resume audio:", e, file=sys.stderr)

    try:
        if sub_off:
            try:
                app._disable_all_subtitles()
            except Exception:
                try:
                    app.set_subtitle_track(-1)
                except Exception:
                    pass
        else:
            list_idx = app._resume_resolve_subtitle_list_index(
                sub_kind, sub_index, sub_path
            )
            if list_idx is None:
                try:
                    app.refresh_subtitle_tracks()
                except Exception:
                    pass
                list_idx = app._resume_resolve_subtitle_list_index(
                    sub_kind, sub_index, sub_path
                )
            if list_idx is None:
                return _tracks_retry(app)
            if list_idx >= 0:
                try:
            
                    app.set_subtitle_track(list_idx)
                except Exception as e:
                    print("resume sub:", e, file=sys.stderr)
    except Exception as e:
        print("resume subtitles:", e, file=sys.stderr)

    app._resume_pending_tracks = None
    app._resume_track_tries = 0
    app._resume_track_guard_until = 0.0
    return False


def _resume_resolve_subtitle_list_index(app, sub_kind, sub_index, sub_path):
    """Retourne l'index dans subtitle_tracks, ou None si pas encore dispo."""
    tracks = list(getattr(app, "subtitle_tracks", None) or [])
    if sub_kind == "external" and sub_path:
        for i, t in enumerate(tracks):
            if (
                isinstance(t, dict)
                and t.get("kind") == "external"
                and t.get("path") == sub_path
            ):
                return i
        try:
            app._register_external_subtitle_tracks()
        except Exception:
            pass
        tracks = list(getattr(app, "subtitle_tracks", None) or [])
        for i, t in enumerate(tracks):
            if (
                isinstance(t, dict)
                and t.get("kind") == "external"
                and t.get("path") == sub_path
            ):
                return i
        return None
    if sub_kind == "embedded" and sub_index is not None and int(sub_index) >= 0:
        want = int(sub_index)
        for i, t in enumerate(tracks):
            if not isinstance(t, dict):
                continue
            if t.get("kind") == "embedded" and int(t.get("index", -1)) == want:
                return i
        if want < len(tracks) and isinstance(tracks[want], dict):
            if tracks[want].get("kind") in (None, "embedded"):
                return want
        return None if not tracks else None
    return None


def _resume_apply_custom_audio_quiet(app, index):
    """Change la piste audio custom sans seek (reprise déjà positionnée)."""
    if not app._custom_audio_pads or app._custom_audio_queue is None:
        return False
    if index < 0 or index >= len(app._custom_audio_pads):
        return False
    if index == getattr(app, "_custom_audio_index", -1):
        app.current_audio_index = index
        return True
    new_pad, label, _media = app._custom_audio_entry(index)
    if new_pad is None:
        return False
    try:
        qsink = app._custom_audio_queue.get_static_pad("sink")
        if qsink is None:
            return False
        peer = qsink.get_peer()
        if peer is not None:
            peer.unlink(qsink)
        if new_pad.link(qsink) != Gst.PadLinkReturn.OK:
            return False
        app._custom_audio_index = index
        app.current_audio_index = index
        return True
    except Exception as e:
        print("resume custom audio quiet:", e, file=sys.stderr)
        return False


def toggle_resume_enabled(app, menuitem):
    app.resume_enabled = bool(menuitem.get_active())
    try:
        app.save_state()
    except Exception:
        pass
    if app.resume_enabled:
        app.status_label.set_text(app.tr("Reprise de lecture activée"))
    else:
        app.status_label.set_text(app.tr("Reprise de lecture désactivée"))


def clear_resume_positions(app, *args):
    try:
        app._resume_map = {}
        app._resume_write_map()
        app.status_label.set_text(app.tr("Positions mémorisées effacées"))
    except Exception as e:
        print("clear resume:", e, file=sys.stderr)


def _relax_video_sink_qos_for_resume(app):
    """Évite les drops QoS pendant le rattrapage post-pause longue."""
    sink = getattr(app, "video_sink", None)
    if sink is None:
        return
    try:
        if sink.find_property("qos") is not None:
            sink.set_property("qos", False)
    except Exception:
        pass
    try:
        if sink.find_property("max-lateness") is not None:
            sink.set_property("max-lateness", -1)
    except Exception:
        pass
    tid = getattr(app, "_qos_restore_tid", 0) or 0
    if tid:
        try:
            GLib.source_remove(tid)
        except Exception:
            pass
    try:
        app._qos_restore_tid = GLib.timeout_add(
            5500, app._restore_video_sink_qos
        )
    except Exception:
        app._qos_restore_tid = 0


def _ss_xdg_resume(app):
    xid = app._ss_xdg_xid
    app._ss_xdg_xid = None
    exe = shutil.which("xdg-screensaver")
    if not exe or not xid:
        return
    app._ss_run([exe, "resume", str(int(xid))])

