# -*- coding: utf-8 -*-
"""Modes compacts de Myostoox : mini-lecteur (bannière, titre défilant) et
nano-lecteur (bannière, playlist latérale, infobulle, habillage), avec la
géométrie de leurs fenêtres et le retour à l'interface normale.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`),
exactement comme dans menus.py, dialogs.py et playlist_view.py.

Les constantes et fonctions utilitaires définies dans le module principal
(APP_NAME, is_stream, format_time, ...) sont injectées par bind(globals())
au chargement du main : cela évite un import circulaire et garantit que ce
module utilise les mêmes objets que le main.
"""

import os
import sys

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gdk", "3.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk, GLib, Pango
try:
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import PangoCairo
except Exception:
    PangoCairo = None


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
APP_NAME = None
format_time = None
get_cdda_track_number = None
is_cdda = None
is_special_source = None
is_stream = None

_MAIN_NAMES = (
    "APP_NAME",
    "format_time",
    "get_cdda_track_number",
    "is_cdda",
    "is_special_source",
    "is_stream",
)


def bind(ns):
    """Reçoit les globales du module principal (appeler avec globals()).

    Retourne la liste des noms attendus mais absents de `ns`.
    """
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


# ----------------------------------------------------------------------
# Mini-lecteur : bannière et titre défilant
# ----------------------------------------------------------------------

def toggle_mini_player(app, *args):
    if bool(getattr(app, "pure_spectrum_mode", False)):
        try:
            app.pure_spectrum_mode = False
            app._apply_pure_spectrum_mode()
        except Exception:
            pass
    want = not bool(getattr(app, "mini_player_mode", False))
    if want:
        app.nano_player_mode = False
        app.mini_player_mode = True
    else:
        app.mini_player_mode = False
        app.nano_player_mode = False
    app._apply_compact_player_mode()
    try: app.save_state()
    except Exception: pass


def toggle_mini_banner(app, *args):
    app.mini_banner_enabled = not getattr(app, "mini_banner_enabled", True)
    app._apply_mini_banner_state()
    try: app.save_state()
    except Exception: pass


def _mini_banner_effectively_on(app):
    if not bool(getattr(app, "mini_player_mode", False)):
        return False
    if bool(getattr(app, "nano_player_mode", False)):
        return False
    if bool(getattr(app, "mini_banner_enabled", True)):
        return True
    if bool(getattr(app, "playlist_only_mode", False)):
        return True
    return False


def _apply_mini_banner_state(app):
    if not getattr(app, "mini_player_mode", False): return
    area = getattr(app, "mini_title_area", None)
    if area is None: return
    try:
        if app._mini_banner_effectively_on():
            app.set_title(APP_NAME)
            try:
                area.set_no_show_all(False)
                area.set_size_request(
                    -1, app._ui_s(app._MINI_MARQUEE_HEIGHT)
                )
                area.show()
            except Exception: pass
            app._mini_marquee_start()
        else:
            app._stop_mini_title_scroll()
            try:
                area.hide()
                area.set_no_show_all(True)
            except Exception: pass
        app._update_mini_title()
        try: app._resize_mini_window()
        except Exception: pass
    except Exception as e:
        print("mini banner:", e, file=sys.stderr)


def _on_mini_banner_button_press(app, widget, event):
    try:
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        if getattr(event, "button", 0) != 3:
            return False
    except Exception:
        return False
    try:
        path = getattr(app, "current_path", None)
        menu = app._build_playlist_context_menu(
            filename=path if path else None, multi=False
        )
        if menu is None:
            return False
        menu.show_all()
        menu.popup_at_pointer(event)
        return True
    except Exception as e:
        print("mini banner menu:", e, file=sys.stderr)
        return False


