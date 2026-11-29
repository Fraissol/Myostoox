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
