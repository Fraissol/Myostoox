# -*- coding: utf-8 -*-
"""Égaliseur de Myostoox : presets, coupure et remise à zéro des 10 bandes,
préampli, balance, pitch / tempo, et reconstruction de la chaîne audio
(égaliseur, pitch, downmix stéréo, normalisation ReplayGain).

L'interface graphique (fenêtres de réglage) est dans dialogs.py. Chaque
fonction reçoit l'instance de Myostoox en premier argument (`app`),
exactement comme dans les autres modules.

Les constantes et fonctions utilitaires définies dans le module principal
(EQ_BANDS, EQ_PRESETS_FILE, is_pure_audio_file, ...) sont injectées par
bind(globals()) au chargement du main : cela évite un import circulaire et
garantit que ce module utilise les mêmes objets que le main.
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
from gi.repository import Gtk, GLib, Gst


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
DEFAULT_EQ_PRESETS = None
EQ_BANDS = None
EQ_MAX_DB = None
EQ_MIN_DB = None
EQ_PRESETS_FILE = None
is_pure_audio_file = None
path_to_uri = None

_MAIN_NAMES = (
    "DEFAULT_EQ_PRESETS",
    "EQ_BANDS",
    "EQ_MAX_DB",
    "EQ_MIN_DB",
    "EQ_PRESETS_FILE",
    "is_pure_audio_file",
    "path_to_uri",
)


def bind(ns):
    """Reçoit les globales du module principal (appeler avec globals()).

    Retourne la liste des noms attendus mais absents de `ns`.
    """
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


# ----------------------------------------------------------------------
# Presets de l'égaliseur
# ----------------------------------------------------------------------

def load_eq_presets(app):
    app.eq_presets = []
    if not os.path.isfile(EQ_PRESETS_FILE):
        try:
            app.eq_presets = [
                {"name": p["name"], "gains": list(p["gains"])}
                for p in DEFAULT_EQ_PRESETS
            ]
            app.save_eq_presets()
        except Exception as e:
            print("init eq presets:", e, file=sys.stderr)
            app.eq_presets = [
                {"name": p["name"], "gains": list(p["gains"])}
                for p in DEFAULT_EQ_PRESETS
            ]
        return
    try:
        with open(EQ_PRESETS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict): continue
                name = item.get("name")
                gains = item.get("gains")
                if isinstance(name, str) and isinstance(gains, list) and len(gains) >= EQ_BANDS:
                    try:
                        app.eq_presets.append({
                            "name": name,
                            "gains": [float(gains[i]) for i in range(EQ_BANDS)],
                        })
                    except Exception: pass
    except Exception as e:
        print("load eq presets:", e, file=sys.stderr)
        if not app.eq_presets:
            app.eq_presets = [
                {"name": p["name"], "gains": list(p["gains"])}
                for p in DEFAULT_EQ_PRESETS
            ]


def save_eq_presets(app):
    try:
        directory = os.path.dirname(EQ_PRESETS_FILE)
        os.makedirs(directory, exist_ok=True)
        temporary = EQ_PRESETS_FILE + ".tmp"
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(app.eq_presets, f, ensure_ascii=False, indent=2)
        os.replace(temporary, EQ_PRESETS_FILE)
    except Exception as exc:
        print("Impossible de sauvegarder les préréglages d'égaliseur :", exc, file=sys.stderr)


def apply_eq_preset(app, *args):
    if app.eq_preset_combo is None or app.equalizer is None: return
    idx = app.eq_preset_combo.get_active()
    if idx < 0 or idx >= len(app.eq_presets): return
    gains = app.eq_presets[idx]["gains"]
    for i in range(EQ_BANDS):
        try:
            gain = max(EQ_MIN_DB, min(EQ_MAX_DB, float(gains[i])))
            app.equalizer.set_property(f"band{i}", gain)
            if i < len(app.eq_scales):
                app.eq_scales[i].set_value(gain)
        except Exception: pass
    app.eq_muted = False
    app.status_label.set_text(app.tr("Préréglage appliqué"))


def save_eq_preset(app, *args):
    if app.equalizer is None: return
    dialog = Gtk.Dialog(
        title=app.tr("Enregistrer le préréglage"),
        parent=app.eq_window if app.eq_window else app,
        flags=Gtk.DialogFlags.MODAL
    )
    dialog.set_default_size(app._ui_s(320), app._ui_s(100))
    dialog.add_button(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("Valider"), Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    area = dialog.get_content_area()
    area.set_border_width(12)
    entry = Gtk.Entry()
    entry.set_placeholder_text(app.tr("Nom du préréglage"))
    entry.set_activates_default(True)
    area.pack_start(entry, False, False, 0)
    dialog.show_all()
    response = dialog.run()
    name = entry.get_text().strip()
    dialog.destroy()
    if response != Gtk.ResponseType.OK or not name: return
    if app.eq_muted and app.eq_saved_gains:
        gains = list(app.eq_saved_gains)
    else:
        gains = []
        for i in range(EQ_BANDS):
            try:
                gains.append(float(app.equalizer.get_property(f"band{i}")))
            except Exception:
                gains.append(0.0)
    for i, preset in enumerate(app.eq_presets):
        if preset["name"] == name:
            app.eq_presets[i]["gains"] = gains
            app.save_eq_presets()
            if app.eq_preset_combo is not None:
                app.eq_preset_combo.set_active(i)
            app.status_label.set_text(app.tr("Préréglage mis à jour"))
            return
    app.eq_presets.append({"name": name, "gains": gains})
    app.save_eq_presets()
    if app.eq_preset_combo is not None:
        app.eq_preset_combo.append_text(name)
        app.eq_preset_combo.set_active(len(app.eq_presets) - 1)
    app.status_label.set_text(app.tr("Préréglage enregistré"))


def delete_eq_preset(app, *args):
    if app.eq_preset_combo is None: return
    idx = app.eq_preset_combo.get_active()
    if idx < 0 or idx >= len(app.eq_presets): return
    del app.eq_presets[idx]
    app.save_eq_presets()
    app.eq_preset_combo.remove(idx)
    if len(app.eq_presets) > 0:
        app.eq_preset_combo.set_active(min(idx, len(app.eq_presets) - 1))
    app.status_label.set_text(app.tr("Préréglage supprimé"))


# ----------------------------------------------------------------------
# Réglages de l'égaliseur
# ----------------------------------------------------------------------

def toggle_eq_mute(app, button=None):
    if app.equalizer is None: return
    if not app.eq_muted:
        app.eq_saved_gains = []
        for i in range(EQ_BANDS):
            try:
                gain = app.equalizer.get_property(f"band{i}")
                app.eq_saved_gains.append(gain)
                app.equalizer.set_property(f"band{i}", 0.0)
            except Exception:
                app.eq_saved_gains.append(0.0)
            if i < len(app.eq_scales):
                try: app.eq_scales[i].set_value(0.0)
                except Exception: pass
        app.eq_muted = True
        if button is not None:
            button.set_label(app.tr("Réactiver EQ"))
        app.status_label.set_text(app.tr("Égaliseur désactivé"))
    else:
        for i, gain in enumerate(app.eq_saved_gains):
            try: app.equalizer.set_property(f"band{i}", gain)
            except Exception: pass
            if i < len(app.eq_scales):
                try: app.eq_scales[i].set_value(gain)
                except Exception: pass
        app.eq_muted = False
        if button is not None:
            button.set_label(app.tr("Bypass EQ"))
        app.status_label.set_text(app.tr("Égaliseur activé"))


def reset_equalizer(app, *args):
    if app.equalizer is None: return
    for i in range(EQ_BANDS):
        try: app.equalizer.set_property(f"band{i}", 0.0)
        except Exception: pass
        if i < len(app.eq_scales):
            app.eq_scales[i].set_value(0.0)
    app.eq_muted = False
    app.eq_preamp_db = 0.0
    try:
        if getattr(app, "eq_preamp_scale", None) is not None:
            app.eq_preamp_scale.set_value(0.0)
    except Exception: pass
    try: app._apply_preamp_gain()
    except Exception: pass
    app.eq_saved_gains = []
    try:
        btn = getattr(app, "eq_mute_btn", None)
        if btn is not None:
            btn.set_label(app.tr("Bypass EQ"))
    except Exception:
        pass
    app.status_label.set_text(app.tr("Égaliseur réinitialisé"))


# ----------------------------------------------------------------------
# Préampli et balance
# ----------------------------------------------------------------------

def _preamp_linear_gain(app):
    try:
        db = float(getattr(app, "eq_preamp_db", 0.0) or 0.0)
    except Exception:
        db = 0.0
    db = max(-12.0, min(12.0, db))
    try:
        return float(10.0 ** (db / 20.0))
    except Exception:
        return 1.0


def _apply_preamp_gain(app):

    try:
        app._apply_current_volume()
    except Exception:
        pass


def _apply_balance_value(app):
    el = getattr(app, "audio_balance_el", None)
    if el is None:
        return
    try:
        bal = float(getattr(app, "audio_balance", 0.0) or 0.0)
    except Exception:
        bal = 0.0
    bal = max(-1.0, min(1.0, bal))
    try:
        el.set_property("panorama", bal)
    except Exception:
        pass


# ----------------------------------------------------------------------
# Pitch et tempo
# ----------------------------------------------------------------------

def _snap_pitch_tempo_values(app):
    try:
        if abs(float(app.pitch_value) - 1.0) < 0.001:
            app.pitch_value = 1.0
        else:
            app.pitch_value = max(0.5, min(2.0, float(app.pitch_value)))
    except Exception:
        app.pitch_value = 1.0
    try:
        if abs(float(app.tempo_value) - 1.0) < 0.001:
            app.tempo_value = 1.0
        else:
            app.tempo_value = max(0.5, min(2.0, float(app.tempo_value)))
    except Exception:
        app.tempo_value = 1.0


def _configure_pitch_element(app):
    if app.pitch is None:
        try:
            app.pitch = Gst.ElementFactory.make("pitch", "pitch")
        except Exception:
            app.pitch = None
    if app.pitch is None: return
    app._snap_pitch_tempo_values()
    for prop, val in (
        ("pitch", float(app.pitch_value)),
        ("tempo", float(app.tempo_value)),
        ("rate", 1.0),
    ):
        try: app.pitch.set_property(prop, val)
        except Exception: pass


def on_pitch_changed(app, scale):
    value = scale.get_value()
    old_need = (
        abs(app.pitch_value - 1.0) > 0.001
        or abs(app.tempo_value - 1.0) > 0.001
    )
    app.pitch_value = value
    new_need = (
        abs(value - 1.0) > 0.001
        or abs(app.tempo_value - 1.0) > 0.001
    )
    if not is_pure_audio_file(getattr(app, "current_path", None)):
        app.status_label.set_text(
            app.tr("Pitch : ")
            + f"{value:.2f}"
            + " — "
            + app.tr("audio uniquement")
        )
        return
    app.rebuild_audio_filter(force=(old_need != new_need))
    app.status_label.set_text(
        app.tr("Pitch : ")
        + f"{value:.2f}"
        + app.tr("  (actif)" if new_need else "  (neutre)")
    )


def on_tempo_changed(app, scale):
    value = scale.get_value()
    old_need = (
        abs(app.pitch_value - 1.0) > 0.001
        or abs(app.tempo_value - 1.0) > 0.001
    )
    app.tempo_value = value
    new_need = (
        abs(app.pitch_value - 1.0) > 0.001
        or abs(value - 1.0) > 0.001
    )
    if not is_pure_audio_file(getattr(app, "current_path", None)):
        app.status_label.set_text(
            app.tr("Tempo : ")
            + f"{value:.2f}"
            + " — "
            + app.tr("audio uniquement")
        )
        return
    app.rebuild_audio_filter(force=(old_need != new_need))
    app.status_label.set_text(
        app.tr("Tempo : ")
        + f"{value:.2f}"
        + app.tr("  (actif)" if new_need else "  (neutre)")
    )


def reset_pitch_tempo(app, *args):
    app.pitch_value = 1.0
    app.tempo_value = 1.0
    if app.pitch_scale is not None:
        app.pitch_scale.handler_block_by_func(app.on_pitch_changed)
        app.pitch_scale.set_value(1.0)
        app.pitch_scale.handler_unblock_by_func(app.on_pitch_changed)
    if app.tempo_scale is not None:
        app.tempo_scale.handler_block_by_func(app.on_tempo_changed)
        app.tempo_scale.set_value(1.0)
        app.tempo_scale.handler_unblock_by_func(app.on_tempo_changed)
    if is_pure_audio_file(getattr(app, "current_path", None)):
        app.rebuild_audio_filter(force=True)
    app.status_label.set_text(app.tr("Pitch / Tempo réinitialisés (pipeline léger)"))


def _update_pitch_menu_sensitivity(app):
    item = getattr(app, "pitch_menu_item", None)
    if item is None: return
    allowed = is_pure_audio_file(getattr(app, "current_path", None))
    try: item.set_sensitive(allowed)
    except Exception: pass
    if not allowed and getattr(app, "pitch_window", None) is not None:
        try: app.pitch_window.destroy()
        except Exception: pass
    try: app._update_speed_menu_sensitivity()
    except Exception: pass


# ----------------------------------------------------------------------
# Chaîne audio (filtre, downmix, normalisation)
# ----------------------------------------------------------------------

def _ensure_downmix_elements(app):
    """Force multi-channel audio to stereo via audioconvert + caps."""
    try:
        if getattr(app, "_downmix_conv", None) is None:
            app._downmix_conv = Gst.ElementFactory.make(
                "audioconvert", "downmix-conv"
            )
        if getattr(app, "_downmix_caps", None) is None:
            el = Gst.ElementFactory.make("capsfilter", "downmix-caps")
            if el is not None:
                el.set_property(
                    "caps",
                    Gst.Caps.from_string(
                        "audio/x-raw,channels=2"
                    ),
                )
            app._downmix_caps = el
        return (
            app._downmix_conv is not None
            and app._downmix_caps is not None
        )
    except Exception as e:
        print("ensure downmix:", e, file=sys.stderr)
        return False


def rebuild_audio_filter(app, force=False, restart=True):
    if getattr(app, "_custom_pipeline", None) is not None: return
    want_pitch = (
        is_pure_audio_file(getattr(app, "current_path", None))
        and (
            abs(app.pitch_value - 1.0) > 0.001
            or abs(app.tempo_value - 1.0) > 0.001
        )
    )
    if want_pitch and app.pitch is None:
        try:
            app.pitch = Gst.ElementFactory.make("pitch", "pitch")
        except Exception:
            app.pitch = None
    need_pitch = want_pitch and app.pitch is not None
    include_spectrum = (
        app.spectrum is not None
        and not bool(getattr(app, "current_is_video", False))
    )
    spectrum_active = include_spectrum and bool(
        getattr(app, "spectrum_enabled", True)
    )
    want_tempo = (
        getattr(app, "scaletempo", None) is not None
        and getattr(app, "tempo_conv", None) is not None
        and bool(getattr(app, "current_is_video", False))
    )
    tempo_active = bool(getattr(app, "_tempo_in_filter", False))
    want_downmix = bool(getattr(app, "audio_downmix", False))
    if (
        not force
        and need_pitch == app._pitch_active
        and spectrum_active == getattr(app, "_spectrum_in_filter", True)
        and want_tempo == tempo_active
        and want_downmix == bool(getattr(app, "_downmix_in_filter", False))
    ):
        if need_pitch and app.pitch is not None:
            app._configure_pitch_element()
        return
    was_playing = app.is_playing and not app.is_paused
    was_paused = app.is_paused
    position = 0.0
    try:
        ok, pos = app.player.query_position(Gst.Format.TIME)
        if ok:
            position = pos / Gst.SECOND
    except Exception: pass
    app.player.set_state(Gst.State.NULL)
    elements = []
    if include_spectrum:
        elements.append(app.spectrum)
        app._spectrum_in_filter = True
    else:
        app._spectrum_in_filter = False
    include_tempo = (
        app.scaletempo is not None
        and app.tempo_conv is not None
        and bool(getattr(app, "current_is_video", False))
    )
    if include_tempo:
        elements.append(app.tempo_conv)
        elements.append(app.scaletempo)
    if need_pitch and app.pitch is not None:
        elements.append(app.pitch)
        app._configure_pitch_element()
    if app.equalizer is not None:
        elements.append(app.equalizer)

    want_downmix = bool(getattr(app, "audio_downmix", False))
    if want_downmix:
        try:
            if app._ensure_downmix_elements():
                for el in (app._downmix_conv, app._downmix_caps):
                    if el is None:
                        continue
                    try:
                        parent = el.get_parent()
                        if parent is not None:
                            parent.remove(el)
                    except Exception:
                        pass
                elements.append(app._downmix_conv)
                elements.append(app._downmix_caps)
                app._downmix_in_filter = True
            else:
                app._downmix_in_filter = False
        except Exception as e:
            print("downmix chain:", e, file=sys.stderr)
            app._downmix_in_filter = False
    else:
        app._downmix_in_filter = False
        for el in (
            getattr(app, "_downmix_conv", None),
            getattr(app, "_downmix_caps", None),
        ):
            if el is None:
                continue
            try:
                parent = el.get_parent()
                if parent is not None:
                    parent.remove(el)
            except Exception:
                pass

    if bool(getattr(app, "audio_mono", False)):
        try:
            if app._ensure_mono_elements():
                app._detach_mono_elements()
                elements.extend(
                    (
                        app._mono_c1,
                        app._mono_caps,
                        app._mono_c2,
                        app._mono_caps2,
                    )
                )
            else:
                app.audio_mono = False
        except Exception as e:
            print("mono chain:", e, file=sys.stderr)
            app.audio_mono = False
    try:
        need_bal = abs(float(getattr(app, "audio_balance", 0.0) or 0.0)) > 0.001
    except Exception:
        need_bal = False
    if need_bal and getattr(app, "audio_balance_el", None) is not None:
        if getattr(app, "_bal_conv", None) is None:
            app._bal_conv = Gst.ElementFactory.make(
                "audioconvert", "bal-conv"
            )
        for el in (app._bal_conv, app.audio_balance_el):
            if el is None:
                continue
            try:
                parent = el.get_parent()
                if parent is not None:
                    parent.remove(el)
            except Exception:
                pass
        try:
            app._apply_balance_value()
        except Exception:
            pass
        if app._bal_conv is not None:
    
            elements.append(app._bal_conv)
        elements.append(app.audio_balance_el)
    if (
        app.rgvolume is not None
        and str(getattr(app, "replaygain_mode", "off") or "off") != "off"
    ):
        try:
            parent = app.rgvolume.get_parent()
            if parent is not None:
                parent.remove(app.rgvolume)
        except Exception: pass
        mode = str(getattr(app, "replaygain_mode", "off") or "off")
        try:
            app.rgvolume.set_property(
                "album-mode", mode == "album"
            )
        except Exception: pass
        elements.append(app.rgvolume)
    app._tempo_in_filter = bool(
        getattr(app, "scaletempo", None) is not None
        and app.scaletempo in elements
    )
    if len(elements) >= 2:
        app.filter_bin = Gst.Bin.new("audio-filter-bin")
        for el in elements:
            parent = el.get_parent()
            if parent is not None:
                parent.remove(el)
            app.filter_bin.add(el)
        for i in range(len(elements) - 1):
            elements[i].link(elements[i + 1])
        sink_pad = Gst.GhostPad.new(
            "sink",
            elements[0].get_static_pad("sink")
        )
        src_pad = Gst.GhostPad.new(
            "src",
            elements[-1].get_static_pad("src")
        )
        app.filter_bin.add_pad(sink_pad)
        app.filter_bin.add_pad(src_pad)
        app.player.set_property("audio-filter", app.filter_bin)
    elif len(elements) == 1:
        parent = elements[0].get_parent()
        if parent is not None:
            parent.remove(elements[0])
        app.player.set_property("audio-filter", elements[0])
        app.filter_bin = None
    else:
        app.player.set_property("audio-filter", None)
        app.filter_bin = None
    app._pitch_active = need_pitch
    try:
        app._detach_idle_sound_elements()
    except Exception:
        pass
    if not restart:
        return
    # Ne pas réécrire l'URI si c'est déjà le même fichier : playbin
    # repart sinon de 0 et le seek de reprise peut arriver trop tôt (MKV 4K).
    if app.current_path:
        try:
            uri = path_to_uri(app.current_path)
            cur = None
            try:
                cur = app.player.get_property("current-uri")
            except Exception:
                try:
                    cur = app.player.get_property("uri")
                except Exception:
                    cur = None
            if not cur or str(cur) != str(uri):
                app.player.set_property("uri", uri)
        except Exception:
            pass
    if was_playing:
        app.player.set_state(Gst.State.PLAYING)
        app.is_playing = True
        app.is_paused = False
        app.play_button.set_label("❚❚")
    elif was_paused or app.current_path:
        app.player.set_state(Gst.State.PAUSED)
        app.is_playing = True
        app.is_paused = True
        app.play_button.set_label("▶")
    else:
        app.player.set_state(Gst.State.NULL)
    if position > 0.05:
        target = float(position)
        attempts = {"n": 0}

        def _restore_pos():
            attempts["n"] += 1
            try:
                ok, st, pending = app.player.get_state(50 * Gst.MSECOND)
                ready = st in (Gst.State.PAUSED, Gst.State.PLAYING) or (
                    pending in (Gst.State.PAUSED, Gst.State.PLAYING)
                )
            except Exception:
                ready = attempts["n"] >= 3
            if not ready and attempts["n"] < 25:
                return True
            try:
                app.seek_to(target)
            except Exception:
                if attempts["n"] < 25:
                    return True
            return False

        GLib.timeout_add(80, _restore_pos)
    if app.current_is_video:
        app._nudge_video_redraw()


def set_replaygain_mode(app, mode):
    mode = str(mode or "off").lower()
    if mode not in ("off", "track", "album", "auto"):
        mode = "off"
    if mode == getattr(app, "replaygain_mode", "off"): return
    app.replaygain_mode = mode
    try:
        app.rebuild_audio_filter(force=True)
    except Exception as e:
        print("replaygain rebuild:", e, file=sys.stderr)
    try: app.save_state()
    except Exception: pass
    labels = {
        "off": app.tr("Normalisation désactivée"),
        "track": app.tr("Normalisation piste"),
        "album": app.tr("Normalisation album"),
        "auto": app.tr("Normalisation auto"),
    }
    try: app.status_label.set_text(labels.get(mode, mode))
    except Exception: pass
