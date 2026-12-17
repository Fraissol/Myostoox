# -*- coding: utf-8 -*-
"""Télécommande locale pour Myostoox.

Serveur HTTP léger (bibliothèque standard), page mobile servie par
l'application, jeton d'accès, dialogue de jumelage. Aucune dépendance
supplémentaire. Les commandes passent par GLib.idle_add avant de toucher
GTK ou GStreamer.
"""

import base64
import json
import os
import secrets
import subprocess
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, Gdk, GLib
except Exception:
    Gtk = Gdk = GLib = None


DEFAULT_PORT = 8765


def bind(ns):
    return []


# QR code, mode octet, niveau L, versions 2 à 5 (un seul bloc).
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a, b):
    if not a or not b:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _poly_mul(p, q):
    out = [0] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        for j, b in enumerate(q):
            out[i + j] ^= _gf_mul(a, b)
    return out


def _rs_encode(data, nsym):
    gen = [1]
    for i in range(nsym):
        gen = _poly_mul(gen, [1, _EXP[i]])
    msg = list(data) + [0] * nsym
    for i in range(len(data)):
        coef = msg[i]
        if coef:
            for j, g in enumerate(gen):
                msg[i + j] ^= _gf_mul(g, coef)
    return msg[-nsym:]


_QR_SPEC = {1: (19, 7), 2: (34, 10), 3: (55, 15), 4: (80, 20), 5: (108, 26)}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30]}
_FORMAT_L = (
    0x77C4, 0x72F3, 0x7DAA, 0x789D,
    0x662F, 0x6318, 0x6C41, 0x6976,
)


