# -*- coding: utf-8 -*-
"""Exposition D-Bus MPRIS2 de Myostoox (contrôles multimédias du bureau) :
enregistrement de `org.mpris.MediaPlayer2.Myostoox` sur le bus session,
dispatch des méthodes, lecture / écriture des propriétés, métadonnées et
signaux PropertiesChanged.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`),
exactement comme dans les autres modules.

Les constantes et fonctions utilitaires définies dans le module principal
(APP_NAME, is_stream, ...) sont injectées par bind(globals()) au chargement
du main : cela évite un import circulaire et garantit que ce module utilise
les mêmes objets que le main.
"""

import os
import sys

import gi
try:
    gi.require_version("Gtk", "3.0")
except Exception:
    pass
from gi.repository import GLib, Gio


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
APP_NAME = None
is_audio_file = None
is_bluray = None
is_cdda = None
is_dvd = None
is_stream = None
is_video_file = None

_MAIN_NAMES = (
    "APP_NAME",
    "is_audio_file",
    "is_bluray",
    "is_cdda",
    "is_dvd",
    "is_stream",
    "is_video_file",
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
# Constantes
# ----------------------------------------------------------------------

_MPRIS_XML = """
    <node>
      <interface name="org.mpris.MediaPlayer2">
        <method name="Raise"/>
        <method name="Quit"/>
        <property name="CanQuit" type="b" access="read"/>
        <property name="CanRaise" type="b" access="read"/>
        <property name="HasTrackList" type="b" access="read"/>
        <property name="Identity" type="s" access="read"/>
        <property name="DesktopEntry" type="s" access="read"/>
        <property name="SupportedUriSchemes" type="as" access="read"/>
        <property name="SupportedMimeTypes" type="as" access="read"/>
      </interface>
      <interface name="org.mpris.MediaPlayer2.Player">
        <method name="Next"/>
        <method name="Previous"/>
        <method name="Pause"/>
        <method name="PlayPause"/>
        <method name="Stop"/>
        <method name="Play"/>
        <method name="Seek">
          <arg direction="in" name="Offset" type="x"/>
        </method>
        <method name="SetPosition">
          <arg direction="in" name="TrackId" type="o"/>
          <arg direction="in" name="Position" type="x"/>
        </method>
        <method name="OpenUri">
          <arg direction="in" name="Uri" type="s"/>
        </method>
        <property name="PlaybackStatus" type="s" access="read"/>
        <property name="LoopStatus" type="s" access="readwrite"/>
        <property name="Rate" type="d" access="readwrite"/>
        <property name="Shuffle" type="b" access="readwrite"/>
        <property name="Metadata" type="a{sv}" access="read"/>
        <property name="Volume" type="d" access="readwrite"/>
        <property name="Position" type="x" access="read"/>
        <property name="MinimumRate" type="d" access="read"/>
        <property name="MaximumRate" type="d" access="read"/>
        <property name="CanGoNext" type="b" access="read"/>
        <property name="CanGoPrevious" type="b" access="read"/>
        <property name="CanPlay" type="b" access="read"/>
        <property name="CanPause" type="b" access="read"/>
        <property name="CanSeek" type="b" access="read"/>
        <property name="CanControl" type="b" access="read"/>
        <signal name="Seeked">
          <arg name="Position" type="x"/>
        </signal>
      </interface>
    </node>
    """


# ----------------------------------------------------------------------
# Enregistrement sur le bus D-Bus et dispatch des appels
# ----------------------------------------------------------------------

def _setup_mpris(app):
    def on_bus_acquired(connection, name):
        try:
            node = Gio.DBusNodeInfo.new_for_xml(_MPRIS_XML)
            for iface in node.interfaces:
                reg_id = connection.register_object(
                    "/org/mpris/MediaPlayer2",
                    iface,
                    app._mpris_method_call,
                    app._mpris_get_property,
                    app._mpris_set_property,
                )
                app._mpris_reg_ids.append(reg_id)
            app._mpris_connection = connection
        except Exception as e:
            print("MPRIS register:", e, file=sys.stderr)
    def on_name_acquired(connection, name):
        pass
    def on_name_lost(connection, name):
        app._mpris_connection = None
    app._mpris_connection = None
    app._mpris_owner_id = Gio.bus_own_name(
        Gio.BusType.SESSION,
        "org.mpris.MediaPlayer2.Myostoox",
        Gio.BusNameOwnerFlags.NONE,
        on_bus_acquired,
        on_name_acquired,
        on_name_lost,
    )


def _mpris_method_call(
    app, connection, sender, object_path, interface_name,
    method_name, parameters, invocation
):
    try:
        if method_name == "Raise":
            app.present()
        elif method_name == "Quit":
            app.close()
        elif method_name == "Next":
            app.next()
        elif method_name == "Previous":
            app.previous()
        elif method_name == "Pause":
            if app.is_playing and not app.is_paused:
                app.toggle_pause()
        elif method_name == "Play":
            if not app.is_playing or app.is_paused:
                app.toggle_pause()
        elif method_name == "PlayPause":
            app.toggle_pause()
        elif method_name == "Stop":
            app.stop()
        elif method_name == "Seek":
            offset = parameters.unpack()[0]
            app.seek_relative(offset / 1_000_000.0)
        elif method_name == "SetPosition":
            _track, pos = parameters.unpack()
            app.seek_to(pos / 1_000_000.0)
        elif method_name == "OpenUri":
            uri = parameters.unpack()[0]
            path = uri
            if uri.startswith("file://"):
                try:
                    path = GLib.filename_from_uri(uri)[0]
                except Exception:
                    path = uri
            if is_audio_file(path) or is_video_file(path) or is_stream(path):
                app.add_file(path, save=True)
                app.play_file(path)
        invocation.return_value(None)
    except Exception as e:
        invocation.return_error_literal(
            Gio.dbus_error_quark(),
            Gio.DBusError.FAILED,
            str(e),
        )


def _mpris_get_property(
    app, connection, sender, object_path, interface_name, property_name
):
    try:
        if interface_name == "org.mpris.MediaPlayer2":
            values = {
                "CanQuit": GLib.Variant("b", True),
                "CanRaise": GLib.Variant("b", True),
                "HasTrackList": GLib.Variant("b", False),
                "Identity": GLib.Variant("s", APP_NAME),
                "DesktopEntry": GLib.Variant("s", APP_NAME.lower()),
                "SupportedUriSchemes": GLib.Variant(
                    "as", ["file", "http", "https", "rtsp", "mms"]
                ),
                "SupportedMimeTypes": GLib.Variant(
                    "as",
                    [
                        "audio/mpeg", "audio/flac", "audio/ogg",
                        "video/mp4", "video/x-matroska",
                    ],
                ),
            }
            return values.get(property_name)
        if property_name == "PlaybackStatus":
            if app.is_playing and not app.is_paused:
                status = "Playing"
            elif app.is_playing and app.is_paused:
                status = "Paused"
            else:
                status = "Stopped"
            return GLib.Variant("s", status)
        if property_name == "LoopStatus":
            return GLib.Variant(
                "s",
                "Track"
                if getattr(app, "repeat_track_path", None)
                else ("Playlist" if app.repeat_mode else "None"),
            )
        if property_name == "Rate": return GLib.Variant("d", 1.0)
        if property_name == "Shuffle": return GLib.Variant("b", bool(app.shuffle_mode))
        if property_name == "Volume":
            vol = 0.0 if app.is_muted else float(
                app.volume_scale.get_value()
            )
            return GLib.Variant("d", vol)
        if property_name == "Position":
            pos_us = int(app._last_known_position * 1_000_000)
            return GLib.Variant("x", pos_us)
        if property_name == "MinimumRate": return GLib.Variant("d", 1.0)
        if property_name == "MaximumRate": return GLib.Variant("d", 1.0)
        if property_name in (
            "CanGoNext", "CanGoPrevious", "CanPlay",
            "CanPause", "CanSeek", "CanControl",
        ):
            return GLib.Variant("b", True)
        if property_name == "Metadata": return app._mpris_metadata_variant()
    except Exception: pass
    return None


def _mpris_set_property(
    app, connection, sender, object_path, interface_name,
    property_name, value
):
    try:
        if property_name == "Volume":
            vol = float(value.unpack())
            vol = max(0.0, min(1.0, vol))
            if vol <= 0.001:
                if not app.is_muted:
                    app.toggle_mute()
            else:
                if app.is_muted:
                    app.is_muted = False
                    app._update_mute_button()
                app.volume_scale.set_value(vol)
        elif property_name == "Shuffle":
            want = bool(value.unpack())
            if want != app.shuffle_mode:
                app.toggle_shuffle(app.shuffle_button)
        elif property_name == "LoopStatus":
            status = value.unpack()
            if status == "Track":
                app.set_repeat_track_mode(True)
            elif status == "Playlist":
                app.set_repeat_playlist_mode(True)
            else:
                app.set_repeat_track_mode(False)
                app.set_repeat_playlist_mode(False)
        elif property_name == "Rate":
            pass
        return True
    except Exception:
        return False


# ----------------------------------------------------------------------
# Métadonnées et notifications de changement
# ----------------------------------------------------------------------

def _mpris_metadata_variant(app):
    meta = {}
    path = app.current_path or ""
    track_id = "/org/mpris/MediaPlayer2/Track/0"
    meta["mpris:trackid"] = GLib.Variant("o", track_id)
    if app.current_duration > 0:
        meta["mpris:length"] = GLib.Variant(
            "x", int(app.current_duration * 1_000_000)
        )
    title = ""
    artist = ""
    album = ""
    try:
        if path and not is_stream(path) and not is_cdda(path):
            t, a, al, _y, _d, _c, _tech = app.get_metadata(
                path, load_cover=False
            )
            title, artist, album = t or "", a or "", al or ""
        elif path:
            title = (
                app.icy_title
                or app.current_tv_name
                or app.current_radio_name
                or os.path.basename(path)
                or path
            )
    except Exception:
        title = os.path.basename(path) if path else ""
    if not title:
        title = APP_NAME
    meta["xesam:title"] = GLib.Variant("s", title)
    if artist:
        meta["xesam:artist"] = GLib.Variant("as", [artist])
    if album:
        meta["xesam:album"] = GLib.Variant("s", album)
    if path:
        try:
            if is_stream(path) or is_cdda(path) or is_dvd(path) or is_bluray(path):
                uri = path
            else:
                uri = GLib.filename_to_uri(os.path.abspath(path), None)
            meta["xesam:url"] = GLib.Variant("s", uri)
        except Exception: pass
    return GLib.Variant("a{sv}", meta)


def _mpris_properties_changed(app, props):
    conn = getattr(app, "_mpris_connection", None)
    if conn is None or not props: return
    try:
        conn.emit_signal(
            None,
            "/org/mpris/MediaPlayer2",
            "org.freedesktop.DBus.Properties",
            "PropertiesChanged",
            GLib.Variant(
                "(sa{sv}as)",
                (
                    "org.mpris.MediaPlayer2.Player",
                    props,
                    [],
                ),
            ),
        )
    except Exception: pass


def _mpris_notify_playback(app):
    if app.is_playing and not app.is_paused:
        status = "Playing"
    elif app.is_playing and app.is_paused:
        status = "Paused"
    else:
        status = "Stopped"
    app._mpris_properties_changed(
        {
            "PlaybackStatus": GLib.Variant("s", status),
            "Metadata": app._mpris_metadata_variant(),
        }
    )
