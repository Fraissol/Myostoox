# -*- coding: utf-8 -*-
"""Mode de performance / rangs des décodeurs pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers et constantes du module principal sont injectés par bind(globals()).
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
from gi.repository import Gtk, Gst


STATE_FILE = None
_NVIDIA_DECODER_NAMES = None
_OTHER_HW_DECODER_NAMES = None
_SOFTWARE_VIDEO_DECODER_NAMES = None
_gst_set_rank = None
apply_safe_gstreamer_ranks = None

_MAIN_NAMES = (
    "STATE_FILE",
    "_NVIDIA_DECODER_NAMES",
    "_OTHER_HW_DECODER_NAMES",
    "_SOFTWARE_VIDEO_DECODER_NAMES",
    "_gst_set_rank",
    "apply_safe_gstreamer_ranks",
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


def _load_performance_mode(app):
    try:
        if os.path.isfile(STATE_FILE):
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state, dict):
                mode = state.get("performance_mode")
                if mode in ("hardware", "software"):
                    return mode
    except Exception:
        pass
    return "hardware"


def _apply_decoder_performance_mode(app, force_software=False):
    mode = getattr(app, "performance_mode", "hardware")
    if force_software:
        mode = "software"
    if mode == "hardware":
        _va_first = os.environ.get("MYOSTOOX_VA_FIRST", "").strip().lower() in (
            "1", "true", "yes", "on"
        )
        for name in _NVIDIA_DECODER_NAMES:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 200)
        for name in _SOFTWARE_VIDEO_DECODER_NAMES:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 80)
        for name in _OTHER_HW_DECODER_NAMES:
            _gst_set_rank(
                name,
                Gst.Rank.PRIMARY + (150 if _va_first else 20),
            )
        try:
            apply_safe_gstreamer_ranks(prefer_nvidia_av1=True)
        except Exception:
            pass
    else:
        for name in _NVIDIA_DECODER_NAMES:
            _gst_set_rank(name, Gst.Rank.NONE)
        for name in _OTHER_HW_DECODER_NAMES:
            _gst_set_rank(name, Gst.Rank.NONE)
        for name in _SOFTWARE_VIDEO_DECODER_NAMES:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 100)
        try:
            apply_safe_gstreamer_ranks(prefer_nvidia_av1=False)
        except Exception:
            pass


def _apply_safe_audio_decoder_ranks(app):
    try:
        factory = Gst.ElementFactory.find("a52dec")
        if factory is not None:
            factory.set_rank(Gst.Rank.NONE)
    except Exception:
        pass
    for name in ("avdec_eac3", "avdec_ac3"):
        try:
            factory = Gst.ElementFactory.find(name)
            if factory is not None:
                factory.set_rank(Gst.Rank.PRIMARY + 100)
        except Exception:
            pass


def set_performance_mode(app, mode):
    if mode not in ("hardware", "software"):
        return
    if mode == getattr(app, "performance_mode", None):
        return
    app.performance_mode = mode
    try:
        app.save_state()
    except Exception:
        pass
    app._apply_decoder_performance_mode()
    try:
        app._configure_playbin_buffers()
    except Exception:
        pass
    label = app.tr("Matériel") if mode == "hardware" else app.tr("Logiciel")
    app.status_label.set_text(app.tr("Performances") + " : " + label)
    dialog = Gtk.MessageDialog(
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
        message_type=Gtk.MessageType.WARNING,
        buttons=Gtk.ButtonsType.OK,
        text=app.tr("Redémarrage recommandé"),
    )
    dialog.format_secondary_text(
        app.tr(
            "Le mode de décodage vidéo a été modifié.\n"
            "Pour une prise en compte complète, redémarrez l'application."
        )
    )
    dialog.run()
    dialog.destroy()



_DECODER_PREFS = ("auto", "va", "vaapi", "nvidia", "software")
_HALF_PREFS = ("auto", "on", "off")


def _load_decoder_pref(app):
    try:
        if os.path.isfile(STATE_FILE):
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state, dict):
                pref = state.get("decoder_pref")
                if pref in _DECODER_PREFS:
                    return pref
                # ancien réglage Matériel / Logiciel
                if state.get("performance_mode") == "software":
                    return "software"
    except Exception:
        pass
    return "auto"


def _load_half_res_pref(app):
    try:
        if os.path.isfile(STATE_FILE):
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state, dict):
                pref = state.get("half_res_pref")
                if pref in _HALF_PREFS:
                    return pref
    except Exception:
        pass
    return "auto"


def apply_decoder_pref(app, pref):
    """Applique le choix de décodeur aux rangs GStreamer."""
    if pref not in _DECODER_PREFS:
        pref = "auto"
    app.decoder_pref = pref
    app.performance_mode = "software" if pref == "software" else "hardware"
    if pref == "software":
        _apply_decoder_performance_mode(app, force_software=True)
        return
    # matériel : on part des rangs hardware, puis on biaise
    _apply_decoder_performance_mode(app, force_software=False)
    if pref == "va":
        # Prioritize modern VA decoders (vah264dec, vah265dec, etc.)
        va_modern = ("vah264dec", "vah265dec", "vaav1dec", "vavp8dec", "vavp9dec", "vampeg2dec")
        for name in va_modern:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 400)
        for name in _OTHER_HW_DECODER_NAMES or []:
            if name not in va_modern:
                _gst_set_rank(name, Gst.Rank.PRIMARY + 50)
        for name in _NVIDIA_DECODER_NAMES or []:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 30)
    elif pref == "vaapi":
        for name in _OTHER_HW_DECODER_NAMES or []:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 300)
        for name in _NVIDIA_DECODER_NAMES or []:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 40)
    elif pref == "nvidia":
        for name in _NVIDIA_DECODER_NAMES or []:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 300)
        for name in _OTHER_HW_DECODER_NAMES or []:
            _gst_set_rank(name, Gst.Rank.PRIMARY + 40)


def _probe_video_path(app):
    """Décodeur et type de mémoire réellement utilisés."""
    pipe = getattr(app, "_custom_pipeline", None) or getattr(app, "player", None)
    dec = None
    mem = None
    if pipe is None or Gst is None:
        return dec, mem
    try:
        it = pipe.iterate_recurse()
        for _ in range(4000):
            res, el = it.next()
            if res == Gst.IteratorResult.RESYNC:
                it.resync()
                continue
            if res != Gst.IteratorResult.OK:
                break
            try:
                fac = el.get_factory()
                name = fac.get_name() if fac is not None else ""
            except Exception:
                name = ""
            if name and (
                name.endswith("dec") or name.endswith("decodebin")
                or "h264dec" in name or "h265dec" in name
            ) and name not in ("decodebin", "uridecodebin"):
                if dec is None and not name.endswith("decodebin"):
                    dec = name
            try:
                for pad in el.pads:
                    caps = pad.get_current_caps()
                    if caps is None:
                        continue
                    s = caps.to_string()
                    if "memory:DMABuf" in s or "memory:VAMemory" in s:
                        mem = "dmabuf"
                        break
                    if s.startswith("video/x-raw") and mem is None:
                        mem = "sys"
            except Exception:
                pass
            if dec and mem == "dmabuf":
                break
    except Exception:
        pass
    return dec, mem


def show_performance_dialog(app, *args):
    if getattr(app, "_perf_dialog", None) is not None:
        try:
            app._perf_dialog.present()
            return
        except Exception:
            app._perf_dialog = None
    dialog = Gtk.Dialog(
        title=app.tr("Performances"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.add_button(app.tr("Fermer"), Gtk.ResponseType.CLOSE)
    dialog.set_default_size(app._ui_s(420), app._ui_s(360))
    dialog.set_border_width(0)
    box = dialog.get_content_area()
    box.set_spacing(10)
    try:
        box.set_margin_start(app._ui_s(12))
        box.set_margin_end(app._ui_s(12))
        box.set_margin_top(app._ui_s(8))
        box.set_margin_bottom(app._ui_s(8))
    except Exception:
        pass

    def _section(title):
        lab = Gtk.Label(label=title)
        lab.set_xalign(0)
        try:
            lab.get_style_context().add_class("app-dialog-title")
        except Exception:
            pass
        box.pack_start(lab, False, False, 0)
        return lab

    _section(app.tr("Décodeur"))
    pref = getattr(app, "decoder_pref", "auto")
    dec_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    group = None
    for key, label in (
        ("auto", app.tr("Automatique")),
        ("va", app.tr("VA (moderne)")),
        ("vaapi", app.tr("VAAPI (Intel / AMD)")),
        ("nvidia", "NVIDIA"),
        ("software", app.tr("Logiciel")),
    ):
        item = Gtk.RadioButton.new_with_label_from_widget(group, label)
        if group is None:
            group = item
        item.set_active(key == pref)
        item.connect("toggled", _on_decoder, app, key)
        dec_box.pack_start(item, False, False, 0)
    box.pack_start(dec_box, False, False, 0)
    hint = Gtk.Label(label=app.tr("Le décodeur sera pris en compte au prochain démarrage."))
    hint.set_xalign(0)
    hint.set_line_wrap(True)
    try:
        hint.get_style_context().add_class("status")
    except Exception:
        pass
    box.pack_start(hint, False, False, 0)

    _section(app.tr("Réduction 4K"))
    half = getattr(app, "half_res_pref", "auto")
    half_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    hgroup = None
    for key, label in (
        ("auto", app.tr("Automatique")),
        ("on", app.tr("Toujours")),
        ("off", app.tr("Jamais")),
    ):
        item = Gtk.RadioButton.new_with_label_from_widget(hgroup, label)
        if hgroup is None:
            hgroup = item
        item.set_active(key == half)
        item.connect("toggled", _on_half, app, key)
        half_box.pack_start(item, False, False, 0)
    box.pack_start(half_box, False, False, 0)
    half_hint = Gtk.Label(
        label=app.tr("Réduit un 4K haut avec sous-titres pour limiter les saccades.")
    )
    half_hint.set_xalign(0)
    half_hint.set_line_wrap(True)
    try:
        half_hint.get_style_context().add_class("status")
    except Exception:
        pass
    box.pack_start(half_hint, False, False, 0)

    hdr = Gtk.CheckButton(label=app.tr("Tone mapping HDR"))
    hdr.set_active(bool(getattr(app, "hdr_tonemap_enabled", True)))
    hdr.connect("toggled", lambda b: _on_hdr(app, b))
    app.hdr_tonemap_item = hdr
    box.pack_start(hdr, False, False, 0)

    _section(app.tr("État actuel"))
    status = Gtk.Label(label=_status_text(app))
    status.set_xalign(0)
    status.set_line_wrap(True)
    status.set_selectable(True)
    box.pack_start(status, False, False, 0)

    try:
        app._style_app_dialog(dialog)
    except Exception:
        pass
    try:
        app._translate_dialog_action_buttons(dialog)
    except Exception:
        pass
    app._perf_dialog = dialog
    dialog.connect("destroy", lambda *_a: setattr(app, "_perf_dialog", None))
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def _on_decoder(button, app, key):
    if not button.get_active():
        return
    apply_decoder_pref(app, key)
    try:
        app.save_state()
    except Exception:
        pass
    try:
        app.status_label.set_text(app.tr("Performances") + " : " + app.tr(_pref_label(key)))
    except Exception:
        pass


def _on_half(button, app, key):
    if not button.get_active():
        return
    app.half_res_pref = key
    try:
        app.save_state()
    except Exception:
        pass


def _on_hdr(app, button):
    try:
        app._on_hdr_tonemap_toggled(button)
    except Exception:
        app.hdr_tonemap_enabled = bool(button.get_active())


def _pref_label(key):
    return {
        "auto": "Automatique",
        "va": "VA (moderne)",
        "vaapi": "VAAPI (Intel / AMD)",
        "nvidia": "NVIDIA",
        "software": "Logiciel",
    }.get(key, "Automatique")


def _status_text(app):
    dec, mem = _probe_video_path(app)
    if not dec:
        return app.tr("Aucun flux vidéo")
    if mem == "dmabuf":
        mem_l = app.tr("DMABuf (zéro-copie)")
    elif mem == "sys":
        mem_l = app.tr("Mémoire système")
    else:
        mem_l = "—"
    hdr = app.tr("Oui") if getattr(app, "_hdr_tonemap_active", False) else app.tr("Non")
    burn = app.tr("Oui") if getattr(app, "_sink_burn_built", False) else app.tr("Non")
    return (
        app.tr("Décodeur") + " : " + dec + "\n"
        + app.tr("Mémoire") + " : " + mem_l + "\n"
        + "HDR : " + hdr + "\n"
        + app.tr("Sous-titres brûlés") + " : " + burn
    )
