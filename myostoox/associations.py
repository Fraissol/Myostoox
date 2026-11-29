# -*- coding: utf-8 -*-
"""Association de formats pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys
import json


ASSOCIATIONS_FILE = None
ASSOCIABLE_FORMATS = None

_MAIN_NAMES = ("ASSOCIATIONS_FILE", "ASSOCIABLE_FORMATS")


def bind(ns):
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


def load_associations(app):
    app.associated_formats = set()
    if not os.path.isfile(ASSOCIATIONS_FILE): return
    try:
        with open(ASSOCIATIONS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            for ext in data:
                if isinstance(ext, str) and ext.startswith("."):
                    app.associated_formats.add(ext.lower())
    except Exception as exc:
        print("Impossible de charger les associations :", exc, file=sys.stderr)


def save_associations(app):
    try:
        directory = os.path.dirname(ASSOCIATIONS_FILE)
        os.makedirs(directory, exist_ok=True)
        temporary = ASSOCIATIONS_FILE + ".tmp"
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(sorted(app.associated_formats), f, ensure_ascii=False, indent=2)
        os.replace(temporary, ASSOCIATIONS_FILE)
    except Exception as exc:
        print("Impossible de sauvegarder les associations :", exc, file=sys.stderr)


def is_format_associated(app, ext):
    return ext.lower() in app.associated_formats


def set_format_association(app, ext, enable):
    ext = ext.lower()
    if enable:
        app.associated_formats.add(ext)
    else:
        app.associated_formats.discard(ext)
    app.save_associations()
    app._ensure_desktop_file()
    for format_ext, mimes in ASSOCIABLE_FORMATS:
        if format_ext == ext:
            if enable:
                for mime in mimes:
                    app._xdg_mime_default(mime, enable=True)
            break
    if enable:
        app.status_label.set_text(
            app.tr("Association activée") + f" ({ext})"
        )
    else:
        app.status_label.set_text(
            app.tr("Association désactivée") + f" ({ext})"
        )


def toggle_format_association(app, menuitem, ext):
    if not getattr(app, "_building_assoc_menu", False):
        app.set_format_association(ext, menuitem.get_active())


def associate_all_formats(app, *args):
    all_associated = all(
        app.is_format_associated(ext)
        for ext, _mimes in ASSOCIABLE_FORMATS
    )
    new_state = not all_associated
    for ext, _mimes in ASSOCIABLE_FORMATS:
        app.set_format_association(ext, new_state)
    if new_state:
        app.status_label.set_text(
            app.tr("Association activée") + " (tous)"
        )
    else:
        app.status_label.set_text(
            app.tr("Association désactivée") + " (tous)"
        )

