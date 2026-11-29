# -*- coding: utf-8 -*-
"""Sélection de périphérique audio (PulseAudio / PipeWire) pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import sys
import subprocess

import gi
for _ns, _ver in (("Gst", "1.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst


def bind(ns):
    return []


def _list_pulse_sinks(app):
    sinks = [("", app.tr("Automatique (défaut)"))]
    try:
        out = subprocess.check_output(
            ["pactl", "list", "short", "sinks"],
            stderr=subprocess.DEVNULL,
            timeout=2.5,
            universal_newlines=True,
        )
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                name = parts[1].strip()
                if name:
                    sinks.append((name, name))
    except Exception:
        pass
    if len(sinks) == 1:
        try:
            out = subprocess.check_output(
                ["pactl", "list", "sinks"],
                stderr=subprocess.DEVNULL,
                timeout=3.0,
                universal_newlines=True,
            )
            name = desc = None
            for line in out.splitlines():
                line = line.strip()
                if line.startswith("Name:"):
                    name = line.split(":", 1)[1].strip()
                elif line.startswith("Description:"):
                    desc = line.split(":", 1)[1].strip()
                    if name:
                        sinks.append((name, desc or name))
                        name = desc = None
        except Exception:
            pass
    return sinks


def _apply_audio_sink(app, sink_name):
    sink_name = (sink_name or "").strip()
    app.audio_sink_name = sink_name
    try:
        if sink_name:
            sink = Gst.ElementFactory.make("pulsesink", "user_asink")
            if sink is None:
                sink = Gst.ElementFactory.make("pipewiresink", "user_asink")
            if sink is not None:
                try:
                    sink.set_property("device", sink_name)
                except Exception:
                    try:
                        sink.set_property("sink", sink_name)
                    except Exception:
                        pass
                app.player.set_property("audio-sink", sink)
                app._audio_sink_element = sink
            else:
                app.player.set_property("audio-sink", None)
                app._audio_sink_element = None
        else:
            app.player.set_property("audio-sink", None)
            app._audio_sink_element = None
    except Exception as e:
        print("audio sink:", e, file=sys.stderr)
    try:
        app.save_state()
    except Exception:
        pass
    return False
