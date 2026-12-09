# -*- coding: utf-8 -*-
"""Outils pour Myostoox
(capture d'écran, Bluetooth, réinitialisation, apparence).

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys
import subprocess

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gdk", "3.0"), ("Gst", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
try:
    from gi.repository import Gtk, Gdk, GLib, Gst
except Exception:
    from gi.repository import Gtk, Gdk, GLib
    Gst = None


CONFIG_DIR = None
STATE_FILE = None
ASSOCIATIONS_FILE = None
EQ_PRESETS_FILE = None
AUTOSTART_DESKTOP_PATH = None
DEFAULT_SHORTCUTS = None

_MAIN_NAMES = (
    "CONFIG_DIR",
    "STATE_FILE",
    "ASSOCIATIONS_FILE",
    "EQ_PRESETS_FILE",
    "AUTOSTART_DESKTOP_PATH",
    "DEFAULT_SHORTCUTS",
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


def capture_screenshot(app, *args):
    if app.video_area is None:
        return
    if not (
        bool(getattr(app, "current_is_video", False))
        or bool(getattr(app, "lyrics_mode", False))
    ):
        return
    window = app.video_area.get_window()
    if window is None:
        app.status_label.set_text(app.tr("Capture impossible"))
        return
    try:
        width = window.get_width()
        height = window.get_height()
        if width <= 0 or height <= 0: return
        pixbuf = Gdk.pixbuf_get_from_window(window, 0, 0, width, height)
        if pixbuf is None:
            app.status_label.set_text(app.tr("Capture impossible"))
            return
    except Exception as e:
        print("Erreur capture:", e, file=sys.stderr)
        app.status_label.set_text(app.tr("Capture impossible"))
        return
    dialog = Gtk.FileChooserDialog(
        title=app.tr("Enregistrer la capture"),
        parent=app,
        action=Gtk.FileChooserAction.SAVE
    )
    dialog.add_buttons(
        Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
        Gtk.STOCK_SAVE, Gtk.ResponseType.OK
    )
    dialog.set_do_overwrite_confirmation(True)
    try:
        downloads = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        if downloads:
            dialog.set_current_folder(downloads)
        else:
            dialog.set_current_folder(os.path.expanduser("~/Downloads"))
    except Exception:
        dialog.set_current_folder(os.path.expanduser("~"))
    filter_png = Gtk.FileFilter()
    filter_png.set_name("PNG (*.png)")
    filter_png.add_pattern("*.png")
    dialog.add_filter(filter_png)
    filter_jpg = Gtk.FileFilter()
    filter_jpg.set_name("JPEG (*.jpg)")
    filter_jpg.add_pattern("*.jpg")
    filter_jpg.add_pattern("*.jpeg")
    dialog.add_filter(filter_jpg)
    filter_bmp = Gtk.FileFilter()
    filter_bmp.set_name("BMP (*.bmp)")
    filter_bmp.add_pattern("*.bmp")
    dialog.add_filter(filter_bmp)
    from datetime import datetime
    default_name = "capture_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".png"
    dialog.set_current_name(default_name)
    response = dialog.run()
    if response == Gtk.ResponseType.OK:
        path = dialog.get_filename()
        chosen_filter = dialog.get_filter()
        ext = os.path.splitext(path)[1].lower()
        if not ext:
            if chosen_filter == filter_jpg:
                path += ".jpg"
                ext = ".jpg"
            elif chosen_filter == filter_bmp:
                path += ".bmp"
                ext = ".bmp"
            else:
                path += ".png"
                ext = ".png"
        try:
            if ext in (".jpg", ".jpeg"):
                pixbuf.savev(path, "jpeg", ["quality"], ["95"])
            elif ext == ".bmp":
                pixbuf.savev(path, "bmp", [], [])
            else:
                pixbuf.savev(path, "png", [], [])
            app.status_label.set_text(app.tr("Capture enregistrée"))
        except Exception as e:
            error = Gtk.MessageDialog(
                parent=app,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.OK,
                text=app.tr("Impossible d'enregistrer la capture.")
            )
            error.format_secondary_text(str(e))
            error.run()
            error.destroy()
    dialog.destroy()


def open_system_bluetooth(app, *args):
    commands = [
        ["blueman-manager"],
        ["blueman-applet"],
        ["gnome-control-center", "bluetooth"],
        ["systemsettings5", "kcm_bluetooth"],
        ["systemsettings", "kcm_bluetooth"],
        ["gnome-bluetooth"],
        ["xfce4-settings-manager"],
        ["unity-control-center", "bluetooth"],
    ]
    uri_cmds = [
        ["xdg-open", "settings://bluetooth"],
        ["xdg-open", "gnome-control-center:bluetooth"],
    ]
    for cmd in commands:
        try:
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            app.status_label.set_text(app.tr("Bluetooth"))
            return
        except FileNotFoundError:
            continue
        except Exception:
            continue
    for cmd in uri_cmds:
        try:
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            app.status_label.set_text(app.tr("Bluetooth"))
            return
        except Exception:
            continue
    try:
        app.status_label.set_text(
            app.tr("Aucun gestionnaire Bluetooth trouvé")
        )
    except Exception: pass
    dialog = Gtk.MessageDialog(
        parent=app,
        flags=0,
        message_type=Gtk.MessageType.INFO,
        buttons=Gtk.ButtonsType.OK,
        text=app.tr("Bluetooth"),
    )
    dialog.format_secondary_text(
        app.tr(
            "Aucun gestionnaire Bluetooth détecté. "
            "Installez blueman ou ouvrez les réglages système."
        )
    )
    dialog.run()
    dialog.destroy()


def factory_reset_and_quit(app):
    app._factory_reset = True
    try:
        try: app.player.set_state(Gst.State.NULL)
        except Exception: pass
        try: app._destroy_custom_pipeline()
        except Exception: pass
        for path in (
            STATE_FILE,
            EQ_PRESETS_FILE,
            ASSOCIATIONS_FILE,
            os.path.join(CONFIG_DIR, "instance.lock"),
            os.path.join(CONFIG_DIR, "instance.sock"),
        ):
            try:
                if os.path.exists(path):
                    os.unlink(path)
            except Exception: pass
        app.shortcuts = dict(DEFAULT_SHORTCUTS)
        app.theme_name = "sombre"
        app.spectrum_style = "pixel"
        app.spectrum_bar_color = (0.31, 0.71, 0.94)
        app.spectrum_sync_offset_ms = 0
        app.replaygain_mode = "off"
        app.crossfade_seconds = 0.0
        app.gapless_enabled = False
        app.audio_sink_name = ""
        app.scrobble_enabled = False
        app.scrobble_token = ""
        app.scrobble_username = ""
        app.scrobble_api_key = ""
        app.scrobble_api_secret = ""
        app.play_next_queue = []
        try: app.cancel_sleep_timer()
        except Exception: pass
        app.playlist_only_mode = False
        app.playlist_only_maximized = False
        app.hide_playlist_mode = False
        app.lyrics_transparent_bg = False
        app.playback_rate = 1.0
        app.window_layer = "normal"
        app.window_borders = True
        app.playlist_transparency = False
        app.show_metadata_panel = True
        app.desktop_notifications = True
        app.autostart_enabled = False
        app.window_placement = "center"
        try:
            if os.path.isfile(AUTOSTART_DESKTOP_PATH):
                os.unlink(AUTOSTART_DESKTOP_PATH)
        except Exception:
            pass
        app.performance_mode = "hardware"
        try: app.status_label.set_text(app.tr("Réinitialisation…"))
        except Exception: pass
    except Exception as e:
        print("factory reset:", e, file=sys.stderr)
    try:
        app.close()
    except Exception:
        try: Gtk.main_quit()
        except Exception: pass

def reset_appearance_defaults(app, *args):
    try:
        if getattr(app, "playlist_only_maximized", False):
            app.set_playlist_only_maximized(False)
    except Exception: pass
    try:
        app.mini_player_mode = False
        app.nano_player_mode = False
        app.playlist_only_mode = False
        app.playlist_only_maximized = False
    except Exception: pass
    app.window_borders = True
    app.window_layer = "normal"
    app.playlist_transparency = False
    app.playlist_transparency_opacity = 0.35
    app.show_metadata_panel = True
    app.desktop_notifications = True
    app.autostart_enabled = False
    app.window_placement = "center"
    app.mini_banner_enabled = True
    app.nano_banner_enabled = False
    try: app.set_decorated(True)
    except Exception: pass
    try: app.set_window_layer("normal")
    except Exception: pass
    try: app._apply_playlist_transparency()
    except Exception: pass
    try: app._apply_metadata_panel_visibility()
    except Exception: pass
    try: app._update_undecorated_move_hint()
    except Exception: pass
    try: app._apply_compact_player_mode()
    except Exception: pass
    try: app._apply_playlist_only_mode()
    except Exception: pass
    try:
        if hasattr(app, "set_playlist_only_maximized"):
            app.set_playlist_only_maximized(False)
    except Exception: pass
    try: app.save_state()
    except Exception: pass
    try: app.status_label.set_text(app.tr("Réinitialisation…"))
    except Exception: pass
    def _msg():
        try: app.status_label.set_text(app.tr("Apparence réinitialisée"))
        except Exception: pass
        return False
    try: GLib.timeout_add(600, _msg)
    except Exception: pass
