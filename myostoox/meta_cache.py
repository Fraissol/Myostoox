# -*- coding: utf-8 -*-
"""Cache disque des métadonnées pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys
import json

import gi
for _ns, _ver in (("GLib", "2.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import GLib


META_CACHE_FILE = None
META_DISK_MAX = None
CONFIG_DIR = None
is_stream = None
is_cdda = None
is_dvd = None
is_bluray = None

_MAIN_NAMES = (
    "META_CACHE_FILE",
    "META_DISK_MAX",
    "CONFIG_DIR",
    "is_stream",
    "is_cdda",
    "is_dvd",
    "is_bluray",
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


def _load_disk_meta_cache(app):
    app._disk_meta_cache = {}
    if not os.path.isfile(META_CACHE_FILE):
        return
    try:
        with open(META_CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            app._disk_meta_cache = data
    except Exception as exc:
        print("meta_cache load:", exc, file=sys.stderr)
        app._disk_meta_cache = {}


def _schedule_disk_meta_save(app):
    app._disk_meta_dirty = True
    tid = getattr(app, "_disk_meta_save_id", 0) or 0
    if tid:
        return

    def _do():
        app._disk_meta_save_id = 0
        try:
            app._save_disk_meta_cache()
        except Exception:
            pass
        return False

    try:
        app._disk_meta_save_id = GLib.timeout_add_seconds(8, _do)
    except Exception:
        try:
            app._save_disk_meta_cache()
        except Exception:
            pass


def _save_disk_meta_cache(app):
    if not getattr(app, "_disk_meta_dirty", False):
        return
    cache = getattr(app, "_disk_meta_cache", None)
    if not isinstance(cache, dict):
        return
    try:
        if len(cache) > META_DISK_MAX:
            keys = list(cache.keys())
            for k in keys[: max(0, len(keys) - META_DISK_MAX)]:
                cache.pop(k, None)
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = META_CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, META_CACHE_FILE)
        app._disk_meta_dirty = False
    except Exception as exc:
        print("meta_cache save:", exc, file=sys.stderr)


def _disk_meta_lookup(app, filename):
    if not filename or is_stream(filename) or is_cdda(filename):
        return None
    if is_dvd(filename) or is_bluray(filename):
        return None
    try:
        st = os.stat(filename)
    except Exception:
        return None
    cache = getattr(app, "_disk_meta_cache", None) or {}
    rec = cache.get(filename)
    if not isinstance(rec, dict):
        return None
    try:
        if int(rec.get("m", -1)) != int(st.st_mtime) or int(rec.get("s", -1)) != int(st.st_size):
            return None
    except Exception:
        return None
    return {
        "title": rec.get("title") or os.path.splitext(os.path.basename(filename))[0],
        "artist": rec.get("artist") or "",
        "album": rec.get("album") or "",
        "year": rec.get("year") or "",
        "duration": float(rec.get("duration") or 0),
        "technical": rec.get("technical") or {},
    }


def _disk_meta_store(app, filename, entry):
    if not filename or is_stream(filename) or is_cdda(filename):
        return
    if is_dvd(filename) or is_bluray(filename):
        return
    try:
        st = os.stat(filename)
    except Exception:
        return
    cache = getattr(app, "_disk_meta_cache", None)
    if cache is None:
        app._disk_meta_cache = {}
        cache = app._disk_meta_cache
    cache[filename] = {
        "m": int(st.st_mtime),
        "s": int(st.st_size),
        "title": entry.get("title") or "",
        "artist": entry.get("artist") or "",
        "album": entry.get("album") or "",
        "year": entry.get("year") or "",
        "duration": float(entry.get("duration") or 0),
        "technical": entry.get("technical") or {},
    }
    app._schedule_disk_meta_save()
