# -*- coding: utf-8 -*-
"""Panneau et édition des métadonnées pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys

import gi
for _ns, _ver in (("Gtk", "3.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, GLib


METADATA_CACHE_MAX = None
load_metadata = None
# Classes mutagen : None si mutagen n'est pas installé (save_metadata le signale).
MutagenFile = None
ID3 = None
ID3NoHeaderError = None
TIT2 = None
TPE1 = None
TALB = None
TDRC = None
FLAC = None
OggOpus = None
MP4 = None

_MAIN_NAMES = (
    "METADATA_CACHE_MAX",
    "load_metadata",
    "MutagenFile",
    "ID3",
    "ID3NoHeaderError",
    "TIT2",
    "TPE1",
    "TALB",
    "TDRC",
    "FLAC",
    "OggOpus",
    "MP4",
)


def bind(ns):
    """Reçoit les globales du module principal (appeler avec globals())."""
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


def get_metadata(app, filename, load_cover=False):
    if not load_cover and filename in app.metadata_cache:
        try: app.metadata_cache.move_to_end(filename)
        except Exception: pass
        data = app.metadata_cache[filename]
        return (
            data["title"],
            data["artist"],
            data["album"],
            data["year"],
            data["duration"],
            None,
            data["technical"],
        )
    if not load_cover:
        try:
            hit = app._disk_meta_lookup(filename)
        except Exception:
            hit = None
        if hit is not None:
            app.metadata_cache[filename] = hit
            try: app.metadata_cache.move_to_end(filename)
            except Exception: pass
            while len(app.metadata_cache) > METADATA_CACHE_MAX:
                try:
                    app.metadata_cache.popitem(last=False)
                except Exception:
                    break
            return (
                hit["title"],
                hit["artist"],
                hit["album"],
                hit["year"],
                hit["duration"],
                None,
                hit.get("technical") or {},
            )
    title, artist, album, year, duration, cover, technical = load_metadata(
        filename,
        load_cover=load_cover
    )
    entry = {
        "title": title,
        "artist": artist,
        "album": album,
        "year": year,
        "duration": duration,
        "technical": technical,
    }
    app.metadata_cache[filename] = entry
    try: app.metadata_cache.move_to_end(filename)
    except Exception: pass
    while len(app.metadata_cache) > METADATA_CACHE_MAX:
        try:
            app.metadata_cache.popitem(last=False)
        except Exception:
            break
    if not load_cover:
        try: app._disk_meta_store(filename, entry)
        except Exception: pass
    return (
        title,
        artist,
        album,
        year,
        duration,
        cover,
        technical,
    )


def save_metadata(app, filename, title, artist, album, year):
    if MutagenFile is None:
        raise RuntimeError(app.tr("Le module Python Mutagen n'est pas installé."))
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".mp3":
        try:
            tags = ID3(filename)
        except ID3NoHeaderError:
            tags = ID3()
        tags.delall("TIT2")
        tags.delall("TPE1")
        tags.delall("TALB")
        tags.delall("TDRC")
        if title:
            tags.add(TIT2(encoding=3, text=title))
        if artist:
            tags.add(TPE1(encoding=3, text=artist))
        if album:
            tags.add(TALB(encoding=3, text=album))
        if year:
            tags.add(TDRC(encoding=3, text=year))
        tags.save(filename)
        return
    if ext == ".flac":
        audio = FLAC(filename)
        app.set_vorbis_tags(audio, title, artist, album, year)
        audio.save()
        return
    if ext in (".ogg", ".oga"):
        audio = MutagenFile(filename)
        if audio is None:
            raise RuntimeError(app.tr("Impossible d'ouvrir ce fichier Ogg."))
        app.set_vorbis_tags(audio, title, artist, album, year)
        audio.save()
        return
    if ext == ".opus":
        audio = OggOpus(filename)
        app.set_vorbis_tags(audio, title, artist, album, year)
        audio.save()
        return
    if ext in (".m4a", ".mp4"):
        audio = MP4(filename)
        if audio.tags is None:
            audio.add_tags()
        tags = audio.tags
        values = {
            "\xa9nam": title,
            "\xa9ART": artist,
            "\xa9alb": album,
            "\xa9day": year,
        }
        for key, value in values.items():
            if value:
                tags[key] = [value]
            else:
                tags.pop(key, None)
        audio.save()
        return
    if ext == ".wav":
        audio = MutagenFile(filename)
        if audio is None:
            raise RuntimeError(app.tr("Ce fichier WAV ne peut pas être édité."))
        if audio.tags is None:
            try:
                audio.add_tags()
            except Exception:
                raise RuntimeError(app.tr("Impossible d'ajouter des métadonnées à ce WAV."))
        tags = audio.tags
        tags.delall("TIT2")
        tags.delall("TPE1")
        tags.delall("TALB")
        tags.delall("TDRC")
        if title:
            tags.add(TIT2(encoding=3, text=title))
        if artist:
            tags.add(TPE1(encoding=3, text=artist))
        if album:
            tags.add(TALB(encoding=3, text=album))
        if year:
            tags.add(TDRC(encoding=3, text=year))
        audio.save()
        return
    if ext == ".aac":
        raise RuntimeError(
            app.tr(
                "Un fichier AAC brut (.aac) ne possède généralement pas "
                "de conteneur permettant cette édition."
            )
        )
    raise RuntimeError(app.tr("Format non pris en charge pour l'édition des métadonnées."))


def _on_metadata_panel_menu_toggled(app, menuitem):
    try:
        enabled = bool(menuitem.get_active())
    except Exception:
        return
    if enabled == bool(getattr(app, "show_metadata_panel", True)): return
    app.show_metadata_panel = enabled
    app._apply_metadata_panel_visibility()
    try: app.save_state()
    except Exception: pass
    try:
        app.status_label.set_text(
            app.tr("Métadonnées activées")
            if enabled
            else app.tr("Métadonnées désactivées")
        )
    except Exception: pass


def _apply_metadata_panel_visibility(app):
    wrap = getattr(app, "bottom_bar_wrap", None)
    bar = getattr(app, "bottom_bar", None)
    if wrap is None and bar is None: return
    compact = bool(getattr(app, "mini_player_mode", False)) or bool(
        getattr(app, "nano_player_mode", False)
    )
    try:
        if compact: return
        # Plein écran : le panneau ne doit jamais réapparaître
        # (changement de piste, EOS, etc.).
        if bool(getattr(app, "is_fullscreen", False)):
            for w in (wrap, bar):
                if w is None: continue
                try: w.hide()
                except Exception: pass
            return
        show = bool(getattr(app, "show_metadata_panel", True))
        for w in (wrap, bar):
            if w is None: continue
            if show:
                w.show()
            else:
                w.hide()
        if show and wrap is not None:
            try: wrap.show_all()
            except Exception: pass
        try:
            app.queue_resize()
        except Exception:
            pass
        try:
            paned = getattr(app, "content_paned", None)
            if paned is not None:
                paned.queue_resize()
        except Exception:
            pass
        try:
            scroll = getattr(app, "playlist_scroll", None)
            if scroll is not None:
                scroll.queue_resize()
        except Exception:
            pass
    except Exception: pass