def _qr_matrix(text):
    data = text.encode("utf-8")
    version = 5
    for ver, (cap, _ecc) in _QR_SPEC.items():
        if 2 + len(data) <= cap:
            version = ver
            break
    cap, nsym = _QR_SPEC[version]
    bits = []

    def put(val, n):
        for i in range(n - 1, -1, -1):
            bits.append((val >> i) & 1)

    put(0b0100, 4)
    put(len(data), 8)
    for byte in data:
        put(byte, 8)
    for _ in range(min(4, cap * 8 - len(bits))):
        bits.append(0)
    while len(bits) % 8:
        bits.append(0)
    pad_index = 0
    while len(bits) < cap * 8:
        put(0xEC if pad_index % 2 == 0 else 0x11, 8)
        pad_index += 1
    words = []
    for i in range(0, len(bits), 8):
        value = 0
        for b in bits[i:i + 8]:
            value = (value << 1) | b
        words.append(value)
    words += _rs_encode(words, nsym)
    size = 21 + 4 * (version - 1)
    grid = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def mark(r, c, val):
        grid[r][c] = val
        reserved[r][c] = True

    def finder(r, c):
        for y in range(7):
            for x in range(7):
                on = y in (0, 6) or x in (0, 6) or (2 <= y <= 4 and 2 <= x <= 4)
                mark(r + y, c + x, 1 if on else 0)

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)
    for i in range(8):
        mark(7, i, 0)
        mark(i, 7, 0)
        mark(7, size - 8 + i, 0)
        mark(i, size - 8, 0)
        mark(size - 8, i, 0)
        mark(size - 8 + i, 7, 0)
    for i in range(8, size - 8):
        mark(6, i, 1 if i % 2 == 0 else 0)
        mark(i, 6, 1 if i % 2 == 0 else 0)
    for ar in _ALIGN[version]:
        for ac in _ALIGN[version]:
            if reserved[ar][ac]:
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    mark(ar + dy, ac + dx, 0 if max(abs(dy), abs(dx)) == 1 else 1)
    for i in list(range(9)) + list(range(size - 8, size)):
        reserved[8][i] = True
        reserved[i][8] = True
    stream = []
    for word in words:
        for i in range(7, -1, -1):
            stream.append((word >> i) & 1)
    idx = 0
    for right in range(size - 1, 0, -2):
        if right <= 6:
            right -= 1
        for vertical in range(size):
            for z in (0, 1):
                j = right - z
                upward = ((right & 2) == 0) ^ (j < 6)
                i = (size - 1 - vertical) if upward else vertical
                if not reserved[i][j] and idx < len(stream):
                    grid[i][j] = stream[idx]
                    idx += 1

    def masked(mask, r, c, bit):
        if mask == 0:
            m = (r + c) % 2 == 0
        elif mask == 1:
            m = r % 2 == 0
        elif mask == 2:
            m = c % 3 == 0
        elif mask == 3:
            m = (r + c) % 3 == 0
        elif mask == 4:
            m = (r // 2 + c // 3) % 2 == 0
        elif mask == 5:
            m = (r * c) % 2 + (r * c) % 3 == 0
        elif mask == 6:
            m = ((r * c) % 2 + (r * c) % 3) % 2 == 0
        else:
            m = ((r + c) % 2 + (r * c) % 3) % 2 == 0
        return bit ^ (1 if m else 0)

    best = None
    best_score = None
    for mask in range(8):
        trial = [row[:] for row in grid]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c]:
                    trial[r][c] = masked(mask, r, c, trial[r][c])
        fmt = _FORMAT_L[mask]
        for i in range(8):
            vbit = (fmt >> i) & 1
            hbit = (fmt >> (14 - i)) & 1
            voff = 1 if i >= 6 else 0
            hoff = 1 if i >= 6 else 0
            trial[i + voff][8] = vbit
            trial[8][i + hoff] = hbit
            trial[8][size - 1 - i] = vbit
            trial[size - 1 - i][8] = hbit
        trial[size - 8][8] = 1
        dark = sum(sum(row) for row in trial)
        score = abs(dark - (size * size) // 2)
        if best_score is None or score < best_score:
            best_score = score
            best = trial
    return best


def _lan_ip():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        try:
            sock.close()
        except Exception:
            pass


def _ensure_token(app):
    token = str(getattr(app, "remote_token", "") or "").strip()
    if len(token) < 8:
        import secrets
        token = secrets.token_urlsafe(9)
        app.remote_token = token
    return token


def _remote_url(app):
    port = int(getattr(app, "remote_port", DEFAULT_PORT) or DEFAULT_PORT)
    return "http://%s:%d/?t=%s" % (_lan_ip(), port, _ensure_token(app))


def _gtk(fn):
    if GLib is None:
        return fn()
    box = {}
    done = threading.Event()

    def _run():
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            done.set()
        return False

    GLib.idle_add(_run)
    if not done.wait(2.0):
        return None
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _labels(app):
    def t(key):
        try:
            return app.tr(key)
        except Exception:
            return key
    return {
        "play": t("Lecture"),
        "pause": t("Pause"),
        "stop": t("Stop"),
        "prev": t("Précédent"),
        "next": t("Suivant"),
        "volume": t("Volume"),
        "mute": t("Muet"),
        "playlist": t("Playlist"),
        "leave_bouquet": t("Vider le bouquet"),
        "search": t("Rechercher"),
        "radios": t("Radios"),
        "tv": t("TV"),
        "iptv": t("IPTV"),
        "more": t("Plus"),
        "files": t("Fichiers"),
        "discs": t("Disques"),
        "cd": t("CD Audio"),
        "dvd": t("DVD"),
        "bluray": t("Blu-Ray"),
        "tray": t("Ouvrir/Fermer tiroir"),
        "chapters": t("Chapitres"),
        "disc_hint": t("Les titres s’ajoutent à la playlist."),
        "fullscreen": t("Plein écran"),
        "add": t("Ajouter"),
        "add_dir": t("Ajouter le dossier"),
        "now": t("En cours"),
        "audio": t("Pistes audio"),
        "subs": t("Sous-titres"),
        "none": t("Aucun"),
        "sleep": t("Minuteur"),
        "end": t("Fin du titre"),
        "off": t("Désactiver"),
        "empty": t("Aucune lecture"),
    }


_VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mpeg", ".mpg", ".webm", ".mov", ".m4v", ".ts", ".wmv", ".flv", ".ogv"}


def _media_kind(app, path):
    if getattr(app, "current_radio_name", None):
        return "radio"
    if getattr(app, "current_tv_name", None):
        return "tv"
    if not isinstance(path, str) or not path:
        return "none"
    low = path.lower()
    if low.startswith(("cdda://", "dvd://", "bluray://", "bd://")):
        return "disc"
    if low.startswith(("http://", "https://", "rtsp://", "mms://", "rtp://")):
        return "stream"
    if os.path.splitext(low)[1] in _VIDEO_EXT:
        return "video"
    return "audio"



def _snapshot(app):
    def _build():
        path = getattr(app, "current_path", None)
        title = artist = album = ""
        try:
            if path:
                meta = app.get_metadata(path, load_cover=False)
                if meta:
                    title, artist, album = meta[0] or "", meta[1] or "", meta[2] or ""
        except Exception:
            pass
        radio = getattr(app, "current_radio_name", None)
        tv = getattr(app, "current_tv_name", None)
        if radio:
            title, artist = radio, app.tr("Radio")
        elif tv:
            title, artist = tv, app.tr("TV")
        if not title and path:
            title = os.path.basename(path)
        position = duration = 0.0
        try:
            from gi.repository import Gst
            pipe = app._active_pipeline()
            if pipe is not None:
                ok, pos = pipe.query_position(Gst.Format.TIME)
                if ok:
                    position = pos / Gst.SECOND
                ok, dur = pipe.query_duration(Gst.Format.TIME)
                if ok and dur > 0:
                    duration = dur / Gst.SECOND
        except Exception:
            pass
        volume = 0.75
        try:
            volume = float(app.volume_scale.get_value())
        except Exception:
            pass
        playlist = []
        try:
            it = app.playlist.get_iter_first()
            while it is not None and len(playlist) < 300:
                p = app.playlist[it][app.COL_PATH]
                name = app.playlist[it][app.COL_TITLE] or os.path.basename(p or "")
                playlist.append({"path": p, "name": name, "current": bool(p and p == path)})
                it = app.playlist.iter_next(it)
        except Exception:
            pass
        radios = [
            {"name": i.get("name") or "", "url": i.get("url") or "",
             "category": i.get("category") or "", "country": i.get("country") or ""}
            for i in (getattr(app, "radios", None) or [])[:200]
        ]
        tvs = [
            {"name": i.get("name") or "", "url": i.get("url") or "",
             "category": i.get("category") or "", "country": i.get("country") or ""}
            for i in (getattr(app, "tvs", None) or [])[:200]
        ]
        audio = []
        try:
            cur = getattr(app, "current_audio_index", -1)
            for i, label in (getattr(app, "audio_tracks", None) or []):
                audio.append({"index": i, "label": label, "current": i == cur})
        except Exception:
            pass
        subs = []
        try:
            cur = getattr(app, "current_subtitle_index", -1)
            enabled = bool(getattr(app, "subtitles_enabled", False))
            for i, track in enumerate(getattr(app, "subtitle_tracks", None) or []):
                subs.append({
                    "index": i,
                    "label": track.get("label") or ("Sub %d" % (i + 1)),
                    "current": enabled and i == cur,
                })
        except Exception:
            pass
        remaining = 0
        try:
            end = float(getattr(app, "sleep_timer_end", 0) or 0)
            if end:
                remaining = max(0, int(end - time.monotonic()))
        except Exception:
            pass
        kind = _media_kind(app, path)
        has_cover = False
        try:
            cache = getattr(app, "_cover_pixbuf_cache", None)
            has_cover = bool(path and cache is not None and cache.get(path))
        except Exception:
            has_cover = False
        bouquets = [
            {"name": i.get("name") or "", "url": i.get("url") or ""}
            for i in (getattr(app, "bouquets", None) or [])[:100]
        ]
        return {
            "playing": bool(getattr(app, "is_playing", False)),
            "fullscreen": bool(getattr(app, "is_fullscreen", False)),
            "kind": kind,
            "paused": bool(getattr(app, "is_paused", False)),
            "title": title, "artist": artist, "album": album,
            "path": path or "",
            "position": round(position, 2), "duration": round(duration, 2),
            "volume": round(volume, 3),
            "muted": bool(getattr(app, "is_muted", False)),
            "has_cover": has_cover,
            "playlist": playlist, "radios": radios, "tvs": tvs, "bouquets": bouquets,
            "bouquet": bool(getattr(app, "bouquet_active", False)),
            "audio": audio, "subs": subs,
            "sleep_remaining": remaining,
            "sleep_end": bool(getattr(app, "sleep_end_of_track", False)),
            "chapters": [
                {"index": i, "title": (c[1] or ""), "start": round(float(c[0] or 0), 1)}
                for i, c in enumerate(getattr(app, "chapters", None) or [])
                if isinstance(c, (list, tuple)) and len(c) >= 2
            ][:80],
            "labels": _labels(app),
        }
    try:
        return _gtk(_build) or {}
    except Exception:
        return {}


def _cover_png(app):
    def _build():
        path = getattr(app, "current_path", None)
        if not path:
            return None
        cache = getattr(app, "_cover_pixbuf_cache", None)
        pix = cache.get(path) if cache is not None else None
        if pix is None:
            try:
                app.get_metadata(path, load_cover=True)
                cache = getattr(app, "_cover_pixbuf_cache", None)
                pix = cache.get(path) if cache is not None else None
            except Exception:
                pix = None
        if pix is None:
            return None
        try:
            ok, buf = pix.save_to_bufferv("png", [], [])
            return bytes(buf) if ok else None
        except Exception:
            return None
    try:
        return _gtk(_build)
    except Exception:
        return None


def _in_playlist(app, path):
    """True si path est une entrée de la playlist."""
    try:
        it = app.playlist.get_iter_first()
        while it is not None:
            if app.playlist[it][app.COL_PATH] == path:
                return True
            it = app.playlist.iter_next(it)
    except Exception:
        pass
    return False


def _in_urls(items, url):
    return bool(url) and any((i.get("url") or "") == url for i in (items or []))


def _dispatch(app, op, args):
    def _run():
        try:
            if op in ("toggle", "playpause"):
                app.toggle_pause()
            elif op == "play":
                path = args.get("path")
                if path:
                    if _in_playlist(app, path):
                        app.play_file(path)
                    else:
                        print("remote cmd: lecture refusée (hors playlist)")
                elif getattr(app, "is_paused", False):
                    app.toggle_pause()
            elif op == "pause":
                if getattr(app, "is_playing", False) and not getattr(app, "is_paused", False):
                    app.toggle_pause()
            elif op == "stop":
                app.stop()
            elif op == "next":
                app.next()
            elif op == "prev":
                app.previous()
            elif op == "seek":
                app.seek_to(float(args.get("seconds") or 0))
            elif op == "seek_rel":
                from gi.repository import Gst
                pipe = app._active_pipeline()
                if pipe is not None:
                    ok, pos = pipe.query_position(Gst.Format.TIME)
                    if ok:
                        app.seek_to(max(0.0, pos / Gst.SECOND + float(args.get("delta") or 0)))
            elif op == "volume":
                value = max(0.0, min(1.0, float(args.get("value") or 0)))
                if getattr(app, "is_muted", False) and value > 0:
                    app.is_muted = False
                app.volume_scale.set_value(value)
            elif op == "mute":
                app.toggle_mute()
            elif op == "radio":
                if _in_urls(getattr(app, "radios", None), args.get("url")):
                    app.play_radio(args.get("url"))
                else:
                    print("remote cmd: radio refusée (hors liste)")
            elif op == "tv":
                if _in_urls(getattr(app, "tvs", None), args.get("url")):
                    app.play_tv(args.get("url"), args.get("name"))
                else:
                    print("remote cmd: TV refusée (hors liste)")
            elif op == "bouquet":
                if _in_urls(getattr(app, "bouquets", None), args.get("url")):
                    app.load_bouquet(args.get("url"))
                else:
                    print("remote cmd: bouquet refusé (hors liste)")
            elif op == "leave_bouquet":
                app.dismiss_bouquet_playlist()
            elif op == "audio":
                app.set_audio_track(int(args.get("index")))
            elif op == "sub":
                app.set_subtitle_track(int(args.get("index")))
            elif op == "sleep":
                minutes = int(args.get("minutes") or 0)
                if args.get("end"):
                    app.set_sleep_timer(end_of_track=True)
                elif minutes <= 0:
                    app.cancel_sleep_timer()
                else:
                    app.set_sleep_timer(minutes=minutes)
            elif op == "fullscreen":
                app.toggle_video_fullscreen()
            elif op == "disc_cd":
                app.add_cd()
            elif op == "disc_dvd":
                app.add_dvd()
            elif op == "disc_bluray":
                app.add_bluray()
            elif op == "disc_tray":
                app.toggle_disc_tray()
            elif op == "chapter":
                app.seek_to_chapter(int(args.get("index") or 0))
            elif op == "add":
                path = _safe_path(args.get("path"))
                if path and os.path.isfile(path):
                    app.add_file(path)
            elif op == "add_dir":
                path = _safe_path(args.get("path"))
                if path and os.path.isdir(path):
                    _add_tree(app, path)
        except Exception as exc:
            print("remote cmd:", exc)
        return False
    if GLib is not None:
        GLib.idle_add(_run)
    else:
        _run()


PAGE = '<!DOCTYPE html>\n<html lang="en" translate="no" class="notranslate">\n<head>\n<meta charset="utf-8">\n<meta name="google" content="notranslate">\n<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n<meta name="theme-color" content="#0c0e12">\n<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png">\n<link rel="apple-touch-icon" href="/icon-192.png">\n<link rel="manifest" href="/manifest.webmanifest">\n<title>Myostoox</title>\n<style>\n:root { --bg:#0c0e12; --card:#171b22; --card-2:#1e242e; --line:#2c3340; --text:#f3f5f8; --muted:#8b94a3; --accent:#3ddc97; --ink:#06281b; }\n* { box-sizing:border-box; }\nhtml, body { margin:0; height:100%; background:var(--bg); color:var(--text); font:16px/1.35 "Segoe UI", system-ui, sans-serif; overflow:hidden; -webkit-font-smoothing:antialiased; }\n* { -webkit-tap-highlight-color:transparent; }\n.app { max-width:520px; height:100dvh; margin:0 auto; padding:16px 16px calc(100px + env(safe-area-inset-bottom)); display:flex; flex-direction:column; overflow:hidden; }\n.now { flex:0 1 auto; min-height:0; max-height:100%; overflow-y:auto; }\n.titleline { display:flex; align-items:center; gap:8px; }\n.titleline .title { flex:1; }\n.dot { width:8px; height:8px; border-radius:50%; background:#5c6573; }\n.dot.on { background:var(--accent); box-shadow:0 0 0 4px rgba(61,220,151,.15); }\n.now { background:var(--card); border:1px solid var(--line); border-radius:20px; padding:16px; box-shadow:0 8px 24px rgba(0,0,0,.22); }\n.identity { display:flex; gap:14px; align-items:center; }\n.coverbox { width:80px; height:80px; border-radius:14px; background:var(--card-2); position:relative; flex:none; overflow:hidden; box-shadow:inset 0 0 0 1px rgba(255,255,255,.04); }\n.cover { width:100%; height:100%; object-fit:cover; display:none; }\n.cover.on { display:block; position:relative; z-index:1; }\n.coverbox.on .covericon { display:none; }\n.covericon { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; color:var(--accent); }\n.covericon svg { width:40px; height:40px; stroke:currentColor; fill:none; stroke-width:1.7; stroke-linecap:round; stroke-linejoin:round; }\n.meta { min-width:0; }\n.title { font-size:1.12rem; font-weight:620; letter-spacing:-.01em; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }\n.artist { color:var(--muted); margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }\n.times { display:flex; justify-content:space-between; color:var(--muted); font-variant-numeric:tabular-nums; font-size:.82rem; margin-top:10px; }\n.bar { height:28px; display:flex; align-items:center; }\n.bar input, .volume input { width:100%; -webkit-appearance:none; appearance:none; height:7px; border-radius:4px; background:#3a4250; outline:none; }\n.bar input::-webkit-slider-thumb, .volume input::-webkit-slider-thumb { -webkit-appearance:none; width:16px; height:16px; margin-top:-5px; background:var(--accent); border:none; border-radius:2px; transform:rotate(45deg); }\n.bar input::-webkit-slider-runnable-track, .volume input::-webkit-slider-runnable-track { height:7px; background:transparent; border-radius:4px; }\n.bar input::-moz-range-thumb, .volume input::-moz-range-thumb { width:16px; height:16px; background:var(--accent); border:none; border-radius:2px; transform:rotate(45deg); }\n.bar input::-moz-range-track, .volume input::-moz-range-track { height:7px; background:transparent; border-radius:4px; }\n.transport { display:flex; justify-content:space-between; align-items:center; margin-top:8px; }\nbutton { font:inherit; color:inherit; background:var(--card-2); border:1px solid var(--line); border-radius:999px; min-width:50px; height:50px; transition:transform .12s ease, background .12s ease; }\nbutton.main { width:68px; height:68px; background:var(--accent); color:var(--ink); border:none; font-size:1.3rem; box-shadow:0 8px 18px rgba(61,220,151,.25); }\nbutton.ghost { background:transparent; }\nbutton.icon { display:inline-flex; align-items:center; justify-content:center; }\nbutton.icon svg { width:22px; height:22px; stroke:currentColor; fill:none; stroke-width:2; stroke-linecap:round; stroke-linejoin:round; }\nbutton.icon .exit, button.icon.on .enter { display:none; }\nbutton.icon.on .exit { display:block; }\nbutton:active { transform:scale(.97); }\n.volume { display:flex; align-items:center; gap:10px; margin-top:8px; }\n#tabname { position:fixed; left:0; right:0; bottom:calc(64px + env(safe-area-inset-bottom)); z-index:5; height:22px; line-height:22px; text-align:center; font-size:.72rem; font-weight:560; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); background:rgba(12,14,18,.96); }\nnav { position:fixed; left:0; right:0; bottom:0; z-index:5; display:flex; gap:4px; padding:6px 8px calc(8px + env(safe-area-inset-bottom)); background:rgba(12,14,18,.96); border-top:1px solid var(--line); }\nnav button { flex:1 1 0; min-width:0; height:48px; border-radius:8px; display:flex; align-items:center; justify-content:center; padding:0; }\nnav button svg { width:22px; height:22px; stroke:currentColor; fill:none; stroke-width:1.7; stroke-linecap:round; stroke-linejoin:round; }\nnav button.on { background:var(--accent); color:var(--ink); border-color:transparent; box-shadow:0 4px 12px rgba(61,220,151,.22); }\n.panel { margin-top:14px; flex:1; min-height:0; display:flex; flex-direction:column; }\n.tools { flex:none; }\n#q { width:100%; height:34px; border-radius:12px; border:1px solid var(--line); background:var(--card); color:var(--text); padding:0 12px; margin-bottom:8px; }\n#q::-webkit-search-cancel-button { -webkit-appearance:none; width:18px; height:18px; margin-left:6px; background:url("data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 24 24%22%3E%3Ccircle cx=%2212%22 cy=%2212%22 r=%2210%22 fill=%22%238b94a3%22/%3E%3Cpath d=%22M8 8l8 8M16 8l-8 8%22 stroke=%22%230c0e12%22 stroke-width=%222.4%22 stroke-linecap=%22round%22/%3E%3C/svg%3E") center/18px no-repeat; cursor:pointer; }\n#list { flex:1; min-height:0; overflow-y:auto; -webkit-overflow-scrolling:touch; }\n.panel.hidden, .tools.hidden, #leave-bouquet.hidden { display:none; }\n@media (min-width:900px) {\n  .app { max-width:1080px; height:100dvh; padding:24px 24px calc(118px + env(safe-area-inset-bottom)); display:grid; grid-template-columns:minmax(340px,420px) 1fr; grid-template-rows:minmax(0,1fr); grid-template-areas:"now panel"; column-gap:20px; align-items:start; }\n  .now { grid-area:now; position:sticky; top:18px; }\n  .panel { grid-area:panel; margin-top:0; min-height:0; height:100%; overflow-y:auto; }\n  .coverbox { width:112px; height:112px; }\n  button.main { width:84px; height:84px; }\n  #tabname { display:block; bottom:calc(78px + env(safe-area-inset-bottom)); height:28px; line-height:28px; font-size:.8rem; z-index:8; }\n  nav { left:0; right:0; z-index:8; gap:8px; padding:10px 16px calc(12px + env(safe-area-inset-bottom)); }\n  nav button { height:60px; border-radius:12px; }\n  nav button svg { width:28px; height:28px; }\n}\n.row { width:100%; text-align:left; border-radius:12px; min-height:48px; margin-bottom:6px; padding:9px 14px; display:flex; justify-content:space-between; align-items:center; gap:10px; }\n.row.on { border-color:var(--accent); background:rgba(61,220,151,.08); }\n.row.leave { border-color:var(--accent); color:var(--accent); justify-content:center; }\n.row small { color:var(--muted); }\n.chips { display:flex; flex-wrap:wrap; gap:8px; }\n.chips button { border-radius:12px; height:42px; padding:0 12px; }\nselect { width:100%; background:var(--card-2); color:var(--text); border:1px solid var(--line); border-radius:12px; height:46px; padding:0 12px; font:inherit; margin-bottom:12px; }\nh3 { margin:16px 0 8px; font-size:.95rem; color:var(--muted); font-weight:600; }\n.hidden { display:none; }\n@media (min-width:860px) {\n  .app { max-width:980px; display:grid; grid-template-columns:420px 1fr; gap:18px; align-items:start; padding-bottom:28px; }\n  header, .now { grid-column:1; }\n  .panel { grid-column:2; grid-row:1 / span 3; margin-top:0; }\n  nav { position:static; grid-column:1 / -1; border:1px solid var(--line); border-radius:16px; background:var(--card); }\n}\n</style>\n</head>\n<body>\n<div class="app">\n  <section class="now">\n    <div class="identity">\n      <div class="coverbox" id="coverbox"><div class="covericon" id="covericon"></div><img id="cover" class="cover" alt=""></div>\n      <div class="meta"><div class="titleline"><div id="title" class="title">—</div><div id="dot" class="dot"></div></div><div id="artist" class="artist"></div></div>\n    </div>\n    <div class="times"><span id="pos">0:00</span><span id="dur">0:00</span></div>\n    <div class="bar"><input id="seek" type="range" min="0" max="1000" value="0"></div>\n    <div class="transport">\n      <button id="back" class="ghost">-10</button>\n      <button id="prev">\u23ee</button>\n      <button id="pp" class="main">&#9654;</button>\n      <button id="next">\u23ed</button>\n      <button id="fwd" class="ghost">+10</button>\n    </div>\n    <div class="volume"><button id="fs" class="ghost icon" aria-label="fullscreen"><svg class="enter" viewBox="0 0 24 24"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg><svg class="exit" viewBox="0 0 24 24"><path d="M9 9H4V4M15 9h5V4M9 15H4v5M15 15h5v5"/></svg></button><button id="stop" class="ghost">\u23f9</button><button id="mute" class="ghost">\u266a</button><input id="vol" type="range" min="0" max="100" value="75"></div>\n  </section>\n  <section id="panel" class="panel">\n    <div class="tools">\n      <input id="q" type="search" enterkeyhint="search" autocomplete="off">\n      <button id="leave-bouquet" class="row leave hidden" type="button"></button>\n    </div>\n    <div id="list"></div>\n  </section>\n  <div id="tabname"></div>\n  <nav>\n    <button data-tab="playlist" aria-label="playlist" class="on"><svg viewBox="0 0 24 24"><path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1" fill="currentColor"/><circle cx="4" cy="12" r="1" fill="currentColor"/><circle cx="4" cy="18" r="1" fill="currentColor"/></svg></button>\n    <button data-tab="radios" aria-label="radios"><svg viewBox="0 0 24 24"><rect x="3" y="8" width="18" height="12" rx="2"/><path d="M7 8l9-5"/><circle cx="8" cy="14" r="2"/><path d="M14 13h5M14 16h3"/></svg></button>\n    <button data-tab="tv" aria-label="tv"><svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="12" rx="2"/><path d="M8 21h8M12 6V3"/></svg></button>\n    <button data-tab="iptv" aria-label="iptv"><svg viewBox="0 0 24 24"><path d="M5 9a7 7 0 0 1 14 0"/><path d="M8 12a4 4 0 0 1 8 0"/><circle cx="12" cy="16" r="1.4" fill="currentColor"/></svg></button>\n    <button data-tab="discs" aria-label="discs"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2.5"/></svg></button>\n    <button data-tab="files" aria-label="files"><svg viewBox="0 0 24 24"><path d="M3 7h6l2 2h10v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg></button>\n    <button data-tab="more" aria-label="more"><svg viewBox="0 0 24 24"><circle cx="6" cy="12" r="1.4" fill="currentColor"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/><circle cx="18" cy="12" r="1.4" fill="currentColor"/></svg></button>\n  </nav>\n</div>\n<script>\nconst token = new URLSearchParams(location.search).get("t") || sessionStorage.getItem("myostoox-token") || "";\nif (token) sessionStorage.setItem("myostoox-token", token);\nlet state = null, tab = "playlist", seeking = false, voling = false, seekHold = 0, volHold = 0;\nlet clock = {pos: 0, at: 0, run: false};\nfunction shownPos() {\n  if (!clock.run) return clock.pos;\n  return clock.pos + (performance.now() - clock.at) / 1000;\n}\nfunction syncClock(s) {\n  const playing = !!(s.playing && !s.paused);\n  clock.pos = playing ? (Number(s.position) || 0) : 0;\n  clock.at = performance.now();\n  clock.run = playing;\n}\nfunction tickClock() {\n  if (!state || seeking) return;\n  const live = (performance.now() < seekHold || clock.run) ? shownPos() : 0;\n  $("pos").textContent = fmt(live);\n  const dur = state.duration || 0;\n  $("seek").value = dur > 0 ? Math.round(1000 * Math.min(live, dur) / dur) : 0;\n  paintRange($("seek"));\n}\nconst $ = (id) => document.getElementById(id);\nfunction fmt(s) {\n  s = Math.max(0, Math.floor(s || 0));\n  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;\n  return h ? h + ":" + String(m).padStart(2,"0") + ":" + String(r).padStart(2,"0")\n           : m + ":" + String(r).padStart(2,"0");\n}\nfunction esc(s) {\n  var a = String.fromCharCode(38);\n  return String(s == null ? "" : s).split(a).join(a + "amp;").split(String.fromCharCode(60)).join(a + "lt;").split(String.fromCharCode(62)).join(a + "gt;").split(String.fromCharCode(34)).join(a + "quot;");\n}\nasync function cmd(op, extra) {\n  await fetch("/api/cmd?t=" + encodeURIComponent(token), {\n    method: "POST", headers: {"Content-Type":"application/json"},\n    body: JSON.stringify(Object.assign({op: op}, extra || {})),\n  });\n}\nfunction rows(list) {\n  if (!list || !list.length) return "";\n  return list.map(function (it, i) {\n    const extra = [it.country, it.category].filter(Boolean).join(" · ");\n    return \'<button class="row\' + (it.current ? " on" : "") + \'" data-i="\' + (it._i != null ? it._i : i) + \'"><span>\' + esc(it.name || it.url || "") + \'</span><small>\' + esc(extra) + \'</small></button>\';\n  }).join("");\n}\nfunction more(L) {\n  const audio = (state.audio || []).map(function (t) {\n    return \'<option value="\' + t.index + \'"\' + (t.current ? " selected" : "") + \'>\' + esc(t.label) + \'</option>\';\n  }).join("");\n  const subs = [\'<option value="-1">\' + esc(L.none || "") + \'</option>\'].concat((state.subs || []).map(function (t) {\n    return \'<option value="\' + t.index + \'"\' + (t.current ? " selected" : "") + \'>\' + esc(t.label) + \'</option>\';\n  })).join("");\n  const chips = [15, 30, 45, 60].map(function (m) { return \'<button data-sleep="\' + m + \'">\' + m + \' min</button>\'; }).join("");\n  return \'<h3>\' + esc(L.audio || "") + \'</h3><select id="audio">\' + audio + \'</select>\'\n    + \'<h3>\' + esc(L.subs || "") + \'</h3><select id="subs">\' + subs + \'</select>\'\n    + \'<h3>\' + esc(L.sleep || "") + \'</h3><div class="chips">\' + chips\n    + \'<button data-sleep="end">\' + esc(L.end || "") + \'</button>\'\n    + \'<button data-sleep="0">\' + esc(L.off || "") + \'</button></div>\';\n}\nfunction filterRows(items) {\n  const q = ((document.getElementById("q") || {}).value || "").trim().toLowerCase();\n  const indexed = (items || []).map(function (it, i) { const copy = {}; for (const k in it) copy[k] = it[k]; copy._i = i; return copy; });\n  const list = !q ? indexed : indexed.filter(function (it) {\n    return ((it.name || "") + " " + (it.category || "") + " " + (it.country || "")).toLowerCase().indexOf(q) >= 0;\n  });\n  return rows(list);\n}\ndocument.getElementById("leave-bouquet").onclick = function () { cmd("leave_bouquet"); };\ndocument.getElementById("q").oninput = function () { render(); };\nfunction setList(html) {\n  const box = document.getElementById("list");\n  if (!box) return;\n  if (box.getAttribute("data-html") === html) return;\n  const top = box.scrollTop;\n  box.innerHTML = html;\n  box.setAttribute("data-html", html);\n  box.scrollTop = top;\n}\nfunction discs(L) {\n  const ch = (state && state.chapters) || [];\n  let html = "<div class=\\"chips\\">";\n  html += "<button data-disc=\\"cd\\">" + esc(L.cd || "CD") + "</button>";\n  html += "<button data-disc=\\"dvd\\">" + esc(L.dvd || "DVD") + "</button>";\n  html += "<button data-disc=\\"bluray\\">" + esc(L.bluray || "Blu-ray") + "</button>";\n  html += "<button data-disc=\\"tray\\">" + esc(L.tray || "Tray") + "</button>";\n  html += "</div>";\n  html += "<div style=\\"margin:12px 0;color:var(--muted)\\">" + esc(L.disc_hint || "") + "</div>";\n  if (ch.length) {\n    html += "<div style=\\"margin:8px 0;color:var(--muted)\\">" + esc(L.chapters || "Chapters") + "</div>";\n    ch.forEach(function (c) {\n      const m = Math.floor((c.start || 0) / 60), s = Math.floor((c.start || 0) % 60);\n      html += "<button class=\\"row\\" data-ch=\\"" + c.index + "\\"><span>" + esc(c.title || "") + "</span><small>" + m + ":" + (s < 10 ? "0" : "") + s + "</small></button>";\n    });\n  }\n  return html;\n}\nfunction render() {\n  if (!state) return;\n  const L = state.labels || {};\n  $("title").textContent = state.title || L.empty || "—";\n  $("artist").textContent = state.artist || "";\n  $("dur").textContent = fmt(state.duration);\n  tickClock();\n  if (!voling && performance.now() >= volHold) $("vol").value = Math.round((state.volume || 0) * 100);\n  paintRange($("seek"));\n  paintRange($("vol"));\n  $("pp").textContent = (state.playing && !state.paused) ? "\u23f8" : "\u25b6";\n  if ($("mute")) { $("mute").textContent = state.muted ? "🔇" : "♪"; $("mute").classList.toggle("on", !!state.muted); }\n  if ($("fs")) $("fs").classList.toggle("on", !!state.fullscreen);\n  document.querySelectorAll("nav button").forEach(function (b) {\n    b.setAttribute("aria-label", L[b.dataset.tab] || b.dataset.tab);\n    b.classList.toggle("on", b.dataset.tab === tab);\n  });\n  const tabname = document.getElementById("tabname");\n  if (tabname) tabname.textContent = L[tab] || tab;\n  const panel = $("panel");\n  panel.classList.remove("hidden");\n  const listBox = document.getElementById("list") || panel;\n  const tools = panel.querySelector(".tools");\n  const showTools = tab === "playlist" || tab === "radios" || tab === "tv" || tab === "iptv";\n  if (tools) tools.classList.toggle("hidden", !showTools);\n  const leave = document.getElementById("leave-bouquet");\n  if (leave) {\n    leave.textContent = L.leave_bouquet || "Clear bouquet";\n    leave.classList.toggle("hidden", !(tab === "playlist" && state.bouquet));\n  }\n  const q = document.getElementById("q");\n  if (q && document.activeElement !== q) q.placeholder = L.search || "Search";\n  if (window._shownTab !== tab) {\n    listBox.removeAttribute("data-html");\n    moreStamp = "";\n    window._shownTab = tab;\n  }\n  if (tab === "playlist") setList(filterRows(state.playlist));\n  if (tab === "radios") setList(filterRows(state.radios));\n  if (tab === "tv") setList(filterRows(state.tvs));\n  if (tab === "iptv") setList(filterRows(state.bouquets));\n  if (tab === "discs") setList(discs(L));\n  if (tab === "files") { panel.classList.remove("hidden"); return; }\n  if (tab === "more") {\n    const busy = document.activeElement && document.activeElement.tagName === "SELECT";\n    const key = JSON.stringify([state.audio, state.subs]);\n    if (!busy && (moreStamp !== key || !listBox.querySelector("#audio"))) {\n      listBox.innerHTML = more(L);\n      listBox.setAttribute(\"data-html\", \"more:\" + key);\n      moreStamp = key;\n    }\n  } else moreStamp = "";\n  listBox.querySelectorAll("[data-i]").forEach(function (el) {\n    el.onclick = function () {\n      const list = tab === "playlist" ? state.playlist : tab === "radios" ? state.radios : tab === "iptv" ? state.bouquets : state.tvs;\n      const it = list[Number(el.dataset.i)];\n      if (!it) return;\n      if (tab === "playlist") cmd("play", {path: it.path});\n      if (tab === "radios") cmd("radio", {url: it.url});\n      if (tab === "tv") cmd("tv", {url: it.url, name: it.name});\n      if (tab === "iptv") cmd("bouquet", {url: it.url});\n    };\n  });\n  listBox.querySelectorAll("[data-disc]").forEach(function (b) {\n    b.onclick = function () {\n      const k = b.getAttribute("data-disc");\n      cmd(k === "tray" ? "disc_tray" : "disc_" + k);\n      if (k !== "tray") { tab = "playlist"; render(); }\n    };\n  });\n  listBox.querySelectorAll("[data-ch]").forEach(function (b) {\n    b.onclick = function () { cmd("chapter", {index: Number(b.getAttribute("data-ch"))}); };\n  });\n  listBox.querySelectorAll("[data-sleep]").forEach(function (b) {\n    b.onclick = function () {\n      const v = b.dataset.sleep;\n      if (v === "end") cmd("sleep", {end: true});\n      else cmd("sleep", {minutes: Number(v)});\n    };\n  });\n  const audio = listBox.querySelector("#audio");\n  if (audio) audio.onchange = function () { cmd("audio", {index: Number(audio.value)}); };\n  const subs = listBox.querySelector("#subs");\n  if (subs) subs.onchange = function () { cmd("sub", {index: Number(subs.value)}); };\n  const cover = $(\"cover\");\n  setCover();\n}\nconst ICONS = {\n  audio: \'<svg viewBox=\"0 0 24 24\"><path d=\"M9 18V6l10-2v12\"/><circle cx=\"7\" cy=\"18\" r=\"2.5\"/><circle cx=\"17\" cy=\"16\" r=\"2.5\"/></svg>\',\n  video: \'<svg viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"5\" width=\"18\" height=\"14\" rx=\"2\"/><path d=\"M10 9l6 3-6 3z\"/></svg>\',\n  radio: \'<svg viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"8\" width=\"18\" height=\"12\" rx=\"2\"/><path d=\"M7 8l9-5\"/><circle cx=\"8\" cy=\"14\" r=\"2\"/><path d=\"M14 13h5M14 16h3\"/></svg>\',\n  tv: \'<svg viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"6\" width=\"18\" height=\"12\" rx=\"2\"/><path d=\"M8 21h8M12 6V3\"/></svg>\',\n  disc: \'<svg viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8\"/><circle cx=\"12\" cy=\"12\" r=\"2.5\"/></svg>\',\n  stream: \'<svg viewBox=\"0 0 24 24\"><path d=\"M5 9a7 7 0 0 1 14 0\"/><path d=\"M8 12a4 4 0 0 1 8 0\"/><circle cx=\"12\" cy=\"16\" r=\"1.4\"/></svg>\',\n  none: \'<svg viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8\"/><path d=\"M10 9l6 3-6 3z\"/></svg>\'\n};\nfunction paintRange(el) {\n  if (!el) return;\n  const max = Number(el.max) || 100;\n  const pct = Math.max(0, Math.min(100, (Number(el.value) / max) * 100));\n  el.style.background = "linear-gradient(to right, var(--accent) " + pct + "%, #3a4250 " + pct + "%)";\n}\nfunction setCover() {\n  const img = $(\"cover\");\n  const icon = $(\"covericon\");\n  const kind = state.kind || \"none\";\n  if (icon) icon.innerHTML = ICONS[kind] || ICONS.none;\n  const local = kind === \"audio\" || kind === \"video\" || kind === \"disc\";\n  if (!local || !(state.playing || state.paused)) {\n    img.classList.remove(\"on\");\n    if (img.parentElement) img.parentElement.classList.remove(\"on\");\n    return;\n  }\n  const src = \"/cover?t=\" + encodeURIComponent(token) + \"&v=\" + encodeURIComponent(state.path || state.title || \"\");\n  img.onload = function () { img.classList.add(\"on\"); if (img.parentElement) img.parentElement.classList.add(\"on\"); };\n  img.onerror = function () { img.classList.remove(\"on\"); if (img.parentElement) img.parentElement.classList.remove(\"on\"); };\n  if (img.getAttribute(\"data-src\") !== src) {\n    img.classList.remove(\"on\");\n    if (img.parentElement) img.parentElement.classList.remove(\"on\");\n    img.src = src;\n    img.setAttribute(\"data-src\", src);\n  } else if (img.complete && img.naturalWidth) {\n    img.classList.add(\"on\");\n    if (img.parentElement) img.parentElement.classList.add(\"on\");\n  }\n}\n\nlet moreStamp = \"\";\nlet filePath = \"\";\nlet filesReq = 0;\nasync function loadFiles(path) {\n  const mine = ++filesReq;\n  const panel = $(\"panel\");\n  panel.classList.remove(\"hidden\");\n  const listBox = document.getElementById(\"list\") || panel;\n  const q = path ? \"&path=\" + encodeURIComponent(path) : \"\";\n  const res = await fetch(\"/api/fs?t=\" + encodeURIComponent(token) + q);\n  const data = await res.json();\n  if (mine !== filesReq || tab !== \"files\") return;\n  filePath = data.path || \"\";\n  const L = (state && state.labels) || {};\n  let html = \"<div class=\\\"chips\\\">\";\n  (data.shortcuts || []).forEach(function (s) {\n    html += \"<button data-go=\\\"\" + esc(s.path) + \"\\\">\" + esc(s.name) + \"</button>\";\n  });\n  html += \"</div>\";\n  html += \"<div class=\\\"chips\\\" style=\\\"margin-top:10px\\\">\";\n  if (data.parent) html += \"<button data-go=\\\"\" + esc(data.parent) + \"\\\">..</button>\";\n  html += \"<button id=\\\"add-dir\\\">\" + esc(L.add_dir || \"Add folder\") + \"</button></div>\";\n  html += \"<div style=\\\"margin:10px 0;color:var(--muted)\\\">\" + esc(data.path || \"\") + \"</div>\";\n  (data.entries || []).forEach(function (it) {\n    html += \"<button class=\\\"row\\\" data-path=\\\"\" + esc(it.path) + \"\\\" data-dir=\\\"\" + (it.dir ? \"1\" : \"0\") + \"\\\"><span>\" + esc(it.name) + \"</span><small>\" + (it.dir ? \"\" : esc(L.add || \"\")) + \"</small></button>\";\n  });\n  listBox.innerHTML = html;\n  listBox.setAttribute(\"data-html\", \"files:\" + (data.path || \"\"));\n  listBox.querySelectorAll(\"[data-go]\").forEach(function (b) {\n    b.onclick = function () { loadFiles(b.getAttribute(\"data-go\")); };\n  });\n  const addDir = listBox.querySelector(\"#add-dir\");\n  if (addDir) addDir.onclick = function () { cmd(\"add_dir\", {path: filePath}); };\n  listBox.querySelectorAll(\"[data-path]\").forEach(function (b) {\n    b.onclick = function () {\n      if (b.getAttribute(\"data-dir\") === \"1\") loadFiles(b.getAttribute(\"data-path\"));\n      else cmd(\"add\", {path: b.getAttribute(\"data-path\")});\n    };\n  });\n}\nasync function poll() {\n  try {\n    const res = await fetch("/api/state?t=" + encodeURIComponent(token));\n    if (!res.ok) throw new Error(res.status);\n    const prev = state;\n    state = await res.json();\n    syncClock(state);\n    if (state.bouquet && !(prev && prev.bouquet) && tab !== "playlist") tab = "playlist";\n    $("dot").classList.add("on");\n    render();\n  } catch (e) {\n    $("dot").classList.remove("on");\n  }\n}\n$("pp").onclick = function () { cmd("toggle"); };\n$("prev").onclick = function () { cmd("prev"); };\n$("next").onclick = function () { cmd("next"); };\n$("back").onclick = function () { cmd("seek_rel", {delta: -10}); };\n$("fwd").onclick = function () { cmd("seek_rel", {delta: 10}); };\n$("stop").onclick = function () { cmd("stop"); };\n$("fs").onclick = function () { cmd("fullscreen"); };\n$("mute").onclick = function () { cmd("mute"); };\n$("vol").onpointerdown = function () { voling = true; };\n$("vol").oninput = function () { paintRange($("vol")); };\n$("vol").onchange = function () {\n  paintRange($("vol"));\n  volHold = performance.now() + 700;\n  voling = false;\n  cmd("volume", {value: Number($("vol").value) / 100});\n};\n$("seek").onpointerdown = function () { seeking = true; };\n$("seek").oninput = function () {\n  seeking = true;\n  paintRange($("seek"));\n  if (state && state.duration) $("pos").textContent = fmt(state.duration * Number($("seek").value) / 1000);\n};\n$("seek").onchange = function () {\n  if (state && state.duration) {\n    const sec = state.duration * Number($("seek").value) / 1000;\n    clock.pos = sec;\n    clock.at = performance.now();\n    $("pos").textContent = fmt(sec);\n    cmd("seek", {seconds: sec});\n  }\n  seekHold = performance.now() + 900;\n  seeking = false;\n};\ndocument.querySelectorAll("nav button").forEach(function (b) {\n  b.onclick = function () { tab = b.dataset.tab; if (tab === "files") loadFiles(filePath || ""); render(); };\n});\nif (token) { poll(); setInterval(poll, 1000); setInterval(tickClock, 250); }\n</script>\n</body>\n</html>\n'


_ICON_192 = base64.b64decode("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")
_ICON_512 = base64.b64decode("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")
_MANIFEST = json.dumps({
    "name": "Myostoox",
    "short_name": "Myostoox",
    "icons": [
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
    ],
    "display": "standalone",
    "background_color": "#0c0e12",
    "theme_color": "#0c0e12",
})



class _Handler(BaseHTTPRequestHandler):
    timeout = 10
    app = None

    def log_message(self, fmt, *args):
        return

    def _token_ok(self):
        expected = str(getattr(self.app, "remote_token", "") or "")
        if not expected:
            return False
        ip = self.client_address[0] if self.client_address else ""
        now = time.monotonic()
        rec = _AUTH_FAILS.get(ip)
        if rec and rec[1] > now:
            return False
        got = (parse_qs(urlparse(self.path).query).get("t") or [""])[0]
        if not got:
            got = self.headers.get("X-Myostoox-Token") or ""
        ok = secrets.compare_digest(got, expected)
        if not ok:
            count = (rec[0] + 1) if rec else 1
            _AUTH_FAILS[ip] = (count, now + 60 if count >= 8 else 0)
            return False
        _AUTH_FAILS.pop(ip, None)
        return True

    def _send(self, code, body, content_type="text/plain; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/icon-192.png", "/apple-touch-icon.png", "/favicon.ico"):
            self._send(200, _ICON_192, "image/png")
            return
        if path == "/icon-512.png":
            self._send(200, _ICON_512, "image/png")
            return
        if path == "/manifest.webmanifest":
            self._send(200, _MANIFEST, "application/manifest+json")
            return
        if path in ("/", "/index.html"):
            if not self._token_ok():
                self._send(401, "Unauthorized")
                return
            self._send(200, PAGE, "text/html; charset=utf-8")
            return
        if not self._token_ok():
            self._send(401, "Unauthorized")
            return
        if path == "/api/state":
            self._send(200, json.dumps(_snapshot(self.app)), "application/json")
            return
        if path == "/api/fs":
            query = parse_qs(urlparse(self.path).query)
            asked = (query.get("path") or [""])[0]
            data = _list_dir(asked)
            for item in data.get("shortcuts") or []:
                try:
                    item["name"] = self.app.tr(item["name"])
                except Exception:
                    pass
            self._send(200, json.dumps(data), "application/json")
            return
        if path == "/cover":
            png = _cover_png(self.app)
            if not png:
                self._send(404, "")
                return
            self._send(200, png, "image/png")
            return
        self._send(404, "Not found")

    def do_POST(self):
        if not self._token_ok():
            self._send(401, "Unauthorized")
            return
        if urlparse(self.path).path != "/api/cmd":
            self._send(404, "Not found")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._send(400, "Bad Request")
            return
        if length < 0:
            self._send(400, "Bad Request")
            return
        if length > _MAX_BODY:
            self._send(413, "Payload Too Large")
            return
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            data = {}
        _dispatch(self.app, str(data.get("op") or ""), data)
        self._send(200, '{"ok":true}', "application/json")


_AUTH_FAILS = {}
_MAX_BODY = 64 * 1024


class _BoundedServer(ThreadingHTTPServer):
    """Limite le nombre de connexions simultanées."""
    daemon_threads = True
    max_connections = 32

    def __init__(self, *args, **kwargs):
        self._slots = threading.BoundedSemaphore(self.max_connections)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


_MEDIA_EXT = {
    ".mp3", ".ogg", ".oga", ".opus", ".flac", ".wav", ".aac", ".m4a",
    ".mp4", ".mkv", ".avi", ".mpeg", ".mpg", ".webm", ".mov", ".m4v",
    ".ts", ".wmv", ".flv", ".ogv", ".mka", ".ac3", ".aiff", ".aif", ".wv", ".wma",
}


def _home():
    return os.path.realpath(os.path.expanduser("~"))


def _safe_path(path):
    home = _home()
    if not path:
        return home
    try:
        real = os.path.realpath(os.path.abspath(os.path.expanduser(str(path))))
    except Exception:
        return None
    if real != home and not real.startswith(home + os.sep):
        return None
    return real


def _is_media(path):
    return os.path.splitext(path)[1].lower() in _MEDIA_EXT


def _list_dir(path):
    root = _safe_path(path) or _home()
    if not os.path.isdir(root):
        root = _home()
    entries = []
    try:
        names = sorted(os.listdir(root), key=lambda s: s.lower())
    except Exception:
        names = []
    for name in names:
        if name.startswith("."):
            continue
        full = os.path.join(root, name)
        try:
            if os.path.isdir(full):
                entries.append({"name": name, "path": full, "dir": True})
            elif os.path.isfile(full) and _is_media(full):
                entries.append({"name": name, "path": full, "dir": False})
        except Exception:
            continue
        if len(entries) >= 400:
            break
    parent = os.path.dirname(root)
    if parent == root or _safe_path(parent) is None:
        parent = ""
    shortcuts = []
    home = _home()
    for label, sub in (("Accueil", ""), ("Musique", "Music"), ("Vidéos", "Videos"), ("Téléchargements", "Downloads")):
        target = home if not sub else os.path.join(home, sub)
        if os.path.isdir(target):
            shortcuts.append({"name": label, "path": target})
    return {
        "path": root,
        "parent": parent,
        "home": home,
        "shortcuts": shortcuts,
        "entries": entries,
    }


def _add_tree(app, path):
    added = 0
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and _safe_path(os.path.join(dirpath, d))]
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            full = os.path.join(dirpath, name)
            if _safe_path(full) and _is_media(full):
                app.add_file(full, save=False)
                added += 1
                if added >= 1500:
                    break
        if added >= 1500:
            break
    try:
        app.save_playlist()
    except Exception:
        pass