def _build_mini_title_marquee(app, main):
    area = Gtk.DrawingArea()
    area.set_size_request(-1, app._ui_s(app._MINI_MARQUEE_HEIGHT))
    area.set_hexpand(True)
    area.get_style_context().add_class("mini-title")
    area.connect("draw", app._mini_marquee_draw)
    area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    area.connect("button-press-event", app._on_mini_banner_button_press)
    area.set_no_show_all(True)
    area.hide()
    main.pack_start(area, False, False, 0)
    app.mini_title_area = area
    layout = area.create_pango_layout("")
    try:
        font_pt = max(8, int(round(9 * float(getattr(app, "ui_scale", 1.0) or 1.0))))
        layout.set_font_description(
            Pango.FontDescription.from_string(f"Sans Bold {font_pt}")
        )
    except Exception:
        try:
            layout.set_font_description(
                Pango.FontDescription.from_string(app._MINI_MARQUEE_FONT)
            )
        except Exception: pass
    app._mini_mq_layout = layout
    app._mini_mq_text = None
    app._mini_mq_text_w = 0
    app._mini_mq_text_h = 0
    app._mini_mq_offset = 0.0
    app._mini_mq_drawn = -1
    app._mini_mq_last_us = None
    app._mini_mq_pause_until = 0
    app._mini_mq_tick_id = 0


def _mini_marquee_start(app):
    area = getattr(app, "mini_title_area", None)
    if area is None: return
    area.show()
    if not app._mini_mq_tick_id:
        app._mini_mq_last_us = None
        app._mini_mq_tick_id = area.add_tick_callback(
            app._mini_marquee_tick
        )


def _stop_mini_title_scroll(app):
    area = getattr(app, "mini_title_area", None)
    tid = getattr(app, "_mini_mq_tick_id", 0) or 0
    if tid and area is not None:
        try: area.remove_tick_callback(tid)
        except Exception: pass
    app._mini_mq_tick_id = 0
    app._mini_mq_text = None
    app._mini_mq_offset = 0.0
    app._mini_mq_drawn = -1
    app._mini_mq_last_us = None


def _mini_marquee_tick(app, widget, frame_clock, *args):
    if not getattr(app, "mini_player_mode", False):
        app._mini_mq_tick_id = 0
        return False
    now = frame_clock.get_frame_time()  # microsecondes
    last = app._mini_mq_last_us
    app._mini_mq_last_us = now
    if last is None or not app._mini_mq_text: return True
    if now < app._mini_mq_pause_until: return True
    width = widget.get_allocated_width()
    text_w = app._mini_mq_text_w
    pad = app._ui_s(app._MINI_MARQUEE_PAD)
    if (not app._MINI_MARQUEE_ALWAYS_SCROLL) and text_w <= width - 2 * pad:
        if app._mini_mq_offset != 0.0:
            app._mini_mq_offset = 0.0
            app._mini_mq_drawn = -1
            widget.queue_draw()
        return True
    period = text_w + app._ui_s(app._MINI_MARQUEE_GAP)
    dt = min(0.1, max(0.0, (now - last) / 1000000.0))
    app._mini_mq_offset += (app._MINI_MARQUEE_SPEED * float(getattr(app, "ui_scale", 1.0) or 1.0)) * dt
    if app._mini_mq_offset >= period:
        app._mini_mq_offset = 0.0
        app._mini_mq_pause_until = (
            now + app._MINI_MARQUEE_PAUSE_MS * 1000
        )
    x = int(app._mini_mq_offset)
    if x != app._mini_mq_drawn:
        app._mini_mq_drawn = x
        widget.queue_draw()
    return True


def _mini_marquee_draw(app, widget, cr):
    width = widget.get_allocated_width()
    height = widget.get_allocated_height()
    ctx = widget.get_style_context()
    Gtk.render_background(ctx, cr, 0, 0, width, height)
    Gtk.render_frame(ctx, cr, 0, 0, width, height)
    layout = app._mini_mq_layout
    text_w = app._mini_mq_text_w
    if (
        layout is None
        or PangoCairo is None
        or not app._mini_mq_text
        or text_w <= 0
    ):
        return False
    rgba = ctx.get_color(Gtk.StateFlags.NORMAL)
    cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
    y = int(round((height - app._mini_mq_text_h) / 2.0))
    pad = app._ui_s(app._MINI_MARQUEE_PAD)
    def paint(x):
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, layout)
    scrolling = (
        app._MINI_MARQUEE_ALWAYS_SCROLL or text_w > width - 2 * pad
    )
    if not scrolling:
        paint(pad)
        return False
    period = text_w + app._ui_s(app._MINI_MARQUEE_GAP)
    x = pad - int(app._mini_mq_offset)
    while x < width:
        if x + text_w > 0:
            paint(x)
        x += period
    return False


