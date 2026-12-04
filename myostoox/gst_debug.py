# -*- coding: utf-8 -*-
"""Debug GStreamer (deep-element-added) pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys

import gi
for _ns, _ver in (("Gst", "1.0"),):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst


# Globales du module principal, injectées par bind(globals()). Sans elles,
# _on_playbin_deep_element_added_debug levait NameError dès sa première ligne :
# aucun élément n'était réglé (_tune_playbin_element) en mode MYOSTOOX_DEBUG_GST.
_HAS_PLAYER_MOD = False
_py = None

_MAIN_NAMES = (
    "_HAS_PLAYER_MOD",
    "_py",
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


def _on_playbin_deep_element_added_debug(app, bin, sub_bin, element):
    try:
        if _HAS_PLAYER_MOD:
            _py._tune_playbin_element(app, element)

        for name in ("vah265dec", "avdec_h265"):
            f = Gst.ElementFactory.find(name)
            print(
                "MYOSTOOX FACTORY RANK:",
                name,
                f.get_rank() if f else "INTROUVABLE",
                file=sys.stderr
            )

        factory = element.get_factory()
        if factory:
            factory_name_debug = factory.get_name()

            if factory_name_debug in (
                "vah265dec",
                "avdec_h265",
                "vaapih265dec"
            ):
                print(
                    "MYOSTOOX DECODEUR INSTANCIE :",
                    factory_name_debug,
                    file=sys.stderr
                )
        factory_name = factory.get_name() if factory else "sans-factory"
        if factory_name in (
            "glimagesink",
            "glcolorconvert",
            "glupload"
        ):
            print(
                "\nMYOSTOOX GL ELEMENT:",
                element.get_name(),
                "| FACTORY:",
                factory_name,
                file=sys.stderr
            )

            for prop in element.list_properties():
                if prop.name in (
                    "sync",
                    "qos",
                    "max-lateness",
                    "processing-deadline",
                    "force-aspect-ratio",
                    "context",
                    "display",
                    "texture-target"
                ):
                    try:
                        print(
                            "MYOSTOOX GL PROPERTY:",
                            element.get_name(),
                            prop.name,
                            "=",
                            element.get_property(prop.name),
                            file=sys.stderr
                        )
                    except Exception:
                        pass
        if factory_name in (
            "vah265dec",
            "deinterlace",
            "videoconvert",
            "videoscale",
            "glupload",
            "glcolorconvert",
            "glimagesink"
        ):
            for debug_pad in element.pads:
                pad_direction = (
                    "SRC"
                    if debug_pad.get_direction() == Gst.PadDirection.SRC
                    else "SINK"
                )

                element_name = element.get_name()

                current_caps = debug_pad.get_current_caps()

                print(
                    "MYOSTOOX INITIAL CAPS:",
                    element_name,
                    pad_direction,
                    debug_pad.get_name(),
                    "=>",
                    current_caps.to_string()
                    if current_caps else "NON NEGOCIEES",
                    file=sys.stderr
                )

                def inspect_caps_event(
                    pad,
                    info,
                    name=element_name,
                    direction=pad_direction
                ):
                    event = info.get_event()

                    if event and event.type == Gst.EventType.CAPS:
                        caps = event.parse_caps()

                        print(
                            "MYOSTOOX NEGOTIATED CAPS:",
                            name,
                            direction,
                            pad.get_name(),
                            "=>",
                            caps.to_string() if caps else "INDISPONIBLES",
                            file=sys.stderr
                        )

                    return Gst.PadProbeReturn.OK

                debug_pad.add_probe(
                    Gst.PadProbeType.EVENT_DOWNSTREAM,
                    inspect_caps_event
                )
        print(
            "MYOSTOOX PIPELINE ELEMENT:",
            element.get_name(),
            "| FACTORY:",
            factory_name,
            file=sys.stderr
        )
        if factory_name == "vah265dec":
            print(
                "MYOSTOOX VA DECODER PARENT:",
                element.get_parent().get_name()
                if element.get_parent() else "AUCUN",
                file=sys.stderr
            )
            srcpad = element.get_static_pad("src")

            print(
                "MYOSTOOX VA SRC PAD:",
                srcpad.get_name() if srcpad else "ABSENT",
                "| ACTIVE:",
                srcpad.is_active() if srcpad else False,
                file=sys.stderr
            )

            if srcpad:
                def inspect_va_output(pad, info):
                    if info.type & Gst.PadProbeType.BUFFER:
                        caps = pad.get_current_caps()

                        print(
                            "\nMYOSTOOX VA OUTPUT CAPS:",
                            caps.to_string() if caps else "INDISPONIBLES",
                            file=sys.stderr
                        )

                        buffer = info.get_buffer()

                        if buffer:
                            print(
                                "MYOSTOOX VA OUTPUT BUFFER SIZE:",
                                buffer.get_size(),
                                file=sys.stderr
                            )

                        return Gst.PadProbeReturn.REMOVE

                    return Gst.PadProbeReturn.OK

                srcpad.add_probe(
                    Gst.PadProbeType.BUFFER,
                    inspect_va_output
                )

                print(
                    "MYOSTOOX VA PROBE INSTALLE SUR:",
                    element.get_name(),
                    file=sys.stderr
                )
        if factory_name == "decodebin":

            if not getattr(element, "_myostoox_sort_connected", False):
                element.connect(
                    "autoplug-sort",
                    app._on_decodebin_autoplug_sort
                )
                element._myostoox_sort_connected = True

            va_factory = Gst.ElementFactory.find("vah265dec")
            va_sink_caps = None

            if va_factory:
                for templ in va_factory.get_static_pad_templates():
                    if templ.direction == Gst.PadDirection.SINK:
                        va_sink_caps = templ.get_caps()
                        break

            print(
                "MYOSTOOX VA SINK CAPS:",
                va_sink_caps.to_string() if va_sink_caps else "INTROUVABLE",
                file=sys.stderr
            )

            def on_autoplug_select(decodebin, pad, caps, factory):
                print(
                    "\nMYOSTOOX AUTOPLUG SELECT :",
                    factory.get_name(),
                    "| CAPS :",
                    caps.to_string(),
                    file=sys.stderr
                )

                try:
                    if caps.get_size() > 0:
                        structure = caps.get_structure(0)

                        if structure.get_name() == "video/x-h265":

                            try:
                                factories = Gst.ElementFactory.list_get_elements(
                                    Gst.ELEMENT_FACTORY_TYPE_DECODABLE,
                                    Gst.Rank.MARGINAL
                                )

                                compatible = Gst.ElementFactory.list_filter(
                                    factories,
                                    caps,
                                    Gst.PadDirection.SINK,
                                    True
                                )

                                print(
                                    "MYOSTOOX HEVC FACTORIES FILTERED:",
                                    [
                                        (f.get_name(), f.get_rank())
                                        for f in compatible
                                    ],
                                    file=sys.stderr
                                )

                            except Exception as e:
                                print(
                                    "MYOSTOOX FACTORY FILTER ERROR:",
                                    repr(e),
                                    file=sys.stderr
                                )

                            print(
                                "MYOSTOOX HEVC INPUT CAPS:",
                                caps.to_string(),
                                file=sys.stderr
                            )

                            print(
                                "MYOSTOOX VA CAPS INTERSECT:",
                                va_sink_caps.can_intersect(caps)
                                if va_sink_caps else False,
                                file=sys.stderr
                            )

                            print(
                                "MYOSTOOX HEVC CANDIDATE:",
                                factory.get_name(),
                                "rank =", factory.get_rank(),
                                "profile =", structure.get_string("profile"),
                                file=sys.stderr
                            )

                except Exception as e:
                    print(
                        "MYOSTOOX AUTOPLUG DEBUG ERROR:",
                        repr(e),
                        file=sys.stderr
                    )
                print(
                    "MYOSTOOX AUTOPLUG SELECT RESULT : TRY",
                    factory.get_name(),
                    file=sys.stderr
                )
                return 0

            element.connect(
                "autoplug-select",
                on_autoplug_select
            )

            print(
                "MYOSTOOX DECODEBIN:",
                element.get_name(),
                file=sys.stderr
            )

    except Exception as e:
        print(
            "DEBUG deep-element-added:",
            repr(e),
            file=sys.stderr
        )


