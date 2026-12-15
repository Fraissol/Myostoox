# -*- coding: utf-8 -*-
"""Affichage des paroles LRC pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
try:
    from myostoox.playlist import is_video_file
except Exception:
    try:
        from playlist import is_video_file
    except Exception:
        def is_video_file(p):
            return False
import sys
import cairo

import gi
for _ns, _ver in (("Gtk", "3.0"), ("PangoCairo", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk, GLib, Pango
try:
    from gi.repository import PangoCairo
except Exception:
    PangoCairo = None


is_pure_audio_file = None
load_lyrics_for_file = None
is_dvd = None
is_bluray = None
is_stream = None

_MAIN_NAMES = (
    "is_pure_audio_file",
    "load_lyrics_for_file",
    "is_dvd",
    "is_bluray",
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


def toggle_lyrics(app, menuitem=None):
    if menuitem is not None and hasattr(menuitem, "get_active"):
        app.lyrics_enabled = bool(menuitem.get_active())
    else:
        app.lyrics_enabled = not getattr(app, "lyrics_enabled", False)
    if app.lyrics_enabled:
        app.status_label.set_text(app.tr("Paroles activées"))
        app._refresh_lyrics_for_current()
    else:
        app.status_label.set_text(app.tr("Paroles désactivées"))
        app._hide_lyrics_display()
    try: app.save_state()
    except Exception: pass

def _hide_lyrics_display(app):
    was = bool(getattr(app, "lyrics_mode", False))
    app.lyrics_mode = False
    app.lyrics_data = None
    app.lyrics_current_index = -1
    path = getattr(app, "current_path", None)
    real_video = bool(
        path
        and (
            is_video_file(path)
            or (is_dvd(path) if callable(is_dvd) else False)
            or (is_bluray(path) if callable(is_bluray) else False)
            or (
                callable(is_stream)
                and is_stream(path)
                and (
                    getattr(app, "bouquet_active", False)
                    or getattr(app, "_prefer_video", False)
                )
            )
        )
    )
    if was and not real_video:
        try: app.show_video_area(False)
        except Exception: pass
    try:
        if app.video_area is not None:
            app.video_area.queue_draw()
    except Exception: pass


def _refresh_lyrics_for_current(app):
    path = getattr(app, "current_path", None)
    dbg = bool(os.environ.get("MYOSTOOX_DEBUG", "").strip())
    if not getattr(app, "lyrics_enabled", False):
        app._lyrics_loaded_for = None
        app._hide_lyrics_display()
        return
    if not path or not is_pure_audio_file(path):
        app._lyrics_loaded_for = None
        app._hide_lyrics_display()
        return
    data = None
    try:
        data = load_lyrics_for_file(path)
    except Exception as e:
        print("load_lyrics_for_file:", e, file=sys.stderr)
        data = None
    if dbg:
        print(
            "[lyrics] path=%s data=%s" % (path, "OK" if data else "None"),
            file=sys.stderr,
        )
    app.lyrics_data = data
    app.lyrics_current_index = -1
    if data is None:
        app._lyrics_loaded_for = None
        app.lyrics_mode = False
        try: app.show_video_area(False)
        except Exception: pass
        app.status_label.set_text(app.tr("Aucune parole trouvée"))
        return
    app._lyrics_loaded_for = path
    app.lyrics_mode = True
    try:
        if hasattr(app, "video_overlay"):
            app.video_overlay.show_all()
            app.video_overlay.show()
        if app.video_area is not None:
            app.video_area.show()
            if getattr(app, "is_fullscreen", False) or bool(
                getattr(app, "hide_playlist_mode", False)
            ):
                app.video_area.set_size_request(-1, -1)
            else:
                app.video_area.set_size_request(-1, 120)
        app.current_is_video = False
        if bool(getattr(app, "playlist_only_mode", False)):
            try:
                app._apply_playlist_only_mode()
            except Exception:
                try:
                    app._apply_video_playlist_split()
                    GLib.idle_add(app._apply_video_playlist_split)
                except Exception: pass
        else:
            try:
                app._apply_video_playlist_split()
                GLib.idle_add(app._apply_video_playlist_split)
            except Exception: pass
        if hasattr(app, "osd_label"):
            app.osd_label.hide()
    except Exception as e:
        print("lyrics show area:", e, file=sys.stderr)
    try:
        if app.video_area is not None:
            app.video_area.queue_draw()
    except Exception: pass
    app._update_lyrics_index(
        getattr(app, "_last_known_position", 0.0) or 0.0
    )


def _ensure_lyrics_visible(app, path):
    """Filet de sécurité : ré-affiche les paroles si l'état a été perdu."""
    try:
        if getattr(app, "_app_closing", False): return False
        if path != getattr(app, "current_path", None): return False
        if getattr(app, "_lyrics_loaded_for", None) != path: return False
        if not getattr(app, "lyrics_enabled", False): return False
        va = getattr(app, "video_area", None)
        vo = getattr(app, "video_overlay", None)
        shown = bool(
            getattr(app, "lyrics_mode", False)
            and va is not None and va.get_visible()
            and vo is not None and vo.get_visible()
        )
        if not shown:
            if bool(os.environ.get("MYOSTOOX_DEBUG", "").strip()):
                print("[lyrics] état perdu → réaffichage", file=sys.stderr)
            app._refresh_lyrics_for_current()
    except Exception as e:
        print("ensure lyrics:", e, file=sys.stderr)
    return False


