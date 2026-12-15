# -*- coding: utf-8 -*-
"""Sauvegarde et restauration de l'état de Myostoox
(préférences, dernière session, UI).

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les constantes du module principal sont injectées par bind(globals()).
"""

import os
import sys
import json

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gst", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import GLib


STATE_FILE = None
WINDOW_PLACEMENTS = None
EQ_BANDS = None
EQ_MIN_DB = None
EQ_MAX_DB = None
DEFAULT_SHORTCUTS = None
CROSSFADE_MAX_S = None
THEME_PALETTES = None
SPECTRUM_SYNC_OFFSET_MIN_MS = None
SPECTRUM_SYNC_OFFSET_MAX_MS = None
PLAYBACK_RATES = None
is_special_source = None
is_video_file = None
is_dvd = None
is_bluray = None

_MAIN_NAMES = (
    "STATE_FILE",
    "WINDOW_PLACEMENTS",
    "EQ_BANDS",
    "EQ_MIN_DB",
    "EQ_MAX_DB",
    "DEFAULT_SHORTCUTS",
    "CROSSFADE_MAX_S",
    "THEME_PALETTES",
    "SPECTRUM_SYNC_OFFSET_MIN_MS",
    "SPECTRUM_SYNC_OFFSET_MAX_MS",
    "PLAYBACK_RATES",
    "is_special_source",
    "is_video_file",
    "is_dvd",
    "is_bluray",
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


def save_state(app):
    if getattr(app, "_factory_reset", False): return
    try:
        directory = os.path.dirname(STATE_FILE)
        os.makedirs(directory, exist_ok=True)
        eq_gains = []
        if app.eq_muted and app.eq_saved_gains:
            eq_gains = list(app.eq_saved_gains)
        elif app.equalizer is not None:
            for i in range(EQ_BANDS):
                try:
                    eq_gains.append(app.equalizer.get_property(f"band{i}"))
                except Exception:
                    eq_gains.append(0.0)
        else:
            eq_gains = [0.0] * EQ_BANDS
        last_path = app.current_path
        if getattr(app, "bouquet_active", False):
            last_path = None
        if not (
            getattr(app, "is_playing", False)
            or getattr(app, "is_paused", False)
        ):
            last_path = None
        # Quitter pendant une vidéo = stop : pas de volet vidéo au prochain lancement.
        try:
            if last_path and (
                bool(getattr(app, "current_is_video", False))
                or (callable(is_video_file) and is_video_file(last_path))
                or (callable(is_dvd) and is_dvd(last_path))
                or (callable(is_bluray) and is_bluray(last_path))
            ):
                last_path = None
        except Exception:
            if bool(getattr(app, "current_is_video", False)):
                last_path = None
        state = {
            "volume": app.volume_scale.get_value(),
            "eq_preamp_db": float(getattr(app, "eq_preamp_db", 0.0) or 0.0),
            "audio_balance": float(getattr(app, "audio_balance", 0.0) or 0.0),
            "audio_mono": bool(getattr(app, "audio_mono", False)),
            "replaygain_mode": str(getattr(app, "replaygain_mode", "off") or "off"),
            "crossfade_seconds": float(getattr(app, "crossfade_seconds", 0.0) or 0.0),
            "gapless_enabled": bool(getattr(app, "gapless_enabled", False)),
            "audio_sink_name": str(getattr(app, "audio_sink_name", "") or ""),
            "scrobble_enabled": bool(getattr(app, "scrobble_enabled", False)),
            "scrobble_service": str(getattr(app, "scrobble_service", "listenbrainz") or "listenbrainz"),
            "scrobble_token": str(getattr(app, "scrobble_token", "") or ""),
            "scrobble_username": str(getattr(app, "scrobble_username", "") or ""),
            "scrobble_api_key": str(getattr(app, "scrobble_api_key", "") or ""),
            "scrobble_api_secret": str(getattr(app, "scrobble_api_secret", "") or ""),
            "last_path": last_path,
            "equalizer": eq_gains,
            "pitch": app.pitch_value,
            "tempo": app.tempo_value,
            "language": app.language,
            "performance_mode": getattr(
                app, "performance_mode", "hardware"
            ),
            "decoder_pref": getattr(app, "decoder_pref", "auto"),
            "half_res_pref": getattr(app, "half_res_pref", "auto"),
            "theme": getattr(app, "theme_name", "sombre"),
            "lyrics_enabled": bool(getattr(app, "lyrics_enabled", False)),
            "mini_player_mode": bool(getattr(app, "mini_player_mode", False)),
            "mini_banner_enabled": bool(getattr(app, "mini_banner_enabled", True)),
            "desktop_notifications": bool(getattr(app, "desktop_notifications", True)),
            "resume_enabled": bool(getattr(app, "resume_enabled", False)),
            "remote_enabled": bool(getattr(app, "remote_enabled", False)),
            "remote_token": str(getattr(app, "remote_token", "") or ""),
            "remote_port": int(getattr(app, "remote_port", 8765) or 8765),
            "autostart_enabled": bool(getattr(app, "autostart_enabled", False)),
            "window_placement": str(getattr(app, "window_placement", "center") or "center"),
            "window_borders": bool(getattr(app, "window_borders", True)),
            "window_layer": str(getattr(app, "window_layer", "normal") or "normal"),
            "playlist_transparency": bool(getattr(app, "playlist_transparency", False)),
            "playlist_transparency_opacity": float(
                getattr(app, "playlist_transparency_opacity", 0.35)
            ),
            "show_metadata_panel": bool(getattr(app, "show_metadata_panel", True)),
            "spectrum_bar_color": list(getattr(app, "spectrum_bar_color", (0.31, 0.71, 0.94))),
            "spectrum_style": str(getattr(app, "spectrum_style", "pixel") or "pixel"),
            "spectrum_sync_offset_ms": int(
                getattr(app, "spectrum_sync_offset_ms", 0) or 0
            ),
            "playlist_only_mode": bool(getattr(app, "playlist_only_mode", False)),
            "playlist_only_maximized": bool(getattr(app, "playlist_only_maximized", False)),
            "playlist_only_prev_size": (
                list(app._playlist_only_prev_size)
                if getattr(app, "_playlist_only_prev_size", None)
                else None
            ),
            "playlist_only_prev_pos": (
                list(app._playlist_only_prev_pos)
                if getattr(app, "_playlist_only_prev_pos", None)
                else None
            ),
            "playlist_only_prev_layer": (
                getattr(app, "_playlist_only_prev_layer", None) or None
            ),
            "hide_playlist_mode": bool(getattr(app, "hide_playlist_mode", False)),
            "pure_spectrum_mode": bool(getattr(app, "pure_spectrum_mode", False)),
            "pure_spectrum_size": str(getattr(app, "pure_spectrum_size", "medium") or "medium"),
            "lyrics_transparent_bg": bool(getattr(app, "lyrics_transparent_bg", False)),
            "playback_rate": float(getattr(app, "playback_rate", 1.0) or 1.0),
            "nano_player_mode": bool(getattr(app, "nano_player_mode", False)),
            "nano_banner_enabled": bool(getattr(app, "nano_banner_enabled", False)),
            "nano_vertical": bool(getattr(app, "nano_vertical", False)),
            "nano_playlist_enabled": bool(
                getattr(app, "nano_playlist_enabled", False)
            ),
            "nano_playlist_side": str(
                getattr(app, "nano_playlist_side", "right") or "right"
            ),
            "shortcuts": dict(getattr(app, "shortcuts", DEFAULT_SHORTCUTS)),
            "colorimetry_enabled": bool(
                getattr(app, "colorimetry_enabled", False)
            ),
            "color_brightness": float(getattr(app, "color_brightness", 0.0)),
            "color_contrast": float(getattr(app, "color_contrast", 1.0)),
            "color_saturation": float(getattr(app, "color_saturation", 1.0)),
            "color_gamma": float(getattr(app, "color_gamma", 1.0)),
        }
        temporary_file = STATE_FILE + ".tmp"
        with open(temporary_file, "w", encoding="utf-8") as file:
            try:
                state["hdr_tonemap_enabled"] = bool(getattr(app, "hdr_tonemap_enabled", True))
            except Exception:
                pass
            json.dump(state, file, ensure_ascii=False, indent=2)
        os.replace(temporary_file, STATE_FILE)
        try: os.chmod(STATE_FILE, 0o600)
        except Exception: pass
    except Exception as e:
        print("Impossible de sauvegarder l'état :", e, file=sys.stderr)


def restore_state(app):
    try:
        app._resume_load_map()
    except Exception:
        app._resume_map = {}
    state = app.load_state()
    try:
        app.hdr_tonemap_enabled = bool(state.get("hdr_tonemap_enabled", True)) if state else True
    except Exception:
        app.hdr_tonemap_enabled = True
    if state:
        pref = state.get("decoder_pref")
        if pref in ("auto", "vaapi", "nvidia", "software"):
            app.decoder_pref = pref
        half = state.get("half_res_pref")
        if half in ("auto", "on", "off"):
            app.half_res_pref = half
    if not state: return
    volume = state.get("volume")
    if isinstance(volume, (int, float)):
        volume = max(0.0, min(1.0, volume))
        app.volume_scale.set_value(volume)
    try:
        app.eq_preamp_db = max(
            -12.0, min(12.0, float(state.get("eq_preamp_db", 0.0) or 0.0))
        )
    except Exception:
        app.eq_preamp_db = 0.0
    try:
        app.audio_balance = max(
            -1.0, min(1.0, float(state.get("audio_balance", 0.0) or 0.0))
        )
    except Exception:
        app.audio_balance = 0.0
    try:
        app.audio_mono = bool(state.get("audio_mono", False))
    except Exception:
        app.audio_mono = False
    try:
        app.audio_downmix = bool(state.get("audio_downmix", False))
    except Exception:
        app.audio_downmix = False
    try:
        if abs(float(getattr(app, "audio_balance", 0.0) or 0.0)) < 0.001:
            app.audio_balance = 0.0
        if abs(float(getattr(app, "eq_preamp_db", 0.0) or 0.0)) < 0.01:
            app.eq_preamp_db = 0.0
    except Exception:
        pass
    try:

        app._apply_preamp_gain()
        app._apply_balance_value()
    except Exception:
        pass
    try:
        if (
            abs(float(getattr(app, "audio_balance", 0.0) or 0.0)) > 0.001
            or bool(getattr(app, "audio_mono", False))
            or bool(getattr(app, "audio_downmix", False))
        ):
            GLib.idle_add(
                lambda: (app.rebuild_audio_filter(force=True, restart=False), False)[1]
            )
    except Exception:
        pass
    try:
        rg = state.get("replaygain_mode")
        if isinstance(rg, str) and rg in ("off", "track", "album", "auto"):
            app.replaygain_mode = rg
            if rg != "off":
                GLib.idle_add(lambda: (app.rebuild_audio_filter(force=True), False)[1])
    except Exception: pass
    try:
        cf = state.get("crossfade_seconds")
        if isinstance(cf, (int, float)):
            app.crossfade_seconds = max(0.0, min(CROSSFADE_MAX_S, float(cf)))
    except Exception: pass
    try: app.gapless_enabled = bool(state.get("gapless_enabled", False))
    except Exception: pass
    try:
        asn = state.get("audio_sink_name")
        if isinstance(asn, str):
            app.audio_sink_name = asn
            if asn:
                GLib.idle_add(lambda: app._apply_audio_sink(asn) or False)
    except Exception: pass
    try:
        app.scrobble_enabled = bool(state.get("scrobble_enabled", False))
        svc = state.get("scrobble_service")
        if isinstance(svc, str) and svc in ("listenbrainz", "lastfm"):
            app.scrobble_service = svc
        tok = state.get("scrobble_token")
        if isinstance(tok, str):
            app.scrobble_token = tok
        user = state.get("scrobble_username")
        if isinstance(user, str):
            app.scrobble_username = user
        akey = state.get("scrobble_api_key")
        if isinstance(akey, str):
            app.scrobble_api_key = akey.strip()
        asec = state.get("scrobble_api_secret")
        if isinstance(asec, str):
            app.scrobble_api_secret = asec.strip()
    except Exception: pass
    eq_gains = state.get("equalizer")
    if isinstance(eq_gains, list) and app.equalizer is not None:
        for i, gain in enumerate(eq_gains):
            if i >= EQ_BANDS: break
            try:
                gain = max(EQ_MIN_DB, min(EQ_MAX_DB, float(gain)))
                app.equalizer.set_property(f"band{i}", gain)
            except Exception: pass
    pitch = state.get("pitch")
    if isinstance(pitch, (int, float)):
        app.pitch_value = max(0.5, min(2.0, float(pitch)))
    tempo = state.get("tempo")
    if isinstance(tempo, (int, float)):
        app.tempo_value = max(0.5, min(2.0, float(tempo)))
    try:
        app._snap_pitch_tempo_values()
    except Exception:
        app.pitch_value = 1.0
        app.tempo_value = 1.0
    try:
        if "colorimetry_enabled" in state:
            app.colorimetry_enabled = bool(state.get("colorimetry_enabled"))
        b = state.get("color_brightness")
        if isinstance(b, (int, float)):
            app.color_brightness = max(-1.0, min(1.0, float(b)))
        c = state.get("color_contrast")
        if isinstance(c, (int, float)):
            app.color_contrast = max(0.0, min(2.0, float(c)))
        s = state.get("color_saturation")
        if isinstance(s, (int, float)):
            app.color_saturation = max(0.0, min(2.0, float(s)))
        g = state.get("color_gamma")
        if isinstance(g, (int, float)):
            app.color_gamma = max(0.3, min(3.0, float(g)))
    except Exception: pass
    app.rebuild_audio_filter(force=True)
    try: app._rebuild_video_color_filter()
    except Exception: pass
    last_path = state.get("last_path")
    # Ancien état : ne pas restaurer une vidéo en pause (volet noir).
    try:
        if last_path and (
            (callable(is_video_file) and is_video_file(last_path))
            or (callable(is_dvd) and is_dvd(last_path))
            or (callable(is_bluray) and is_bluray(last_path))
        ):
            last_path = None
    except Exception:
        pass
    if last_path and last_path in app.get_paths():
        if is_special_source(last_path) or (
            isinstance(last_path, str) and os.path.isfile(last_path)
        ):
            app._pending_restore_path = last_path
            GLib.idle_add(app._deferred_restore_paused)


def _load_ui_prefs(app):
    try:
        state = app.load_state()
        if not state: return
        theme = state.get("theme")
        if theme in THEME_PALETTES:
            app.theme_name = theme
        if "lyrics_enabled" in state:
            app.lyrics_enabled = bool(state.get("lyrics_enabled"))
        if "mini_player_mode" in state:
            app.mini_player_mode = bool(state.get("mini_player_mode"))
        if "mini_banner_enabled" in state:
            app.mini_banner_enabled = bool(state.get("mini_banner_enabled"))
        if "desktop_notifications" in state:
            app.desktop_notifications = bool(
                state.get("desktop_notifications")
            )
        if "resume_enabled" in state:
            app.resume_enabled = bool(state.get("resume_enabled"))
        if "remote_enabled" in state:
            app.remote_enabled = bool(state.get("remote_enabled"))
        if state.get("remote_token"):
            app.remote_token = str(state.get("remote_token"))
        if state.get("remote_port"):
            try:
                app.remote_port = int(state.get("remote_port"))
            except Exception:
                app.remote_port = 8765
        if "autostart_enabled" in state:
            app.autostart_enabled = bool(state.get("autostart_enabled"))
        if "window_placement" in state:
            pl = str(state.get("window_placement") or "center")
            if pl in WINDOW_PLACEMENTS:
                app.window_placement = pl
            else:
                app.window_placement = "center"
        if "window_borders" in state:
            app.window_borders = bool(state.get("window_borders"))
        if "window_layer" in state:
            layer = str(state.get("window_layer") or "normal").lower()
            if layer not in ("normal", "below"):
                layer = "normal"
            app.window_layer = layer
        if "playlist_transparency" in state:
            app.playlist_transparency = bool(
                state.get("playlist_transparency")
            )
        if "show_metadata_panel" in state:
            app.show_metadata_panel = bool(state.get("show_metadata_panel"))
        if "playlist_transparency_opacity" in state:
            try:
                op = float(state.get("playlist_transparency_opacity"))
                app.playlist_transparency_opacity = max(0.0, min(1.0, op))
            except Exception: pass
        if "nano_player_mode" in state:
            app.nano_player_mode = bool(state.get("nano_player_mode"))
        if "nano_banner_enabled" in state:
            app.nano_banner_enabled = bool(state.get("nano_banner_enabled"))
        if "nano_vertical" in state:
            app.nano_vertical = bool(state.get("nano_vertical"))
        if "nano_playlist_enabled" in state:
            app.nano_playlist_enabled = bool(state.get("nano_playlist_enabled"))
        if "nano_playlist_side" in state:
            side = str(state.get("nano_playlist_side") or "right").lower()
            app.nano_playlist_side = "left" if side == "left" else "right"
        sc_col = state.get("spectrum_bar_color")
        if isinstance(sc_col, (list, tuple)) and len(sc_col) >= 3:
            try:
                app.spectrum_bar_color = (
                    float(sc_col[0]),
                    float(sc_col[1]),
                    float(sc_col[2]),
                )
            except Exception: pass
        if "spectrum_style" in state:
            st = str(state.get("spectrum_style") or "pixel").lower()
            if st not in ("bars", "oscilloscope", "pixel"):
                st = "pixel"
            app.spectrum_style = st
        if "spectrum_sync_offset_ms" in state:
            try:
                v = int(round(float(state.get("spectrum_sync_offset_ms") or 0)))
                app.spectrum_sync_offset_ms = max(
                    SPECTRUM_SYNC_OFFSET_MIN_MS,
                    min(SPECTRUM_SYNC_OFFSET_MAX_MS, v),
                )
            except Exception:
                app.spectrum_sync_offset_ms = 0
        if "playlist_only_mode" in state:
            app.playlist_only_mode = bool(state.get("playlist_only_mode"))
        if "playlist_only_maximized" in state:
            app.playlist_only_maximized = bool(
                state.get("playlist_only_maximized")
            )
        try:
            v = state.get("playlist_only_prev_size")
            if isinstance(v, (list, tuple)) and len(v) == 2:
                pw, ph = int(v[0]), int(v[1])
                if pw > 0 and ph > 0:
                    app._playlist_only_prev_size = (pw, ph)
        except Exception: pass
        try:
            v = state.get("playlist_only_prev_pos")
            if isinstance(v, (list, tuple)) and len(v) == 2:
                app._playlist_only_prev_pos = (int(v[0]), int(v[1]))
        except Exception: pass
        try:
            v = state.get("playlist_only_prev_layer")
            if v in ("normal", "below"):
                app._playlist_only_prev_layer = v
        except Exception: pass
        if "hide_playlist_mode" in state:
            app.hide_playlist_mode = bool(state.get("hide_playlist_mode"))
        if "pure_spectrum_mode" in state:
            app.pure_spectrum_mode = bool(state.get("pure_spectrum_mode"))
        if "pure_spectrum_size" in state:
            sz = str(state.get("pure_spectrum_size") or "medium").lower()
            if sz not in ("compact", "medium", "large"):
                sz = "medium"
            app.pure_spectrum_size = sz
        if "lyrics_transparent_bg" in state:
            app.lyrics_transparent_bg = bool(state.get("lyrics_transparent_bg"))
            try: GLib.idle_add(lambda: (app._apply_lyrics_transparent_surface() or False))
            except Exception: pass
        if "playback_rate" in state:
            try:
                r = float(state.get("playback_rate") or 1.0)
                allowed = PLAYBACK_RATES
                app.playback_rate = min(allowed, key=lambda x: abs(x - r))
            except Exception:
                app.playback_rate = 1.0
        sc = state.get("shortcuts")
        if isinstance(sc, dict):
            merged = dict(DEFAULT_SHORTCUTS)
            for k, v in sc.items():
                if k in merged and isinstance(v, str) and v.strip():
                    merged[k] = v.strip()
            app.shortcuts = merged
    except Exception: pass

