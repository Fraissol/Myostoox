# -*- coding: utf-8 -*-
"""Gestion des pochettes pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys

import gi
for _ns, _ver in (("Gtk", "3.0"), ("GdkPixbuf", "2.0"), ("Gio", "2.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, GdkPixbuf, Gio, GLib


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
trim_memory = None

_MAIN_NAMES = (
    "trim_memory",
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


def set_default_cover(app):
    try:
        app.cover.set_from_icon_name("audio-x-generic", Gtk.IconSize.DIALOG)
    except Exception:
        app.cover.clear()


def set_cover(app, data, for_path=None):
    if not data:
        app.set_default_cover()
        return
    try:
        if isinstance(data, memoryview):
            data = data.tobytes()
        elif isinstance(data, bytearray):
            data = bytes(data)
        elif not isinstance(data, bytes):
            data = bytes(data)
    except Exception:
        app.set_default_cover()
        return
    if not data:
        app.set_default_cover()
        return
    if for_path:
        try:
            cache = getattr(app, "_cover_pixbuf_cache", None)
            if cache is not None and for_path in cache:
                try: cache.move_to_end(for_path)
                except Exception: pass
                try:
                    app.cover.set_from_pixbuf(cache[for_path])
                    return
                except Exception: pass
        except Exception: pass
    pixbuf = None
    try:
        target_px = max(64, int(COVER_DECODE_MAX_PX))
    except Exception:
        target_px = 256
    try:
        gbytes = GLib.Bytes.new(data)
        stream = Gio.MemoryInputStream.new_from_bytes(gbytes)
        pixbuf = GdkPixbuf.Pixbuf.new_from_stream_at_scale(
            stream, target_px, target_px, True, None
        )
    except Exception:
        pixbuf = None
    if pixbuf is None:
        try:
            loader = GdkPixbuf.PixbufLoader()
            loader.write(data)
            loader.close()
            pixbuf = loader.get_pixbuf()
            if pixbuf is not None:
                w, h = pixbuf.get_width(), pixbuf.get_height()
                if max(w, h) > target_px:
                    sc = float(target_px) / float(max(w, h))
                    pixbuf = pixbuf.scale_simple(
                        max(1, int(w * sc)),
                        max(1, int(h * sc)),
                        GdkPixbuf.InterpType.BILINEAR,
                    )
        except Exception:
            pixbuf = None
    if pixbuf is None:
        mime_guess = None
        if data[:3] == b"\xff\xd8\xff":
            mime_guess = "image/jpeg"
        elif data[:8] == b"\x89PNG\r\n\x1a\n":
            mime_guess = "image/png"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            mime_guess = "image/webp"
        elif data[:6] in (b"GIF87a", b"GIF89a"):
            mime_guess = "image/gif"
        mimes = []
        if mime_guess:
            mimes.append(mime_guess)
        for m in ("image/jpeg", "image/png", "image/webp", "image/gif"):
            if m not in mimes:
                mimes.append(m)
        for mime in mimes:
            try:
                loader = GdkPixbuf.PixbufLoader.new_with_mime_type(mime)
                loader.write(data)
                loader.close()
                pixbuf = loader.get_pixbuf()
                if pixbuf is not None: break
            except Exception:
                pixbuf = None
    if pixbuf is None:
        app.set_default_cover()
        return
    try:
        width = pixbuf.get_width()
        height = pixbuf.get_height()
        if width <= 0 or height <= 0:
            app.set_default_cover()
            return
        size = min(width, height)
        x = max(0, (width - size) // 2)
        y = max(0, (height - size) // 2)
        if size > 0:
            pixbuf = pixbuf.new_subpixbuf(x, y, size, size)
        cs = app._ui_s(105)
        pixbuf = pixbuf.scale_simple(cs, cs, GdkPixbuf.InterpType.BILINEAR)
        app.cover.set_from_pixbuf(pixbuf)
        try:
            if for_path:
                if not hasattr(app, "_cover_pixbuf_cache") or app._cover_pixbuf_cache is None:
                    app._cover_pixbuf_cache = OrderedDict()
                app._cover_pixbuf_cache[for_path] = pixbuf
                try: app._cover_pixbuf_cache.move_to_end(for_path)
                except Exception: pass
                while len(app._cover_pixbuf_cache) > COVER_PIXBUF_CACHE_MAX:
                    try:
                        app._cover_pixbuf_cache.popitem(last=False)
                    except Exception:
                        break
        except Exception: pass
        try:
            if data is not None and len(data) > 512 * 1024:
                GLib.idle_add(lambda: (trim_memory(force=True, full=True), False)[1])
        except Exception: pass
    except Exception as exc:
        print("set_cover:", exc, file=sys.stderr)
        app.set_default_cover()

