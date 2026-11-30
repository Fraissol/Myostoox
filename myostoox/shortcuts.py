# -*- coding: utf-8 -*-
"""Keyboard shortcuts for Myostoox.

Pure dispatch: no GStreamer, no pipeline. The window object is passed in.
"""

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, Gdk
except Exception:
    Gtk = None
    Gdk = None


DEFAULT_SHORTCUTS = {
    "play_pause": "space",
    "mute": "m",
    "fullscreen": "F11",
    "fullscreen_alt": "f",
    "seek_back_5": "Left",
    "seek_forward_5": "Right",
    "seek_back_10": "j",
    "seek_forward_10": "l",
    "seek_back_30": "Page_Up",
    "seek_forward_30": "Page_Down",
    "volume_up": "Ctrl+Up",
    "volume_down": "Ctrl+Down",
    "playlist_up": "Up",
    "playlist_down": "Down",
    "delete": "Delete",
    "clear_playlist": "F1",
    "screenshot": "F12",
    "quit": "Alt+q",
    "factory_reset": "Ctrl+Alt+x",
    "playlist_menu": "Ctrl+p",
    "focus_search": "Ctrl+r",
    "toggle_recording": "Ctrl+s",
    "toggle_playlist_only": "Ctrl+n",
}

SHORTCUT_LABELS = {
    "play_pause": "Lecture / Pause",
    "mute": "Muet",
    "clear_playlist": "Vider la playlist",
    "fullscreen": "Plein écran",
    "fullscreen_alt": "Plein écran (alt.)",
    "seek_back_5": "Seek −5 s",
    "seek_forward_5": "Seek +5 s",
    "seek_back_10": "Seek −10 s",
    "seek_forward_10": "Seek +10 s",
    "seek_back_30": "Seek −30 s",
    "seek_forward_30": "Seek +30 s",
    "volume_up": "Volume +",
    "volume_down": "Volume −",
    "playlist_up": "Playlist ↑",
    "playlist_down": "Playlist ↓",
    "delete": "Supprimer la sélection",
    "screenshot": "Capture d'écran",
    "quit": "Quitter",
    "factory_reset": "Quitter et réinitialiser",
    "playlist_menu": "Menu playlist",
    "focus_search": "Champ de recherche",
    "toggle_recording": "Enregistrement",
    "toggle_playlist_only": "Sans lecteur",
}


def normalize_key_name(key):
    if not key:
        return ""
    aliases = {
        "space": "space", "Space": "space",
        "Left": "Left", "Right": "Right", "Up": "Up", "Down": "Down",
        "uparrow": "Up", "downarrow": "Down",
        "KP_Up": "Up", "KP_Down": "Down",
        "Page_Up": "Page_Up", "Page_Down": "Page_Down",
        "Escape": "Escape", "Esc": "Escape",
        "Delete": "Delete", "BackSpace": "BackSpace",
    }
    if key in aliases:
        return aliases[key]
    if len(key) == 1:
        return key.lower()
    if key.startswith("F") and key[1:].isdigit():
        return key.upper() if key[1:] else key
    if key.lower().startswith("f") and key[1:].isdigit():
        return "F" + key[1:]
    return key


def event_to_shortcut(event):
    if Gdk is None or event is None:
        return ""
    try:
        keyval = Gdk.keyval_to_lower(event.keyval)
    except Exception:
        keyval = event.keyval
    key = Gdk.keyval_name(keyval)
    if key is None:
        key = Gdk.keyval_name(event.keyval)
    if key is None:
        return ""
    key = normalize_key_name(key)
    parts = []
    state = int(getattr(event, "state", 0) or 0)
    if state & Gdk.ModifierType.CONTROL_MASK:
        parts.append("Ctrl")
    if state & Gdk.ModifierType.SHIFT_MASK:
        if not (len(key) == 1 and key.isalpha()):
            parts.append("Shift")
    alt_mask = int(Gdk.ModifierType.MOD1_MASK)
    try:
        alt_mask |= int(Gdk.ModifierType.META_MASK)
    except Exception:
        pass
    if state & alt_mask:
        parts.append("Alt")
    parts.append(key)
    return "+".join(parts)


def shortcut_matches(app, action, event_str, key_name):
    binding = (getattr(app, "shortcuts", None) or DEFAULT_SHORTCUTS).get(action, "")
    if not binding:
        binding = DEFAULT_SHORTCUTS.get(action, "")
    if not binding:
        return False
    binding = binding.strip()
    return binding.lower() == (event_str or "").lower()


def is_text_input_focused(app):
    try:
        w = app.get_focus()
    except Exception:
        return False
    if w is None:
        return False
    try:
        if not w.get_mapped():
            return False
    except Exception:
        pass
    if Gtk is not None:
        try:
            if isinstance(w, (Gtk.Entry, Gtk.TextView, Gtk.SpinButton)):
                return True
        except Exception:
            pass
    try:
        name = type(w).__name__
        if name in ("Entry", "SearchEntry", "TextView", "SpinButton"):
            return True
    except Exception:
        pass
    return False


