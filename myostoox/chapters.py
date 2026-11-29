# -*- coding: utf-8 -*-
"""Chapitres / TOC pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import gi
for _ns, _ver in (("Gst", "1.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst


format_time = None

_MAIN_NAMES = ("format_time",)


def bind(ns):
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


def _ingest_toc(app, toc):
    if toc is None:
        return
    found = []

    def _walk(entry):
        try:
            etype = entry.get_entry_type()
        except Exception:
            etype = None
        start_ns = None
        try:
            ret = entry.get_start_stop_times()
            if isinstance(ret, tuple) and len(ret) >= 3 and isinstance(ret[0], bool):
                if ret[0]:
                    start_ns = int(ret[1])
            elif isinstance(ret, tuple) and len(ret) >= 2 and not isinstance(ret[0], bool):
                start_ns = int(ret[0])
            elif isinstance(ret, tuple) and len(ret) == 2 and isinstance(ret[0], bool):
                if ret[0]:
                    start_ns = int(ret[1])
        except Exception:
            start_ns = None
        title = None
        try:
            tags = entry.get_tags()
            if tags is not None:
                ok, t = tags.get_string(Gst.TAG_TITLE)
                if ok and t:
                    title = t.strip()
        except Exception:
            pass
        is_chapter = False
        try:
            if etype == Gst.TocEntryType.CHAPTER:
                is_chapter = True
            elif etype is not None and "CHAPTER" in str(etype).upper():
                is_chapter = True
        except Exception:
            pass
        if is_chapter and start_ns is not None and start_ns >= 0:
            sec = start_ns / float(Gst.SECOND)
            if title is None:
                title = f"{app.tr('Chapitre')} {len(found) + 1}"
            found.append((sec, title))
        try:
            for sub in entry.get_sub_entries() or []:
                _walk(sub)
        except Exception:
            pass

    try:
        for entry in toc.get_entries() or []:
            _walk(entry)
    except Exception:
        pass
    if found:
        found.sort(key=lambda x: x[0])
        app.chapters = found


def seek_to_chapter(app, index):
    if index < 0 or index >= len(app.chapters):
        return
    start, title = app.chapters[index]
    app.seek_to(start, accurate=True)
    try:
        app._show_fs_toast(
            "tl",
            "⏭  %s  (%s)" % (title, format_time(start)),
            2000,
        )
    except Exception:
        pass
