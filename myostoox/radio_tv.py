# -*- coding: utf-8 -*-
"""Radios Internet, chaînes TV, bouquets IPTV et enregistrement de flux
(MP3 320 kbps) pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les constantes du module principal (RADIOS_FILE, TVS_FILE, APP_NAME, ...)
sont injectées par bind(globals()) au chargement.
"""

import os
import sys
import json
import tempfile
import threading

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gst", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, GLib, Gst


APP_NAME = None
RADIOS_FILE = None
TVS_FILE = None
BOUQUETS_FILE = None
is_stream = None

_MAIN_NAMES = (
    "APP_NAME",
    "RADIOS_FILE",
    "TVS_FILE",
    "BOUQUETS_FILE",
    "is_stream",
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


def parse_m3u_playlist(text):
    channels = []
    if not text: return channels
    pending_name = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line: continue
        if line.startswith("#EXTM3U"): continue
        if line.startswith("#EXTINF"):
            name = ""
            if "," in line:
                name = line.split(",", 1)[1].strip()
            pending_name = name or None
            continue
        if line.startswith("#"): continue
        url = line
        if not (
            url.startswith("http://")
            or url.startswith("https://")
            or url.startswith("rtsp://")
            or url.startswith("mms://")
            or url.startswith("rtp://")
        ):
            if "://" not in url:
                pending_name = None
                continue
        title = pending_name or url
        if len(title) > 120:
            title = title[:117] + "…"
        channels.append((title, url))
        pending_name = None
    return channels


def load_radios(app):
    app.radios = []
    if not os.path.isfile(RADIOS_FILE): return
    try:
        with open(RADIOS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and "name" in item and "url" in item:
                    app.radios.append({
                        "name": str(item["name"]).strip(),
                        "url": str(item["url"]).strip(),
                        "category": str(item.get("category") or "").strip(),
                        "country": str(item.get("country") or "").strip().upper(),
                    })
    except Exception as exc:
        print("Impossible de charger les radios :", exc, file=sys.stderr)


def save_radios(app):
    try:
        directory = os.path.dirname(RADIOS_FILE)
        os.makedirs(directory, exist_ok=True)
        temporary = RADIOS_FILE + ".tmp"
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(app.radios, f, ensure_ascii=False, indent=2)
        os.replace(temporary, RADIOS_FILE)
    except Exception as exc:
        print("Impossible de sauvegarder les radios :", exc, file=sys.stderr)


def find_radio_name(app, url):
    if not url: return None
    for radio in app.radios:
        if radio["url"] == url: return radio["name"]
    base = url.split("?")[0]
    for radio in app.radios:
        if radio["url"].split("?")[0] == base: return radio["name"]
    return None


def play_radio(app, url):
    if not url: return
    app.dismiss_bouquet_playlist()
    app._prefer_video = False
    app.current_tv_name = None
    app.current_radio_name = app.find_radio_name(url)
    app.play_file(url)
    try:
        app.lyrics_mode = False
        app.lyrics_data = None
        app.lyrics_current_index = -1
        app.show_video_area(False)
    except Exception: pass
    app.status_label.set_text(app.tr("Radio en cours"))


def load_tvs(app):
    app.tvs = []
    if not os.path.isfile(TVS_FILE): return
    try:
        with open(TVS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and "name" in item and "url" in item:
                    app.tvs.append({
                        "name": str(item["name"]).strip(),
                        "url": str(item["url"]).strip(),
                        "category": str(item.get("category") or "").strip(),
                        "country": str(item.get("country") or "").strip().upper(),
                    })
    except Exception as exc:
        print("Impossible de charger les TV :", exc, file=sys.stderr)


def save_tvs(app):
    try:
        directory = os.path.dirname(TVS_FILE)
        os.makedirs(directory, exist_ok=True)
        temporary = TVS_FILE + ".tmp"
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(app.tvs, f, ensure_ascii=False, indent=2)
        os.replace(temporary, TVS_FILE)
    except Exception as exc:
        print("Impossible de sauvegarder les TV :", exc, file=sys.stderr)


def find_tv_name(app, url):
    if not url: return None
    for tv in app.tvs:
        if tv["url"] == url: return tv["name"]
    base = url.split("?")[0]
    for tv in app.tvs:
        if tv["url"].split("?")[0] == base: return tv["name"]
    return None


def play_tv(app, url, name=None):
    try:
        if bool(getattr(app, "pure_spectrum_mode", False)):
            app.pure_spectrum_mode = False
            try:
                app.set_size_request(-1, -1)
            except Exception:
                pass
            try:
                app._apply_pure_spectrum_mode()
            except Exception:
                pass
            try:
                GLib.idle_add(app._restore_geometry_after_pure_spectrum)
            except Exception:
                pass
    except Exception:
        pass
    if not url: return
    app.dismiss_bouquet_playlist()
    app._prefer_video = True
    app.current_tv_name = (name or "").strip() or app.find_tv_name(url)
    app.current_radio_name = None
    try: app.show_video_area(True)
    except Exception: pass
    app.play_file(url)
    app.status_label.set_text(app.tr("TV en cours"))


def load_bouquets(app):
    app.bouquets = []
    if not os.path.isfile(BOUQUETS_FILE): return
    try:
        with open(BOUQUETS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and "name" in item and "url" in item:
                    app.bouquets.append({
                        "name": str(item["name"]).strip(),
                        "url": str(item["url"]).strip(),
                    })
    except Exception as exc:
        print("Impossible de charger les bouquets :", exc, file=sys.stderr)


def save_bouquets(app):
    try:
        directory = os.path.dirname(BOUQUETS_FILE)
        os.makedirs(directory, exist_ok=True)
        temporary = BOUQUETS_FILE + ".tmp"
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(app.bouquets, f, ensure_ascii=False, indent=2)
        os.replace(temporary, BOUQUETS_FILE)
    except Exception as exc:
        print("Impossible de sauvegarder les bouquets :", exc, file=sys.stderr)


def dismiss_bouquet_playlist(app):
    if not getattr(app, "bouquet_active", False): return
    app.bouquet_active = False
    try: app.stop()
    except Exception: pass
    app.current_path = None
    try:
        app._clear_playlist_search()
    except Exception:
        app.search_text = ""
    try:
        app._playlist_views_detach_clear_reattach(clear_cache=True)
    except Exception:
        try: app.playlist.clear()
        except Exception: pass
        try: app.metadata_cache.clear()
        except Exception: pass
        try:
            tree = getattr(app, "tree", None)
            flt = getattr(app, "playlist_filter", None)
            if tree is not None and flt is not None:
                tree.set_model(flt)
                flt.refilter()
        except Exception: pass
    try:
        app.bottom_title.set_text(app.tr("Aucun morceau sélectionné"))
        app.bottom_artist.set_text("")
        app.bottom_album.set_text("")
        app.set_default_cover()
    except Exception: pass
    try:
        app._restore_playlist_from_disk(quiet=True)
    except Exception as e:
        print("dismiss bouquet restore:", e, file=sys.stderr)
    try: app._refresh_playlist_scroll_adjustments()
    except Exception: pass
    try:
        tree = getattr(app, "tree", None)
        if tree is not None:
            tree.queue_draw()
    except Exception: pass


def load_bouquet(app, m3u_url):
    if not m3u_url: return
    app.status_label.set_text(app.tr("Chargement du bouquet…"))
    def worker():
        try:
            from urllib.request import Request, urlopen
            request = Request(
                m3u_url,
                headers={"User-Agent": "Myostoox/1.0"},
            )
            with urlopen(request, timeout=20) as response:
                raw = response.read()
            GLib.idle_add(app._bouquet_loaded, raw, None)
        except Exception as e:
            GLib.idle_add(app._bouquet_loaded, None, e)
    threading.Thread(target=worker, daemon=True).start()


def _bouquet_loaded(app, raw, err):
    if err is not None:
        dialog = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("Impossible de charger le bouquet"),
        )
        dialog.format_secondary_text(str(err))
        dialog.run()
        dialog.destroy()
        app.status_label.set_text(app.tr("Prêt"))
        return False
    text = None
    for encoding in ("utf-8", "latin-1", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except Exception:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    channels = parse_m3u_playlist(text)
    if not channels:
        dialog = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("Aucune chaîne trouvée dans la playlist"),
        )
        dialog.run()
        dialog.destroy()
        app.status_label.set_text(app.tr("Prêt"))
        return False
    app.stop()
    app.current_path = None
    try:
        app._clear_playlist_search()
    except Exception:
        app.search_text = ""
    try:
        app._playlist_views_detach_clear_reattach(clear_cache=True)
    except Exception:
        try: app.playlist.clear()
        except Exception: pass
        try: app.metadata_cache.clear()
        except Exception: pass
    app.bottom_title.set_text(app.tr("Aucun morceau sélectionné"))
    app.bottom_artist.set_text("")
    app.bottom_album.set_text("")
    app.set_default_cover()
    first_url = None
    for title, url in channels:
        app.playlist.append([
            url,
            title,
            app.tr("Bouquet vidéos"),
            "",
            "",
            0.0,
        ])
        if first_url is None:
            first_url = url
    app.bouquet_active = True
    try:
        if getattr(app, "playlist_filter", None) is not None:
            app.playlist_filter.refilter()
    except Exception: pass
    try: app._refresh_playlist_scroll_adjustments()
    except Exception: pass
    count = len(channels)
    app.status_label.set_text(
        app.tr("Bouquet chargé") + f" — {count}" + app.tr(" chaîne(s) chargée(s)")
    )
    if first_url:
        app._prefer_video = True
        app.play_file(first_url)
    return False