def _compose_mini_banner_text(app):
    def _clean(s):
        return (s or "").strip()
    def _join(artist, title):
        artist, title = _clean(artist), _clean(title)
        if artist and title:
            low_t, low_a = title.casefold(), artist.casefold()
            if low_t == low_a or low_t.startswith(low_a + " —") or low_t.startswith(low_a + " -"): return title
            return "%s — %s" % (artist, title)
        return title or artist or ""
    path = getattr(app, "current_path", None)
    empty = app.tr("Aucun morceau sélectionné")
    if path and is_stream(path):
        station = _clean(
            getattr(app, "current_tv_name", None)
            or app.find_tv_name(path)
            or getattr(app, "current_radio_name", None)
            or app.find_radio_name(path)
        )
        icy_title = _clean(getattr(app, "icy_title", None))
        icy_artist = _clean(getattr(app, "icy_artist", None))
        now = _join(icy_artist, icy_title)
        if station and now:
            low_s, low_n = station.casefold(), now.casefold()
            if low_n == low_s or low_n.startswith(low_s + " —") or low_n.startswith(low_s + " -"): return now
            return "%s — %s" % (station, now)
        return station or now or app.tr("En direct")
    if path and is_cdda(path):
        track = get_cdda_track_number(path) or 0
        title = app.tr("Piste ") + "%02d" % track
        artist = ""
        try: artist = _clean(app.bottom_artist.get_text())
        except Exception: pass
        if not artist or artist == app.tr("CD Audio"):
            try:
                t, a, *_rest = app.get_metadata(path, load_cover=False)
                if a:
                    artist = _clean(a)
                if t and _clean(t) and not _clean(t).startswith("Piste"):
                    title = _clean(t)
            except Exception: pass
        return _join(artist or app.tr("CD Audio"), title)
    title = artist = ""
    try:
        if hasattr(app, "bottom_title"):
            title = _clean(app.bottom_title.get_text())
        if hasattr(app, "bottom_artist"):
            artist = _clean(app.bottom_artist.get_text())
    except Exception: pass
    if title == empty:
        title = ""
    if not title and path:
        try:
            title = (
                os.path.basename(path)
                if not is_special_source(path)
                else path
            )
        except Exception:
            title = ""
    return _join(artist, title)


def _update_mini_title(app):
    if not getattr(app, "mini_player_mode", False):
        app._stop_mini_title_scroll()
        try: app.set_title(APP_NAME)
        except Exception: pass
        return
    try:
        title = app._compose_mini_banner_text()
    except Exception as exc:
        print("compose mini banner:", exc, file=sys.stderr)
        title = ""
    if not getattr(app, "mini_banner_enabled", True):
        try:
            app.set_title(
                "%s — %s" % (APP_NAME, title) if title else APP_NAME
            )
        except Exception: pass
        return
    if title == getattr(app, "_mini_mq_text", None): return
    app._mini_mq_text = title
    layout = getattr(app, "_mini_mq_layout", None)
    text_w = text_h = 0
    if layout is not None:
        try:
            layout.set_text(title or "", -1)
            text_w, text_h = layout.get_pixel_size()
        except Exception: pass
    app._mini_mq_text_w = text_w
    app._mini_mq_text_h = text_h
    app._mini_mq_offset = 0.0
    app._mini_mq_drawn = -1
    app._mini_mq_pause_until = (
        GLib.get_monotonic_time() + app._MINI_MARQUEE_PAUSE_MS * 1000
    )
    area = getattr(app, "mini_title_area", None)
    if area is not None:
        area.queue_draw()
    try: app._update_nano_tooltip()
    except Exception: pass