def on_key_press(app, widget, event):
    if Gdk is None:
        return False
    key = Gdk.keyval_name(event.keyval)
    if key is None:
        return False
    key_n = normalize_key_name(key)
    event_str = event_to_shortcut(event)
    if key in ("XF86AudioPlay", "XF86AudioPause", "AudioPlay", "AudioPause"):
        app.toggle_pause()
        return True
    if key in ("XF86AudioStop", "AudioStop"):
        app.stop()
        return True
    if key in ("XF86AudioNext", "AudioNext"):
        app.next()
        return True
    if key in ("XF86AudioPrev", "AudioPrev"):
        app.previous()
        return True
    if key in ("XF86AudioMute", "AudioMute"):
        app.toggle_mute()
        return True
    if key in ("XF86AudioRaiseVolume", "AudioRaiseVolume"):
        app.adjust_volume(+0.05)
        return True
    if key in ("XF86AudioLowerVolume", "AudioLowerVolume"):
        app.adjust_volume(-0.05)
        return True
    if key_n in ("Escape", "Esc") and app.is_fullscreen:
        app.toggle_video_fullscreen()
        return True
    is_quit = shortcut_matches(app, "quit", event_str, key_n)
    is_reset = shortcut_matches(app, "factory_reset", event_str, key_n)
    is_pl_menu = shortcut_matches(app, "playlist_menu", event_str, key_n)
    is_focus_search = shortcut_matches(app, "focus_search", event_str, key_n)
    is_toggle_rec = shortcut_matches(app, "toggle_recording", event_str, key_n)
    is_toggle_po = shortcut_matches(app, "toggle_playlist_only", event_str, key_n)
    if is_quit:
        try:
            app.close()
        except Exception:
            try:
                if Gtk is not None:
                    Gtk.main_quit()
            except Exception:
                pass
        return True
    if is_reset:
        app.factory_reset_and_quit()
        return True
    if is_pl_menu:
        app._popup_playlist_menu_from_shortcut()
        return True
    if is_focus_search:
        app.focus_search_entry()
        return True
    if is_toggle_rec:
        app.toggle_recording()
        return True
    if is_toggle_po:
        app.set_playlist_only_mode(
            not bool(getattr(app, "playlist_only_mode", False))
        )
        return True
    if is_text_input_focused(app):
        return False
    if key_n in ("Return", "Enter", "KP_Enter", "space") and not (
        int(getattr(event, "state", 0) or 0) & (
            Gdk.ModifierType.CONTROL_MASK
            | Gdk.ModifierType.MOD1_MASK
        )
    ):
        # Check nano playlist tree first if it has focus
        nano_tree = getattr(app, "nano_playlist_tree", None)
        if nano_tree is not None and nano_tree.has_focus():
            try:
                model, it = nano_tree.get_selection().get_selected()
                if it is not None:
                    path = model.get_value(it, app.COL_PATH)
                    if path:
                        if path == getattr(app, "current_path", None):
                            app.toggle_pause()
                        else:
                            app.play_file(path)
                        return True
            except Exception:
                pass
        tree = getattr(app, "tree", None)
        if tree is not None:
            try:
                sel = tree.get_selection()
                model, paths = sel.get_selected_rows()
                if not paths:
                    try:
                        cursor_path, _ = tree.get_cursor()
                        if cursor_path is not None:
                            paths = [cursor_path]
                    except Exception:
                        paths = []
                if paths:
                    iterator = model.get_iter(paths[0])
                    if iterator is not None:
                        filename = model[iterator][app.COL_PATH]
                        if filename:
                            if filename == getattr(app, "current_path", None):
                                app.toggle_pause()
                            else:
                                app.play_file(filename)
                            return True
            except Exception:
                pass
    if shortcut_matches(app, "play_pause", event_str, key_n):
        app.toggle_play()
        return True
    if shortcut_matches(app, "mute", event_str, key_n):
        app.toggle_mute()
        return True
    if (
        shortcut_matches(app, "fullscreen", event_str, key_n)
        or shortcut_matches(app, "fullscreen_alt", event_str, key_n)
    ):
        if app.current_is_video:
            app.toggle_video_fullscreen()
            return True
    if shortcut_matches(app, "screenshot", event_str, key_n):
        if app.current_is_video:
            app.capture_screenshot()
            return True
    if shortcut_matches(app, "seek_forward_5", event_str, key_n):
        app.seek_relative(5)
        app._osd_seek_feedback(5)
        return True
    if shortcut_matches(app, "seek_back_5", event_str, key_n):
        app.seek_relative(-5)
        app._osd_seek_feedback(-5)
        return True
    if shortcut_matches(app, "seek_forward_10", event_str, key_n):
        app.seek_relative(10)
        app._osd_seek_feedback(10)
        return True
    if shortcut_matches(app, "seek_back_10", event_str, key_n):
        app.seek_relative(-10)
        app._osd_seek_feedback(-10)
        return True
    if shortcut_matches(app, "seek_forward_30", event_str, key_n):
        app.seek_relative(30)
        app._osd_seek_feedback(30)
        return True
    if shortcut_matches(app, "seek_back_30", event_str, key_n):
        app.seek_relative(-30)
        app._osd_seek_feedback(-30)
        return True
    if shortcut_matches(app, "volume_up", event_str, key_n):
        app.adjust_volume(+0.05)
        return True
    if shortcut_matches(app, "volume_down", event_str, key_n):
        app.adjust_volume(-0.05)
        return True
    if shortcut_matches(app, "playlist_up", event_str, key_n):
        if event.state & Gdk.ModifierType.SHIFT_MASK:
            return False
        app.move_playlist_selection(-1)
        return True
    if shortcut_matches(app, "playlist_down", event_str, key_n):
        if event.state & Gdk.ModifierType.SHIFT_MASK:
            return False
        app.move_playlist_selection(1)
        return True
    if shortcut_matches(app, "delete", event_str, key_n):
        app.remove_selected()
        return True
    if shortcut_matches(app, "clear_playlist", event_str, key_n):
        app.clear_playlist()
        return True
    return False
