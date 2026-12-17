# -*- coding: utf-8 -*-
"""Fullscreen OSD and toast windows for Myostoox.

UI only: show/hide, position, CSS, pointer watch. No pipeline changes.
"""

import os
import sys
import time
import math

DEBUG_MYOSTOOX = bool(os.environ.get("MYOSTOOX_DEBUG", "").strip())

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, Gdk, GLib, Gst
except Exception:
    Gtk = Gdk = GLib = Gst = None

try:
    import cairo
except Exception:
    cairo = None

try:
    from myostoox.playlist import (
        is_stream, is_cdda, is_dvd, is_bluray, is_video_file,
    )
except Exception:
    def is_stream(path):
        return isinstance(path, str) and path.startswith(("http://", "https://", "rtsp://", "mms://"))
    def is_cdda(path):
        return isinstance(path, str) and path.lower().startswith("cdda://")
    def is_dvd(path):
        return isinstance(path, str) and path.lower().startswith("dvd://")
    def is_bluray(path):
        return isinstance(path, str) and path.lower().startswith("bluray://")
    def is_video_file(path):
        if not isinstance(path, str):
            return False
        ext = path.lower().rsplit(".", 1)[-1] if "." in path else ""
        return ext in {"mp4", "mkv", "avi", "webm", "mov", "m4v", "ts", "wmv", "flv", "ogv"}

try:
    from myostoox.metadata import format_time
except Exception:
    def format_time(seconds):
        try:
            s = int(max(0, float(seconds)))
        except Exception:
            return "0:00"
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"

FS_OSD_AUTOHIDE_MS = 2800
FS_OSD_LEAVE_HIDE_MS = 450
FS_OSD_MAX_WIDTH = 1100
FS_OSD_COMPACT_WIDTH = 760
FS_OSD_SHOW_ON_ANY_MOTION = False
FS_BAR_ALPHA = 0.62
FS_OSD_EXIT_SUPPRESS_MS = 800


def _is_osd_video_media(app, path=None):
    """Vidéo locale, DVD ou Blu-ray (pas radios / IPTV / audio pur)."""
    path = path if path is not None else getattr(app, "current_path", None)
    if not path or not isinstance(path, str):
        return False
    try:
        if is_dvd(path) or is_bluray(path):
            return True
    except Exception:
        pass
    try:
        if is_stream(path) or is_cdda(path):
            return False
    except Exception:
        pass
    try:
        return bool(is_video_file(path))
    except Exception:
        return False


def _build_fullscreen_controls(app):
    s = app._ui_s
    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=s(4))
    try:
        bar.get_style_context().add_class("fs-controls")
    except Exception:
        pass
    try:
        bar.set_margin_start(s(8))
        bar.set_margin_end(s(8))
        bar.set_margin_top(s(4))
        bar.set_margin_bottom(s(4))
    except Exception:
        pass

    def _style(b, tooltip=None):
        b.set_relief(Gtk.ReliefStyle.NONE)
        b.set_can_focus(False)
        try:
            b.set_focus_on_click(False)
        except Exception:
            pass
        try:
            b.get_style_context().add_class("fs-ctrl-btn")
        except Exception:
            pass
        if tooltip:
            b.set_tooltip_text(tooltip)
        return b

    def _btn(label, cb, tooltip=None):
        b = Gtk.Button(label=label)
        b.connect("clicked", cb)
        return _style(b, tooltip)

    app.fs_play_btn = _btn(
        "▶",
        lambda *a: app.toggle_pause() if app.current_path else app.toggle_play(),
        app.tr("Lecture / Pause"),
    )
    bar.pack_start(app.fs_play_btn, False, False, 0)
    bar.pack_start(
        _btn("⏮", lambda *a: app.previous(), app.tr("Morceau précédent")),
        False, False, 0,
    )

    def _stop_fs(*_a):
        try:
            if app.is_fullscreen:
                app.toggle_video_fullscreen()
        except Exception:
            pass
        app.stop()

    bar.pack_start(_btn("■", _stop_fs, app.tr("Stop")), False, False, 0)
    bar.pack_start(
        _btn("⏭", lambda *a: app.next(), app.tr("Morceau suivant")),
        False, False, 0,
    )

    app.fs_scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL, 0, 1, 0.1
    )
    app.fs_scale.set_draw_value(False)
    app.fs_scale.set_hexpand(True)
    app.fs_scale.set_can_focus(False)
    app.fs_scale.set_valign(Gtk.Align.CENTER)
    app.fs_scale.set_size_request(s(120), -1)
    app.fs_scale.add_events(
        Gdk.EventMask.SCROLL_MASK
        | Gdk.EventMask.SMOOTH_SCROLL_MASK
        | Gdk.EventMask.POINTER_MOTION_MASK
    )
    app.fs_scale.connect("button-press-event", app.seek_press)
    app.fs_scale.connect("button-release-event", app.seek_release)
    app.fs_scale.connect("value-changed", app.seek_value_changed)
    app.fs_scale.connect("scroll-event", app._fs_on_seek_scroll)
    app.fs_scale.connect("motion-notify-event", app._fs_scale_hover)
    bar.pack_start(app.fs_scale, True, True, 0)

    app.fs_time_label = Gtk.Label(label="0:00 • 0:00")
    app.fs_time_label.get_style_context().add_class("fs-time")
    app.fs_time_label.set_width_chars(15)
    app.fs_time_label.set_margin_start(s(6))
    app.fs_time_label.set_margin_end(s(6))
    bar.pack_start(app.fs_time_label, False, False, 0)

    app.fs_mute_btn = _btn(
        "♪", lambda *a: app.toggle_mute(), app.tr("Muet") + " (M)"
    )
    bar.pack_start(app.fs_mute_btn, False, False, 0)
    app.fs_volume_scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL, 0, 1, 0.01
    )
    app.fs_volume_scale.set_draw_value(False)
    app.fs_volume_scale.set_can_focus(False)
    app.fs_volume_scale.set_valign(Gtk.Align.CENTER)
    app.fs_volume_scale.set_size_request(s(90), -1)
    app.fs_volume_scale.add_events(
        Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK
    )
    app.fs_volume_scale.connect("value-changed", app._fs_on_volume_scale)
    app.fs_volume_scale.connect("scroll-event", app._fs_on_volume_scroll)
    bar.pack_start(app.fs_volume_scale, False, False, 0)

    def _icon_btn(icon_names, fallback_label, cb, tooltip):
        b = Gtk.Button()
        b.connect("clicked", cb)
        _style(b)
        img = None
        for name in icon_names:
            if not name:
                continue
            try:
                theme = Gtk.IconTheme.get_default()
                if theme is not None and not theme.has_icon(name):
                    continue
                img = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.BUTTON)
                if img is not None:
                    break
            except Exception:
                img = None
        if img is not None:
            b.set_image(img)
            try:
                b.set_always_show_image(True)
            except Exception:
                pass
        else:
            b.set_label(fallback_label)
        b.set_tooltip_text(tooltip)
        return b

    app.fs_shot_btn = _icon_btn(
        (
            "camera-photo-symbolic",
            "camera-photo",
            "applets-screenshooter-symbolic",
            "applets-screenshooter",
            "camera-video-symbolic",
            "camera",
        ),
        "📷",
        app._fs_quick_screenshot,
        app.tr("Capture d'écran"),
    )
    bar.pack_start(app.fs_shot_btn, False, False, 0)

    app.fs_audio_btn = _icon_btn(
        (), "👂", lambda *a: app._fs_popup_audio_menu(), app.tr("Pistes audio")
    )
    try:
        app.fs_audio_btn.get_style_context().add_class("fs-ctrl-btn-ear")
    except Exception:
        pass
    try:
        lab = app.fs_audio_btn.get_child()
        if isinstance(lab, Gtk.Label):
            lab.set_markup('<span size="16000" weight="normal">👂</span>')
    except Exception:
        pass
    bar.pack_start(app.fs_audio_btn, False, False, 0)

    app.fs_subs_btn = _btn(
        app.tr("ST"),
        lambda *a: app._fs_popup_subtitle_menu(),
        app.tr("Sous-titres"),
    )
    bar.pack_start(app.fs_subs_btn, False, False, 0)

    app.fs_full_btn = _btn(
        "⛶",
        lambda *a: app._fs_toggle_fullscreen(),
        app.tr("Plein écran"),
    )
    bar.pack_start(app.fs_full_btn, False, False, 0)

    app.fs_playlist_btn = _icon_btn(
        (
            "view-list-symbolic",
            "view-list",
            "open-menu-symbolic",
            "media-playlist-consecutive-symbolic",
            "media-playlist-consecutive",
        ),
        "☰",
        lambda *a: app._fs_popup_osd_menu(),
        app.tr("Menu"),
    )
    bar.pack_start(app.fs_playlist_btn, False, False, 0)

    for child in bar.get_children():
        child.show_all()

    popup = Gtk.Window(type=Gtk.WindowType.POPUP)
    popup.set_transient_for(app)
    popup.set_accept_focus(False)
    popup.set_focus_on_map(False)
    popup.set_decorated(False)
    popup.set_skip_taskbar_hint(True)
    popup.set_skip_pager_hint(True)
    popup.set_app_paintable(True)
    try:
        visual = popup.get_screen().get_rgba_visual()
        if visual is not None:
            popup.set_visual(visual)
    except Exception:
        pass
    popup.connect("draw", app._on_fs_popup_draw)
    popup.add(bar)
    bar.show()
    popup.add_events(
        Gdk.EventMask.POINTER_MOTION_MASK
        | Gdk.EventMask.ENTER_NOTIFY_MASK
        | Gdk.EventMask.LEAVE_NOTIFY_MASK
    )
    popup.connect("enter-notify-event", app._on_fs_controls_enter)
    popup.connect("leave-notify-event", app._on_fs_controls_leave)
    popup.connect("motion-notify-event", app._on_fs_controls_motion)
    app.fs_controls = popup
    app._fs_controls_visible = False
    app._fs_popup_geom = None
    app._fs_menu_open = False
    app._fs_vol_sync = False
    app._fs_autohide_tid = 0
    app._fs_leave_tid = 0
    app._fs_fade_tid = 0
    app._fs_scroll_t = 0.0
    try:
        app._install_fs_osd_css()
    except Exception as e:
        print("fs osd css:", e, file=sys.stderr)
    try:
        app._fs_sync_volume_ui()
    except Exception:
        pass
    try:
        app._fs_update_video_buttons()
    except Exception:
        pass