# ----------------------------------------------------------------------
# Nano-lecteur : bannière, playlist, infobulle, habillage
# ----------------------------------------------------------------------

def toggle_nano_player(app, *args):
    if bool(getattr(app, "pure_spectrum_mode", False)):
        try:
            app.pure_spectrum_mode = False
            app._apply_pure_spectrum_mode()
        except Exception:
            pass
    want = not bool(getattr(app, "nano_player_mode", False))
    if want:
        app.mini_player_mode = False
        app.nano_player_mode = True
        app.nano_banner_enabled = False
        # Ensure top bar is visible when coming from mini + hide playlist
        try:
            top = getattr(app, "top_bar", None)
            top_wrap = getattr(app, "top_bar_wrap", None)
            for w in (top, top_wrap):
                if w is not None:
                    w.set_no_show_all(False)
                    w.show()
        except Exception:
            pass
    else:
        app.nano_player_mode = False
        app.mini_player_mode = False
    app._apply_compact_player_mode()
    try: app.save_state()
    except Exception: pass


def toggle_nano_banner(app, *args):
    app.nano_banner_enabled = not bool(getattr(app, "nano_banner_enabled", False))
    if getattr(app, "nano_player_mode", False):
        app._apply_nano_banner_state()
    try: app.save_state()
    except Exception: pass


def toggle_nano_vertical(app, *args):
    app.nano_vertical = not bool(getattr(app, "nano_vertical", False))
    if getattr(app, "nano_player_mode", False):
        app._apply_compact_player_mode()
    try: app.save_state()
    except Exception: pass


def toggle_nano_playlist(app, *args):
    app.nano_playlist_enabled = not bool(
        getattr(app, "nano_playlist_enabled", False)
    )
    if getattr(app, "nano_player_mode", False):
        app._apply_compact_player_mode()
    try: app.save_state()
    except Exception: pass


def set_nano_playlist_side(app, side):
    side = "left" if str(side).lower() == "left" else "right"
    if getattr(app, "nano_playlist_side", "right") == side: return
    app.nano_playlist_side = side
    if getattr(app, "nano_player_mode", False) and getattr(
        app, "nano_playlist_enabled", False
    ):
        app._apply_compact_player_mode()
    try: app.save_state()
    except Exception: pass


def _apply_nano_playlist_layout(app):
    box = getattr(app, "nano_playlist_box", None)
    if box is None: return
    nano = bool(getattr(app, "nano_player_mode", False))
    enabled = bool(nano and getattr(app, "nano_playlist_enabled", False))
    main = None
    try:
        main = app.get_child()
    except Exception:
        main = None
    if not enabled:
        app._hide_nano_playlist_panel()
        try:
            if main is not None:
                main.set_orientation(Gtk.Orientation.VERTICAL)
        except Exception: pass
        return
    row_h = max(16, app._ui_s(20))
    pl_h = row_h * 8
    vertical = bool(getattr(app, "nano_vertical", False))
    side = getattr(app, "nano_playlist_side", "right") or "right"
    top_wrap = getattr(app, "top_bar_wrap", None) or getattr(app, "top_bar", None)
    try:
        box.set_no_show_all(False)
        scroll = getattr(app, "nano_playlist_scroll", None)
        tree = getattr(app, "nano_playlist_tree", None)
        for w in (scroll, tree):
            if w is not None:
                w.set_no_show_all(False)
        if vertical:
            pl_w = app._ui_s(180)
            box.set_size_request(pl_w, pl_h)
            if scroll is not None:
                scroll.set_size_request(pl_w, pl_h)
        else:
            box.set_size_request(-1, pl_h)
            if scroll is not None:
                scroll.set_size_request(-1, pl_h)
        try:
            box.set_hexpand(False)
            box.set_vexpand(False)
        except Exception: pass
        box.show_all()
        try:
            tree = getattr(app, "nano_playlist_tree", None)
            if tree is not None:
                try:
                    cur = getattr(app, "current_path", None)
                    if cur and tree.get_model() is not None:
                        model = tree.get_model()
                        it = model.get_iter_first()
                        while it is not None:
                            if model.get_value(it, app.COL_PATH) == cur:
                                path = model.get_path(it)
                                tree.get_selection().unselect_all()
                                tree.get_selection().select_path(path)
                                tree.set_cursor(path, None, False)
                                tree.scroll_to_cell(path, None, True, 0.5, 0)
                                break
                            it = model.iter_next(it)
                except Exception: pass
                tree.grab_focus()
        except Exception: pass
    except Exception as e:
        print("nano playlist show:", e, file=sys.stderr)
        return
    if main is None: return
    try:
        if vertical:
            main.set_orientation(Gtk.Orientation.HORIZONTAL)
            if side == "left":
                main.reorder_child(box, 0)
                if top_wrap is not None:
                    main.reorder_child(top_wrap, 1)
            else:
                if top_wrap is not None:
                    main.reorder_child(top_wrap, 0)
                main.reorder_child(box, 1)
        else:
            main.set_orientation(Gtk.Orientation.VERTICAL)
            if top_wrap is not None:
                main.reorder_child(top_wrap, 0)
            main.reorder_child(box, 1)
    except Exception as e:
        print("nano playlist reorder:", e, file=sys.stderr)


