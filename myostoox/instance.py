# -*- coding: utf-8 -*-
"""Serveur d'instance unique (socket Unix) pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys
import socket
import threading

import gi
for _ns, _ver in (("GLib", "2.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import GLib


CONFIG_DIR = None
SOCKET_FILE = None
is_audio_file = None
is_video_file = None
is_stream = None
is_cdda = None

_MAIN_NAMES = (
    "CONFIG_DIR",
    "SOCKET_FILE",
    "is_audio_file",
    "is_video_file",
    "is_stream",
    "is_cdda",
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


def start_single_instance_server(app):
    app.instance_socket = None
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
    except Exception:
        pass
    if os.path.exists(SOCKET_FILE):
        try:
            os.unlink(SOCKET_FILE)
        except Exception:
            pass
    try:
        app.instance_socket = socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM,
        )
        old_mask = os.umask(0o077)
        try:
            app.instance_socket.bind(SOCKET_FILE)
        finally:
            os.umask(old_mask)
        app.instance_socket.listen(16)
        thread = threading.Thread(
            target=app.instance_server_loop,
            daemon=True,
            name="myostoox-instance-server",
        )
        thread.start()
        return True
    except Exception as exc:
        print("Serveur d'instance unique indisponible :", exc, file=sys.stderr)
        app.instance_socket = None
        return False


def instance_server_loop(app):
    while True:
        sock = getattr(app, "instance_socket", None)
        if sock is None:
            break
        try:
            connection, _ = sock.accept()
        except OSError:
            break
        except Exception as exc:
            print("instance_server accept:", exc, file=sys.stderr)
            continue
        try:
            chunks = []
            connection.settimeout(5.0)
            while True:
                try:
                    data = connection.recv(1024 * 256)
                except socket.timeout:
                    break
                except Exception:
                    break
                if not data:
                    break
                chunks.append(data)
                if sum(len(c) for c in chunks) > 8 * 1024 * 1024:
                    break
            payload = b"".join(chunks).decode("utf-8", errors="ignore")
            files = [
                line.strip()
                for line in payload.splitlines()
                if line.strip()
            ]
            GLib.idle_add(app.receive_external_files, files)
        except Exception as exc:
            print("instance_server handle:", exc, file=sys.stderr)
        finally:
            try:
                connection.close()
            except Exception:
                pass


def receive_external_files(app, files):
    try:
        app.present()
        try:
            app.set_keep_above(True)
            app.set_keep_above(False)
        except Exception:
            pass
        app.present()
        try:
            GLib.timeout_add(1500, app._apply_window_layer)
        except Exception:
            pass
    except Exception:
        pass
    if not files:
        return False
    try:
        app.cancel_pending_session_restore()
    except Exception:
        pass
    added = False
    valid_paths = []
    for filename in files:
        if not isinstance(filename, str):
            continue
        if (
            is_audio_file(filename)
            or is_video_file(filename)
            or is_stream(filename)
            or is_cdda(filename)
        ):
            app.add_file(filename, save=False)
            valid_paths.append(filename)
            added = True
    if added:
        app.save_playlist()
    if len(valid_paths) == 1:
        app.play_file(valid_paths[0])
    return False
