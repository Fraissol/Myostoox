# -*- coding: utf-8 -*-
"""Scrobbling ListenBrainz et Last.fm pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les constantes et helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys
import time
import threading

import gi
try:
    gi.require_version("Gtk", "3.0")
except Exception:
    pass
from gi.repository import GLib


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
is_stream = None
is_cdda = None

_MAIN_NAMES = (
    "is_stream",
    "is_cdda",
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


def _lastfm_call(app, params, secret):
    """Appel signé de l'API Last.fm (à lancer hors thread GTK). Retourne le JSON."""
    import hashlib
    import json as _json
    import urllib.request
    import urllib.parse
    import urllib.error
    p = {k: str(v) for k, v in params.items()}
    sig = "".join(k + p[k] for k in sorted(p.keys())) + secret
    p["api_sig"] = hashlib.md5(sig.encode("utf-8")).hexdigest()
    p["format"] = "json"
    req = urllib.request.Request(
        "https://ws.audioscrobbler.com/2.0/",
        data=urllib.parse.urlencode(p).encode("utf-8"),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()   # Last.fm renvoie le détail de l'erreur en JSON
    try:
        return _json.loads(body.decode("utf-8", "replace"))
    except Exception:
        raise RuntimeError("Réponse Last.fm illisible")

def _scrobble_payload(app, path):
    if not path or is_stream(path) or is_cdda(path): return None
    try:
        title, artist, album, year, duration, cover, tech = app.get_metadata(
            path, load_cover=False
        )
    except Exception:
        title = artist = album = ""
        duration = 0
    title = (title or "").strip() or os.path.splitext(os.path.basename(path))[0]
    artist = (artist or "").strip() or "Unknown Artist"
    album = (album or "").strip()
    return artist, title, album, float(duration or 0)


def _scrobble_send_async(app, kind, artist, title, album, duration=0):
    if not getattr(app, "scrobble_enabled", False): return
    token = (getattr(app, "scrobble_token", "") or "").strip()
    if not token: return
    service = str(getattr(app, "scrobble_service", "listenbrainz") or "listenbrainz")
    def _worker():
        try:
            import urllib.request
            import urllib.error
            import urllib.parse
            import json as _json
            if service == "listenbrainz":
                payload = {
                    "listen_type": "playing_now" if kind == "nowplaying" else "single",
                    "payload": [{
                        "track_metadata": {
                            "artist_name": artist,
                            "track_name": title,
                            "release_name": album or None,
                        }
                    }],
                }
                if kind == "scrobble":
                    payload["payload"][0]["listened_at"] = int(time.time())
                if not album:
                    payload["payload"][0]["track_metadata"].pop("release_name", None)
                data = _json.dumps(payload).encode("utf-8")
                req = urllib.request.Request(
                    "https://api.listenbrainz.org/1/submit-listens",
                    data=data,
                    headers={
                        "Authorization": "Token " + token,
                        "Content-Type": "application/json",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    resp.read()
            else:
                api_key = (getattr(app, "scrobble_api_key", "") or "").strip()
                api_secret = (getattr(app, "scrobble_api_secret", "") or "").strip()
                if not api_key or not api_secret: return
                import hashlib
                method = (
                    "track.updateNowPlaying"
                    if kind == "nowplaying"
                    else "track.scrobble"
                )
                params = {
                    "method": method,
                    "artist": artist,
                    "track": title,
                    "api_key": api_key,
                    "sk": token,
                }
                if album:
                    params["album"] = album
                if kind == "scrobble":
                    params["timestamp"] = str(int(time.time()))
                sig_str = "".join(
                    k + params[k] for k in sorted(params.keys())
                ) + api_secret
                params["api_sig"] = hashlib.md5(sig_str.encode("utf-8")).hexdigest()
                params["format"] = "json"
                data = urllib.parse.urlencode(params).encode("utf-8")
                req = urllib.request.Request(
                    "https://ws.audioscrobbler.com/2.0/",
                    data=data,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    body = resp.read().decode("utf-8", "replace")
                try:
                    res = _json.loads(body)
                    if isinstance(res, dict) and res.get("error"):
                        print(
                            "scrobble Last.fm:",
                            res.get("error"),
                            res.get("message"),
                            file=sys.stderr,
                        )
                except Exception: pass
        except Exception as exc:
            print("scrobble:", exc, file=sys.stderr)
    try:
        threading.Thread(target=_worker, daemon=True).start()
    except Exception as e:
        print("scrobble thread:", e, file=sys.stderr)


def _scrobble_on_track_start(app, path):
    app._scrobble_sent_for = None
    app._nowplaying_sent_for = None
    app._scrobble_started_at = time.monotonic()
    if not getattr(app, "scrobble_enabled", False): return
    info = app._scrobble_payload(path)
    if not info: return
    artist, title, album, duration = info
    app._nowplaying_sent_for = path
    app._scrobble_send_async("nowplaying", artist, title, album, duration)


def _scrobble_maybe_submit(app, path, position, duration):
    if not getattr(app, "scrobble_enabled", False): return
    if path is None or path == getattr(app, "_scrobble_sent_for", None): return
    if is_stream(path) or is_cdda(path): return
    try:
        pos = float(position or 0)
        dur = float(duration or 0)
    except Exception:
        return
    elapsed = time.monotonic() - float(getattr(app, "_scrobble_started_at", 0) or 0)
    ok = False
    if dur >= 30 and pos >= dur * 0.5:
        ok = True
    if elapsed >= 240:
        ok = True
    if not ok: return
    info = app._scrobble_payload(path)
    if not info: return
    artist, title, album, _d = info
    app._scrobble_sent_for = path
    app._scrobble_send_async("scrobble", artist, title, album, dur)

