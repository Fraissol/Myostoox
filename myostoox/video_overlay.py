# -*- coding: utf-8 -*-
"""Overlay vidéo et sinks pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys

GST_ELEMENT_DEBUG = bool(os.environ.get("MYOSTOOX_DEBUG_GST", "").strip())

import gi
for _ns, _ver in (("Gst", "1.0"), ("GstVideo", "1.0"), ("GLib", "2.0"), ("Gdk", "3.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst, GstVideo, GLib, Gdk


_HAS_PLAYER_MOD = None
_py = None

_MAIN_NAMES = (
    "_HAS_PLAYER_MOD",
    "_py",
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


def _ensure_video_sink(app):
    want_scale = True
    try:
        if _HAS_PLAYER_MOD and hasattr(_py, "_should_downscale_for_display"):
            want_scale = bool(_py._should_downscale_for_display(app, True))
        else:
            dims = getattr(app, "_current_video_dims", None)
            if dims is not None and len(dims) >= 2:
                h = int(dims[1] or 0)
                if h > 0 and h < 2000:
                    want_scale = False
    except Exception:
        want_scale = True
    want_hdr = False
    try:
        if _HAS_PLAYER_MOD and hasattr(_py, "hdr_tonemap_wanted"):
            want_hdr = bool(_py.hdr_tonemap_wanted(app))
    except Exception:
        want_hdr = False
    have_hdr = bool(getattr(app, "_video_sink_has_tonemap", False))
    have = getattr(app, "_video_sink_has_scale", None)
    # Sous-titres brûlés avant le shader HDR : le sink doit être reconstruit
    # quand l'état « burn voulu » ne correspond plus à celui du sink en place.
    want_burn = False
    try:
        if want_hdr and _HAS_PLAYER_MOD and hasattr(_py, "_hdr_burn_needed"):
            want_burn = bool(_py._hdr_burn_needed(app))
    except Exception:
        want_burn = False
    have_burn = bool(getattr(app, "_sink_burn_built", False))
    if (
        getattr(app, "_video_sink_is_real", False)
        and app.video_sink is not None
        and have is not None
        and bool(have) == bool(want_scale)
        and have_hdr == want_hdr
        and (not (want_hdr and have_hdr) or have_burn == want_burn)
    ):
        return app.video_sink
    try:
        if getattr(app, "_video_sink_is_real", False):
            try:
                app._release_real_video_sink()
            except Exception:
                app._video_sink_is_real = False
                app.video_sink = None
    except Exception:
        pass
    try:
        sink = app._create_video_sink(half_res=True)
    except Exception:
        sink = None
    if sink is None:
        return app.video_sink
    app.video_sink = sink
    app._video_sink_is_real = True
    try:
        app._video_sink_has_scale = bool(want_scale)
    except Exception:
        pass
    try:
        if app.player is not None:
            app.player.set_property("video-sink", sink)
    except Exception:
        pass
    return sink

def _release_real_video_sink(app):
    if not getattr(app, "_video_sink_is_real", False): return
    try:
        fake = Gst.ElementFactory.make("fakesink", "video_sink_placeholder")
        if fake is None: return
        try: fake.set_property("sync", False)
        except Exception: pass
        try: fake.set_property("async", False)
        except Exception: pass
        if app.player is not None:
            app.player.set_property("video-sink", fake)
        app.video_sink = fake
        app._video_sink_is_real = False
        try:
            app._video_sink_overlay = None
        except Exception:
            pass
        try: app._pause_pixbuf = None
        except Exception: pass
    except Exception as exc:
        print("release video sink:", exc, file=sys.stderr)



def _apply_av_sync_compensation(app, enable=True):
    try:
        if _HAS_PLAYER_MOD:
            _py._apply_av_sync_compensation(app, enable=False)
    except Exception:
        pass
    try:
        if app.player is not None and app.player.find_property("av-offset") is not None:
            app.player.set_property("av-offset", 0)
    except Exception:
        pass


def _on_decodebin_autoplug_sort(app, decodebin, pad, caps, factories):
    if not caps or not caps.to_string().startswith("video/x-h265"):
        return factories

    print(
        "\nMYOSTOOX AUTOPLUG-SORT AVANT :",
        [f.get_name() for f in factories],
        file=sys.stderr
    )

    try:
        ordered = sorted(
            factories,
            key=lambda f: (
                0 if f.get_name() == "vah265dec" else
                1 if f.get_name() == "avdec_h265" else
                2
            )
        )

        print(
            "MYOSTOOX AUTOPLUG-SORT APRES :",
            [f.get_name() for f in ordered],
            file=sys.stderr
        )

        return ordered

    except Exception as e:
        print(
            "MYOSTOOX AUTOPLUG-SORT ERROR:",
            repr(e),
            file=sys.stderr
        )
        return factories

def _debug_video_pad_caps(app, element):
    try:
        for pad in element.pads:
            if pad.get_direction() == Gst.PadDirection.SRC:
                caps = pad.get_current_caps()

                print(
                    "MYOSTOOX PAD CAPS:",
                    element.get_name(),
                    "=>",
                    caps.to_string() if caps else "NON NEGOCIEES",
                    file=sys.stderr
                )

    except Exception as e:
        print(
            "MYOSTOOX PAD CAPS ERROR:",
            repr(e),
            file=sys.stderr
        )

def _on_playbin_deep_element_added(app, bin, sub_bin, element):
    if GST_ELEMENT_DEBUG:
        return app._on_playbin_deep_element_added_debug(bin, sub_bin, element)
    try:
        from myostoox.player import _tune_playbin_element
        _tune_playbin_element(app, element)
    except Exception:
        pass
    try:
        factory = element.get_factory()
        if (
            factory is not None
            and factory.get_name() == "decodebin"
            and not getattr(element, "_myostoox_sort_connected", False)
        ):
            element.connect("autoplug-sort", app._on_decodebin_autoplug_sort)
            element._myostoox_sort_connected = True
    except Exception:
        pass

def _on_playbin_deep_element_added_debug(app, bin, sub_bin, element):
    try:
        from myostoox import gst_debug as _gstdebugmod
        return _gstdebugmod._on_playbin_deep_element_added_debug(app, bin, sub_bin, element)
    except Exception:
        return None

def _configure_playbin_buffers(app, audio_only=False):
    try:
        from myostoox.player import _configure_playbin_buffers as _fn
        return _fn(app, audio_only=audio_only)
    except Exception as e:
        print("configure_playbin_buffers:", e, file=sys.stderr)
        return None


def _set_spectrum_active_for_media(app, is_video):
    try:
        from myostoox import spectrum as _spectrummod
        return _spectrummod._set_spectrum_active_for_media(app, is_video)
    except Exception:
        return None

def _spectrum_messages_wanted(app):
    try:
        from myostoox import spectrum as _spectrummod
        return _spectrummod._spectrum_messages_wanted(app)
    except Exception:
        return False

def _visualizer_should_animate(app):
    try:
        from myostoox import spectrum as _spectrummod
        return _spectrummod._visualizer_should_animate(app)
    except Exception:
        return False


def _sync_spectrum_activity(app):
    try:
        from myostoox import spectrum as _spectrummod
        return _spectrummod._sync_spectrum_activity(app)
    except Exception:
        return None

def _ensure_visualizer_timer(app):
    try:
        from myostoox import spectrum as _spectrummod
        return _spectrummod._ensure_visualizer_timer(app)
    except Exception:
        return None

def _release_pause_pixbuf(app):
    app._pause_pixbuf = None

def _cache_video_window_handle(app):
    if app.video_area is None: return None
    try:
        if not app.video_area.get_realized():
            app.video_area.realize()
        try:
            if not app.video_area.get_mapped():
                app.video_area.show()
                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
        except Exception: pass
        window = app.video_area.get_window()
        if window is None: return None
        try: window.ensure_native()
        except Exception: pass
        xid = window.get_xid()
        if xid and xid != 0:
            app._video_window_handle = xid
            return xid
    except Exception as e:
        print("Erreur cache window handle:", e, file=sys.stderr)
    return None

def _iter_video_overlay_targets(app, root):
    """Yield elements that can take an X11 window handle (unwrap bins)."""
    if root is None:
        return
    seen = set()
    stack = [root]
    while stack:
        el = stack.pop()
        if el is None:
            continue
        try:
            i = id(el)
            if i in seen:
                continue
            seen.add(i)
        except Exception:
            pass
        yield el
        try:
            it = el.iterate_elements()
        except Exception:
            it = None
        if it is None:
            continue
        try:
            while True:
                ok, child = it.next()
                if not ok:
                    break
                stack.append(child)
        except Exception:
            pass

def _apply_video_overlay_handle(app, sink=None):
    handle = getattr(app, "_video_window_handle", None)
    if not handle:
        handle = app._cache_video_window_handle()
    if not handle:
        return False
    targets = []
    ov = getattr(app, "_video_sink_overlay", None)
    if ov is not None:
        targets.append(ov)
    if sink is not None:
        targets.append(sink)
    vs = getattr(app, "video_sink", None)
    if vs is not None:
        targets.append(vs)
    ok = False
    tried = set()
    for root in targets:
        for target in app._iter_video_overlay_targets(root):
            try:
                tid = id(target)
                if tid in tried:
                    continue
                tried.add(tid)
            except Exception:
                pass
            try:
                if isinstance(target, GstVideo.VideoOverlay):
                    GstVideo.VideoOverlay.set_window_handle(target, handle)
                    ok = True
                elif hasattr(target, "set_window_handle"):
                    target.set_window_handle(handle)
                    ok = True
            except Exception as e:
                print("apply overlay handle:", e, file=sys.stderr)
    return ok

def on_sync_message(app, bus, message):
    try:
        if not GstVideo.is_video_overlay_prepare_window_handle_message(message): return
    except Exception:
        structure = message.get_structure()
        if structure is None: return
        if structure.get_name() != "prepare-window-handle": return
    handle = app._video_window_handle
    if handle is None:
        handle = app._cache_video_window_handle()
    if handle is None: return
    try:
        sink = message.src
        if isinstance(sink, GstVideo.VideoOverlay):
            GstVideo.VideoOverlay.set_window_handle(sink, handle)
        elif hasattr(sink, "set_window_handle"):
            sink.set_window_handle(handle)
        app._apply_video_overlay_handle(sink)
    except Exception as e:
        print("Erreur prepare-window-handle:", e, file=sys.stderr)

def _nudge_video_redraw(app):
    if not app.current_is_video or app.video_sink is None: return False
    try:
        if isinstance(app.video_sink, GstVideo.VideoOverlay):
            GstVideo.VideoOverlay.expose(app.video_sink)
        if app.video_area is not None:
            app.video_area.queue_draw()
    except Exception: pass
    return False

