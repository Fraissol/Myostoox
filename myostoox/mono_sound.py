# -*- coding: utf-8 -*-
"""Module extrait pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import sys

import gi
for _ns, _ver in (("Gst", "1.0"), ("GLib", "2.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst, GLib


def bind(ns):
    return []


def _ensure_mono_elements(app):
    """Stereo → mono → stereo (L=R). No channel-mask (avoids bad upmix)."""
    try:
        if getattr(app, "_mono_c1", None) is None:
            app._mono_c1 = Gst.ElementFactory.make("audioconvert", "mono-c1")
        if getattr(app, "_mono_caps", None) is None:
            el = Gst.ElementFactory.make("capsfilter", "mono-caps")
            if el is not None:
                el.set_property(
                    "caps", Gst.Caps.from_string("audio/x-raw,channels=1")
                )
            app._mono_caps = el
        if getattr(app, "_mono_c2", None) is None:
            app._mono_c2 = Gst.ElementFactory.make("audioconvert", "mono-c2")
        if getattr(app, "_mono_caps2", None) is None:
            el = Gst.ElementFactory.make("capsfilter", "mono-caps2")
            if el is not None:
                el.set_property(
                    "caps", Gst.Caps.from_string("audio/x-raw,channels=2")
                )
            app._mono_caps2 = el
    except Exception as e:
        print("mono elements:", e, file=sys.stderr)
        return False
    return all(
        (
            app._mono_c1,
            app._mono_caps,
            app._mono_c2,
            app._mono_caps2,
        )
    )

def _detach_mono_elements(app):
    for name in ("_mono_c1", "_mono_caps", "_mono_c2", "_mono_caps2"):
        el = getattr(app, name, None)
        if el is None:
            continue
        try:
            parent = el.get_parent()
            if parent is not None:
                parent.remove(el)
        except Exception:
            pass



def _detach_idle_sound_elements(app):
    """Detach mono/balance elements when they are not in use."""
    try:
        need_bal = abs(float(getattr(app, "audio_balance", 0.0) or 0.0)) > 0.001
    except Exception:
        need_bal = False
    if not bool(getattr(app, "audio_mono", False)):
        try:
            app._detach_mono_elements()
        except Exception:
            pass
    if not need_bal:
        for el in (
            getattr(app, "_bal_conv", None),
            getattr(app, "audio_balance_el", None),
        ):
            if el is None:
                continue
            try:
                parent = el.get_parent()
                if parent is not None:
                    parent.remove(el)
            except Exception:
                pass

def _apply_sound_settings(app):
    try:
        app._apply_preamp_gain()
    except Exception:
        pass
    try:
        app._apply_balance_value()
    except Exception:
        pass
    try:
        app.rebuild_audio_filter(force=True, restart=True)
    except Exception:
        pass