def _ensure_cert():
    base = os.path.join(os.path.expanduser("~"), ".config", "Myostoox", "remote")
    os.makedirs(base, mode=0o700, exist_ok=True)
    cert = os.path.join(base, "remote.crt")
    key = os.path.join(base, "remote.key")
    if os.path.isfile(cert) and os.path.isfile(key):
        return cert, key
    subprocess.check_call([
        "openssl", "req", "-x509", "-newkey", "rsa:2048",
        "-keyout", key, "-out", cert, "-days", "3650", "-nodes",
        "-subj", "/CN=Myostoox",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        os.chmod(key, 0o600)
        os.chmod(cert, 0o644)
    except Exception:
        pass
    return cert, key



def start_remote(app):
    stop_remote(app)
    _ensure_token(app)
    port = int(getattr(app, "remote_port", DEFAULT_PORT) or DEFAULT_PORT)
    _Handler.app = app
    try:
        server = _BoundedServer(("0.0.0.0", port), _Handler)
    except Exception as exc:
        print("remote server:", exc)
        app._remote_error = str(exc)
        return False
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="myostoox-remote", daemon=True)
    thread.start()
    app._remote_server = server
    app._remote_thread = thread
    app.remote_enabled = True
    app._remote_error = ""
    try:
        app.save_state()
    except Exception:
        pass
    return True


def stop_remote(app):
    server = getattr(app, "_remote_server", None)
    if server is not None:
        try:
            server.shutdown()
        except Exception:
            pass
        try:
            server.server_close()
        except Exception:
            pass
    app._remote_server = None
    app._remote_thread = None


def show_remote_dialog(app, *args):
    if Gtk is None:
        return
    dialog = Gtk.Dialog(title=app.tr("Télécommande"), parent=app, flags=Gtk.DialogFlags.MODAL)
    dialog.set_default_size(app._ui_s(420), app._ui_s(560))
    dialog.add_button(app.tr("Fermer"), Gtk.ResponseType.CLOSE)
    try:
        app._style_app_dialog(dialog)
    except Exception:
        pass
    area = dialog.get_content_area()
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    try:
        box.set_margin_start(16)
        box.set_margin_end(16)
        box.set_margin_top(8)
        box.set_margin_bottom(12)
    except Exception:
        pass
    area.pack_start(box, True, True, 0)
    enable = Gtk.CheckButton(label=app.tr("Activer"))
    enable.set_active(bool(getattr(app, "remote_enabled", False)) and getattr(app, "_remote_server", None) is not None)
    box.pack_start(enable, False, False, 0)
    hint = Gtk.Label(label=app.tr("Ouvrez ce lien sur le même Wi-Fi."), xalign=0)
    hint.set_line_wrap(True)
    box.pack_start(hint, False, False, 0)
    qr_area = Gtk.DrawingArea()
    qr_area.set_size_request(app._ui_s(220), app._ui_s(220))
    state = {"matrix": None}

    def _draw(_w, cr):
        matrix = state.get("matrix")
        w = qr_area.get_allocated_width()
        h = qr_area.get_allocated_height()
        cr.set_source_rgb(0.96, 0.97, 0.98)
        cr.paint()
        if not matrix:
            return False
        n = len(matrix)
        cell = max(1.0, (min(w, h) - 24) / n)
        origin = (min(w, h) - cell * n) / 2
        cr.set_source_rgb(0.08, 0.09, 0.11)
        for r, row in enumerate(matrix):
            for c, bit in enumerate(row):
                if bit:
                    cr.rectangle(origin + c * cell, origin + r * cell, cell, cell)
                    cr.fill()
        return False

    qr_area.connect("draw", _draw)
    box.pack_start(qr_area, False, False, 0)
    url_entry = Gtk.Entry()
    url_entry.set_editable(False)
    box.pack_start(url_entry, False, False, 0)
    buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    copy_btn = Gtk.Button(label=app.tr("Copier le lien"))
    new_btn = Gtk.Button(label=app.tr("Nouveau jeton"))
    buttons.pack_start(copy_btn, True, True, 0)
    buttons.pack_start(new_btn, True, True, 0)
    box.pack_start(buttons, False, False, 0)
    status = Gtk.Label(xalign=0)
    status.set_line_wrap(True)
    box.pack_start(status, False, False, 0)

    def _refresh():
        on = bool(getattr(app, "remote_enabled", False)) and getattr(app, "_remote_server", None) is not None
        for widget in (hint, qr_area, url_entry, buttons):
            widget.set_visible(on)
        if not on:
            status.set_text(getattr(app, "_remote_error", "") or "")
            return
        url = _remote_url(app)
        url_entry.set_text(url)
        try:
            state["matrix"] = _qr_matrix(url)
        except Exception:
            state["matrix"] = None
        qr_area.queue_draw()
        status.set_text(app.tr("Jeton") + " : " + str(getattr(app, "remote_token", "")))

    def _on_enable(btn):
        if btn.get_active():
            app.remote_enabled = True
            if not start_remote(app):
                app.remote_enabled = False
                btn.handler_block_by_func(_on_enable)
                btn.set_active(False)
                btn.handler_unblock_by_func(_on_enable)
        else:
            app.remote_enabled = False
            stop_remote(app)
            try:
                app.save_state()
            except Exception:
                pass
        _refresh()

    def _on_copy(_b):
        url = url_entry.get_text()
        if not url:
            return
        try:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(url, -1)
            status.set_text(app.tr("Lien copié"))
        except Exception:
            pass

    def _on_new(_b):
        import secrets
        app.remote_token = secrets.token_urlsafe(9)
        if getattr(app, "_remote_server", None):
            start_remote(app)
        try:
            app.save_state()
        except Exception:
            pass
        _refresh()

    enable.connect("toggled", _on_enable)
    copy_btn.connect("clicked", _on_copy)
    new_btn.connect("clicked", _on_new)
    try:
        app._translate_dialog_action_buttons(dialog)
    except Exception:
        pass
    dialog.show_all()
    _refresh()
    dialog.run()
    dialog.destroy()
