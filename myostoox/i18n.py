# -*- coding: utf-8 -*-
"""Internationalisation pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers/constantes du module principal sont injectés par bind(globals()).
"""

import os
import json

STATE_FILE = None
LANGUAGES = None
TRANSLATIONS = None
APP_NAME = None

_MAIN_NAMES = (
    "STATE_FILE",
    "LANGUAGES",
    "TRANSLATIONS",
    "APP_NAME",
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


def load_saved_language(app):
    try:
        if os.path.isfile(STATE_FILE):
            with open(STATE_FILE, "r", encoding="utf-8") as file:
                state = json.load(file)
            language = state.get("language") if isinstance(state, dict) else None
            if language in LANGUAGES:
                return language
    except Exception:
        pass
    return "English"


def tr(app, text):
    if app.language == "Français":
        return text
    table = getattr(app, "_tr_table", None)
    if table is None:
        table = TRANSLATIONS.get(app.language, {})
    return table.get(text, text)


def _load_tr_table(app, language):
    if language == "Français":
        app._tr_table = {}
        return
    table = TRANSLATIONS.get(language)
    if isinstance(table, dict):
        app._tr_table = table
    else:
        app._tr_table = {}


def set_language(app, language):
    if language not in LANGUAGES:
        return
    app.language = language
    try:
        app._load_tr_table(language)
    except Exception:
        app._tr_table = TRANSLATIONS.get(language, {}) or {}
    app.apply_language()
    app.save_state()


def apply_language(app):
    app.set_title(APP_NAME)
    try:
        app._fs_retranslate_controls()
    except Exception:
        pass
    try:
        app._fs_update_video_buttons()
    except Exception:
        pass
    if hasattr(app, "add_files_button"):
        app.add_files_button.set_tooltip_text(app.tr("Ajout des fichiers"))
    if hasattr(app, "record_button"):
        if getattr(app, "_recording", False):
            app.record_button.set_tooltip_text(app.tr("Arrêter l'enregistrement"))
        else:
            app.record_button.set_tooltip_text(app.tr("Enregistrement"))
    if hasattr(app, "previous_button"):
        app.previous_button.set_tooltip_text(app.tr("Morceau précédent"))
    if hasattr(app, "play_button"):
        app.play_button.set_tooltip_text(app.tr("Lecture / Pause"))
    if hasattr(app, "stop_button"):
        app.stop_button.set_tooltip_text(app.tr("Stop"))
    if hasattr(app, "next_button"):
        app.next_button.set_tooltip_text(app.tr("Morceau suivant"))
    if hasattr(app, "shuffle_button"):
        app.shuffle_button.set_tooltip_text(
            app.tr(
                "Lecture aléatoire activée"
                if app.shuffle_mode
                else "Lecture aléatoire"
            )
        )
    if hasattr(app, "repeat_button"):
        if app.repeat_track_path:
            app.repeat_button.set_tooltip_text(app.tr("Répétition du morceau sélectionné activée"))
        elif app.repeat_mode:
            app.repeat_button.set_tooltip_text(app.tr("Répétition de la playlist activée"))
        else:
            app.repeat_button.set_tooltip_text(app.tr("Répéter la playlist"))
    if hasattr(app, "bluetooth_button"):
        app.bluetooth_button.set_tooltip_text(
            app.tr("Bluetooth")
            + " — "
            + app.tr("Ouvrir les réglages Bluetooth du système")
        )
    if hasattr(app, "search_entry"):
        app.search_entry.set_placeholder_text(app.tr("Rechercher un titre, un artiste, un album…"))
    if hasattr(app, "bottom_title") and app.current_path is None:
        app.bottom_title.set_text(app.tr("Aucun morceau sélectionné"))
    if hasattr(app, "status_label"):
        app.status_label.set_text(app.tr("Prêt"))
    if hasattr(app, "tree"):
        titles = ["Titre", "Artiste", "Album", "Durée"]
        for column, title in zip(app.tree.get_columns(), titles):
            column.set_title(app.tr(title))
    try:
        app._update_undecorated_move_hint()
    except Exception:
        pass
