# -*- coding: utf-8 -*-
"""Fichiers récents pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys
import json

import gi
for _ns, _ver in (("Gtk", "3.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import GLib


is_stream = None
is_cdda = None
is_dvd = None
is_bluray = None
RECENT_FILE = None
RECENT_MAX = None

_MAIN_NAMES = ("is_stream", "is_cdda", "is_dvd", "is_bluray", "RECENT_FILE", "RECENT_MAX")


def bind(ns):
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


def _load_recent_files(app):
    app.recent_files = []
    try:
        if not os.path.isfile(RECENT_FILE): return
        with open(RECENT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            app.recent_files = [
                p for p in data if isinstance(p, str) and p.strip()
            ][:RECENT_MAX]
    except Exception as e:
        print("load recent:", e, file=sys.stderr)
        app.recent_files = []


def _save_recent_files(app):
    try:
        os.makedirs(os.path.dirname(RECENT_FILE), exist_ok=True)
        tmp = RECENT_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(
                app.recent_files[:RECENT_MAX], f, ensure_ascii=False, indent=2
            )
        os.replace(tmp, RECENT_FILE)
    except Exception as e:
        print("save recent:", e, file=sys.stderr)


def _push_recent_file(app, path):
    if not path or not isinstance(path, str): return
    if is_stream(path) or is_cdda(path) or is_dvd(path) or is_bluray(path): return
    try:
        if os.path.isfile(path):
            path = os.path.abspath(path)
    except Exception: pass
    try:
        app.recent_files = [p for p in app.recent_files if p != path]
        app.recent_files.insert(0, path)
        app.recent_files = app.recent_files[:RECENT_MAX]
        app._save_recent_files()
    except Exception: pass


def clear_recent_files(app, *args):
    app.recent_files = []
    app._save_recent_files()
    try: app.status_label.set_text(app.tr("Historique vide"))
    except Exception: pass

def _play_recent_file(app, path):
    if not path: return
    if not (
        is_stream(path) or is_cdda(path) or is_dvd(path) or is_bluray(path)
    ):
        if not os.path.isfile(path):
            try:
                app.status_label.set_text(
                    app.tr("Fichier manquant")
                    + " — "
                    + os.path.basename(path)
                )
            except Exception: pass
            return
    try:
        paths = app.get_paths() if hasattr(app, "get_paths") else []
        if path not in paths:
            app.add_file(path, save=True)
    except Exception: pass
    app.play_file(path)

