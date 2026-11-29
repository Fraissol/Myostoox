# -*- coding: utf-8 -*-
"""Inhibition de l'écran de veille pour Myostoox
(xdg-screensaver, D-Bus IdleInhibit, fallback).

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys
import time
import subprocess
import threading

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gio", "2.0"), ("Gdk", "3.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import GLib, Gio, Gdk

try:
    import dbus
except Exception:
    dbus = None


def bind(ns):
    """Pas de globales requises pour l'instant."""
    return []


def _xdg_screensaver_window_id(app):
    """XID de la fenêtre. À appeler UNIQUEMENT depuis le thread GTK."""
    try:
        gdk_win = app.get_window()
        if gdk_win is None:
            return None
        try:
            return int(gdk_win.get_xid())
        except Exception:
            pass
        try:
            return int(gdk_win.get_handle())
        except Exception:
            return None
    except Exception:
        return None


def _inhibit_screensaver(app, enable):
    enable = bool(enable)
    xid = None
    if enable:
        try:
            xid = app._xdg_screensaver_window_id()
        except Exception:
            xid = None
    with app._ss_cond:
        if app._ss_quit:
            return
        if not enable:
            t = app._ss_thread
            if t is None or not t.is_alive():
                app._ss_want = False
                return
        app._ss_want = enable
        if xid:
            if xid != app._ss_xid:
                app._ss_retry_at = 0.0
            app._ss_xid = xid
        app._ss_idle.clear()
        t = app._ss_thread
        if t is None or not t.is_alive():
            t = threading.Thread(
                target=app._ss_worker,
                name="myostoox-screensaver",
                daemon=True,
            )
            app._ss_thread = t
            t.start()
        app._ss_cond.notify_all()


def _screensaver_shutdown(app, timeout=3.0):
    """Libération synchrone mais bornée (fermeture de l'application)."""
    with app._ss_cond:
        app._ss_want = False
        app._ss_quit = True
        app._ss_idle.clear()
        t = app._ss_thread
        app._ss_cond.notify_all()
    if t is not None and t.is_alive():
        try:
            t.join(timeout)
        except Exception:
            pass


def _ss_worker(app):
    cond = app._ss_cond
    while True:
        with cond:
            want, xid = app._ss_want, app._ss_xid
            action = None
            delay = None
            if want and app._ss_method is None:
                delay = app._ss_retry_at - time.monotonic()
                if delay <= 0:
                    action = "on"
            elif (not want) and app._ss_method is not None:
                action = "off"
            if action is None:
                app._ss_idle.set()
                if app._ss_quit:
                    return
                cond.wait(timeout=delay if (delay and delay > 0) else None)
                continue
        try:
            if action == "on":
                app._ss_apply_on(xid)
            else:
                app._ss_apply_off()
        except Exception as exc:
            print("screensaver worker:", exc, file=sys.stderr)
            if action == "on":
                app._ss_retry_at = time.monotonic() + 15.0
            else:
                app._ss_method = None


def _ss_apply_on(app, xid):
    if app._ss_dbus_inhibit():
        app._ss_method = "dbus"
        return
    if app._ss_xdg_suspend(xid):
        app._ss_method = "xdg"
        return

    app._ss_retry_at = time.monotonic() + 15.0


def _ss_apply_off(app):
    method = app._ss_method
    app._ss_method = None
    if method == "dbus":
        app._ss_dbus_release()
    elif method == "xdg":
        app._ss_xdg_resume()


def _ss_get_bus(app):
    if app._ss_bus is None:
        app._ss_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return app._ss_bus


def _ss_dbus_inhibit(app):
    try:
        bus = app._ss_get_bus()
    except Exception as exc:
        if DEBUG_MYOSTOOX:
            print("screensaver bus:", exc, file=sys.stderr)
        return False
    reason = "Myostoox playback"
    checked = {}
    for kind, name, path, iface in app._SS_DBUS_CANDIDATES:
        try:
            if name not in checked:
                checked[name] = bool(
                    bus.call_sync(
                        "org.freedesktop.DBus",
                        "/org/freedesktop/DBus",
                        "org.freedesktop.DBus",
                        "NameHasOwner",
                        GLib.Variant("(s)", (name,)),
                        GLib.VariantType("(b)"),
                        Gio.DBusCallFlags.NONE,
                        1000,
                        None,
                    ).unpack()[0]
                )
            if not checked[name]:
                continue
            if kind == "gnome":
                params = GLib.Variant("(susu)", (APP_NAME, 0, reason, 8))
            else:
                params = GLib.Variant("(ss)", (APP_NAME, reason))
            res = bus.call_sync(
                name, path, iface, "Inhibit", params,
                GLib.VariantType("(u)"),
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            cookie = int(res.unpack()[0])
            app._ss_dbus = (kind, name, path, iface, cookie)
            if DEBUG_MYOSTOOX:
                print("screensaver: D-Bus inhibit via", name, file=sys.stderr)
            return True
        except Exception as exc:
            if DEBUG_MYOSTOOX:
                print("screensaver dbus", name, path, exc, file=sys.stderr)
            continue
    return False


def _ss_dbus_release(app):
    info = app._ss_dbus
    app._ss_dbus = None
    if not info:
        return
    kind, name, path, iface, cookie = info
    methods = ("Uninhibit", "UnInhibit") if kind == "gnome" else ("UnInhibit", "Uninhibit")
    try:
        bus = app._ss_get_bus()
    except Exception:
        return
    for method in methods:
        try:
            bus.call_sync(
                name, path, iface, method,
                GLib.Variant("(u)", (int(cookie),)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            return
        except Exception:
            continue


def _ss_run(app, cmd, timeout=6.0):
    """Lance une commande, l'attend (bornée), tue son groupe si elle pend."""
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except Exception as exc:
        if DEBUG_MYOSTOOX:
            print("screensaver exec:", exc, file=sys.stderr)
        return False
    try:
        return proc.wait(timeout=timeout) == 0
    except subprocess.TimeoutExpired:
        print("screensaver: %s ne répond pas, arrêt forcé" % cmd[0],
              file=sys.stderr)
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            proc.wait(timeout=2.0)
        except Exception:
            pass
        return False
    except Exception:
        return False


def _ss_xdg_suspend(app, xid):
    exe = shutil.which("xdg-screensaver")
    if not exe or not xid:
        return False
    if app._ss_run([exe, "suspend", str(int(xid))]):
        app._ss_xdg_xid = int(xid)
        return True
    return False



def _update_screensaver_inhibit(app):
    """Empêche la veille au moins en plein écran, et en lecture vidéo."""
    playing = bool(getattr(app, "is_playing", False)) and not bool(
        getattr(app, "is_paused", False)
    )
    video = bool(getattr(app, "current_is_video", False))
    fs = bool(getattr(app, "is_fullscreen", False))
    want = bool(fs or (video and playing))
    app._inhibit_screensaver(want)


