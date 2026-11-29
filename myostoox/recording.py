# -*- coding: utf-8 -*-
"""Enregistrement de flux en MP3 320 kbps pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les constantes du module principal sont injectées par bind(globals()).
"""

import os
import sys
import tempfile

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
APP_NAME = None
is_stream = None

_MAIN_NAMES = (
    "APP_NAME",
    "is_stream",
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


def _update_record_button_state(app):
    btn = getattr(app, "record_button", None)
    if btn is None: return
    try:
        can = bool(
            app.current_path
            and is_stream(app.current_path)
            and (app.is_playing or app.is_paused or app._recording)
        )
        btn.set_sensitive(can or app._recording)
    except Exception: pass
    try:
        if app._recording:
            btn.set_label("◼")
            btn.set_tooltip_text(app.tr("Arrêter l'enregistrement"))
            try: btn.get_style_context().add_class("recording")
            except Exception: pass
        else:
            btn.set_label("●")
            btn.set_tooltip_text(app.tr("Enregistrement"))
            try: btn.get_style_context().remove_class("recording")
            except Exception: pass
    except Exception: pass


def toggle_recording(app, *args):
    if getattr(app, "_recording", False):
        app._stop_recording(show_save_dialog=True)
    else:
        app._start_recording()


def _start_recording(app):
    path = getattr(app, "current_path", None)
    if not path or not is_stream(path):
        try:
            app.status_label.set_text(
                app.tr("Enregistrement disponible uniquement pour les flux")
            )
        except Exception: pass
        return
    if not (app.is_playing or app.is_paused):
        try:
            app.status_label.set_text(
                app.tr("Lancez d'abord la lecture du flux")
            )
        except Exception: pass
        return
    if app._recording: return
    try: app._destroy_record_pipeline()
    except Exception: pass
    import tempfile
    try:
        cache_root = GLib.get_user_cache_dir()
        rec_dir = os.path.join(cache_root or os.path.expanduser("~/.cache"), APP_NAME)
        os.makedirs(rec_dir, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            prefix="myostoox_rec_", suffix=".mp3", dir=rec_dir
        )
        os.close(fd)
    except Exception as exc:
        print("record temp:", exc, file=sys.stderr)
        try: app.status_label.set_text(app.tr("Enregistrement impossible"))
        except Exception: pass
        return
    app._record_temp_path = tmp
    uri = path if is_stream(path) else path_to_uri(path)
    audio_bin = None
    try:
        convert = Gst.ElementFactory.make("audioconvert", "rec_convert")
        resample = Gst.ElementFactory.make("audioresample", "rec_resample")
        queue = Gst.ElementFactory.make("queue", "rec_queue")
        enc = Gst.ElementFactory.make("lamemp3enc", "rec_enc")
        sink = Gst.ElementFactory.make("filesink", "rec_sink")
        if not all((convert, resample, queue, enc, sink)):
            missing = []
            if convert is None:
                missing.append("audioconvert")
            if resample is None:
                missing.append("audioresample")
            if queue is None:
                missing.append("queue")
            if enc is None:
                missing.append("lamemp3enc")
            if sink is None:
                missing.append("filesink")
            raise RuntimeError(
                "éléments manquants : " + ", ".join(missing)
            )
        try:
            queue.set_property("max-size-buffers", 0)
            queue.set_property("max-size-time", 3 * Gst.SECOND)
            queue.set_property("max-size-bytes", 4 * 1024 * 1024)
            queue.set_property("leaky", 0)
        except Exception: pass
        try:
            enc.set_property("target", 1)
        except Exception:
            try: enc.set_property("target", "bitrate")
            except Exception: pass
        try: enc.set_property("bitrate", 320)
        except Exception: pass
        try: enc.set_property("cbr", True)
        except Exception: pass
        sink.set_property("location", tmp)
        try: sink.set_property("sync", False)
        except Exception: pass
        try: sink.set_property("async", False)
        except Exception: pass
        audio_bin = Gst.Bin.new("rec_audio_bin")
        for el in (convert, resample, queue, enc, sink):
            audio_bin.add(el)
        if not convert.link(resample):
            raise RuntimeError("link convert→resample")
        if not resample.link(queue):
            raise RuntimeError("link resample→queue")
        if not queue.link(enc):
            raise RuntimeError("link queue→enc")
        if not enc.link(sink):
            raise RuntimeError("link enc→sink")
        sink_pad = convert.get_static_pad("sink")
        if sink_pad is None:
            raise RuntimeError("pad sink convert")
        ghost = Gst.GhostPad.new("sink", sink_pad)
        if not audio_bin.add_pad(ghost):
            raise RuntimeError("ghost pad")
    except Exception as exc:
        print("record audio bin:", exc, file=sys.stderr)
        audio_bin = None
    if audio_bin is None:
        try:
            app.status_label.set_text(
                app.tr("Enregistrement impossible")
                + " (lamemp3enc ?)"
            )
        except Exception: pass
        try: os.unlink(tmp)
        except Exception: pass
        app._record_temp_path = None
        return
    try:
        rec = Gst.ElementFactory.make("playbin", "recorder")
        if rec is None:
            raise RuntimeError("playbin recorder introuvable")
        rec.set_property("uri", uri)
        try:
            flags = int(rec.get_property("flags"))
            flags = (flags | 2)   # AUDIO
            flags = flags & ~1   # pas de VIDEO
            flags = flags & ~4   # pas de sous-titres
            flags = flags & ~8   # pas de visualisation
            rec.set_property("flags", flags)
        except Exception: pass
        try:
            vfake = Gst.ElementFactory.make("fakesink", "rec_vfake")
            if vfake is not None:
                try: vfake.set_property("sync", False)
                except Exception: pass
                try: vfake.set_property("async", False)
                except Exception: pass
                rec.set_property("video-sink", vfake)
        except Exception: pass
        rec.set_property("audio-sink", audio_bin)
        try: rec.set_property("volume", 1.0)
        except Exception: pass
        try: rec.set_property("mute", False)
        except Exception: pass
        app._record_pipeline = rec
    except Exception as exc:
        print("record playbin:", exc, file=sys.stderr)
        try: os.unlink(tmp)
        except Exception: pass
        app._record_temp_path = None
        app._record_pipeline = None
        try: app.status_label.set_text(app.tr("Enregistrement impossible"))
        except Exception: pass
        return
    try:
        bus = app._record_pipeline.get_bus()
        bus.add_signal_watch()
        app._record_bus_watch_id = bus.connect(
            "message", app._on_record_bus_message
        )
    except Exception as exc:
        print("record bus:", exc, file=sys.stderr)
    ret = app._record_pipeline.set_state(Gst.State.PLAYING)
    if ret == Gst.StateChangeReturn.FAILURE:
        try: app._destroy_record_pipeline()
        except Exception: pass
        try:
            if app._record_temp_path and os.path.exists(app._record_temp_path):
                os.unlink(app._record_temp_path)
        except Exception: pass
        app._record_temp_path = None
        try: app.status_label.set_text(app.tr("Enregistrement impossible"))
        except Exception: pass
        return
    app._recording = True
    app._update_record_button_state()
    try: app.status_label.set_text(app.tr("Enregistrement en cours…"))
    except Exception: pass

def _on_record_bus_message(app, bus, message):
    try:
        t = message.type
    except Exception:
        return
    if t == Gst.MessageType.ERROR:
        err, dbg = message.parse_error()
        print("record error:", err, dbg, file=sys.stderr)
        GLib.idle_add(app._on_record_failed, str(err) if err else "")
    elif t == Gst.MessageType.EOS:
        GLib.idle_add(app._on_record_eos)
    return


def _on_record_failed(app, err_msg=""):
    if not getattr(app, "_recording", False): return False
    app._recording = False
    try: app._destroy_record_pipeline()
    except Exception: pass
    try:
        app.status_label.set_text(
            app.tr("Enregistrement impossible")
            + ((" — " + err_msg) if err_msg else "")
        )
    except Exception: pass
    app._update_record_button_state()
    return False


def _on_record_eos(app):
    if getattr(app, "_recording", False):
        app._stop_recording(show_save_dialog=True)
    return False


def _destroy_record_pipeline(app):
    pipe = getattr(app, "_record_pipeline", None)
    app._record_pipeline = None
    wid = getattr(app, "_record_bus_watch_id", 0) or 0
    app._record_bus_watch_id = 0
    if pipe is not None:
        try:
            bus = pipe.get_bus()
            if wid:
                try: bus.disconnect(wid)
                except Exception: pass
            try: bus.remove_signal_watch()
            except Exception: pass
        except Exception: pass
        try:
            pipe.set_state(Gst.State.NULL)
            pipe.get_state(500 * Gst.MSECOND)
        except Exception: pass


def _stop_recording(app, show_save_dialog=True):
    if not getattr(app, "_recording", False) and not getattr(
        app, "_record_pipeline", None
    ):
        return
    app._recording = False
    tmp = getattr(app, "_record_temp_path", None)
    app._record_temp_path = None
    pipe = getattr(app, "_record_pipeline", None)
    if pipe is not None:
        try:
            pipe.send_event(Gst.Event.new_eos())
            bus = pipe.get_bus()
            if bus is not None:
                bus.timed_pop_filtered(
                    5 * Gst.SECOND,
                    Gst.MessageType.EOS | Gst.MessageType.ERROR,
                )
        except Exception as exc:
            print("record EOS:", exc, file=sys.stderr)
        try:
            pipe.set_state(Gst.State.NULL)
            pipe.get_state(2 * Gst.SECOND)
        except Exception: pass
        try: app._destroy_record_pipeline()
        except Exception: pass
    app._update_record_button_state()
    if not show_save_dialog:
        try:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
        except Exception: pass
        return
    size = 0
    try:
        if tmp and os.path.isfile(tmp):
            size = os.path.getsize(tmp)
    except Exception:
        size = 0
    if not tmp or not os.path.isfile(tmp) or size < 256:
        try:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
        except Exception: pass
        try: app.status_label.set_text(app.tr("Enregistrement vide ou impossible"))
        except Exception: pass
        return
    app._prompt_save_recording(tmp)


