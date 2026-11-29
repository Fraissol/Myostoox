# -*- coding: utf-8 -*-
"""Notifications bureau pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Notify", "0.7")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import GLib, Gio
try:
    from gi.repository import Notify
except Exception:
    Notify = None


def bind(ns):
    return []


def _notify_track_change(app, title, artist, album=None):
    if not getattr(app, "desktop_notifications", True): return
    if Notify is None: return
    if getattr(app, "_notify_unavailable", False): return
    if not getattr(app, "_notify_service_checked", False):
        app._notify_service_checked = True
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            has = bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                GLib.Variant("(s)", ("org.freedesktop.Notifications",)),
                GLib.VariantType("(b)"),
                Gio.DBusCallFlags.NONE,
                500,
                None,
            ).unpack()[0]
            if not has:
                app._notify_unavailable = True
                return
        except Exception: pass
    title = (title or "").strip() or app.tr("Inconnu")
    artist = (artist or "").strip()
    key = (title, artist)
    if key == getattr(app, "_last_notify_key", None): return
    app._last_notify_key = key
    body = artist
    if album and str(album).strip():
        body = (body + " — " + str(album).strip()) if body else str(album).strip()
    try:
        n = Notify.Notification.new(title, body or None, "audio-x-generic")
        try:
            n.set_urgency(Notify.Urgency.LOW)
            n.set_timeout(4000)
        except Exception: pass
        n.show()
    except Exception:
        app._notify_unavailable = True


def toggle_desktop_notifications(app, menuitem):
    enabled = bool(menuitem.get_active())
    app.desktop_notifications = enabled
    try: app.save_state()
    except Exception: pass
    try:
        app.status_label.set_text(
            app.tr("Notifications activées")
            if enabled
            else app.tr("Notifications désactivées")
        )
    except Exception: pass