def _update_lyrics_index(app, position_sec):
    data = getattr(app, "lyrics_data", None)
    if not data or not data.get("timed"): return
    lines = data.get("lines") or []
    if not lines: return
    idx = -1
    for i, (sec, _txt) in enumerate(lines):
        if sec is not None and sec <= position_sec + 0.05:
            idx = i
        else:
            break
    if idx != app.lyrics_current_index:
        app.lyrics_current_index = idx
        try:
            if app.video_area is not None:
                app.video_area.queue_draw()
        except Exception: pass


def _draw_lyrics(app, widget, cr):
    allocation = widget.get_allocation()
    w = max(1, allocation.width)
    h = max(1, allocation.height)
    transparent = bool(getattr(app, "lyrics_transparent_bg", False))
    cr.save()
    cr.set_operator(cairo.OPERATOR_SOURCE)
    if transparent:
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
    else:
        cr.set_source_rgb(0.04, 0.05, 0.07)
    cr.paint()
    cr.restore()
    cr.set_operator(cairo.OPERATOR_OVER)
    data = getattr(app, "lyrics_data", None)
    if not data or not data.get("lines"):
        app._cairo_center_text(
            cr, w, h, app.tr("Aucune parole trouvée"), 22, (0.55, 0.58, 0.62)
        )
        return
    lines = data["lines"]
    timed = bool(data.get("timed"))
    margin_x = max(24, int(w * 0.08))
    line_h = max(28, int(h * 0.055))
    font_size = max(14, min(32, int(line_h * 0.72)))
    active_size = int(font_size * 1.25)
    if timed:
        cur = getattr(app, "lyrics_current_index", -1)
        center_y = h * 0.45
        for i, (_sec, txt) in enumerate(lines):
            y = center_y + (i - max(0, cur)) * line_h
            if y < -line_h or y > h + line_h: continue
            is_active = i == cur
            if is_active:
                color = (0.95, 0.97, 1.0)
                size = active_size
                weight = cairo.FONT_WEIGHT_BOLD
            else:
                dist = abs(i - cur) if cur >= 0 else i
                alpha = max(0.25, 1.0 - dist * 0.18)
                color = (
                    0.55 * alpha + 0.2,
                    0.58 * alpha + 0.2,
                    0.62 * alpha + 0.22,
                )
                size = font_size
                weight = cairo.FONT_WEIGHT_NORMAL
            app._cairo_draw_line(
                cr, txt, margin_x, y, w - 2 * margin_x, size, color, weight
            )
    else:
        n = len(lines)
        pos = float(getattr(app, "_last_known_position", 0.0) or 0.0)
        speed = line_h / 3.2
        offset = (pos * speed) % max(line_h, n * line_h + h * 0.5)
        start_y = h * 0.25 - offset
        for i, (_sec, txt) in enumerate(lines):
            y = start_y + i * line_h
            if y < -line_h or y > h + line_h: continue
            mid = h * 0.45
            dist = abs(y - mid) / max(1.0, h * 0.4)
            alpha = max(0.3, 1.0 - dist)
            color = (
                0.75 * alpha + 0.15,
                0.78 * alpha + 0.15,
                0.82 * alpha + 0.18,
            )
            size = font_size if dist > 0.15 else active_size
            weight = (
                cairo.FONT_WEIGHT_BOLD
                if dist <= 0.15
                else cairo.FONT_WEIGHT_NORMAL
            )
            app._cairo_draw_line(
                cr, txt, margin_x, y, w - 2 * margin_x, size, color, weight
            )


def _apply_lyrics_transparent_surface(app):
    transparent = bool(getattr(app, "lyrics_transparent_bg", False))
    for attr in ("video_area", "video_overlay"):
        w = getattr(app, attr, None)
        if w is None:
            continue
        try:
            w.set_app_paintable(True)
        except Exception:
            pass
        try:
            ctx = w.get_style_context()
            if transparent:
                ctx.add_class("lyrics-transparent")
            else:
                ctx.remove_class("lyrics-transparent")
        except Exception:
            pass
        try:
            if transparent:
                rgba = Gdk.RGBA(red=0, green=0, blue=0, alpha=0)
                w.override_background_color(Gtk.StateFlags.NORMAL, rgba)
                w.override_background_color(Gtk.StateFlags.ACTIVE, rgba)
                w.override_background_color(Gtk.StateFlags.PRELIGHT, rgba)
            else:
                w.override_background_color(Gtk.StateFlags.NORMAL, None)
                w.override_background_color(Gtk.StateFlags.ACTIVE, None)
                w.override_background_color(Gtk.StateFlags.PRELIGHT, None)
        except Exception:
            pass
        try:
            w.queue_draw()
            win = w.get_window()
            if win is not None:
                win.invalidate_rect(None, True)
        except Exception:
            pass


def _on_lyrics_transparent_toggled(app, menuitem):
    app.lyrics_transparent_bg = bool(menuitem.get_active())
    try: app.save_state()
    except Exception: pass
    try:
        app._apply_lyrics_transparent_surface()
    except Exception as e:
        print("lyrics transparent surface:", e, file=sys.stderr)
    try:
        app.status_label.set_text(
            app.tr("Fond transparent des paroles activé")
            if app.lyrics_transparent_bg
            else app.tr("Fond transparent des paroles désactivé")
        )
    except Exception: pass

