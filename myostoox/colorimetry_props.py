# -*- coding: utf-8 -*-
"""Module extrait pour Myostoox.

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


is_pure_audio_file = None
is_cdda = None
is_video_file = None
is_dvd = None
is_bluray = None
is_stream = None

_MAIN_NAMES = (
    "is_pure_audio_file",
    "is_cdda",
    "is_video_file",
    "is_dvd",
    "is_bluray",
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


def _dims_are_4k(dims):
    try:
        if dims is not None and len(dims) >= 2:
            return int(dims[0] or 0) >= 3840 or int(dims[1] or 0) >= 2160
    except Exception:
        pass
    return False


def _probe_video_size_for_colorimetry(app):
    try:
        pipe = app._active_pipeline()
        if pipe is None: return
        ok, w = pipe.query_duration(Gst.Format.TIME)
    except Exception: pass
    width = height = 0
    try:
        pipe = app._active_pipeline()
        if pipe is None: return
        try:
            pad = pipe.emit("get-video-pad", 0)
        except Exception:
            pad = None
        if pad is None:
            try:
                pad = pipe.get_static_pad("src")
            except Exception:
                pad = None
        caps = None
        if pad is not None:
            caps = pad.get_current_caps()
            if caps is None:
                caps = pad.query_caps(None)
        if caps is not None and not caps.is_empty():
            st = caps.get_structure(0)
            if st is not None:
                ok, width = st.get_int("width")
                if not ok:
                    width = 0
                ok, height = st.get_int("height")
                if not ok:
                    height = 0
    except Exception:
        width = height = 0
    if width or height:
        app._maybe_disable_colorimetry_for_4k(width, height)

def _maybe_disable_colorimetry_for_4k(app, width=None, height=None):
    try:
        w = int(width or 0)
        h = int(height or 0)
    except Exception:
        w = h = 0
    if w <= 0 and h <= 0: return
    is_4k = (w >= 3840) or (h >= 2160)
    if not is_4k: return
    if not bool(getattr(app, "colorimetry_enabled", False)): return
    app.colorimetry_enabled = False
    try: app._apply_video_colorimetry()
    except Exception: pass
    # Retirer le filtre déjà en place (c'est lui qui coûte en 4K) : sans cela
    # la case est décochée mais le pipeline reste chargé.
    try:
        if (
            getattr(app, "_video_color_bin", None) is not None
            or getattr(app, "_custom_vbalance", None) is not None
        ):
            GLib.idle_add(lambda: (app._apply_colorimetry_state(), False)[1])
    except Exception: pass
    try: app._update_colorimetry_menu_sensitivity()
    except Exception: pass
    try:
        item = getattr(app, "colorimetry_check_item", None) or getattr(
            app, "colorimetry_menu_item", None
        )
        if item is not None and hasattr(item, "set_active"):
            try:
                item.handler_block_by_func(app.toggle_colorimetry_enabled)
                item.set_active(False)
                item.handler_unblock_by_func(app.toggle_colorimetry_enabled)
            except Exception:
                item.set_active(False)
    except Exception: pass
    try:
        app.status_label.set_text(
            app.tr("Colorimétrie") + " — 4K"
        )
    except Exception: pass
    try: app.save_state()
    except Exception: pass
def _colorimetry_allowed(app):
    path = getattr(app, "current_path", None)
    if not path: return False
    if is_pure_audio_file(path) or is_cdda(path): return False
    if _dims_are_4k(getattr(app, "_current_video_dims", None)): return False  # 4K : coût trop élevé
    if is_video_file(path) or is_dvd(path) or is_bluray(path): return True
    if getattr(app, "current_is_video", False): return True
    if is_stream(path) and (
        getattr(app, "bouquet_active", False)
        or getattr(app, "_prefer_video", False)
    ):
        return True
    return False

def _update_colorimetry_menu_sensitivity(app):
    # État cohérent avant d'afficher : 4K impossible ; HDR et colorimétrie
    # jamais cochés ensemble (le HDR l'emporte en cas de conflit au chargement).
    try:
        if bool(getattr(app, "colorimetry_enabled", False)):
            dims = getattr(app, "_current_video_dims", None)
            if _dims_are_4k(dims):
                app._maybe_disable_colorimetry_for_4k(dims[0], dims[1])
            if bool(getattr(app, "colorimetry_enabled", False)) and bool(
                getattr(app, "hdr_tonemap_enabled", False)
            ):
                app.colorimetry_enabled = False
    except Exception: pass
    allowed = False
    try:
        allowed = app._colorimetry_allowed()
    except Exception:
        allowed = False
    enabled = bool(getattr(app, "colorimetry_enabled", False))
    for attr in (
        "colorimetry_menu_item",
        "colorimetry_check_item",
        "colorimetry_adjust_item",
    ):
        item = getattr(app, attr, None)
        if item is None: continue
        try:
            if attr == "colorimetry_adjust_item":
                item.set_sensitive(allowed and enabled)
            else:
                item.set_sensitive(allowed)
        except Exception: pass
    check = getattr(app, "colorimetry_check_item", None)
    if check is not None:
        try:
            if bool(check.get_active()) != enabled:
                check.handler_block_by_func(app.toggle_colorimetry_enabled)
                check.set_active(enabled)
                check.handler_unblock_by_func(app.toggle_colorimetry_enabled)
        except Exception:
            try: check.set_active(enabled)
            except Exception: pass
    if not allowed:
        win = getattr(app, "colorimetry_window", None)
        if win is not None:
            try: win.destroy()
            except Exception: pass
def _apply_color_props_to(app, balance, gamma):
    if balance is not None:
        for prop, val in (
            ("brightness", float(app.color_brightness)),
            ("contrast", float(app.color_contrast)),
            ("saturation", float(app.color_saturation)),
        ):
            try: balance.set_property(prop, val)
            except Exception: pass
    if gamma is not None:
        try: gamma.set_property("gamma", float(app.color_gamma))
        except Exception: pass
def _apply_video_colorimetry(app):
    app._apply_color_props_to(
        getattr(app, "_video_balance", None),
        getattr(app, "_video_gamma", None),
    )
    app._apply_color_props_to(
        getattr(app, "_custom_vbalance", None),
        getattr(app, "_custom_vgamma", None),
    )