def _apply_nano_banner_state(app):
    if not getattr(app, "nano_player_mode", False): return
    area = getattr(app, "mini_title_area", None)
    if area is None: return
    try:
        if getattr(app, "nano_banner_enabled", False):
            app.set_title(APP_NAME)
            try:
                h = max(12, app._ui_s(10))
                area.set_size_request(-1, h)
            except Exception: pass
            app._mini_marquee_start()
        else:
            app._stop_mini_title_scroll()
            area.hide()
        app._update_mini_title()
        try: app._resize_nano_window()
        except Exception: pass
    except Exception as e:
        print("nano banner:", e, file=sys.stderr)


def _nano_tooltip_text(app):
    try:
        title = app._compose_mini_banner_text() or app.tr("Aucun morceau sélectionné")
    except Exception:
        title = app.tr("Aucun morceau sélectionné")
    lines = [title]
    path = getattr(app, "current_path", None)
    if path and not is_stream(path) and not is_cdda(path):
        try:
            t, a, al, y, dur, _c, tech = app.get_metadata(path, load_cover=False)
            if a:
                lines.append(a)
            if al:
                lines.append(al)
            if y:
                lines.append(str(y))
            if dur:
                lines.append(format_time(dur))
            fmt = (tech or {}).get("format") if isinstance(tech, dict) else None
            if fmt:
                lines.append(str(fmt))
        except Exception: pass
    elif path and is_stream(path):
        try:
            icy = (getattr(app, "icy_title", "") or "").strip()
            if icy and icy not in title:
                lines.append(icy)
        except Exception: pass
    out = []
    seen = set()
    for ln in lines:
        s = (ln or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return "\n".join(out) if out else APP_NAME


def _update_nano_tooltip(app):
    if not getattr(app, "nano_player_mode", False):
        try: app.set_tooltip_text(None)
        except Exception: pass
        for attr in (
            "top_bar", "top_bar_wrap", "nano_playlist_box",
            "nano_playlist_tree", "nano_playlist_scroll",
        ):
            w = getattr(app, attr, None)
            if w is not None:
                try: w.set_tooltip_text(None)
                except Exception: pass
        return
    text = None
    try:
        text = app._nano_tooltip_text()
    except Exception:
        text = APP_NAME
    for attr in (
        None,
        "top_bar",
        "top_bar_wrap",
        "nano_playlist_box",
        "nano_playlist_tree",
        "nano_playlist_scroll",
    ):
        w = app if attr is None else getattr(app, attr, None)
        if w is None: continue
        try: w.set_tooltip_text(text)
        except Exception: pass


def _nano_chrome_widgets(app):
    names = (
        "position_scale",
        "time_label",
        "mute_button",
        "volume_scale",
        "bluetooth_button",
    )
    out = []
    for n in names:
        w = getattr(app, n, None)
        if w is not None:
            out.append(w)
    return out


def _apply_nano_chrome(app, active):
    for w in app._nano_chrome_widgets():
        try:
            if active:
                w.hide()
            else:
                w.show()
        except Exception: pass
    marquee = getattr(app, "mini_title_area", None)
    if active and marquee is not None:
        try:
            app._stop_mini_title_scroll()
            marquee.hide()
        except Exception: pass


# ----------------------------------------------------------------------
# Géométrie des fenêtres compactes
# ----------------------------------------------------------------------

def _queue_resize_recursive(app, widget):
    if widget is None: return
    try: widget.queue_resize()
    except Exception: pass
    try:
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                app._queue_resize_recursive(child)
    except Exception: pass


def _resize_nano_window_deferred(app):
    if getattr(app, "nano_player_mode", False):
        app._resize_nano_window(_deferred=True)
    return False


def _resize_nano_window(app, _deferred=False):
    if not bool(getattr(app, "nano_player_mode", False)): return
    pl = bool(getattr(app, "nano_playlist_enabled", False))
    vertical = bool(getattr(app, "nano_vertical", False))
    row_h = max(16, app._ui_s(18))
    pl_h = row_h * 8
    pl_w = app._ui_s(180)
    top = getattr(app, "top_bar", None)
    measure = getattr(app, "top_bar_wrap", None) or top
    btn_w, btn_h = app._ui_s(210), app._ui_s(28)
    try:
        if measure is not None:
            app._queue_resize_recursive(measure)
            _min, nat = measure.get_preferred_size()
            nw = int(getattr(nat, "width", 0) or 0)
            nh = int(getattr(nat, "height", 0) or 0)
            if nw > 0:
                btn_w = nw
            if nh > 0:
                btn_h = nh
    except Exception: pass
    if vertical:
        btn_w = max(btn_w, app._ui_s(32))
        btn_h = max(btn_h, app._ui_s(180))
    else:
        btn_w = max(btn_w, app._ui_s(200))
        btn_h = max(btn_h, app._ui_s(26))
    banner_h = 0
    try:
        if bool(getattr(app, "nano_banner_enabled", False)):
            banner_h = max(12, app._ui_s(10))
    except Exception:
        banner_h = 0
    if pl:
        if vertical:
            w = btn_w + pl_w
            h = max(pl_h, btn_h) + banner_h
        else:
            w = max(btn_w, pl_w)
            h = btn_h + pl_h + banner_h
    else:
        w, h = btn_w, btn_h + banner_h
    w = max(1, int(w))
    h = max(1, int(h))
    try: app._apply_compact_fixed_geometry(w, h)
    except Exception: pass
    if not _deferred:
        try: GLib.timeout_add(150, app._resize_nano_window_deferred)
        except Exception: pass


def _apply_compact_fixed_geometry(app, width, height):
    try:
        if app.is_maximized():
            app.unmaximize()
    except Exception: pass
    try:
        if bool(getattr(app, "is_fullscreen", False)):
            try: app.unfullscreen()
            except Exception: pass
    except Exception: pass
    try: app.set_resizable(False)
    except Exception: pass
    w = max(1, int(width))
    h = max(1, int(height))
    try: app.set_size_request(1, 1)
    except Exception: pass
    try: app.resize(w, h)
    except Exception: pass
    try: app.set_size_request(w, h)
    except Exception: pass


def _resize_mini_window(app):
    if not bool(getattr(app, "mini_player_mode", False)): return
    if bool(getattr(app, "nano_player_mode", False)): return
    marquee = getattr(app, "mini_title_area", None)
    top = getattr(app, "top_bar", None)
    top_wrap = getattr(app, "top_bar_wrap", None) or top
    banner_on = app._mini_banner_effectively_on()
    if marquee is not None:
        try:
            if banner_on:
                marquee.set_no_show_all(False)
                marquee.set_size_request(
                    -1, app._ui_s(app._MINI_MARQUEE_HEIGHT)
                )
                marquee.show()
            else:
                app._stop_mini_title_scroll()
                marquee.hide()
                marquee.set_no_show_all(True)
        except Exception: pass
    mini_w = app._ui_s(520)
    btn_h = app._ui_s(40)
    banner_h = 0
    try:
        measure = top_wrap or top
        if measure is not None:
            app._queue_resize_recursive(measure)
            _min, nat = measure.get_preferred_size()
            nw = int(getattr(nat, "width", 0) or 0)
            nh = int(getattr(nat, "height", 0) or 0)
            if nw > 0:
                mini_w = max(mini_w, nw)
            if nh > 0:
                btn_h = nh
    except Exception: pass
    if banner_on and marquee is not None:
        try:
            app._queue_resize_recursive(marquee)
            _min, nat = marquee.get_preferred_size()
            mh = int(getattr(nat, "height", 0) or 0)
            if mh > 0:
                banner_h = mh
            else:
                banner_h = app._ui_s(app._MINI_MARQUEE_HEIGHT)
        except Exception:
            banner_h = app._ui_s(app._MINI_MARQUEE_HEIGHT)
    mini_h = max(1, int(btn_h) + int(banner_h))
    try: app._apply_compact_fixed_geometry(mini_w, mini_h)
    except Exception: pass


# ----------------------------------------------------------------------
# Application des modes compacts
# ----------------------------------------------------------------------

def _restore_normal_ui_widgets(app):
    for attr in (
        "content_paned",
        "playlist_box",
        "playlist_scroll",
        "tree",
        "search_row",
        "search_entry",
        "visualizer",
        "video_overlay",
        "video_area",
        "bottom_bar_wrap",
        "bottom_bar",
        "top_bar_wrap",
        "top_bar",
        "position_scale",
        "time_label",
        "mute_button",
        "volume_scale",
        "bluetooth_button",
    ):
        w = getattr(app, attr, None)
        if w is None: continue
        try: w.set_no_show_all(False)
        except Exception: pass
    try:
        main = app.get_child()
        if main is not None:
            main.set_orientation(Gtk.Orientation.VERTICAL)
    except Exception: pass
    top = getattr(app, "top_bar", None)
    try:
        if top is not None:
            top.set_orientation(Gtk.Orientation.HORIZONTAL)
    except Exception: pass
    for attr in ("top_bar_wrap", "top_bar", "content_paned"):
        w = getattr(app, attr, None)
        if w is not None:
            try: w.show()
            except Exception: pass
    for attr in ("playlist_box", "playlist_scroll", "search_row", "search_entry", "tree"):
        w = getattr(app, attr, None)
        if w is not None:
            try: w.show()
            except Exception: pass
    try:
        tree = getattr(app, "tree", None)
        if tree is not None:
            tree.set_headers_visible(
                not bool(getattr(app, "playlist_only_mode", False))
            )
    except Exception: pass
    try:
        vis = getattr(app, "visualizer", None)
        if vis is not None:
            vis.show()
    except Exception: pass
    app._apply_nano_chrome(False)
    try: app._apply_metadata_panel_visibility()
    except Exception: pass
    try:
        if getattr(app, "current_is_video", False):
            app.show_video_area(True)
        elif getattr(app, "lyrics_mode", False):
            app._refresh_lyrics_for_current()
        else:
            app.show_video_area(False)
    except Exception: pass
    try: app._hide_nano_playlist_panel()
    except Exception: pass
    marquee = getattr(app, "mini_title_area", None)
    if marquee is not None:
        try:
            app._stop_mini_title_scroll()
            marquee.hide()
        except Exception: pass
    try:
        if bool(getattr(app, "playlist_only_mode", False)):
            app._apply_playlist_only_mode()
    except Exception: pass


def _apply_compact_player_mode(app):
    if bool(getattr(app, "pure_spectrum_mode", False)):
        return
    if getattr(app, "nano_player_mode", False) and getattr(
        app, "mini_player_mode", False
    ):
        app.mini_player_mode = False
    nano = bool(getattr(app, "nano_player_mode", False))
    mini = bool(getattr(app, "mini_player_mode", False)) and not nano
    marquee = getattr(app, "mini_title_area", None)
    top = getattr(app, "top_bar", None)
    top_wrap = getattr(app, "top_bar_wrap", None) or top
    try:
        if nano or mini:
            if app._normal_size is None:
                try:
                    app._normal_size = app.get_size()
                except Exception:
                    app._normal_size = (950, 620)
            try:
                child = app.get_child()
                nano_pl = getattr(app, "nano_playlist_box", None)
                if child is not None:
                    for c in child.get_children():
                        if c is top_wrap or c is top:
                            try: c.show()
                            except Exception: pass
                        elif c is marquee:
                            continue
                        elif c is nano_pl:
                            continue
                        else:
                            try: c.hide()
                            except Exception: pass
            except Exception: pass
            try: app._apply_window_layer()
            except Exception: pass
            try: app.set_title(APP_NAME)
            except Exception: pass
            if nano:
                try: app.get_style_context().add_class("nano-mode")
                except Exception: pass
                # Force top bar visible (may have been hidden by hide_playlist)
                try:
                    for attr in ("top_bar", "top_bar_wrap"):
                        w = getattr(app, attr, None)
                        if w is not None:
                            w.set_no_show_all(False)
                            w.show()
                except Exception:
                    pass
                try:
                    if top is not None:
                        if getattr(app, "nano_vertical", False):
                            top.set_orientation(Gtk.Orientation.VERTICAL)
                        else:
                            top.set_orientation(Gtk.Orientation.HORIZONTAL)
                except Exception: pass
                app._apply_nano_chrome(True)
                for attr in (
                    "content_paned",
                    "bottom_bar_wrap",
                    "bottom_bar",
                    "video_overlay",
                ):
                    w = getattr(app, attr, None)
                    if w is not None:
                        try: w.hide()
                        except Exception: pass
                if marquee is not None:
                    try:
                        app._stop_mini_title_scroll()
                        marquee.hide()
                    except Exception: pass
                try:
                    app._apply_nano_playlist_layout()
                except Exception as e:
                    print("nano playlist layout:", e, file=sys.stderr)
                try: app._resize_nano_window()
                except Exception: pass
                try: app._update_nano_tooltip()
                except Exception: pass
            else:
                try: app.get_style_context().remove_class("nano-mode")
                except Exception: pass
                try:
                    if top is not None:
                        top.set_orientation(Gtk.Orientation.HORIZONTAL)
                except Exception: pass
                app._apply_nano_chrome(False)
                try: app._hide_nano_playlist_panel()
                except Exception: pass
                try:
                    if marquee is not None:
                        if app._mini_banner_effectively_on():
                            marquee.set_no_show_all(False)
                            marquee.set_size_request(
                                -1, app._ui_s(app._MINI_MARQUEE_HEIGHT)
                            )
                            marquee.show()
                            app._mini_marquee_start()
                        else:
                            app._stop_mini_title_scroll()
                            marquee.hide()
                            marquee.set_no_show_all(True)
                    app._update_mini_title()
                except Exception: pass
                try: app._resize_mini_window()
                except Exception: pass
                try: app.set_tooltip_text(None)
                except Exception: pass
        else:
            try: app.get_style_context().remove_class("nano-mode")
            except Exception: pass
            try: app.set_title(APP_NAME)
            except Exception: pass
            try: app.set_tooltip_text(None)
            except Exception: pass
            try:
                app._restore_normal_ui_widgets()
            except Exception as e:
                print("restore normal ui:", e, file=sys.stderr)
            try: app._apply_window_layer()
            except Exception: pass
            try: app.set_resizable(True)
            except Exception: pass
            try: app.set_size_request(app._ui_s(700), app._ui_s(430))
            except Exception: pass
            if app._normal_size:
                try:
                    app.resize(
                        int(app._normal_size[0]), int(app._normal_size[1])
                    )
                except Exception: pass
            app._normal_size = None
    except Exception as e:
        print("compact player:", e, file=sys.stderr)