def _install_fs_osd_css(app, force=False):
    old = getattr(app, "_fs_osd_css_provider", None)
    if old is not None and not force:
        return
    screen = Gdk.Screen.get_default()
    if old is not None:
        try:
            Gtk.StyleContext.remove_provider_for_screen(screen, old)
        except Exception:
            pass
        app._fs_osd_css_provider = None
    s = app._ui_s

    th = max(4, s(6))
    base = max(th + 8, s(16))
    tri_h = max(th + 6, s(14))
    mv = max(1, (tri_h - th + 1) // 2)
    mh = max(1, base // 2)
    v = {
        "bw": s(30),
        "bh": s(28),
        "bpy": s(2),
        "bpx": s(6),
        "brad": s(7),
        "th": th,
        "trad": max(1, th // 2),
        "base": base,
        "trih": tri_h,
        "bw2": max(1, base // 2),
        "mv": mv,
        "mh": mh,
        "padv": s(12),
        "padh": mh,
    }
    css = """
.fs-controls .fs-ctrl-btn {
min-width: %(bw)dpx; min-height: %(bh)dpx;
padding: %(bpy)dpx %(bpx)dpx; border-radius: %(brad)dpx;
transition: 120ms ease-in-out;
}
.fs-controls .fs-ctrl-btn:hover {
background-image: none; background-color: rgba(255,255,255,0.14);
}
.fs-controls .fs-ctrl-btn:active {
background-image: none; background-color: rgba(255,255,255,0.24);
}

.fs-controls scale {
min-height: 0; min-width: 0; margin: 0;
padding: %(padv)dpx %(padh)dpx;
}
.fs-controls scale trough {
min-height: %(th)dpx; min-width: 0; margin: 0; padding: 0;
border: none; border-radius: %(trad)dpx; outline: none;
background-image: none; background-color: rgba(90, 150, 230, 0.32);
box-shadow: none;
}
.fs-controls scale:hover trough {
background-color: rgba(100, 165, 245, 0.45);
}
.fs-controls scale trough highlight {
min-height: %(th)dpx; min-width: 0; margin: 0; padding: 0;
border: none; border-radius: %(trad)dpx; outline: none;
background-image: none; background-color: #4DA3FF;
box-shadow: none;
}
.fs-controls scale trough slider,
.fs-controls scale slider {
min-width: 0; min-height: 0;
margin: -%(mv)dpx -%(mh)dpx; padding: 0;
border-style: solid;
border-width: %(trih)dpx %(bw2)dpx 0 %(bw2)dpx;
border-color: #5EB0FF transparent transparent transparent;
border-radius: 0;
outline: none;
background-image: none;
background-color: transparent;
box-shadow: none;
transition: 120ms ease-out;
}
.fs-controls scale trough slider:hover,
.fs-controls scale slider:hover {
border-color: #8CC8FF transparent transparent transparent;
background-color: transparent;
}
.fs-controls scale trough slider:active,
.fs-controls scale slider:active {
border-color: #3D94F0 transparent transparent transparent;
background-color: transparent;
}
""" % v
    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(css.encode("utf-8"))
    except Exception as e:
        print("fs osd css:", e, file=sys.stderr)
        return
    Gtk.StyleContext.add_provider_for_screen(
        screen,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_USER + 1,
    )
    app._fs_osd_css_provider = provider


def _fs_on_volume_scale(app, scale):
    if getattr(app, "_fs_vol_sync", False):
        return
    try:
        app.volume_scale.set_value(float(scale.get_value()))
    except Exception:
        pass


def _fs_sync_volume_ui(app):
    sc = getattr(app, "fs_volume_scale", None)
    if sc is not None:
        app._fs_vol_sync = True
        try:
            v = float(app.volume_scale.get_value())
            if abs(sc.get_value() - v) > 0.0005:
                sc.set_value(v)
        except Exception:
            pass
        finally:
            app._fs_vol_sync = False
    b = getattr(app, "fs_mute_btn", None)
    if b is not None:
        try:
            lab = "⌀" if getattr(app, "is_muted", False) else "♪"
            if b.get_label() != lab:
                b.set_label(lab)
        except Exception:
            pass


def _fs_retranslate_controls(app):
    pairs = (
        ("fs_play_btn", "Lecture / Pause"),
        ("fs_mute_btn", None),
        ("fs_shot_btn", "Capture d'écran"),
        ("fs_audio_btn", "Pistes audio"),
        ("fs_subs_btn", "Sous-titres"),
        ("fs_full_btn", "Plein écran"),
        ("fs_playlist_btn", "Menu"),
    )
    for attr, key in pairs:
        w = getattr(app, attr, None)
        if w is None or key is None:
            continue
        try:
            w.set_tooltip_text(app.tr(key))
        except Exception:
            pass
    try:
        b = getattr(app, "fs_subs_btn", None)
        if b is not None:
            b.set_label(app.tr("ST"))
            b.set_tooltip_text(app.tr("Sous-titres"))
    except Exception:
        pass
    try:
        app._fs_sync_volume_ui()
        b = getattr(app, "fs_mute_btn", None)
        if b is not None:
            if getattr(app, "is_muted", False):
                b.set_tooltip_text(app.tr("Son activé") + " (M)")
            else:
                b.set_tooltip_text(app.tr("Muet") + " (M)")
    except Exception:
        pass
    try:
        bar = None
        popup = getattr(app, "fs_controls", None)
        if popup is not None:
            kids = popup.get_children()
            if kids:
                bar = kids[0]
        if bar is not None:
    
            buttons = [c for c in bar.get_children() if isinstance(c, Gtk.Button)]
            known = {
                getattr(app, "fs_play_btn", None),
                getattr(app, "fs_mute_btn", None),
                getattr(app, "fs_shot_btn", None),
                getattr(app, "fs_audio_btn", None),
                getattr(app, "fs_subs_btn", None),
                getattr(app, "fs_full_btn", None),
                getattr(app, "fs_playlist_btn", None),
            }
            labels_tooltips = [
                (None, "Lecture / Pause"),
            ]
            ordered = []
            for c in bar.get_children():
                if isinstance(c, Gtk.Button):
                    ordered.append(c)
            if len(ordered) >= 4:
                try:
                    ordered[1].set_tooltip_text(app.tr("Morceau précédent"))
                    ordered[2].set_tooltip_text(app.tr("Stop"))
                    ordered[3].set_tooltip_text(app.tr("Morceau suivant"))
                except Exception:
                    pass
    except Exception:
        pass
    try:
        app._fs_update_video_buttons()
    except Exception:
        pass


def _fs_scroll_direction(app, event):
    try:
        d = event.direction
        if d in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.RIGHT):
            return 1
        if d in (Gdk.ScrollDirection.DOWN, Gdk.ScrollDirection.LEFT):
            return -1
        if d == Gdk.ScrollDirection.SMOOTH:
            ok, dx, dy = event.get_scroll_deltas()
            if ok:
                delta = dy if abs(dy) >= abs(dx) else dx
                return -1 if delta > 0 else (1 if delta < 0 else 0)
    except Exception:
        pass
    return 0


def _fs_on_volume_scroll(app, scale, event):
    d = app._fs_scroll_direction(event)
    if d:
        app.adjust_volume(0.05 * d)
    return True


def _fs_on_seek_scroll(app, scale, event):
    d = app._fs_scroll_direction(event)
    now = time.monotonic()
    if d and (now - float(getattr(app, "_fs_scroll_t", 0.0))) >= 0.12:
        app._fs_scroll_t = now
        app.seek_relative(5 * d)
        try:
            app._osd_seek_feedback(5 * d)
        except Exception:
            pass
    return True


def _fs_scale_hover(app, scale, event):
    try:
        dur = float(getattr(app, "current_duration", 0) or 0)
        if dur <= 0:
            scale.set_tooltip_text(None)
            return False
        rect = scale.get_range_rect()
        if rect.width <= 0:
            return False
        frac = max(0.0, min(1.0, (event.x - rect.x) / float(rect.width)))
        scale.set_tooltip_text(format_time(frac * dur))
    except Exception:
        pass
    return False


def _fs_pointer_screen_xy(app):
    try:
        seat = app.get_display().get_default_seat()
        _scr, x, y = seat.get_pointer().get_position()
        return int(x), int(y)
    except Exception:
        return None


def _fs_pointer_over_widget(app, widget, margin=0):
    xy = app._fs_pointer_screen_xy()
    if xy is None or widget is None:
        return False
    try:
        win = widget.get_window()
        if win is None:
            return False
        origin = win.get_origin()
        ox, oy = origin[-2], origin[-1]
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        x, y = xy
        return (ox - margin) <= x <= (ox + w + margin) and (
            oy - margin
        ) <= y <= (oy + h + margin)
    except Exception:
        return False


def _fs_arm_autohide(app, delay_ms=None):
    tid = getattr(app, "_fs_autohide_tid", 0) or 0
    if tid:
        try:
            GLib.source_remove(tid)
        except Exception:
            pass
        app._fs_autohide_tid = 0
    if not getattr(app, "_fs_controls_visible", False):
        return
    delay = int(FS_OSD_AUTOHIDE_MS if delay_ms is None else delay_ms)

    def _fire():
        app._fs_autohide_tid = 0
        try:
            if not getattr(app, "_fs_controls_visible", False):
                return False
            if app._fs_pure_idle():
                return False
            if not app._fs_osd_nav_allowed():
                app._hide_fs_controls()
                return False
            if app._fs_popup_stale():
                app._hide_fs_controls(immediate=True, force=True)
                return False
            if (
                getattr(app, "user_seeking", False)
                or getattr(app, "_fs_menu_open", False)
                or app._pointer_over_fs_controls()
            ):
                app._fs_arm_autohide()
                return False
            app._hide_fs_controls()
        except Exception:
            pass
        return False

    app._fs_autohide_tid = GLib.timeout_add(max(100, delay), _fire)


def _fs_schedule_leave_check(app):
    if getattr(app, "user_seeking", False):
        return
    tid = getattr(app, "_fs_leave_tid", 0) or 0
    if tid:
        try:
            GLib.source_remove(tid)
        except Exception:
            pass
    app._fs_leave_tid = GLib.timeout_add(120, app._fs_leave_check)


def _fs_leave_check(app):
    app._fs_leave_tid = 0
    try:
        if not getattr(app, "_fs_controls_visible", False):
            return False
        if getattr(app, "_fs_menu_open", False) or app._pointer_over_fs_controls():
            return False
        va = getattr(app, "video_area", None)
        if va is not None and app._fs_pointer_over_widget(va):
            app._fs_arm_autohide()
        else:
            app._fs_arm_autohide(FS_OSD_LEAVE_HIDE_MS)
    except Exception:
        pass
    return False


def on_video_leave(app, widget, event):
    if getattr(app, "_fs_controls_visible", False):
        app._fs_schedule_leave_check()
    return False


def _fs_popup_menu_above(app, menu, anchor):
    menu.connect("deactivate", app._fs_on_menu_deactivate)
    try:
        menu.popup_at_widget(
            anchor, Gdk.Gravity.NORTH, Gdk.Gravity.SOUTH, None
        )
    except Exception:
        try:
            menu.popup(
                None, None, None, None, 0, Gtk.get_current_event_time()
            )
        except Exception:
            return
    app._fs_menu_open = True


def _fs_on_menu_deactivate(app, menu):
    app._fs_menu_open = False
    try:
        GLib.idle_add(menu.destroy)
    except Exception:
        pass
    app._fs_arm_autohide()
    return False


def _ensure_fs_toast_windows(app):
    for corner in ("tl", "tr"):
        attr = "fs_toast_%s" % corner
        if getattr(app, attr, None) is not None:
            continue
        popup = Gtk.Window(type=Gtk.WindowType.POPUP)
        popup.set_transient_for(app)
        popup.set_accept_focus(False)
        popup.set_focus_on_map(False)
        popup.set_decorated(False)
        popup.set_skip_taskbar_hint(True)
        popup.set_skip_pager_hint(True)
        popup.set_app_paintable(True)
        try:
            visual = popup.get_screen().get_rgba_visual()
            if visual is not None:
                popup.set_visual(visual)
        except Exception:
            pass
        popup.connect("draw", app._on_fs_popup_draw)
        lab = Gtk.Label(label="")
        lab.set_halign(Gtk.Align.CENTER)
        lab.set_valign(Gtk.Align.CENTER)
        try:
            lab.get_style_context().add_class("fs-toast")
        except Exception:
            pass
        try:
            s = app._ui_s
            lab.set_margin_start(s(12))
            lab.set_margin_end(s(12))
            lab.set_margin_top(s(6))
            lab.set_margin_bottom(s(6))
        except Exception:
            lab.set_margin_start(12)
            lab.set_margin_end(12)
            lab.set_margin_top(6)
            lab.set_margin_bottom(6)
        popup.add(lab)
        lab.show()
        popup.hide()
        setattr(app, attr, popup)
        setattr(app, "fs_toast_%s_label" % corner, lab)


def _position_fs_toast(app, corner):
    """Place le toast en haut à gauche/droite de la zone vidéo."""
    popup = getattr(app, "fs_toast_%s" % corner, None)
    if popup is None:
        return
    try:
        va = getattr(app, "video_area", None)
        if va is None:
            return
        gw = va.get_window()
        if gw is None:
            return
        res = gw.get_origin()
        ox, oy = res[-2], res[-1]
        vw = va.get_allocated_width() or 0
        popup.show()
        tw, th = 120, 28
        try:
            nat = popup.get_preferred_size()[1]
            tw = max(nat.width, 40)
            th = max(nat.height, 24)
        except Exception:
            try:
                a = popup.get_allocation()
                tw = max(a.width, 40)
                th = max(a.height, 24)
            except Exception:
                pass
        margin = 16
        try:
            margin = int(app._ui_s(16))
        except Exception:
            pass
        if corner == "tl":
            x = ox + margin
            y = oy + margin
        else:
            x = ox + max(0, vw - tw - margin)
            y = oy + margin
        popup.move(int(x), int(y))
        try:
            popup.resize(int(tw), int(th))
        except Exception:
            pass
    except Exception as e:
        print("position toast:", e, file=sys.stderr)


def _hide_fs_toasts(app):
    """Masque immédiatement tous les toasts OSD."""
    for corner in ("tl", "tr"):
        attr_t = "_fs_toast_%s_timeout" % corner
        tid = getattr(app, attr_t, 0) or 0
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            try:
                setattr(app, attr_t, 0)
            except Exception:
                pass
        popup = getattr(app, "fs_toast_%s" % corner, None)
        if popup is not None:
            try:
                popup.hide()
            except Exception:
                pass


def _show_fs_toast(app, corner, text, duration_ms=1800):
    if not (
        getattr(app, "is_fullscreen", False)
        or bool(getattr(app, "current_is_video", False))
        or bool(getattr(app, "hide_playlist_mode", False))
    ):
        return
    try:
        app._ensure_fs_toast_windows()
    except Exception:
        pass
    popup = getattr(app, "fs_toast_%s" % corner, None)
    lab = getattr(app, "fs_toast_%s_label" % corner, None)
    if popup is None or lab is None:
        return
    try:
        lab.set_text(str(text))
        lab.show()
        app._position_fs_toast(corner)
        popup.show()
        popup.queue_draw()
    except Exception as e:
        print("show toast:", e, file=sys.stderr)
        return
    attr = "_fs_toast_%s_timeout" % corner
    tid = getattr(app, attr, 0) or 0
    if tid:
        try:
            GLib.source_remove(tid)
        except Exception:
            pass
    def _hide(a=attr, p=popup):
        setattr(app, a, 0)
        try:
            p.hide()
        except Exception:
            pass
        return False
    setattr(app, attr, GLib.timeout_add(max(200, int(duration_ms)), _hide))


def _fs_quick_screenshot(app, *args):
    if app.video_area is None:
        return
    if not (
        bool(getattr(app, "current_is_video", False))
        or bool(getattr(app, "lyrics_mode", False))
    ):
        return
    try: app._hide_fs_controls(immediate=True, force=True)
    except Exception: pass
    for lab in (
        getattr(app, "fs_toast_tl", None),
        getattr(app, "fs_toast_tr", None),
        getattr(app, "osd_label", None),
    ):
        if lab is not None:
            try: lab.hide()
            except Exception: pass
    while Gtk.events_pending():
        Gtk.main_iteration()
    GLib.timeout_add(60, app._fs_quick_screenshot_do)
    return


def _fs_quick_screenshot_do(app):
    try:
        window = app.video_area.get_window() if app.video_area else None
        if window is None: return False
        width = window.get_width()
        height = window.get_height()
        if width <= 0 or height <= 0: return False
        pixbuf = Gdk.pixbuf_get_from_window(window, 0, 0, width, height)
        if pixbuf is None: return False
        try:
            downloads = GLib.get_user_special_dir(
                GLib.UserDirectory.DIRECTORY_DOWNLOAD
            )
        except Exception:
            downloads = None
        if not downloads:
            downloads = os.path.expanduser("~/Téléchargements")
            if not os.path.isdir(downloads):
                downloads = os.path.expanduser("~/Downloads")
        os.makedirs(downloads, exist_ok=True)
        from datetime import datetime
        name = "capture_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".bmp"
        path = os.path.join(downloads, name)
        pixbuf.savev(path, "bmp", [], [])
        app._show_fs_toast("tr", app.tr("Image capturée !"), 1600)
        app.status_label.set_text(app.tr("Capture enregistrée"))
    except Exception as e:
        print("FS capture:", e, file=sys.stderr)
    return False


def _announce_track_change(app, path):
    if not path: return
    try:
        if is_stream(path) or is_cdda(path) or is_dvd(path) or is_bluray(path):
            name = path
        else:
            name = os.path.basename(path)
    except Exception:
        name = str(path)
    try:
        for row in app.playlist:
            if row[app.COL_PATH] == path:
                t = row[app.COL_TITLE]
                if t:
                    name = t
                break
    except Exception: pass
    app._show_fs_toast("tl", name, 2000)


def _local_video_display_title(app):
    """Nom du fichier vidéo local sans extension (pas DVD/stream)."""
    path = getattr(app, "current_path", None)
    if not path or not isinstance(path, str):
        return None
    try:
        if is_stream(path) or is_cdda(path) or is_dvd(path) or is_bluray(path):
            return None
    except Exception:
        return None
    try:
        if not is_video_file(path):
            return None
    except Exception:
        return None
    try:
        base = os.path.basename(path)
        name, _ext = os.path.splitext(base)
        name = (name or "").strip()
        return name or None
    except Exception:
        return None


def _fs_maybe_show_pause_title(app):
    """En pause, affiche le titre fichier en haut à gauche au survol OSD."""
    try:
        if not bool(getattr(app, "is_paused", False)):
            return
        if not (
            bool(getattr(app, "current_is_video", False))
            or bool(getattr(app, "hide_playlist_mode", False))
        ):
            return
        title = app._local_video_display_title()
        if not title:
            return
        app._show_fs_toast("tl", title, duration_ms=1800)
    except Exception:
        pass


def _on_fs_controls_enter(app, *args):
    app._show_cursor()
    try: app._fs_maybe_show_pause_title()
    except Exception: pass
    return False


def _pointer_over_fs_controls(app):
    popup = getattr(app, "fs_controls", None)
    if popup is None or not popup.get_visible():
        return False
    return app._fs_pointer_over_widget(popup, margin=app._ui_s(6))


def _stop_fs_pointer_watch(app):
    for attr in ("_fs_autohide_tid", "_fs_ptr_watch_tid", "_fs_leave_tid"):
        tid = getattr(app, attr, 0) or 0
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
        try:
            setattr(app, attr, 0)
        except Exception:
            pass


def _on_fs_controls_leave(app, widget, event):
    try:
        if getattr(event, "detail", None) == Gdk.NotifyType.INFERIOR:
            return False
    except Exception:
        pass
    app._fs_schedule_leave_check()
    return False


def _on_fs_controls_motion(app, *args):
    app._show_cursor()
    try: app._fs_maybe_show_pause_title()
    except Exception: pass
    return False


def _sync_fs_transport_ui(app, force=False):
    if not app._fs_osd_nav_allowed():
        return
    seeking = bool(getattr(app, "user_seeking", False))
    if (
        not force
        and not getattr(app, "_fs_controls_visible", False)
        and not seeking
    ):
        return
    # En pause, la position n'est plus poussée par update_position.
    # On interroge le pipeline une fois pour que le timer OSD soit juste.
    if bool(getattr(app, "is_paused", False)) and not seeking:
        try:
            pipe = app._active_pipeline()
            ok, pos = pipe.query_position(Gst.Format.TIME)
            if ok and pos >= 0:
                secs = pos / Gst.SECOND
                app._last_known_position = secs
                tl = getattr(app, "time_label", None)
                if tl is not None and not getattr(app, "user_seeking", False):
                    dur = float(getattr(app, "current_duration", 0) or 0)
                    if dur > 0:
                        tl.set_text(
                            f"{format_time(secs)} • {format_time(dur)}"
                        )
                    else:
                        tl.set_text(format_time(secs))
        except Exception:
            pass
    try:
        btn = getattr(app, "fs_play_btn", None)
        if btn is not None:
            lab = "❚❚" if (app.is_playing and not app.is_paused) else "▶"
            if btn.get_label() != lab:
                btn.set_label(lab)
        lbl = getattr(app, "fs_time_label", None)
        if (
            lbl is not None
            and not seeking
            and getattr(app, "time_label", None) is not None
        ):
            txt = app.time_label.get_text()
            if lbl.get_text() != txt:
                lbl.set_text(txt)
        sc = getattr(app, "fs_scale", None)
        if (
            sc is not None
            and not seeking
            and getattr(app, "position_scale", None) is not None
        ):
            dur = max(1.0, float(app.current_duration or 0) or 1.0)
            app._updating_position_scale = True
            try:
                if abs(sc.get_adjustment().get_upper() - dur) > 0.01:
                    sc.set_range(0, dur)
                val = app.position_scale.get_value()
                if abs(sc.get_value() - val) > 0.01:
                    sc.set_value(val)
            finally:
                app._updating_position_scale = False
    except Exception:
        pass


def _fs_pure_idle(app):
    if bool(getattr(app, "lyrics_mode", False)):
        return False
    if bool(getattr(app, "playlist_only_mode", False)) and not bool(
        getattr(app, "hide_playlist_mode", False)
    ):
        return False
    if bool(getattr(app, "is_playing", False)) or bool(
        getattr(app, "is_paused", False)
    ):
        return False
    return bool(getattr(app, "hide_playlist_mode", False))


def _fs_sync_play_button(app):
    b = getattr(app, "fs_play_btn", None)
    if b is None:
        return
    try:
        lab = "❚❚" if (app.is_playing and not app.is_paused) else "▶"
        if b.get_label() != lab:
            b.set_label(lab)
    except Exception:
        pass


def _fs_ensure_idle_osd(app):
    try:
        if not app._fs_pure_idle():
            return False
        remaining = float(getattr(app, "_fs_suppress_until", 0.0)) - time.monotonic()
        if remaining > 0:
            GLib.timeout_add(int(remaining * 1000) + 60, app._fs_ensure_idle_osd)
            return False
        if not getattr(app, "_fs_controls_visible", False):
            app._show_fs_controls()
    except Exception:
        pass
    return False


def _dbg_transport(app, tag):
    if not DEBUG_MYOSTOOX:
        return
    import traceback
    print(
        "[transport] %s playing=%s paused=%s path=%s"
        % (tag, app.is_playing, app.is_paused, app.current_path),
        file=sys.stderr,
    )
    traceback.print_stack(limit=7)


def _fs_osd_nav_allowed(app):
    try:
        if app._fs_pure_idle():
            return True
    except Exception:
        pass
    if bool(getattr(app, "is_fullscreen", False)):
        return True
    if bool(getattr(app, "hide_playlist_mode", False)):
        return True
    if bool(getattr(app, "lyrics_mode", False)):
        return bool(getattr(app, "playlist_only_mode", False))
    if bool(getattr(app, "playlist_only_mode", False)):
        if not (
            bool(getattr(app, "is_playing", False))
            or bool(getattr(app, "is_paused", False))
        ):
            return False
        if not bool(getattr(app, "current_is_video", False)):
            return False
        va = getattr(app, "video_area", None)
        if va is None:
            return False
        try:
            return bool(va.get_mapped() and va.get_visible())
        except Exception:
            return False
    if not bool(getattr(app, "current_is_video", False)):
        return False
    va = getattr(app, "video_area", None)
    if va is None:
        return False
    try:
        return bool(va.get_mapped() and va.get_visible())
    except Exception:
        return False


def _on_fs_popup_draw(app, widget, cr):
    try:
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        if w <= 2 or h <= 2:
            return False
        composited = False
        try:
            scr = widget.get_screen()
            composited = bool(
                scr is not None
                and scr.is_composited()
                and scr.get_rgba_visual() is not None
            )
        except Exception:
            pass
        base = float(FS_BAR_ALPHA) if composited else 1.0
        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.restore()
        r = max(1.0, min(float(app._ui_s(12)), (h - 1) / 2.0, (w - 1) / 2.0))
        x0, y0, x1, y1 = 0.5, 0.5, w - 0.5, h - 0.5
        cr.new_sub_path()
        cr.arc(x1 - r, y0 + r, r, -math.pi / 2, 0)
        cr.arc(x1 - r, y1 - r, r, 0, math.pi / 2)
        cr.arc(x0 + r, y1 - r, r, math.pi / 2, math.pi)
        cr.arc(x0 + r, y0 + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        grad = cairo.LinearGradient(0, 0, 0, h)
        grad.add_color_stop_rgba(0.0, 0.14, 0.15, 0.17, min(1.0, base + 0.12))
        grad.add_color_stop_rgba(1.0, 0.02, 0.02, 0.03, min(1.0, base + 0.20))
        cr.set_source(grad)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.14 if composited else 0.22)
        cr.set_line_width(1.0)
        cr.stroke()
    except Exception:
        pass
    return False


def _video_area_root_rect(app):
    va = getattr(app, "video_area", None)
    if va is None:
        return None
    try:
        if not va.get_mapped():
            return None
        vw = va.get_allocated_width()
        vh = va.get_allocated_height()
        if vw <= 1 or vh <= 1:
            return None
        ox = oy = None
        try:
            ok, lx, ly = va.translate_coordinates(app, 0, 0)
            if ok:
                win = app.get_window()
                if win is not None:
                    origin = win.get_origin()
                    ox = int(origin[-2] + lx)
                    oy = int(origin[-1] + ly)
        except Exception:
            ox = oy = None
        if ox is None or oy is None:
            gw = va.get_window()
            if gw is None:
                return None
            origin = gw.get_origin()
            ox, oy = int(origin[-2]), int(origin[-1])
        return (ox, oy, int(vw), int(vh))
    except Exception:
        return None


def _position_fs_popup(app):
    try:
        popup = getattr(app, "fs_controls", None)
        if popup is None:
            return False
        rect = app._video_area_root_rect()
        if rect is None:
            return False
        ox, oy, vw, vh = rect
        margin = app._ui_s(16)
        bottom = app._ui_s(12)
        width = max(
            app._ui_s(240),
            min(vw - 2 * margin, app._ui_s(FS_OSD_MAX_WIDTH)),
        )
        width = max(1, min(width, vw - 2))
        vs = getattr(app, "fs_volume_scale", None)
        if vs is not None:
            want = width >= app._ui_s(FS_OSD_COMPACT_WIDTH)
            if bool(vs.get_visible()) != want:
                if want:
                    vs.show()
                else:
                    vs.hide()
        popup.set_size_request(width, -1)
        _min_h, nat_h = popup.get_preferred_height()
        h = max(1, int(nat_h))
        x = int(ox + max(0, (vw - width) / 2))
        y = int(oy + max(0, vh - h - bottom))
        if x < ox:
            x = ox
        if x + width > ox + vw:
            x = max(ox, ox + vw - width)
        if y < oy:
            y = oy
        if y + h > oy + vh:
            y = max(oy, oy + vh - h)
        geom = (x, y, width, h)
        if geom == getattr(app, "_fs_popup_geom", None) and popup.get_visible():
            return True
        app._fs_popup_geom = geom
        popup.resize(width, h)
        popup.move(x, y)
        return True
    except Exception as e:
        print("fs popup position:", e, file=sys.stderr)
    return False


def _on_main_configure_for_fs_popup(app, widget, event):
    if not getattr(app, "_fs_controls_visible", False):
        return False
    try:
        if not app._fs_osd_nav_allowed():
            app._hide_fs_controls(immediate=True, force=True)
            return False
        app._fs_popup_geom = None
        app._position_fs_popup()
        if app._fs_popup_stale():
            app._hide_fs_controls(immediate=True, force=True)
    except Exception:
        pass
    return False


def _fs_update_video_buttons(app):
    show = False
    try:
        if bool(getattr(app, "lyrics_mode", False)):
            show = True
        elif bool(getattr(app, "hide_playlist_mode", False)):
            show = True
        else:
            show = bool(app._is_osd_video_media()) and bool(
                getattr(app, "current_is_video", False)
            )
    except Exception:
        show = False
    try:
        b = getattr(app, "fs_audio_btn", None)
        if b is not None:
            b.set_tooltip_text(app.tr("Pistes audio"))
        b = getattr(app, "fs_subs_btn", None)
        if b is not None:
            b.set_label(app.tr("ST"))
            b.set_tooltip_text(app.tr("Sous-titres"))
        b = getattr(app, "fs_playlist_btn", None)
        if b is not None:
            b.set_tooltip_text(app.tr("Menu"))
        b = getattr(app, "fs_full_btn", None)
        if b is not None:
            fs = bool(getattr(app, "is_fullscreen", False))
            b.set_label("🡽" if fs else "⛶")
            b.set_tooltip_text(
                app.tr("Quitter le plein écran") if fs else app.tr("Plein écran")
            )
    except Exception: pass
    for attr in ("fs_audio_btn", "fs_subs_btn", "fs_full_btn", "fs_playlist_btn"):
        w = getattr(app, attr, None)
        if w is None: continue
        try:
            if show:
                w.show()
            else:
                w.hide()
        except Exception: pass


def _fs_toggle_fullscreen(app, *args):
    try:
        app.toggle_video_fullscreen()
    except Exception as e:
        print("fs fullscreen:", e, file=sys.stderr)
    try: app._fs_update_video_buttons()
    except Exception: pass


def _fs_return_to_playlist_mode(app, *args):
    was_pure = bool(getattr(app, "hide_playlist_mode", False))
    was_fs = bool(getattr(app, "is_fullscreen", False))
    try:
        if was_pure:
            app.set_hide_playlist_mode(False)
    except Exception as e:
        print("return playlist pure:", e, file=sys.stderr)
    try:
        if was_fs or getattr(app, "is_fullscreen", False):
            app.toggle_video_fullscreen()
    except Exception:
        pass
    try:
        if bool(getattr(app, "playlist_only_mode", False)):
            app._apply_playlist_only_mode()
        else:
            if hasattr(app, "playlist_box") and app.playlist_box is not None:
                app.playlist_box.show()
            try:
                app._apply_video_playlist_split()
            except Exception:
                pass
    except Exception:
        pass
    if was_pure:
        try:
            GLib.idle_add(
                lambda: (app._restore_pre_pure_video_window() or False)
            )
            GLib.timeout_add(
                120, lambda: (app._restore_pre_pure_video_window() or False)
            )
        except Exception:
            pass
    try:
        app._fs_on_fullscreen_left()
    except Exception:
        try:
            app._hide_fs_controls(immediate=True, force=True)
        except Exception:
            pass

    def _ready_osd(_n=[0]):
        try:
            app._fs_suppress_until = 0.0
            app._fs_popup_geom = None
            app._fs_controls_visible = False
            app._fs_menu_open = False
            app.user_seeking = False
        except Exception:
            pass
        _n[0] += 1
        if _n[0] == 1:
            try:
                va = getattr(app, "video_area", None)
                if va is not None and app._fs_osd_nav_allowed():
                    if app._fs_pointer_over_widget(va, margin=0):
                        app._show_fs_controls()
            except Exception:
                pass
        return False

    try:
        GLib.timeout_add(200, _ready_osd)
        GLib.timeout_add(500, _ready_osd)
    except Exception:
        pass
    try:
        app.status_label.set_text(app.tr("Mode playlist"))
    except Exception:
        pass


def _fs_popup_osd_menu(app, *args):
    menu = Gtk.Menu()
    open_item = Gtk.MenuItem(label=app.tr("Ouvrir un fichier"))
    open_item.connect("activate", lambda *a: app.add_files())
    menu.append(open_item)
    back_item = Gtk.MenuItem(label=app.tr("Revenir au mode avec playlist"))
    back_item.connect("activate", lambda *a: app._fs_return_to_playlist_mode())
    menu.append(back_item)
    menu.append(Gtk.SeparatorMenuItem())
    quit_item = Gtk.MenuItem(label=app.tr("Quitter"))
    quit_item.connect("activate", lambda *a: app.close())
    menu.append(quit_item)
    menu.show_all()
    app._fs_popup_menu_above(menu, getattr(app, "fs_playlist_btn", app))


def _fs_popup_audio_menu(app, *args):
    menu = Gtk.Menu()
    tracks = list(getattr(app, "audio_tracks", None) or [])
    if not tracks:
        empty = Gtk.MenuItem(label=app.tr("Aucune piste disponible"))
        empty.set_sensitive(False)
        menu.append(empty)
    else:
        group = None
        cur = int(getattr(app, "current_audio_index", 0) or 0)
        for idx, label in tracks:
            item = Gtk.RadioMenuItem.new_with_label_from_widget(group, label)
            item.set_active(idx == cur)
            if group is None:
                group = item
            item.connect(
                "toggled",
                lambda m, i=idx: app.set_audio_track(i) if m.get_active() else None,
            )
            menu.append(item)
    menu.show_all()
    app._fs_popup_menu_above(menu, getattr(app, "fs_audio_btn", app))


def _fs_popup_subtitle_menu(app, *args):
    menu = Gtk.Menu()
    on = Gtk.CheckMenuItem(label=app.tr("Activer les sous-titres"))
    on.set_active(bool(getattr(app, "subtitles_enabled", False)))
    on.connect("toggled", app.toggle_subtitles)
    menu.append(on)
    tracks = list(getattr(app, "subtitle_tracks", None) or [])
    if tracks:
        menu.append(Gtk.SeparatorMenuItem())
        none_item = Gtk.RadioMenuItem.new_with_label_from_widget(
            None, app.tr("Aucun")
        )
        none_item.set_active(int(getattr(app, "current_subtitle_index", -1)) < 0)
        none_item.connect(
            "toggled",
            lambda m: app.set_subtitle_track(-1) if m.get_active() else None,
        )
        menu.append(none_item)
        group = none_item
        for list_idx, track in enumerate(tracks):
            label = track.get("label") if isinstance(track, dict) else str(track)
            item = Gtk.RadioMenuItem.new_with_label_from_widget(group, label)
            item.set_active(list_idx == int(getattr(app, "current_subtitle_index", -1)))
            item.connect(
                "toggled",
                lambda m, i=list_idx: app.set_subtitle_track(i) if m.get_active() else None,
            )
            menu.append(item)
    else:
        empty = Gtk.MenuItem(label=app.tr("Aucune piste disponible"))
        empty.set_sensitive(False)
        menu.append(empty)
    menu.show_all()
    app._fs_popup_menu_above(menu, getattr(app, "fs_subs_btn", app))


def _show_fs_controls(app):
    if time.monotonic() < float(getattr(app, "_fs_suppress_until", 0.0)):
        return
    if not app._fs_osd_nav_allowed():
        return
    popup = getattr(app, "fs_controls", None)
    if popup is None:
        return
    if app._video_area_root_rect() is None:
        return
    try:
        app._sync_fs_transport_ui(force=True)
        app._fs_sync_volume_ui()
        app._fs_update_video_buttons()
        app._fs_popup_geom = None
        app._position_fs_popup()
        if app._fs_popup_geom is None or app._fs_popup_stale():
            try:
                popup.hide()
            except Exception:
                pass
            app._fs_controls_visible = False
            return
        app._fs_controls_visible = True
        try:
            popup.set_opacity(1.0)
            popup.show()
        except Exception:
            pass
        app._position_fs_popup()
        if app._fs_popup_stale():
            try:
                popup.hide()
            except Exception:
                pass
            app._fs_controls_visible = False
            return
        app._fs_arm_autohide()
    except Exception as e:
        print("show fs controls:", e, file=sys.stderr)
        try:
            app._fs_controls_visible = False
            popup.hide()
        except Exception:
            pass


def _fs_on_fullscreen_left(app):
    app._fs_suppress_until = (
        time.monotonic() + FS_OSD_EXIT_SUPPRESS_MS / 1000.0
    )
    app.user_seeking = False
    try:
        app._seek_user_moved = False
    except Exception:
        pass
    app._fs_menu_open = False
    app._fs_controls_visible = False
    app._fs_popup_geom = None
    try:
        app._stop_fs_pointer_watch()
    except Exception:
        pass
    popup = getattr(app, "fs_controls", None)
    if popup is not None:
        tid = getattr(app, "_fs_fade_tid", 0) or 0
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            app._fs_fade_tid = 0
        try:
            popup.set_opacity(1.0)
        except Exception:
            pass
        try:
            popup.hide()
        except Exception:
            pass
    try:
        app._hide_fs_toasts()
    except Exception:
        pass


def _fs_popup_stale(app):
    """True si la barre OSD affichée n'est plus dans la zone vidéo."""
    popup = getattr(app, "fs_controls", None)
    if popup is None:
        return False
    try:
        if not popup.get_visible():
            return False
        rect = app._video_area_root_rect()
        if rect is None:
            return True
        ox, oy, vw, vh = rect
        px, py = popup.get_position()
        pw = popup.get_allocated_width() or 1
        ph = popup.get_allocated_height() or 1
        tol = app._ui_s(12)
        return not (
            ox - tol <= px
            and px + pw <= ox + vw + tol
            and oy - tol <= py
            and py + ph <= oy + vh + tol
        )
    except Exception:
        return False


def _hide_fs_controls(app, immediate=False, force=False):
    if not force and app._fs_pure_idle():
        return
    if force:
        app._fs_menu_open = False
        app.user_seeking = False
    else:
        if getattr(app, "user_seeking", False):
            return
        if getattr(app, "_fs_menu_open", False) and not immediate:
            return
    try:
        app._stop_fs_pointer_watch()
    except Exception:
        pass
    popup = getattr(app, "fs_controls", None)
    app._fs_controls_visible = False
    if popup is None:
        return
    try:
        tid = getattr(app, "_fs_fade_tid", 0) or 0
        if tid:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            app._fs_fade_tid = 0
        try:
            popup.set_opacity(1.0)
        except Exception:
            pass
        popup.hide()
    except Exception:
        pass


def _fs_hot_zone_px(app, area_h):
    bar_h = 0
    try:
        geom = getattr(app, "_fs_popup_geom", None)
        if geom:
            bar_h = int(geom[3])
    except Exception:
        pass
    zone = max(app._ui_s(140), bar_h + app._ui_s(90), int(area_h * 0.15))
    return int(min(zone, max(app._ui_s(80), area_h * 0.40)))


def on_video_motion(app, widget, event):
    if not app._fs_osd_nav_allowed():
        if getattr(app, "_fs_controls_visible", False):
            try:
                app._hide_fs_controls(immediate=True, force=True)
            except Exception:
                pass
        return False
    if app.is_fullscreen:
        app._reset_cursor_hide_timer()
    try:
        popup = getattr(app, "fs_controls", None)
        visible = bool(getattr(app, "_fs_controls_visible", False))
        if popup is not None:
            try:
                actually = bool(popup.get_visible())
            except Exception:
                actually = False
            if visible != actually:
                visible = actually
                app._fs_controls_visible = actually
        h = widget.get_allocated_height() or 1
        zone = app._fs_hot_zone_px(h)
        in_zone = FS_OSD_SHOW_ON_ANY_MOTION or event.y >= h - zone
        if in_zone and not visible:
            app._show_fs_controls()
        elif visible:
            if app._fs_popup_stale():
                app._hide_fs_controls(immediate=True, force=True)
            elif event.y < h - (zone + app._ui_s(60)) and not FS_OSD_SHOW_ON_ANY_MOTION:
                app._fs_arm_autohide(FS_OSD_LEAVE_HIDE_MS)
            else:
                app._fs_arm_autohide()
    except Exception:
        pass
    return False


def _reset_cursor_hide_timer(app):
    app._show_cursor()
    if app._cursor_hide_timeout_id:
        try: GLib.source_remove(app._cursor_hide_timeout_id)
        except Exception: pass
        app._cursor_hide_timeout_id = 0
    if not app.is_fullscreen: return
    def _hide():
        app._cursor_hide_timeout_id = 0
        if app.is_fullscreen:
            app._hide_cursor()
        return False
    app._cursor_hide_timeout_id = GLib.timeout_add(4000, _hide)


def _hide_cursor(app):
    try:
        window = app.get_window()
        if window is None: return
        display = window.get_display()
        blank = Gdk.Cursor.new_from_name(display, "none")
        if blank is None:
            blank = Gdk.Cursor.new_for_display(display, Gdk.CursorType.BLANK_CURSOR)
        window.set_cursor(blank)
        app._cursor_hidden = True
    except Exception: pass


def _show_cursor(app):
    try:
        window = app.get_window()
        if window is not None:
            window.set_cursor(None)
        app._cursor_hidden = False
    except Exception: pass
    if app._cursor_hide_timeout_id:
        try: GLib.source_remove(app._cursor_hide_timeout_id)
        except Exception: pass
        app._cursor_hide_timeout_id = 0


def show_osd(app, text, duration_ms=1600):
    return


def _osd_seek_feedback(app, delta):
    sign = "+" if delta >= 0 else ""
    pos = app._last_known_position
    pend = getattr(app, "_seek_pending_target", None)
    if pend is not None:
        pos = pend
    else:
        try:
            ok, p = app.player.query_position(Gst.Format.TIME)
            if ok and p >= 0:
                pos = p / Gst.SECOND
        except Exception: pass
    total = app.current_duration
    msg = f"{sign}{int(delta)} s"
    if total > 0:
        msg += f"  ·  {format_time(pos)} • {format_time(total)}"
    else:
        msg += f"  ·  {format_time(pos)}"
    try: app._show_fs_toast("tr", msg, 1200)
    except Exception: app.show_osd(msg)

