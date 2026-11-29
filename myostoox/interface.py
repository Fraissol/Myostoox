# -*- coding: utf-8 -*-
"""Construction de l'interface principale pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gdk", "3.0"), ("Pango", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk, Pango, GLib


def bind(ns):
    return []


def build_interface(app):
    main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    app.add(main)
    top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    top.get_style_context().add_class("topbar")
    top.set_margin_start(7)
    top.set_margin_end(7)
    top.set_margin_top(6)
    top.set_margin_bottom(6)
    app.top_bar = top
    top_wrap = Gtk.EventBox()
    try: top_wrap.get_style_context().add_class("chrome-drag")
    except Exception: pass
    try: top_wrap.set_above_child(False)
    except Exception: pass
    top_wrap.add(top)
    top_wrap.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK
        | Gdk.EventMask.BUTTON1_MOTION_MASK
        | Gdk.EventMask.BUTTON3_MOTION_MASK
    )
    top_wrap.connect("button-press-event", app._on_chrome_press_for_move)
    app.top_bar_wrap = top_wrap
    main.pack_start(top_wrap, False, False, 0)
    app._build_mini_title_marquee(main)
    app._build_nano_playlist_panel(main)
    try: app._update_undecorated_move_hint()
    except Exception: pass
    menu = Gtk.Button(label="≡")
    menu.get_style_context().add_class("menu-button")
    menu.connect("clicked", app.show_menu)
    top.pack_start(menu, False, False, 0)
    button = app.make_button("+", app.tr("Ajout des fichiers"))
    app.add_files_button = button
    button.get_style_context().add_class("add-control")
    button.connect("clicked", app._on_add_button_clicked)
    top.pack_start(button, False, False, 0)
    button = app.make_button("●", app.tr("Enregistrement"))
    app.record_button = button
    button.connect("clicked", app.toggle_recording)
    top.pack_start(button, False, False, 0)
    try: app._update_record_button_state()
    except Exception: pass
    button = app.make_button("◀◀", app.tr("Morceau précédent"))
    app.previous_button = button
    button.connect("clicked", app.previous)
    top.pack_start(button, False, False, 0)
    app.play_button = app.make_button("▶", app.tr("Lecture / Pause"))
    app.play_button.get_style_context().add_class("play-control")
    app.play_button.connect("clicked", app.toggle_play)
    top.pack_start(app.play_button, False, False, 0)
    button = app.make_button("▶▶", app.tr("Morceau suivant"))
    app.next_button = button
    button.connect("clicked", app.next)
    top.pack_start(button, False, False, 0)
    button = app.make_button("■", app.tr("Stop"))
    app.stop_button = button
    button.connect("clicked", app.stop)
    top.pack_start(button, False, False, 0)
    app.shuffle_button = app.make_button("⇄", app.tr("Lecture aléatoire"))
    app.shuffle_button.get_style_context().add_class("symbol-bold")
    app.shuffle_button.connect("clicked", app.toggle_shuffle)
    top.pack_start(app.shuffle_button, False, False, 0)
    app.repeat_button = app.make_button("↻", app.tr("Répéter la playlist"))
    app.repeat_button.get_style_context().add_class("symbol-bold")
    app.repeat_button.connect("clicked", app.toggle_repeat)
    top.pack_start(app.repeat_button, False, False, 0)
    app.position_scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL, 0, 1, 0.01
    )
    app.position_scale.set_draw_value(False)
    app.position_scale.set_size_request(app._ui_s(150), -1)
    app.position_scale.connect("button-press-event", app.seek_press)
    app.position_scale.connect("button-release-event", app.seek_release)
    app.position_scale.connect("value-changed", app.seek_value_changed)
    top.pack_start(app.position_scale, True, True, 5)
    app.time_label = Gtk.Label(label="0:00 • 0:00")
    app.time_label.get_style_context().add_class("display-time")
    try:
        app.time_label.set_events(
            app.time_label.get_events() | Gdk.EventMask.BUTTON_PRESS_MASK
        )
        app.time_label.connect(
            "button-press-event", app._on_chrome_press_for_move
        )
    except Exception: pass
    top.pack_start(app.time_label, False, False, 3)
    app.mute_button = app.make_button("♪", app.tr("Muet") + " (M)")
    app.mute_button.connect("clicked", app.toggle_mute)
    top.pack_start(app.mute_button, False, False, 0)
    app.volume_scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL, 0, 1, 0.01
    )
    app.volume_scale.set_value(0.75)
    app.volume_scale.set_draw_value(False)
    app.volume_scale.set_size_request(app._ui_s(75), -1)
    app.volume_scale.connect("value-changed", app.volume_changed)
    top.pack_start(app.volume_scale, False, False, 2)
    app.bluetooth_button = app.make_button(
        "ᛒ",  # rune Bjarkan et logo Bluetooth — suit btn_fg
        app.tr("Bluetooth")
        + " — "
        + app.tr("Ouvrir les réglages Bluetooth du système"),
    )
    app.bluetooth_button.connect("clicked", app.open_system_bluetooth)
    top.pack_start(app.bluetooth_button, False, False, 2)
    app.content_paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
    main.pack_start(app.content_paned, True, True, 0)
    app.pure_spectrum_stage = Gtk.EventBox()
    try:
        app.pure_spectrum_stage.set_visible_window(True)
    except Exception:
        pass
    try:
        app.pure_spectrum_stage.set_above_child(True)
    except Exception:
        pass
    app.pure_spectrum_stage.set_no_show_all(True)
    app.pure_spectrum_stage.set_can_focus(True)
    app.pure_spectrum_draw = Gtk.DrawingArea()
    app.pure_spectrum_draw.set_hexpand(True)
    app.pure_spectrum_draw.set_vexpand(True)
    app.pure_spectrum_draw.set_can_focus(True)
    try:
        app.pure_spectrum_draw.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
    except Exception:
        pass
    app.pure_spectrum_draw.connect("draw", app.draw_visualizer)
    app.pure_spectrum_draw.connect(
        "button-press-event", app._on_pure_spectrum_button_press
    )
    app.pure_spectrum_stage.add(app.pure_spectrum_draw)
    try:
        app.pure_spectrum_stage.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
    except Exception:
        pass
    app.pure_spectrum_stage.connect(
        "button-press-event", app._on_pure_spectrum_button_press
    )
    app.pure_spectrum_stage.connect(
        "enter-notify-event", app._on_pure_spectrum_enter
    )
    app.pure_spectrum_stage.connect(
        "leave-notify-event", app._on_pure_spectrum_leave
    )
    app.pure_spectrum_stage.connect(
        "motion-notify-event", app._on_pure_spectrum_motion
    )
    main.pack_start(app.pure_spectrum_stage, True, True, 0)
    try:
        app.pure_spectrum_stage.hide()
    except Exception:
        pass
    app.video_overlay = Gtk.Overlay()
    app.video_overlay.set_no_show_all(True)
    app.video_overlay.hide()
    app.video_area = Gtk.DrawingArea()
    app.video_area.set_size_request(-1, 0)
    app.video_area.set_hexpand(True)
    app.video_area.set_vexpand(True)
    app.video_area.connect("realize", app.on_video_realize)
    app.video_area.connect("size-allocate", app.on_video_size_allocate)
    app.video_area.connect("draw", app.on_video_draw)
    app.video_area.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK
        | Gdk.EventMask.STRUCTURE_MASK
        | Gdk.EventMask.POINTER_MOTION_MASK
        | Gdk.EventMask.LEAVE_NOTIFY_MASK
    )
    app.video_area.connect("button-press-event", app.on_video_button_press)
    app.video_area.connect("motion-notify-event", app.on_video_motion)
    app.video_area.connect("leave-notify-event", app.on_video_leave)
    app.video_overlay.add(app.video_area)
    app.osd_label = Gtk.Label(label="")
    app.osd_label.set_halign(Gtk.Align.CENTER)
    app.osd_label.set_valign(Gtk.Align.CENTER)
    app.osd_label.set_no_show_all(True)
    app.osd_label.hide()
    app.osd_label.get_style_context().add_class("osd")
    app.video_overlay.add_overlay(app.osd_label)
    app.fs_toast_tl = None
    app.fs_toast_tr = None
    app.fs_toast_tl_label = None
    app.fs_toast_tr_label = None
    app._fs_toast_tl_timeout = 0
    app._fs_toast_tr_timeout = 0
    try:
        app._ensure_fs_toast_windows()
    except Exception as e:
        print("init toasts:", e, file=sys.stderr)
    app._build_fullscreen_controls()
    app.content_paned.pack1(app.video_overlay, True, True)
    app.connect("window-state-event", app.on_window_state_event)
    app.connect("configure-event", app._on_main_configure_for_fs_popup)
    app.connect("focus-in-event", app.on_window_focus_in)
    app.connect("map-event", app.on_window_map)
    playlist_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    playlist_box.set_margin_start(8)
    playlist_box.set_margin_end(8)
    try: playlist_box.get_style_context().add_class("playlist-box")
    except Exception: pass
    app.playlist_box = playlist_box
    app.content_paned.pack2(playlist_box, True, True)
    app.content_paned.set_position(0)
    search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    app.search_row = search_row
    playlist_box.pack_start(search_row, False, False, 0)
    app.search_entry = Gtk.SearchEntry()
    app.search_entry.set_placeholder_text(
        app.tr("Rechercher un titre, un artiste, un album…")
    )
    app.search_entry.get_style_context().add_class("playlist-header")
    app.search_entry.connect("search-changed", app.on_search_changed)
    search_row.pack_start(app.search_entry, True, True, 0)
    app.visualizer = Gtk.DrawingArea()
    app.visualizer.set_size_request(app._ui_s(230), app._ui_s(34))
    app.visualizer.connect("draw", app.draw_visualizer)
    search_row.pack_start(app.visualizer, False, False, 0)
    scroll = Gtk.ScrolledWindow()
    app.playlist_scroll = scroll
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.set_hexpand(True)
    scroll.set_vexpand(True)
    try: scroll.get_style_context().add_class("playlist-scroll")
    except Exception: pass
    try:
        scroll.set_propagate_natural_height(False)
        scroll.set_propagate_natural_width(False)
    except Exception: pass
    try: scroll.set_overlay_scrolling(False)
    except Exception: pass
    try:
        scroll.set_policy(
            Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC
        )
    except Exception: pass
    try:
        scroll.set_vexpand(True)
        scroll.set_hexpand(True)
    except Exception: pass
    playlist_box.pack_start(scroll, True, True, 0)
    app.playlist_scroll = scroll
    app.playlist_filter = app.playlist.filter_new()
    app.playlist_filter.set_visible_func(app.playlist_filter_func)
    app.tree = Gtk.TreeView(model=app.playlist_filter)
    app.tree.set_hexpand(True)
    app.tree.set_vexpand(True)
    try:
        app.tree.set_vadjustment(scroll.get_vadjustment())
        app.tree.set_hadjustment(scroll.get_hadjustment())
    except Exception: pass
    app.create_columns()
    app.tree.connect("row-activated", app.row_activated)
    app.tree.connect("button-press-event", app.on_tree_button_press)
    app.tree.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
    app.tree.get_selection().connect("changed", app.selection_changed)
    scroll.add(app.tree)
    bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    bottom.get_style_context().add_class("bottom")
    bottom.set_border_width(8)
    app.bottom_bar = bottom
    bottom_wrap = Gtk.EventBox()
    try: bottom_wrap.get_style_context().add_class("chrome-drag")
    except Exception: pass
    try: bottom_wrap.set_above_child(False)
    except Exception: pass
    bottom_wrap.add(bottom)
    bottom_wrap.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK
        | Gdk.EventMask.BUTTON1_MOTION_MASK
        | Gdk.EventMask.BUTTON3_MOTION_MASK
    )
    bottom_wrap.connect("button-press-event", app._on_chrome_press_for_move)
    app.bottom_bar_wrap = bottom_wrap
    main.pack_end(bottom_wrap, False, False, 0)
    app.cover = Gtk.Image()
    app.cover.set_size_request(app._ui_s(105), app._ui_s(105))
    app.cover.get_style_context().add_class("cover")
    app.set_default_cover()
    bottom.pack_end(app.cover, False, False, 0)
    info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    try:
        info.set_margin_start(app._ui_s(4))
    except Exception:
        info.set_margin_start(14)
    try:
        info.set_margin_top(app._ui_s(4))
    except Exception:
        info.set_margin_top(4)
    bottom.pack_start(info, True, True, 0)
    app.bottom_title = Gtk.Label(label=app.tr("Aucun morceau sélectionné"))
    app.bottom_title.set_xalign(0)
    app.bottom_title.set_ellipsize(Pango.EllipsizeMode.END)
    app.bottom_title.get_style_context().add_class("song-title")
    info.pack_start(app.bottom_title, False, False, 0)
    app.bottom_artist = Gtk.Label()
    app.bottom_artist.set_xalign(0)
    app.bottom_artist.get_style_context().add_class("song-info")
    info.pack_start(app.bottom_artist, False, False, 0)
    app.bottom_album = Gtk.Label()
    app.bottom_album.set_xalign(0)
    app.bottom_album.get_style_context().add_class("song-info")
    info.pack_start(app.bottom_album, False, False, 0)
    for _lbl in (app.bottom_title, app.bottom_artist, app.bottom_album):
        try:
            _lbl.set_events(
                _lbl.get_events() | Gdk.EventMask.BUTTON_PRESS_MASK
            )
            _lbl.connect("button-press-event", app._on_chrome_press_for_move)
        except Exception: pass
    app.status_label = Gtk.Label(label=app.tr("Prêt"))
    app.status_label.set_xalign(0)
    app.status_label.get_style_context().add_class("status")
    info.pack_end(app.status_label, False, False, 0)

