# -*- coding: utf-8 -*-
"""Pistes de sous-titres et sonde vidéo pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys
import threading
import time
from collections import OrderedDict

import gi
for _ns, _ver in (("Gst", "1.0"), ("GstPbutils", "1.0"), ("GstVideo", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst, GLib
try:
    from gi.repository import GstPbutils
except Exception:
    GstPbutils = None
try:
    from gi.repository import GstVideo
except Exception:
    GstVideo = None


guess_subtitle_encoding = None
is_special_source = None
path_to_uri = None
PROBE_CACHE_MAX = None
SUBTITLE_FONT_DESC = None
DEBUG_MYOSTOOX = None

_MAIN_NAMES = (
    "guess_subtitle_encoding",
    "is_special_source",
    "path_to_uri",
    "PROBE_CACHE_MAX",
    "SUBTITLE_FONT_DESC",
    "DEBUG_MYOSTOOX",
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


def _discover_info(app, filepath):
    """GstDiscoverer mutualisé (cache sauf TIMEOUT/ERROR partiel)."""
    if GstPbutils is None or not isinstance(filepath, str) or not filepath:
        return None
    try:
        abspath = os.path.abspath(filepath)
        st = os.stat(abspath)
        key = (abspath, int(st.st_mtime), int(st.st_size))
    except Exception:
        return None
    R = GstPbutils.DiscovererResult
    lock = getattr(app, "_discover_lock", None)
    if lock is None:
        app._discover_lock = threading.Lock()
        lock = app._discover_lock
    with lock:
        cache = getattr(app, "_discover_info_cache", None)
        if not isinstance(cache, OrderedDict):
            app._discover_info_cache = OrderedDict()
            cache = app._discover_info_cache
        info = cache.get(key)
        if info is not None:
            try:
                cache.move_to_end(key)
            except Exception:
                pass
            return info
        try:
            disc = app._get_discoverer()
            if disc is None:
                return None
            uri = GLib.filename_to_uri(abspath, None)
        except Exception as exc:
            print("Discoverer:", exc, file=sys.stderr)
            return None
        info = None
        res = None
        for _attempt in range(2):  # retry once on TIMEOUT
            try:
                info = disc.discover_uri(uri)
            except Exception as exc:
                print("Discoverer:", exc, file=sys.stderr)
                return None
            try:
                res = info.get_result()
            except Exception:
                res = None
            if res != R.TIMEOUT:
                break
        if res in (R.TIMEOUT, R.ERROR):
            if DEBUG_MYOSTOOX:
                print(
                    "Discoverer: résultat %s, non mis en cache" % res,
                    file=sys.stderr,
                )
            return info
        cache[key] = info
        while len(cache) > 4:
            try:
                cache.popitem(last=False)
            except Exception:
                break
        return info



def _probe_video_info(app, filepath):
    if GstPbutils is None or not isinstance(filepath, str): return None
    try:
        if is_special_source(filepath) or not os.path.isfile(filepath): return None
    except Exception:
        return None
    try:
        st = os.stat(filepath)
        key = (os.path.abspath(filepath), int(st.st_mtime), int(st.st_size))
    except Exception:
        return None
    cache = getattr(app, "_video_probe_cache", None)
    if not isinstance(cache, OrderedDict):
        app._video_probe_cache = OrderedDict()
        cache = app._video_probe_cache
    if key in cache:
        try:
            cache.move_to_end(key)
        except Exception:
            pass
        return cache[key] or None
    info = app._discover_info(filepath)
    if info is None:
        return None
    try:
        res = info.get_result()
        if res in (
            GstPbutils.DiscovererResult.TIMEOUT,
            GstPbutils.DiscovererResult.ERROR,
        ):
            return None
    except Exception: pass
    result = {}
    try:
        streams = info.get_video_streams() or []
    except Exception:
        streams = []
    for stream in streams:
        try:
            try:
                if stream.is_image(): continue
            except Exception: pass
            w = int(stream.get_width())
            h = int(stream.get_height())
            if w <= 0 or h <= 0: continue
            fps = None
            try:
                num = int(stream.get_framerate_num())
                den = int(stream.get_framerate_denom())
                if num > 0 and den > 0:
                    fps = num / float(den)
            except Exception:
                fps = None
            par_n, par_d = 1, 1
            try:
                par_n = int(stream.get_par_num()) or 1
                par_d = int(stream.get_par_denom()) or 1
            except Exception:
                par_n = par_d = 1
            if par_n <= 0: par_n = 1
            if par_d <= 0: par_d = 1
            hdr = False
            try:
                caps = stream.get_caps()
                cst = (
                    caps.get_structure(0)
                    if caps is not None and caps.get_size() > 0
                    else None
                )
                cstr = cst.get_string("colorimetry") if cst is not None else None
                if cstr:
                    low = str(cstr).lower()
                    if "bt2100-pq" in low or "smpte2084" in low:
                        hdr = True
                    else:
                        col = GstVideo.VideoColorimetry()
                        if col.from_string(str(cstr)):
                            hdr = (
                                col.transfer
                                == GstVideo.VideoTransferFunction.SMPTE2084
                            )
                if os.environ.get("MYOSTOOX_DEBUG", "").strip():
                    print(
                        "Myostoox: colorimétrie vidéo =", cstr,
                        "→ HDR10" if hdr else "",
                        file=sys.stderr,
                    )
            except Exception:
                hdr = False
            result = {
                "width": w,
                "height": h,
                "fps": fps,
                "par_n": par_n,
                "par_d": par_d,
                "hdr": hdr,
            }
            break
        except Exception:
            continue
    try:
        cache[key] = result
        try:
            cache.move_to_end(key)
        except Exception:
            pass
        while len(cache) > PROBE_CACHE_MAX:
            try:
                cache.popitem(last=False)
            except Exception:
                break
    except Exception: pass
    return result or None


def _apply_external_suburi(app, path, restore_position=True):
    if not path or not os.path.isfile(path): return False
    was_playing = app.is_playing and not app.is_paused
    was_paused = app.is_playing and app.is_paused
    position = float(app._last_known_position or 0.0) if restore_position else 0.0
    try:
        sub_uri = GLib.filename_to_uri(os.path.abspath(path), None)
    except Exception as e:
        print("URI sous-titre externe impossible :", e, file=sys.stderr)
        return False
    media_uri = None
    try:
        media_uri = app.player.get_property("uri")
    except Exception:
        media_uri = None
    if not media_uri and app.current_path:
        try:
            media_uri = path_to_uri(app.current_path)
        except Exception:
            media_uri = None
    try:
        app.player.set_state(Gst.State.READY)
        app.player.get_state(int(2 * Gst.SECOND))
        app._ensure_playbin_text_flag()
        if media_uri:
            try: app.player.set_property("uri", media_uri)
            except Exception: pass
        try:
            app.player.set_property("suburi", None)
        except Exception:
            try: app.player.set_property("suburi", "")
            except Exception: pass
        try:
            app.player.set_property("suburi", sub_uri)
        except Exception as e:
            print("set suburi:", e, file=sys.stderr)
            return False
        try:
            if app.player.find_property("subtitle-font-desc"):
                app.player.set_property(
                    "subtitle-font-desc", SUBTITLE_FONT_DESC
                )
        except Exception:
            pass
        for enc in (guess_subtitle_encoding(path), "UTF-8", "ISO-8859-1"):
            try:
                app.player.set_property("subtitle-encoding", enc)
                break
            except Exception: pass
        app._active_external_sub_path = path
        app.subtitles_enabled = True
        app.player.set_state(Gst.State.PAUSED)
        app.player.get_state(int(3 * Gst.SECOND))
        app._select_playbin_external_text_track()
        if was_playing:
            app.player.set_state(Gst.State.PLAYING)
            app.is_playing = True
            app.is_paused = False
            try: app.play_button.set_label("❚❚")
            except Exception: pass
        elif was_paused or app.current_path:
            app.player.set_state(Gst.State.PAUSED)
            app.is_playing = True
            app.is_paused = True
            try: app.play_button.set_label("▶")
            except Exception: pass
        else:
            app.player.set_state(Gst.State.NULL)
        def _after_suburi_ready(retry=0):
            try: app._select_playbin_external_text_track()
            except Exception: pass
            if restore_position and position > 0.05:
                try:
                    app.player.seek_simple(
                        Gst.Format.TIME,
                        Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                        int(position * Gst.SECOND),
                    )
                    app._last_known_position = position
                except Exception: pass
            if retry < 2:
                try:
                    n = int(app.player.get_property("n-text") or 0)
                except Exception:
                    n = 0
                if n <= 0:
                    GLib.timeout_add(
                        400, lambda: _after_suburi_ready(retry + 1) or False
                    )
            return False
        GLib.timeout_add(250, lambda: _after_suburi_ready(0) or False)
        GLib.timeout_add(900, lambda: _after_suburi_ready(1) or False)
        return True
    except Exception as e:
        print("Erreur application suburi :", e, file=sys.stderr)
        return False


def _unlink_custom_text_sink(app):
    """Débranche la source de texte de l'overlay et détruit la branche
    « sous-titres externes » (filesrc → queue → subparse).

    Le thread de la branche est bloqué dans la chaîne texte de textoverlay
    (un seul cue en attente) : set_state(NULL) ferait un join infini.
    On réveille donc textoverlay par un FLUSH_START sur son pad texte AVANT
    de détruire les éléments, puis FLUSH_STOP APRÈS (les threads sont
    alors terminés).
    """
    text_sink = app._custom_text_sink_pad()
    pipe = getattr(app, "_custom_pipeline", None)
    ext = []
    for name in ("_custom_ext_sub_src", "_custom_ext_sub_q", "_custom_ext_sub_parse"):
        el = getattr(app, name, None)
        setattr(app, name, None)
        if el is not None:
            ext.append(el)
    live = []
    for el in ext:
        try:
            if pipe is not None and el.get_parent() is pipe:
                live.append(el)
        except Exception:
            pass
    flushed = False
    if live and text_sink is not None:
        try:
            text_sink.send_event(Gst.Event.new_flush_start())
            flushed = True
        except Exception as e:
            print("flush text pad:", e, file=sys.stderr)
    if text_sink is not None:
        try:
            peer = text_sink.get_peer()
            if peer is not None:
                peer.unlink(text_sink)
        except Exception:
            pass
    for el in live:
        try:
            el.set_state(Gst.State.NULL)
        except Exception:
            pass
        try:
            pipe.remove(el)
        except Exception:
            pass
    if flushed:
        try:
            text_sink.send_event(Gst.Event.new_flush_stop(False))
        except Exception:
            pass


def _link_external_subtitle_custom(app, path):
    pipe = getattr(app, "_custom_pipeline", None)
    overlay = getattr(app, "_custom_sub_overlay", None)
    if pipe is None or overlay is None: return False
    if not path or not os.path.isfile(path): return False
    app._unlink_custom_text_sink()
    try:
        q = getattr(app, "_custom_sub_queue", None)
        if q is not None:
            qsrc = q.get_static_pad("src")
            if qsrc is not None:
                peer = qsrc.get_peer()
                if peer is not None:
                    qsrc.unlink(peer)
    except Exception: pass
    filesrc = Gst.ElementFactory.make("filesrc", "mkv-ext-sub-src")
    queue = Gst.ElementFactory.make("queue", "mkv-ext-sub-q")
    parser = Gst.ElementFactory.make("subparse", "mkv-ext-subparse")
    if not filesrc or not queue: return False
    try:
        filesrc.set_property("location", os.path.abspath(path))
    except Exception:
        return False
    try:
        queue.set_property("max-size-time", int(2 * Gst.SECOND))
        queue.set_property("max-size-buffers", 20)
    except Exception: pass
    try:
        pipe.add(filesrc)
        pipe.add(queue)
        if parser is not None:
            pipe.add(parser)
    except Exception as e:
        print("ext sub add:", e, file=sys.stderr)
        return False
    try:
        if not filesrc.link(queue): return False
        text_sink = None
        if getattr(app, "_custom_sub_overlay_is_text", True):
            text_sink = overlay.get_static_pad("text_sink")
            if text_sink is None:
                try:
                    text_sink = overlay.get_request_pad("text_sink")
                except Exception:
                    text_sink = None
        else:
            text_sink = overlay.get_static_pad("subtitle_sink")
        if text_sink is None: return False
        ok = False
        if parser is not None:
            if queue.link(parser):
                srcp = parser.get_static_pad("src")
                if srcp is not None and srcp.link(text_sink) == Gst.PadLinkReturn.OK:
                    ok = True
        if not ok:
            srcp = queue.get_static_pad("src")
            if srcp is not None and srcp.link(text_sink) == Gst.PadLinkReturn.OK:
                ok = True
        if not ok: return False
    except Exception as e:
        print("ext sub link:", e, file=sys.stderr)
        return False
    if parser is not None:
        for enc in (guess_subtitle_encoding(path), "UTF-8", "ISO-8859-1"):
            try:
                parser.set_property("subtitle-encoding", enc)
                break
            except Exception: pass
    for el in (parser, queue, filesrc):
        if el is None: continue
        try: el.sync_state_with_parent()
        except Exception: pass
    try:
        overlay.set_property("silent", False)
        if overlay.find_property("wait-text") is not None:
            overlay.set_property("wait-text", False)
    except Exception: pass
    app._custom_ext_sub_src = filesrc
    app._custom_ext_sub_q = queue
    app._custom_ext_sub_parse = parser
    app._custom_sub_linked = True
    app._active_external_sub_path = path
    app.subtitles_enabled = True
    if DEBUG_MYOSTOOX:
        print(
            "Myostoox: sous-titres externes → %s" % os.path.basename(path),
            file=sys.stderr,
        )
    return True


def _link_custom_subtitle_pad_now(app, pipe, pad, sidx, nice, sub_overlay):
    if getattr(app, "_custom_sub_linked", False): return False
    if pipe is None or pad is None or sub_overlay is None: return False
    queue = Gst.ElementFactory.make("queue", "mkv-squeue")
    if queue is None: return False
    try:
        queue.set_property("leaky", 2)
        queue.set_property("max-size-buffers", 50)
        queue.set_property("max-size-time", int(2 * Gst.SECOND))
    except Exception: pass
    subparse = Gst.ElementFactory.make("subparse", "mkv-subparse")
    if subparse is None:
        subparse = Gst.ElementFactory.make("ssaparse", "mkv-ssaparse")
    try:
        pipe.add(queue)
        queue.sync_state_with_parent()
        if subparse is not None:
            pipe.add(subparse)
            subparse.sync_state_with_parent()
    except Exception as e:
        print("sub queue add:", e, file=sys.stderr)
        return False
    try:
        if pad.link(queue.get_static_pad("sink")) != Gst.PadLinkReturn.OK: return False
    except Exception:
        return False
    text_sink = None
    if getattr(app, "_custom_sub_overlay_is_text", True):
        text_sink = sub_overlay.get_static_pad("text_sink")
        if text_sink is None:
            try:
                text_sink = sub_overlay.get_request_pad("text_sink")
            except Exception:
                text_sink = None
    else:
        text_sink = sub_overlay.get_static_pad("subtitle_sink")
        if text_sink is None:
            try:
                text_sink = sub_overlay.get_request_pad("subtitle_sink")
            except Exception:
                text_sink = None
    ok = False
    if text_sink is not None:
        if subparse is not None and queue.link(subparse):
            srcp = subparse.get_static_pad("src")
            if (
                srcp is not None
                and srcp.link(text_sink) == Gst.PadLinkReturn.OK
            ):
                ok = True
        if not ok:
            srcp = queue.get_static_pad("src")
            if (
                srcp is not None
                and srcp.link(text_sink) == Gst.PadLinkReturn.OK
            ):
                ok = True
    if not ok: return False
    app._custom_sub_linked = True
    app._custom_sub_queue = queue
    app._custom_subtitle_index = sidx
    app._custom_sub_muted = False
    app.current_subtitle_index = -1
    for i, t in enumerate(app.subtitle_tracks or []):
        if (
            isinstance(t, dict)
            and t.get("kind") == "embedded"
            and t.get("index") == sidx
        ):
            app.current_subtitle_index = i
            break
    if DEBUG_MYOSTOOX:
        print(
        "Myostoox: sous-titres overlay GStreamer (%s)" % nice,
        file=sys.stderr,
    )
    return True


def _set_custom_subtitle_active(app, pad_index):
    pads = getattr(app, "_custom_subtitle_pads", None) or []
    queue = getattr(app, "_custom_sub_queue", None)
    overlay = getattr(app, "_custom_sub_overlay", None)
    def _unlink_all():
        if queue is not None:
            qsink = queue.get_static_pad("sink")
            if qsink is not None:
                peer = qsink.get_peer()
                if peer is not None:
                    try: peer.unlink(qsink)
                    except Exception: pass
        for entry in pads:
            p = entry[0] if entry else None
            if p is None: continue
            try:
                pr = p.get_peer()
                if pr is not None:
                    p.unlink(pr)
            except Exception: pass
    if pad_index < 0:
        app._custom_sub_muted = True
        app._custom_subtitle_index = -1
        app._preferred_custom_sub_index = -1
        pipe = getattr(app, "_custom_pipeline", None)
        was_playing = bool(getattr(app, "is_playing", False)) and not bool(getattr(app, "is_paused", False))
        try:
            if pipe is not None:
                pipe.set_state(Gst.State.PAUSED)
                pipe.get_state(int(400 * Gst.MSECOND))
        except Exception:
            pass
        _unlink_all()
        try: app._unlink_custom_text_sink()
        except Exception: pass
        app._active_external_sub_path = None
        try:
            if overlay is not None:
                overlay._myostoox_sub_muted = True
                overlay.set_property("silent", True)
                if overlay.find_property("text") is not None:
                    overlay.set_property("text", "")
                if overlay.find_property("wait-text") is not None:
                    overlay.set_property("wait-text", False)
        except Exception: pass
        try:
            app._flush_pipeline_at_position(pipe)
        except Exception:
            pass
        try:
            if was_playing and pipe is not None:
                pipe.set_state(Gst.State.PLAYING)
        except Exception:
            pass
        return
    if pad_index >= len(pads): return
    entry = pads[pad_index]
    new_pad = entry[0]
    lab = entry[1] if len(entry) > 1 else "Sub"
    is_text = entry[2] if len(entry) > 2 else True
    if not is_text:
        app.status_label.set_text(
            app.tr("Sous-titres") + " — image non supportée (PGS/VobSub)"
        )
        return
    try:
        if any(
            getattr(app, n, None) is not None
            for n in ("_custom_ext_sub_src", "_custom_ext_sub_q", "_custom_ext_sub_parse")
        ):
            app._unlink_custom_text_sink()
            app._active_external_sub_path = None
        try:
            if overlay is not None:
                overlay._myostoox_sub_muted = False
                overlay.set_property("silent", False)
        except Exception: pass
        _unlink_all()
        if queue is None:
            pipe = getattr(app, "_custom_pipeline", None)
            if pipe is not None and overlay is not None:
                app._custom_sub_linked = False
                if app._link_custom_subtitle_pad_now(
                    pipe, new_pad, pad_index, lab, overlay
                ):
                    app._custom_sub_muted = False
            else:
                app._custom_subtitle_index = pad_index
                app._custom_sub_muted = False
            return
        qsink = queue.get_static_pad("sink")
        if qsink is None: return
        ret = new_pad.link(qsink)
        if ret != Gst.PadLinkReturn.OK:
            if DEBUG_MYOSTOOX:
                print(
                "Myostoox: lien sous-titre pad %d échoué: %s"
                % (pad_index, ret),
                file=sys.stderr,
            )
            return
        app._reconnect_custom_sub_queue_output()
        app._custom_subtitle_index = pad_index
        app._custom_sub_muted = False
        if DEBUG_MYOSTOOX:
            print(
            "Myostoox: sous-titres → %s (pad %d)" % (lab, pad_index),
            file=sys.stderr,
        )
    except Exception as e:
        print("custom subtitle switch:", e, file=sys.stderr)


def _flush_pipeline_at_position(app, pipe=None, pos_seconds=None):
    """Seek FLUSH à la position courante (réaffichage des sous-titres).

    Exécuté dans un thread dédié : un seek FLUSH est synchrone côté
    GStreamer et attend les threads de streaming. Dans le thread GTK, un
    thread de streaming bloqué gèlerait toute l'interface.
    """
    if pipe is None:
        try:
            pipe = app._active_pipeline()
        except Exception:
            pipe = None
    if pipe is None:
        return False
    pos_ns = None
    if pos_seconds is not None:
        try:
            pos_ns = max(0, int(float(pos_seconds) * Gst.SECOND))
        except Exception:
            pos_ns = None
    if pos_ns is None:
        try:
            ok, pos = pipe.query_position(Gst.Format.TIME)
            if ok and pos is not None and pos >= 0:
                pos_ns = int(pos)
        except Exception:
            pos_ns = None
    if pos_ns is None:
        try:
            pos_ns = max(
                0,
                int(float(getattr(app, "_last_known_position", 0.0) or 0.0) * Gst.SECOND),
            )
        except Exception:
            pos_ns = 0
    # Essai A/B (HDR) : MYOSTOOX_SUB_FLUSH=0 supprime ce seek FLUSH quand la
    # chaîne de tone mapping HDR est active (voir « Failed to upload buffer »).
    if (
        os.environ.get("MYOSTOOX_SUB_FLUSH", "").strip() == "0"
        and getattr(app, "_video_sink_has_tonemap", False)
    ):
        if DEBUG_MYOSTOOX:
            print("[SUB] seek FLUSH ignoré (MYOSTOOX_SUB_FLUSH=0, HDR actif)",
                  file=sys.stderr)
        return True
    if DEBUG_MYOSTOOX:
        print("[SUB] seek FLUSH|ACCURATE à %.2fs après changement de piste"
              % (pos_ns / float(Gst.SECOND)), file=sys.stderr)
    gen = app._playback_generation
    serial = int(getattr(app, "_seek_serial", 0) or 0)
    if getattr(app, "_sub_flush_busy_gen", -1) == gen:
        app._sub_flush_again = True
        return True
    app._sub_flush_busy_gen = gen
    app._sub_flush_started_t = time.monotonic()  # lu par _seek_coalesce_fire
    app._sub_flush_again = False
    flags = Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE
    t0 = time.monotonic()
    done = {"v": False}

    def _user_seek_active():
        return (
            bool(getattr(app, "_seek_in_progress", False))
            or getattr(app, "_seek_pending_target", None) is not None
            or bool(getattr(app, "user_seeking", False))
        )

    def _finish(ok):
        done["v"] = True
        GLib.idle_add(app._sub_flush_finished, gen, ok, time.monotonic() - t0)

    def _worker():
        # Un seek utilisateur fait déjà un FLUSH, qui rafraîchit les sous-titres,
        # et le chemin custom sérialise ses seeks : on lui laisse la place au
        # lieu de le croiser (deux seeks FLUSH simultanés pouvaient laisser
        # l'image noire et la lecture figée).
        deadline = time.monotonic() + 1.5
        while _user_seek_active() and time.monotonic() < deadline:
            time.sleep(0.05)
        if serial != int(getattr(app, "_seek_serial", 0) or 0) or _user_seek_active():
            if DEBUG_MYOSTOOX:
                print("[SUB] flush abandonné : seek utilisateur en cours",
                      file=sys.stderr)
            _finish(True)
            return
        seek_ns = pos_ns
        try:  # position fraîche : la capture initiale peut dater
            ok_p, p = pipe.query_position(Gst.Format.TIME)
            if ok_p and p is not None and p >= 0 and abs(int(p) - pos_ns) < 5 * Gst.SECOND:
                seek_ns = int(p)
        except Exception:
            pass
        # dernière vérification juste avant d'émettre le seek
        if serial != int(getattr(app, "_seek_serial", 0) or 0) or _user_seek_active():
            if DEBUG_MYOSTOOX:
                print("[SUB] flush abandonné : seek utilisateur survenu",
                      file=sys.stderr)
            _finish(True)
            return
        ok = False
        try:
            ok = bool(app._seek_with_rate(pipe, flags, seek_ns))
        except Exception as e:
            print("flush pipeline:", e, file=sys.stderr)
        if not ok:
            try:
                ok = bool(pipe.seek_simple(Gst.Format.TIME, flags, seek_ns))
            except Exception:
                ok = False
        _finish(ok)

    def _watchdog():
        if not done["v"] and gen == app._playback_generation:
            print(
                "Sous-titres : seek FLUSH toujours en cours après 3 s "
                "(thread de streaming bloqué ?)",
                file=sys.stderr,
            )
            try:
                app.status_label.set_text(app.tr("Sous-titres") + " …")
            except Exception:
                pass
        return False

    try:
        threading.Thread(
            target=_worker, daemon=True, name="myostoox-sub-flush"
        ).start()
        GLib.timeout_add(3000, _watchdog)
    except Exception as e:
        print("flush thread:", e, file=sys.stderr)
        app._sub_flush_busy_gen = -1
        return False
    return True

