# -*- coding: utf-8 -*-
"""Dialogues de Myostoox : fenêtres de réglages, gestionnaires de listes,
sélecteurs de fichiers, boîtes de confirmation et « À propos ».

Construction des dialogues uniquement. Les actions restent sur l'objet
fenêtre : chaque fonction reçoit l'instance de Myostoox en premier argument
(`app`), exactement comme dans menus.py.

Les constantes et fonctions utilitaires définies dans le module principal
(APP_NAME, EQ_BANDS, is_stream, format_time, ...) sont injectées par
bind(globals()) au chargement du main : cela évite un import circulaire et
garantit que ce module utilise les mêmes objets que le main.
"""

import os
import sys
import time
import threading
import subprocess

import gi
for _ns, _ver in (
    ("Gtk", "3.0"), ("Gdk", "3.0"), ("Gst", "1.0"), ("GdkPixbuf", "2.0"),
):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk, GLib, Gst, GdkPixbuf, Pango
try:
    gi.require_version("GstPbutils", "1.0")
    from gi.repository import GstPbutils
except Exception:
    GstPbutils = None


APP_NAME = None
DEFAULT_SHORTCUTS = None
SHORTCUT_LABELS = None
WINDOW_PLACEMENTS = None
PLAYBACK_RATES = None
SLEEP_PRESETS_MIN = None
CROSSFADE_MAX_S = None
SPECTRUM_SYNC_OFFSET_MIN_MS = None
SPECTRUM_SYNC_OFFSET_MAX_MS = None
EQ_BANDS = None
EQ_FREQS = None
EQ_MIN_DB = None
EQ_MAX_DB = None
AUDIO_EXTENSIONS = None
VIDEO_EXTENSIONS = None
is_stream = None
is_cdda = None
is_special_source = None
path_to_uri = None
is_video_file = None
is_pure_audio_file = None
format_time = None
format_video_resolution = None
format_video_fps = None

_MAIN_NAMES = (
    "APP_NAME",
    "DEFAULT_SHORTCUTS",
    "SHORTCUT_LABELS",
    "WINDOW_PLACEMENTS",
    "PLAYBACK_RATES",
    "SLEEP_PRESETS_MIN",
    "CROSSFADE_MAX_S",
    "SPECTRUM_SYNC_OFFSET_MIN_MS",
    "SPECTRUM_SYNC_OFFSET_MAX_MS",
    "EQ_BANDS",
    "EQ_FREQS",
    "EQ_MIN_DB",
    "EQ_MAX_DB",
    "AUDIO_EXTENSIONS",
    "VIDEO_EXTENSIONS",
    "is_stream",
    "is_cdda",
    "is_special_source",
    "path_to_uri",
    "is_video_file",
    "is_pure_audio_file",
    "format_time",
    "format_video_resolution",
    "format_video_fps",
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


# Habillage commun des dialogues
def _translate_dialog_action_buttons(app, dialog):
    if dialog is None: return
    def _norm(text):
        return (text or "").replace("_", "").strip().casefold()
    known = {
        "ok": app.tr("Valider"),
        "OK": app.tr("Valider"),
        "gtk-ok": app.tr("Valider"),
        "validate": app.tr("Valider"),
        "valider": app.tr("Valider"),
        "apply": app.tr("Appliquer"),
        "appliquer": app.tr("Appliquer"),
        "cancel": app.tr("Annuler"),
        "annuler": app.tr("Annuler"),
        "gtk-cancel": app.tr("Annuler"),
        "close": app.tr("Fermer"),
        "fermer": app.tr("Fermer"),
        "gtk-close": app.tr("Fermer"),
        "open": app.tr("Ouvrir"),
        "ouvrir": app.tr("Ouvrir"),
        "gtk-open": app.tr("Ouvrir"),
        "öffnen": app.tr("Ouvrir"),
        "abrir": app.tr("Ouvrir"),
        "apri": app.tr("Ouvrir"),
        "openen": app.tr("Ouvrir"),
        "otwórz": app.tr("Ouvrir"),
        "öppna": app.tr("Ouvrir"),
        "открыть": app.tr("Ouvrir"),
        "save": app.tr("Enregistrer"),
        "enregistrer": app.tr("Enregistrer"),
        "select": app.tr("Valider"),
        "sélectionner": app.tr("Valider"),
        "select color": app.tr("Valider"),
        "sélectionner la couleur": app.tr("Valider"),
        "select colour": app.tr("Valider"),
    }
    for msgid, our in (
        ("_OK", "Valider"),
        ("_Cancel", "Annuler"),
        ("_Close", "Fermer"),
        ("_Open", "Ouvrir"),
        ("_Save", "Enregistrer"),
        ("Select", "Valider"),
        ("_Select", "Valider"),
    ):
        try:
            native = GLib.dgettext("gtk30", msgid)
            if native:
                known[_norm(native)] = app.tr(our)
        except Exception: pass
    buttons = []
    def _walk(w):
        if isinstance(w, Gtk.Button):
            buttons.append(w)
        elif isinstance(w, Gtk.Container):
            for c in w.get_children():
                _walk(c)
    try: _walk(dialog)
    except Exception: pass
    try:
        area = dialog.get_action_area()
        if area is not None:
            _walk(area)
    except Exception: pass
    seen = set()
    for btn in buttons:
        if id(btn) in seen: continue
        seen.add(id(btn))
        try:
            lab = btn.get_label()
        except Exception:
            lab = None
        if not lab: continue
        mapped = known.get(_norm(lab))
        if mapped:
            try: btn.set_label(mapped)
            except Exception: pass
        try:
            resp = dialog.get_response_for_widget(btn)
            nlab = _norm(lab)
            if resp == Gtk.ResponseType.OK:
                if nlab in (
                    "open", "ouvrir", "gtk-open", "öffnen", "abrir",
                    "apri", "openen", "otwórz", "öppna", "открыть",
                ) or nlab.startswith("open") or "ouvrir" in nlab:
                    btn.set_label(app.tr("Ouvrir"))
                elif nlab in (
                    "ok", "gtk-ok", "select", "select color", "select colour",
                    "sélectionner", "sélectionner la couleur", "valider",
                ):
                    btn.set_label(app.tr("Valider"))
                elif nlab in ("save", "enregistrer", "gtk-save"):
                    btn.set_label(app.tr("Enregistrer"))
            elif resp == Gtk.ResponseType.CANCEL:
                btn.set_label(app.tr("Annuler"))
            elif resp == Gtk.ResponseType.CLOSE:
                btn.set_label(app.tr("Fermer"))
            elif resp == Gtk.ResponseType.ACCEPT:
                if nlab in ("open", "ouvrir", "gtk-open") or "open" in nlab:
                    btn.set_label(app.tr("Ouvrir"))
        except Exception: pass


def _style_app_dialog(app, widget):
    if widget is None: return
    if getattr(widget, "_app_dialog_chrome", False): return
    try: widget._app_dialog_chrome = True
    except Exception: pass
    try: widget.get_style_context().add_class("app-dialog")
    except Exception: pass
    try: widget.set_decorated(False)
    except Exception: pass
    try: widget.set_border_width(0)
    except Exception: pass
    title = ""
    try:
        title = widget.get_title() or ""
    except Exception:
        title = ""
    header = Gtk.EventBox()
    try: header.get_style_context().add_class("app-dialog-header")
    except Exception: pass
    header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    try:
        header_box.set_margin_start(app._ui_s(6))
        header_box.set_margin_end(app._ui_s(4))
        header_box.set_margin_top(app._ui_s(2))
        header_box.set_margin_bottom(app._ui_s(2))
    except Exception: pass
    header.add(header_box)
    title_lbl = Gtk.Label(label=title)
    title_lbl.set_xalign(0)
    title_lbl.set_hexpand(True)
    title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
    try: title_lbl.get_style_context().add_class("app-dialog-title")
    except Exception: pass
    header_box.pack_start(title_lbl, True, True, 0)
    close_btn = Gtk.Button(label="×")
    try: close_btn.get_style_context().add_class("app-dialog-close")
    except Exception: pass
    close_btn.set_relief(Gtk.ReliefStyle.NONE)
    close_btn.set_can_focus(False)
    try: close_btn.set_tooltip_text(app.tr("Fermer"))
    except Exception: pass
    def _close(_btn=None):
        try:
            if isinstance(widget, Gtk.Dialog):
                widget.response(Gtk.ResponseType.CLOSE)
                return
        except Exception: pass
        try: widget.destroy()
        except Exception: pass
    close_btn.connect("clicked", _close)
    header_box.pack_end(close_btn, False, False, 0)
    def _on_header_press(_w, event):
        try:
            if event.type != Gdk.EventType.BUTTON_PRESS: return False
            if int(getattr(event, "button", 0) or 0) not in (1, 2, 3): return False
            widget.begin_move_drag(
                int(event.button),
                int(event.x_root),
                int(event.y_root),
                int(event.time),
            )
            return True
        except Exception:
            return False
    try:
        header.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON1_MOTION_MASK
        )
        header.connect("button-press-event", _on_header_press)
    except Exception: pass
    try:
        if isinstance(widget, Gtk.Dialog):
            area = widget.get_content_area()
            if area is not None:
                try: area.get_style_context().add_class("app-dialog")
                except Exception: pass
                try: area.set_border_width(0)
                except Exception: pass
                area.pack_start(header, False, False, 0)
                area.reorder_child(header, 0)
                try:
                    for child in area.get_children():
                        if child is header: continue
                        try:
                            child.set_margin_start(app._ui_s(10))
                            child.set_margin_end(app._ui_s(10))
                            child.set_margin_top(app._ui_s(8))
                            child.set_margin_bottom(app._ui_s(8))
                        except Exception: pass
                except Exception: pass
            try:
                action = widget.get_action_area()
                if action is not None:
                    action.get_style_context().add_class("app-dialog")
                    try:
                        action.set_margin_start(app._ui_s(8))
                        action.set_margin_end(app._ui_s(8))
                        action.set_margin_bottom(app._ui_s(8))
                    except Exception: pass
            except Exception: pass
        else:
            child = None
            try:
                child = widget.get_child()
            except Exception:
                child = None
            if child is not None:
                try:
                    widget.remove(child)
                except Exception:
                    child = None
            shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            try: shell.get_style_context().add_class("app-dialog")
            except Exception: pass
            shell.pack_start(header, False, False, 0)
            if child is not None:
                body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
                try: body.get_style_context().add_class("app-dialog-body")
                except Exception: pass
                try:
                    body.set_border_width(0)
                    child.set_margin_start(app._ui_s(4))
                    child.set_margin_end(app._ui_s(4))
                    child.set_margin_bottom(app._ui_s(4))
                except Exception: pass
                body.pack_start(child, True, True, 0)
                shell.pack_start(body, True, True, 0)
            widget.add(shell)
    except Exception as exc:
        print("app dialog chrome:", exc, file=sys.stderr)
    try: header.show_all()
    except Exception: pass

# Gestion des Radios / TV / Bouquets

# Catégories suggérées (clé française, affichée via tr()).
# Une catégorie libre saisie par l'utilisateur est conservée telle quelle.
SUGGESTED_MEDIA_CATEGORIES = (
    "Infos",
    "Sport",
    "Météo",
    "Documentaires",
    "Musique",
    "Musique Jazz",
    "Musique Rock",
    "Culture",
    "Jeunesse",
    "Local",
)

# Codes pays ISO 3166-1 alpha-2. La clé est le code ; le nom affiché
# est la traduction de « Pays:XX ». Un code libre reste éditable.
SUGGESTED_COUNTRY_CODES = (
    "FR", "US", "GB", "DE", "ES", "IT", "BE", "CH", "CA", "BR",
    "PT", "NL", "PL", "SE", "JP", "CN", "KR", "RU", "AU", "MX",
)


def _canonical_category(app, text):
    text = (text or "").strip()
    if not text:
        return ""
    for key in SUGGESTED_MEDIA_CATEGORIES:
        if text == key or text == app.tr(key):
            return key
    return text


def _country_label(app, code):
    code = (code or "").strip().upper()
    if not code:
        return ""
    key = "Pays:" + code
    label = app.tr(key)
    if label == key:
        return code
    return code + " — " + label


def _canonical_country(app, text):
    text = (text or "").strip()
    if not text:
        return ""
    upper = text.upper()
    if upper in SUGGESTED_COUNTRY_CODES:
        return upper
    for code in SUGGESTED_COUNTRY_CODES:
        if text == _country_label(app, code) or text == app.tr("Pays:" + code):
            return code
    # Code libre : deux lettres si possible, sinon le texte saisi.
    compact = "".join(ch for ch in upper if ch.isalnum())
    if len(compact) == 2 and compact.isalpha():
        return compact
    return text


def _country_combo(app, current="", extra=()):
    combo = Gtk.ComboBoxText.new_with_entry()
    seen = set()
    for code in list(SUGGESTED_COUNTRY_CODES) + list(extra or []):
        code = (code or "").strip().upper()
        if not code or code in seen:
            continue
        seen.add(code)
        # id = code, pour éviter le gel du set_text qui matche une entrée.
        combo.append(code, _country_label(app, code))
    entry = combo.get_child()
    entry.set_hexpand(True)
    current = (current or "").strip().upper()
    if current:
        if not combo.set_active_id(current):
            entry.set_text(current)
    return combo


def _category_combo(app, current="", extra=()):
    combo = Gtk.ComboBoxText.new_with_entry()
    seen = set()
    for key in list(SUGGESTED_MEDIA_CATEGORIES) + list(extra or []):
        key = (key or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        combo.append_text(app.tr(key) if key in SUGGESTED_MEDIA_CATEGORIES else key)
    entry = combo.get_child()
    shown = ""
    if current:
        shown = (
            app.tr(current)
            if current in SUGGESTED_MEDIA_CATEGORIES
            else current
        )
    entry.set_text(shown)
    entry.set_hexpand(True)
    return combo


def _manage_media_list(app, title, items, save_fn, edit_fn, play_label):
    dialog = Gtk.Dialog(
        title=title,
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.set_default_size(app._ui_s(760), app._ui_s(440))
    dialog.add_button(app.tr("Fermer"), Gtk.ResponseType.CLOSE)
    app._style_app_dialog(dialog)
    area = dialog.get_content_area()
    area.set_border_width(12)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    area.pack_start(box, True, True, 0)

    filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    box.pack_start(filter_row, False, False, 0)
    filter_row.pack_start(
        Gtk.Label(label=app.tr("Catégorie :"), xalign=0), False, False, 0
    )
    filter_combo = Gtk.ComboBoxText()
    filter_combo.set_hexpand(True)
    filter_row.pack_start(filter_combo, True, True, 0)

    store = Gtk.ListStore(str, str, str, str)
    for item in items:
        store.append([
            item.get("name") or "",
            item.get("url") or "",
            item.get("category") or "",
            item.get("country") or "",
        ])

    def _known_categories():
        cats = []
        seen = set()
        for row in store:
            c = (row[2] or "").strip()
            if c and c not in seen:
                seen.add(c)
                cats.append(c)
        return cats

    def _refill_filter(keep=None):
        current = keep
        if current is None:
            current = filter_combo.get_active_id() or "all"
        filter_combo.remove_all()
        filter_combo.append("all", app.tr("Toutes"))
        has_plain = any(not (row[2] or "").strip() for row in store)
        if has_plain:
            filter_combo.append("__plain__", app.tr("Divers"))
        for c in sorted(_known_categories(), key=lambda x: app.tr(x).lower()):
            label = app.tr(c) if c in SUGGESTED_MEDIA_CATEGORIES else c
            filter_combo.append(c, label)
        if not filter_combo.set_active_id(current or "all"):
            filter_combo.set_active(0)

    filt = store.filter_new()

    def _visible(model, it, _data):
        wanted = filter_combo.get_active_id() or "all"
        if wanted in ("", "all"):
            return True
        cat = (model[it][2] or "").strip()
        if wanted == "__plain__":
            return not cat
        return cat == wanted

    filt.set_visible_func(_visible)
    filter_combo.connect("changed", lambda *a: filt.refilter())

    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    box.pack_start(scroll, True, True, 0)
    tree = Gtk.TreeView(model=filt)
    tree.set_headers_visible(True)
    renderer = Gtk.CellRendererText()
    col = Gtk.TreeViewColumn(app.tr("Nom"), renderer, text=0)
    col.set_expand(True)
    tree.append_column(col)
    renderer = Gtk.CellRendererText()
    col = Gtk.TreeViewColumn(app.tr("Catégorie"), renderer)
    col.set_expand(False)
    col.set_min_width(app._ui_s(120))

    def _cat_cell(_col, cell, model, it, _data):
        raw = (model[it][2] or "").strip()
        if not raw:
            cell.set_property("text", "")
        elif raw in SUGGESTED_MEDIA_CATEGORIES:
            cell.set_property("text", app.tr(raw))
        else:
            cell.set_property("text", raw)

    col.set_cell_data_func(renderer, _cat_cell)
    tree.append_column(col)
    renderer = Gtk.CellRendererText()
    col = Gtk.TreeViewColumn(app.tr("Pays"), renderer, text=3)
    col.set_expand(False)
    col.set_min_width(app._ui_s(56))
    tree.append_column(col)
    renderer = Gtk.CellRendererText()
    col = Gtk.TreeViewColumn(app.tr("URL"), renderer, text=1)
    col.set_expand(True)
    tree.append_column(col)
    scroll.add(tree)

    def _sync():
        rebuilt = []
        for row in store:
            entry = {"name": row[0], "url": row[1]}
            cat = (row[2] or "").strip()
            if cat:
                entry["category"] = cat
            country = (row[3] or "").strip().upper()
            if country:
                entry["country"] = country
            rebuilt.append(entry)
        save_fn(rebuilt)
        _refill_filter()

    def on_add(*a):
        result = edit_fn(parent=dialog)
        if not result or not result[0] or not result[1]:
            return
        name, url, cat, country = result
        store.append([name, url, cat, country])
        _sync()

    def on_edit(*a):
        fit = tree.get_selection().get_selected()[1]
        if fit is None:
            return
        cit = filt.convert_iter_to_child_iter(fit)
        old_name = store[cit][0]
        old_url = store[cit][1]
        old_cat = store[cit][2]
        old_country = store[cit][3]
        result = edit_fn(old_name, old_url, old_cat, old_country, parent=dialog)
        if not result or not result[0] or not result[1]:
            return
        name, url, cat, country = result
        store[cit][0] = name
        store[cit][1] = url
        store[cit][2] = cat
        store[cit][3] = country
        _sync()

    def on_remove(*a):
        fit = tree.get_selection().get_selected()[1]
        if fit is None:
            return
        cit = filt.convert_iter_to_child_iter(fit)
        store.remove(cit)
        _sync()

    def on_move(delta):
        fit = tree.get_selection().get_selected()[1]
        if fit is None:
            return
        cit = filt.convert_iter_to_child_iter(fit)
        path = store.get_path(cit)
        idx = path.get_indices()[0]
        # Déplacer parmi les lignes visibles du filtre courant.
        visible = []
        it = filt.get_iter_first()
        while it is not None:
            visible.append(filt.convert_iter_to_child_iter(it))
            it = filt.iter_next(it)
        pos = None
        for i, vit in enumerate(visible):
            if store.get_path(vit).get_indices()[0] == idx:
                pos = i
                break
        if pos is None:
            return
        new_pos = pos + delta
        if new_pos < 0 or new_pos >= len(visible):
            return
        other = visible[new_pos]
        store.swap(cit, other)
        tree.get_selection().select_iter(filt.convert_child_iter_to_iter(cit))
        tree.scroll_to_cell(filt.get_path(filt.convert_child_iter_to_iter(cit)), None, False, 0, 0)
        _sync()

    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    box.pack_start(btn_row, False, False, 0)
    btn_left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_row.pack_start(btn_left, False, False, 0)
    btn_up = Gtk.Button(label="▲")
    btn_up.set_tooltip_text(app.tr("Monter"))
    btn_up.connect("clicked", lambda *a: on_move(-1))
    btn_left.pack_start(btn_up, False, False, 0)
    btn_down = Gtk.Button(label="▼")
    btn_down.set_tooltip_text(app.tr("Descendre"))
    btn_down.connect("clicked", lambda *a: on_move(1))
    btn_left.pack_start(btn_down, False, False, 0)
    btn_right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_right.set_halign(Gtk.Align.END)
    btn_row.pack_end(btn_right, False, False, 0)
    btn_add = Gtk.Button(label=app.tr("Ajouter"))
    btn_add.connect("clicked", on_add)
    btn_right.pack_start(btn_add, False, False, 0)
    btn_edit = Gtk.Button(label=app.tr("Modifier"))
    btn_edit.connect("clicked", on_edit)
    btn_right.pack_start(btn_edit, False, False, 0)
    btn_remove = Gtk.Button(label=app.tr("Supprimer"))
    btn_remove.connect("clicked", on_remove)
    btn_right.pack_start(btn_remove, False, False, 0)

    _refill_filter("all")
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def manage_radios(app, *args):
    def _save(items):
        app.radios = items
        app.save_radios()

    def _edit(name="", url="", category="", country="", parent=None):
        return app._radio_edit_dialog(name, url, category, country, parent)

    _manage_media_list(
        app,
        app.tr("Gérer les radios"),
        app.radios,
        _save,
        _edit,
        app.tr("Radios"),
    )


def _radio_edit_dialog(app, name="", url="", category="", country="", parent=None):
    return _media_edit_dialog(app, app.tr("Radio"), name, url, category, country, parent)


def manage_tvs(app, *args):
    def _save(items):
        app.tvs = items
        app.save_tvs()

    def _edit(name="", url="", category="", country="", parent=None):
        return app._tv_edit_dialog(name, url, category, country, parent)

    _manage_media_list(
        app,
        app.tr("Gérer la TV"),
        app.tvs,
        _save,
        _edit,
        app.tr("TV"),
    )


def _tv_edit_dialog(app, name="", url="", category="", country="", parent=None):
    return _media_edit_dialog(app, app.tr("TV"), name, url, category, country, parent)


def _media_edit_dialog(app, title, name="", url="", category="", country="", parent=None):
    d = Gtk.Dialog(
        title=title,
        parent=parent or app,
        flags=Gtk.DialogFlags.MODAL,
    )
    d.set_default_size(app._ui_s(480), app._ui_s(280))
    d.add_button(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL)
    d.add_button(app.tr("Valider"), Gtk.ResponseType.OK)
    d.set_default_response(Gtk.ResponseType.OK)
    try:
        app._style_app_dialog(d)
    except Exception:
        pass
    area = d.get_content_area()
    area.set_border_width(12)
    grid = Gtk.Grid()
    grid.set_row_spacing(8)
    grid.set_column_spacing(10)
    area.pack_start(grid, True, True, 0)
    grid.attach(Gtk.Label(label=app.tr("Nom :"), xalign=1), 0, 0, 1, 1)
    entry_name = Gtk.Entry()
    entry_name.set_text(name)
    entry_name.set_hexpand(True)
    grid.attach(entry_name, 1, 0, 1, 1)
    grid.attach(Gtk.Label(label=app.tr("URL :"), xalign=1), 0, 1, 1, 1)
    entry_url = Gtk.Entry()
    entry_url.set_text(url)
    entry_url.set_hexpand(True)
    grid.attach(entry_url, 1, 1, 1, 1)
    grid.attach(Gtk.Label(label=app.tr("Catégorie :"), xalign=1), 0, 2, 1, 1)
    extra = []
    try:
        for seq in (getattr(app, "radios", None) or [], getattr(app, "tvs", None) or []):
            for it in seq:
                c = str(it.get("category") or "").strip()
                if c:
                    extra.append(c)
    except Exception:
        pass
    combo = _category_combo(app, category, extra)
    grid.attach(combo, 1, 2, 1, 1)
    grid.attach(Gtk.Label(label=app.tr("Pays :"), xalign=1), 0, 3, 1, 1)
    extra_countries = []
    try:
        for seq in (getattr(app, "radios", None) or [], getattr(app, "tvs", None) or []):
            for it in seq:
                c = str(it.get("country") or "").strip().upper()
                if c:
                    extra_countries.append(c)
    except Exception:
        pass
    country_combo = _country_combo(app, country, extra_countries)
    grid.attach(country_combo, 1, 3, 1, 1)
    d.show_all()
    response = d.run()
    new_name = entry_name.get_text().strip()
    new_url = entry_url.get_text().strip()
    new_cat = _canonical_category(app, combo.get_child().get_text())
    new_country = _canonical_country(app, country_combo.get_child().get_text())
    d.destroy()
    if response == Gtk.ResponseType.OK and new_name and new_url:
        return new_name, new_url, new_cat, new_country
    return None, None, "", ""


def manage_bouquets(app, *args):
    dialog = Gtk.Dialog(
        title=app.tr("Gérer les bouquets"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.set_default_size(app._ui_s(560), app._ui_s(380))
    dialog.add_button(app.tr("Fermer"), Gtk.ResponseType.CLOSE)
    app._style_app_dialog(dialog)
    area = dialog.get_content_area()
    area.set_border_width(12)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    area.pack_start(box, True, True, 0)
    store = Gtk.ListStore(str, str)
    for bouquet in app.bouquets:
        store.append([bouquet["name"], bouquet["url"]])
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    box.pack_start(scroll, True, True, 0)
    tree = Gtk.TreeView(model=store)
    tree.set_headers_visible(True)
    renderer = Gtk.CellRendererText()
    col = Gtk.TreeViewColumn(app.tr("Nom"), renderer, text=0)
    col.set_expand(True)
    tree.append_column(col)
    renderer = Gtk.CellRendererText()
    col = Gtk.TreeViewColumn(app.tr("URL"), renderer, text=1)
    col.set_expand(True)
    tree.append_column(col)
    scroll.add(tree)
    def _sync_bouquets_from_store():
        app.bouquets = [
            {"name": row[0], "url": row[1]} for row in store
        ]
        app.save_bouquets()
    def on_add(*a):
        name, url = app._bouquet_edit_dialog()
        if name and url:
            store.append([name, url])
            _sync_bouquets_from_store()
    def on_edit(*a):
        model, it = tree.get_selection().get_selected()
        if it is None: return
        old_name = model[it][0]
        old_url = model[it][1]
        name, url = app._bouquet_edit_dialog(old_name, old_url)
        if name and url:
            model[it][0] = name
            model[it][1] = url
            _sync_bouquets_from_store()
    def on_remove(*a):
        model, it = tree.get_selection().get_selected()
        if it is None: return
        model.remove(it)
        _sync_bouquets_from_store()
    def on_move(delta):
        model, it = tree.get_selection().get_selected()
        if it is None: return
        path = model.get_path(it)
        idx = path.get_indices()[0]
        new_idx = idx + delta
        n = len(model)
        if new_idx < 0 or new_idx >= n: return
        other = model.get_iter(Gtk.TreePath.new_from_indices([new_idx]))
        model.swap(it, other)
        tree.get_selection().select_iter(it)
        tree.scroll_to_cell(model.get_path(it), None, False, 0, 0)
        _sync_bouquets_from_store()
    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    box.pack_start(btn_row, False, False, 0)
    btn_left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_row.pack_start(btn_left, False, False, 0)
    btn_up = Gtk.Button(label="▲")
    btn_up.set_tooltip_text(app.tr("Monter"))
    btn_up.connect("clicked", lambda *a: on_move(-1))
    btn_left.pack_start(btn_up, False, False, 0)
    btn_down = Gtk.Button(label="▼")
    btn_down.set_tooltip_text(app.tr("Descendre"))
    btn_down.connect("clicked", lambda *a: on_move(1))
    btn_left.pack_start(btn_down, False, False, 0)
    btn_right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_right.set_halign(Gtk.Align.END)
    btn_row.pack_end(btn_right, False, False, 0)
    btn_add = Gtk.Button(label=app.tr("Ajouter"))
    btn_add.connect("clicked", on_add)
    btn_right.pack_start(btn_add, False, False, 0)
    btn_edit = Gtk.Button(label=app.tr("Modifier"))
    btn_edit.connect("clicked", on_edit)
    btn_right.pack_start(btn_edit, False, False, 0)
    btn_remove = Gtk.Button(label=app.tr("Supprimer"))
    btn_remove.connect("clicked", on_remove)
    btn_right.pack_start(btn_remove, False, False, 0)
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def _bouquet_edit_dialog(app, name="", url=""):
    d = Gtk.Dialog(
        title=app.tr("Bouquet"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    d.set_default_size(app._ui_s(480), app._ui_s(160))
    d.add_button(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL)
    d.add_button(app.tr("Valider"), Gtk.ResponseType.OK)
    d.set_default_response(Gtk.ResponseType.OK)
    area = d.get_content_area()
    area.set_border_width(12)
    grid = Gtk.Grid()
    grid.set_row_spacing(8)
    grid.set_column_spacing(10)
    area.pack_start(grid, True, True, 0)
    grid.attach(Gtk.Label(label=app.tr("Nom :"), xalign=1), 0, 0, 1, 1)
    entry_name = Gtk.Entry()
    entry_name.set_text(name)
    entry_name.set_hexpand(True)
    grid.attach(entry_name, 1, 0, 1, 1)
    grid.attach(
        Gtk.Label(label=app.tr("URL de la playlist (m3u)") + " :", xalign=1),
        0, 1, 1, 1,
    )
    entry_url = Gtk.Entry()
    entry_url.set_text(url)
    entry_url.set_hexpand(True)
    entry_url.set_placeholder_text(
        "https://www.my-tv-playlist.test/playlist.m3u"
    )
    grid.attach(entry_url, 1, 1, 1, 1)
    d.show_all()
    response = d.run()
    new_name = entry_name.get_text().strip()
    new_url = entry_url.get_text().strip()
    d.destroy()
    if response == Gtk.ResponseType.OK and new_name and new_url: return new_name, new_url
    return None, None

# Fenêtre, reprise de lecture, ajout de médias, enregistrement, flux
def show_window_placement_dialog(app, *args):
    dialog = Gtk.Dialog(
        title=app.tr("Placement"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.add_button(app.tr("Annuler"), Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("OK"), Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    try:
        dialog.set_default_size(app._ui_s(360), app._ui_s(280))
    except Exception:
        pass
    try:
        app._style_app_dialog(dialog)
    except Exception:
        pass
    area = dialog.get_content_area()
    area.set_spacing(10)
    try:
        area.set_margin_start(14)
        area.set_margin_end(14)
        area.set_margin_top(12)
        area.set_margin_bottom(8)
    except Exception:
        area.set_border_width(12)
    info = Gtk.Label(
        label=app.tr(
            "Position de la fenêtre au lancement de l'application."
        ),
        xalign=0,
    )
    info.set_line_wrap(True)
    try:
        info.get_style_context().add_class("status")
    except Exception:
        pass
    area.pack_start(info, False, False, 0)
    grid = Gtk.Grid()
    grid.set_row_spacing(8)
    grid.set_column_spacing(8)
    grid.set_halign(Gtk.Align.CENTER)
    area.pack_start(grid, True, True, 8)
    current = str(getattr(app, "window_placement", "center") or "center")
    if current not in WINDOW_PLACEMENTS:
        current = "center"
    group = None
    radios = {}
    layout = (
        (("top-left", "Haut-gauche"), ("top-right", "Haut-droit")),
        (("center", "Centre"),),
        (("bottom-left", "Bas-gauche"), ("bottom-right", "Bas-droit")),
    )
    for row_i, row in enumerate(layout):
        for col_i, (key, label_key) in enumerate(row):
            item = Gtk.RadioButton.new_with_label_from_widget(
                group, app.tr(label_key)
            )
            if group is None:
                group = item
            item.set_active(key == current)
            radios[key] = item
            if key == "center":
                grid.attach(item, 0, row_i, 2, 1)
                item.set_halign(Gtk.Align.CENTER)
            else:
                grid.attach(item, col_i, row_i, 1, 1)
    sketch = Gtk.DrawingArea()
    sketch.set_size_request(app._ui_s(220), app._ui_s(130))

    def _draw_sketch(widget, cr):
        alloc = widget.get_allocation()
        w, h = alloc.width, alloc.height
        cr.set_source_rgb(0.15, 0.15, 0.18)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        pad = 10
        cr.set_source_rgb(0.35, 0.38, 0.45)
        cr.set_line_width(2)
        cr.rectangle(pad, pad, w - 2 * pad, h - 2 * pad)
        cr.stroke()
        sel = "center"
        for k, r in radios.items():
            if r.get_active():
                sel = k
                break
        bw, bh = (w - 2 * pad) * 0.32, (h - 2 * pad) * 0.28
        m = 8
        if sel == "top-left":
            bx, by = pad + m, pad + m
        elif sel == "top-right":
            bx, by = w - pad - m - bw, pad + m
        elif sel == "bottom-left":
            bx, by = pad + m, h - pad - m - bh
        elif sel == "bottom-right":
            bx, by = w - pad - m - bw, h - pad - m - bh
        else:
            bx, by = (w - bw) / 2, (h - bh) / 2
        cr.set_source_rgba(0.31, 0.71, 0.94, 0.85)
        cr.rectangle(bx, by, bw, bh)
        cr.fill()
        return False

    sketch.connect("draw", _draw_sketch)
    for r in radios.values():
        r.connect("toggled", lambda *a: sketch.queue_draw())
    area.pack_start(sketch, False, False, 4)
    dialog.show_all()
    resp = dialog.run()
    if resp == Gtk.ResponseType.OK:
        chosen = "center"
        for k, r in radios.items():
            if r.get_active():
                chosen = k
                break
        app.window_placement = chosen
        try:
            app.save_state()
        except Exception:
            pass
        try:
            app._apply_window_placement(chosen)
        except Exception:
            pass
        try:
            app.status_label.set_text(
                app.tr("Placement") + " : " + app.tr(
                    {
                        "center": "Centre",
                        "top-left": "Haut-gauche",
                        "top-right": "Haut-droit",
                        "bottom-left": "Bas-gauche",
                        "bottom-right": "Bas-droit",
                    }.get(chosen, "Centre")
                )
            )
        except Exception:
            pass
    dialog.destroy()


def _resume_ask(app, path, pos):
    """Dialogue Reprendre / Recommencer. True = reprendre."""
    try:
        dlg = Gtk.MessageDialog(
            transient_for=app,
            flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text=app.tr("Reprendre la lecture ?"),
        )
        try:
            dlg.format_secondary_text(
                app.tr("Reprendre à %s ?") % format_time(pos)
            )
        except Exception:
            pass
        dlg.add_button(app.tr("Recommencer"), Gtk.ResponseType.REJECT)
        dlg.add_button(app.tr("Reprendre"), Gtk.ResponseType.ACCEPT)
        dlg.set_default_response(Gtk.ResponseType.ACCEPT)
        try:
            app._style_app_dialog(dlg)
        except Exception:
            pass
        resp = dlg.run()
        dlg.destroy()
        return resp == Gtk.ResponseType.ACCEPT
    except Exception as e:
        print("resume ask:", e, file=sys.stderr)
        return False


def _add_files_dialog(app, *args):
    dialog = Gtk.FileChooserDialog(
        title=app.tr("Ajouter des fichiers"),
        parent=app,
        action=Gtk.FileChooserAction.OPEN,
    )
    dialog.add_button(app.tr("Annuler"), Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("Ouvrir"), Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.set_select_multiple(True)
    try: dialog.set_local_only(False)
    except Exception: pass
    try:
        filt_media = Gtk.FileFilter()
        filt_media.set_name(app.tr("Fichiers multimédias"))
        for ext in sorted(AUDIO_EXTENSIONS | VIDEO_EXTENSIONS):
            filt_media.add_pattern("*" + ext)
            filt_media.add_pattern("*" + ext.upper())
        dialog.add_filter(filt_media)
        filt_all = Gtk.FileFilter()
        filt_all.set_name(app.tr("Tous les fichiers"))
        filt_all.add_pattern("*")
        dialog.add_filter(filt_all)
        dialog.set_filter(filt_media)
    except Exception: pass
    try: app._translate_dialog_action_buttons(dialog)
    except Exception: pass
    paths = []
    try:
        if dialog.run() == Gtk.ResponseType.OK:
            paths = list(dialog.get_filenames() or [])
    finally:
        dialog.destroy()
    if paths:
        app._ingest_media_paths(paths)


def _add_folder_dialog(app, *args):
    dialog = Gtk.FileChooserDialog(
        title=app.tr("Ajouter un dossier"),
        parent=app,
        action=Gtk.FileChooserAction.SELECT_FOLDER,
    )
    dialog.add_button(app.tr("Annuler"), Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("Ouvrir"), Gtk.ResponseType.OK)
    dialog.set_default_response(Gtk.ResponseType.OK)
    try: app._translate_dialog_action_buttons(dialog)
    except Exception: pass
    folder = None
    try:
        if dialog.run() == Gtk.ResponseType.OK:
            folder = dialog.get_filename()
    finally:
        dialog.destroy()
    if folder:
        app.add_directory(folder)


def _prompt_save_recording(app, temp_path):
    from datetime import datetime
    default_name = "Audio_" + datetime.now().strftime("%H-%M_%d-%m-%Y") + ".mp3"
    dialog = Gtk.FileChooserDialog(
        title=app.tr("Enregistrer l'audio"),
        parent=app,
        action=Gtk.FileChooserAction.SAVE,
    )
    dialog.add_buttons(
        Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
        app.tr("Enregistrer"), Gtk.ResponseType.OK,
    )
    dialog.set_do_overwrite_confirmation(True)
    try: app._style_app_dialog(dialog)
    except Exception: pass
    try: app._translate_dialog_action_buttons(dialog)
    except Exception: pass
    try:
        downloads = GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_DOWNLOAD
        )
        if downloads:
            dialog.set_current_folder(downloads)
        else:
            dialog.set_current_folder(os.path.expanduser("~/Downloads"))
    except Exception:
        try:
            fr = os.path.expanduser("~/Téléchargements")
            if os.path.isdir(fr):
                dialog.set_current_folder(fr)
            else:
                dialog.set_current_folder(os.path.expanduser("~/Downloads"))
        except Exception:
            dialog.set_current_folder(os.path.expanduser("~"))
    filt = Gtk.FileFilter()
    filt.set_name("MP3 (*.mp3)")
    filt.add_pattern("*.mp3")
    dialog.add_filter(filt)
    dialog.set_current_name(default_name)
    dest = None
    try:
        if dialog.run() == Gtk.ResponseType.OK:
            dest = dialog.get_filename()
    finally:
        dialog.destroy()
    if not dest:
        try: os.unlink(temp_path)
        except Exception: pass
        try: app.status_label.set_text(app.tr("Enregistrement annulé"))
        except Exception: pass
        return
    if not dest.lower().endswith(".mp3"):
        dest = dest + ".mp3"
    try:
        import shutil
        shutil.move(temp_path, dest)
        try:
            app.status_label.set_text(
                app.tr("Enregistrement sauvegardé") + " — " + os.path.basename(dest)
            )
        except Exception: pass
    except Exception as exc:
        print("save recording:", exc, file=sys.stderr)
        try:
            import shutil
            shutil.copy2(temp_path, dest)
            os.unlink(temp_path)
            app.status_label.set_text(
                app.tr("Enregistrement sauvegardé") + " — " + os.path.basename(dest)
            )
        except Exception as exc2:
            print("save recording copy:", exc2, file=sys.stderr)
            try: app.status_label.set_text(app.tr("Impossible d'enregistrer l'audio."))
            except Exception: pass
            try:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
            except Exception: pass


def open_stream_url(app, *args):
    dialog = Gtk.Dialog(
        title=app.tr("Ouvrir une URL de flux"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL
    )
    dialog.set_default_size(app._ui_s(520), app._ui_s(120))
    dialog.add_button(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("Écouter"), Gtk.ResponseType.OK)
    try:
        app._style_app_dialog(dialog)
    except Exception:
        pass
    area = dialog.get_content_area()
    area.set_border_width(12)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    area.pack_start(box, True, True, 0)
    label = Gtk.Label(label=app.tr("Adresse du flux (http://, https://, mms://…)"))
    label.set_xalign(0)
    box.pack_start(label, False, False, 0)
    entry = Gtk.Entry()
    entry.set_placeholder_text("https://exemple.com/stream.mp3")
    entry.set_activates_default(True)
    box.pack_start(entry, False, False, 0)
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    response = dialog.run()
    url = entry.get_text().strip()
    dialog.destroy()
    if response != Gtk.ResponseType.OK or not url: return
    if not is_stream(url):
        error = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("URL non reconnue")
        )
        error.format_secondary_text(
            app.tr("L'adresse doit commencer par http://, https://, mms:// ou rtsp://")
        )
        try:
            app._style_app_dialog(error)
        except Exception:
            pass
        error.run()
        error.destroy()
        return
    app.add_file(url, save=True)
    app.play_file(url)
    app.status_label.set_text(app.tr("Flux démarré"))

# Raccourcis clavier et métadonnées
def show_keyboard_shortcuts(app, *args):
    dialog = Gtk.Dialog(
        title=app.tr("Raccourcis clavier"),
        parent=app,
        modal=True,
    )
    dialog.set_default_size(app._ui_s(520), app._ui_s(480))
    dialog.add_button(
        app.tr("Réinitialiser les raccourcis"), Gtk.ResponseType.REJECT
    )
    dialog.add_button(app.tr("Fermer"), Gtk.ResponseType.CLOSE)
    help_btn = dialog.add_button("?", Gtk.ResponseType.HELP)
    try: help_btn.set_tooltip_text(app.tr("Aide raccourcis"))
    except Exception: pass
    try:
        app._style_app_dialog(dialog)
    except Exception:
        pass
    area = dialog.get_content_area()
    area.set_border_width(12)
    hint = Gtk.Label(
        label=app.tr("Appuyez sur une touche…")
        + " — "
        + app.tr("Action")
    )
    hint.set_xalign(0)
    area.pack_start(hint, False, False, 4)
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    area.pack_start(scroll, True, True, 0)
    store = Gtk.ListStore(str, str, str)
    for action_id in DEFAULT_SHORTCUTS.keys():
        label = SHORTCUT_LABELS.get(action_id, action_id)
        key = app.shortcuts.get(action_id, DEFAULT_SHORTCUTS[action_id])
        store.append([action_id, app.tr(label), key])
    tree = Gtk.TreeView(model=store)
    tree.set_headers_visible(True)
    renderer = Gtk.CellRendererText()
    col = Gtk.TreeViewColumn(app.tr("Action"), renderer, text=1)
    col.set_expand(True)
    tree.append_column(col)
    renderer_key = Gtk.CellRendererText()
    col_key = Gtk.TreeViewColumn(app.tr("Touche"), renderer_key, text=2)
    col_key.set_min_width(120)
    tree.append_column(col_key)
    scroll.add(tree)
    capture = {"action": None, "iter": None}
    def on_row_activated(tv, path, column):
        it = store.get_iter(path)
        capture["action"] = store[it][0]
        capture["iter"] = it
        hint.set_markup(
            "<b>"
            + GLib.markup_escape_text(app.tr("Appuyez sur une touche…"))
            + "</b>  →  "
            + GLib.markup_escape_text(store[it][1])
        )
        dialog.present()
    tree.connect("row-activated", on_row_activated)
    def on_key(widget, event):
        if capture["action"] is None: return False
        key = Gdk.keyval_name(event.keyval)
        if key is None: return True
        if key in (
            "Control_L", "Control_R", "Shift_L", "Shift_R",
            "Alt_L", "Alt_R", "Meta_L", "Meta_R", "Super_L", "Super_R",
        ):
            return True
        binding = app._event_to_shortcut(event)
        if not binding: return True
        store[capture["iter"]][2] = binding
        app.shortcuts[capture["action"]] = binding
        capture["action"] = None
        capture["iter"] = None
        hint.set_text(app.tr("Raccourcis enregistrés"))
        try: app.save_state()
        except Exception: pass
        return True
    dialog.connect("key-press-event", on_key)
    dialog.show_all()
    while True:
        response = dialog.run()
        if response == Gtk.ResponseType.REJECT:
            app.shortcuts = dict(DEFAULT_SHORTCUTS)
            store.clear()
            for action_id in DEFAULT_SHORTCUTS.keys():
                label = SHORTCUT_LABELS.get(action_id, action_id)
                store.append([
                    action_id,
                    app.tr(label),
                    DEFAULT_SHORTCUTS[action_id],
                ])
            try: app.save_state()
            except Exception: pass
            hint.set_text(app.tr("Raccourcis enregistrés"))
            continue
        if response == Gtk.ResponseType.HELP:
            try:
                hint.set_markup(
                    "<i>"
                    + GLib.markup_escape_text(
                        app.tr("Appuyez sur une touche…")
                    )
                    + "</i> — "
                    + GLib.markup_escape_text(
                        app.tr("Réinitialiser les raccourcis")
                    )
                )
            except Exception: pass
            continue
        break
    dialog.destroy()


def show_metadata(app, filename):
    title, artist, album, year, duration, cover, technical = \
        app.get_metadata(filename, load_cover=False)
    dialog = Gtk.Dialog(
        title=app.tr("Informations — ") + (
            os.path.basename(filename)
            if not (is_cdda(filename) or is_stream(filename))
            else filename
        ),
        parent=app,
        flags=Gtk.DialogFlags.MODAL
    )
    dialog.set_default_size(app._ui_s(650), app._ui_s(500))
    dialog.add_button(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("Enregistrer"), Gtk.ResponseType.OK)
    try:
        app._style_app_dialog(dialog)
    except Exception:
        pass
    area = dialog.get_content_area()
    area.set_border_width(15)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    area.pack_start(box, True, True, 0)
    frame = Gtk.Frame(label=app.tr("Informations éditables"))
    box.pack_start(frame, False, False, 0)
    grid = Gtk.Grid()
    grid.set_border_width(10)
    grid.set_row_spacing(8)
    grid.set_column_spacing(12)
    frame.add(grid)
    entries = {}
    fields = [
        ("Titre", title),
        ("Artiste", artist),
        ("Album", album),
        (app.tr("Année"), year),
    ]
    for row, (label_text, value) in enumerate(fields):
        label = Gtk.Label(label=app.tr(label_text) + " :")
        label.set_xalign(1)
        entry = Gtk.Entry()
        entry.set_text(value or "")
        entry.set_hexpand(True)
        grid.attach(label, 0, row, 1, 1)
        grid.attach(entry, 1, row, 1, 1)
        entries[label_text] = entry
    tech_frame = Gtk.Frame(label=app.tr("Informations techniques"))
    box.pack_start(tech_frame, False, False, 0)
    tech = Gtk.Grid()
    tech.set_border_width(10)
    tech.set_row_spacing(5)
    tech.set_column_spacing(15)
    tech_frame.add(tech)
    rows = [
        ("Format", technical.get("format") or "—"),
        ("Durée", format_time(duration) if duration > 0 else "—"),
        ("Fréquence", technical.get("sample_rate") or "—"),
        ("Canaux", technical.get("channels") or "—"),
        ("Débit", technical.get("bitrate") or "—"),
        ("Profondeur", technical.get("bits") or "—"),
    ]
    for row, (key, value) in enumerate(rows):
        l1 = Gtk.Label(label=app.tr(key) + " :")
        l1.set_xalign(1)
        l2 = Gtk.Label(label=value or "—")
        l2.set_xalign(0)
        tech.attach(l1, 0, row, 1, 1)
        tech.attach(l2, 1, row, 1, 1)
    video_widgets = []
    res_label = fps_label = None
    try:
        probe_ok = (
            GstPbutils is not None
            and not is_special_source(filename)
            and is_video_file(filename)
            and os.path.isfile(filename)
        )
    except Exception:
        probe_ok = False
    if probe_ok:
        base_row = len(rows)
        lines = []
        for offset, key in enumerate(("Résolution", "Fréquence d'images")):
            l1 = Gtk.Label(label=app.tr(key) + " :")
            l1.set_xalign(1)
            l2 = Gtk.Label(label="…")
            l2.set_xalign(0)
            tech.attach(l1, 0, base_row + offset, 1, 1)
            tech.attach(l2, 1, base_row + offset, 1, 1)
            video_widgets.extend([l1, l2])
            lines.append(l2)
        res_label, fps_label = lines
    file_label = Gtk.Label(
        label=app.tr("Fichier : ") + (
            os.path.basename(filename)
            if not (is_cdda(filename) or is_stream(filename))
            else filename
        )
    )
    file_label.set_xalign(0)
    file_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    box.pack_start(file_label, False, False, 0)
    path_label = Gtk.Label(label=app.tr("Chemin : ") + filename)
    path_label.set_xalign(0)
    path_label.set_selectable(True)
    path_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    path_label.get_style_context().add_class("status")
    box.pack_start(path_label, False, False, 0)
    dialog.show_all()
    if res_label is not None:
        alive = {"ok": True}
        def _mark_dead(*_a):
            alive["ok"] = False
        try: dialog.connect("destroy", _mark_dead)
        except Exception: pass
        def _apply_video_info(info):
            if not alive.get("ok"): return False
            try:
                if not info:
                    for w in video_widgets:
                        try: w.hide()
                        except Exception: pass
                    return False
                res_label.set_text(
                    format_video_resolution(
                        info.get("width"), info.get("height")
                    )
                )
                res_fps = format_video_fps(info.get("fps"))
                fps_label.set_text(
                    res_fps if res_fps else app.tr("Variable")
                )
            except Exception as exc:
                print("apply video info:", exc, file=sys.stderr)
            return False
        def _video_worker():
            try:
                info = app._probe_video_info(filename)
            except Exception:
                info = None
            try: GLib.idle_add(_apply_video_info, info)
            except Exception: pass
        try:
            threading.Thread(
                target=_video_worker,
                daemon=True,
                name="myostoox-probe-video",
            ).start()
        except Exception as exc:
            print("probe video thread:", exc, file=sys.stderr)
    response = dialog.run()
    if response == Gtk.ResponseType.OK and not (is_cdda(filename) or is_stream(filename)):
        new_title = entries["Titre"].get_text().strip()
        new_artist = entries["Artiste"].get_text().strip()
        new_album = entries["Album"].get_text().strip()
        new_year = entries[app.tr("Année")].get_text().strip()
        try:
            app.save_metadata(filename, new_title, new_artist, new_album, new_year)
            app.refresh_file(filename)
            app.update_information(filename)
            app.status_label.set_text(app.tr("Informations enregistrées"))
        except Exception as e:
            error = Gtk.MessageDialog(
                parent=app,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.OK,
                text=app.tr("Impossible d'enregistrer les métadonnées.")
            )
            error.format_secondary_text(str(e))
            try:
                app._style_app_dialog(error)
            except Exception:
                pass
            error.run()
            error.destroy()
    dialog.destroy()

# Audio et vidéo
def show_sound_settings(app, *args):
    if getattr(app, "sound_settings_window", None) is not None:
        try:
            app.sound_settings_window.present()
        except Exception:
            pass
        return
    win = Gtk.Window(title=app.tr("Réglages son"))
    win.set_transient_for(app)
    win.set_default_size(app._ui_s(420), app._ui_s(260))
    win.set_resizable(False)
    win.set_border_width(14)
    app.sound_settings_window = win

    def _on_destroy(*_a):
        app.sound_settings_window = None
        try:
            app.save_state()
        except Exception:
            pass

    win.connect("destroy", _on_destroy)
    main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    win.add(main)

    mono_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    mono_lbl = Gtk.Label(label=app.tr("Mono"), xalign=0)
    mono_lbl.set_hexpand(True)
    mono_row.pack_start(mono_lbl, True, True, 0)
    mono_sw = Gtk.Switch()
    mono_sw.set_active(bool(getattr(app, "audio_mono", False)))
    mono_sw.set_halign(Gtk.Align.END)
    mono_sw.set_valign(Gtk.Align.CENTER)

    def _on_mono(sw, _gparam):
        app.audio_mono = bool(sw.get_active())
        try:
    
            app.rebuild_audio_filter(force=True, restart=True)
        except Exception as e:
            print("mono rebuild:", e, file=sys.stderr)
        try:
            app.status_label.set_text(
                app.tr("Mono activé")
                if app.audio_mono
                else app.tr("Mono désactivé")
            )
        except Exception:
            pass

    mono_sw.connect("notify::active", _on_mono)
    mono_row.pack_start(mono_sw, False, False, 0)
    main.pack_start(mono_row, False, False, 0)

    dm_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    dm_lbl = Gtk.Label(label=app.tr("Downmix (multi-canaux → stéréo)"), xalign=0)
    dm_lbl.set_hexpand(True)
    dm_row.pack_start(dm_lbl, True, True, 0)
    dm_sw = Gtk.Switch()
    dm_sw.set_active(bool(getattr(app, "audio_downmix", False)))
    dm_sw.set_halign(Gtk.Align.END)
    dm_sw.set_valign(Gtk.Align.CENTER)

    def _on_downmix(sw, _gparam):
        app.audio_downmix = bool(sw.get_active())
        try:
            app.rebuild_audio_filter(force=True, restart=True)
        except Exception as e:
            print("downmix rebuild:", e, file=sys.stderr)
        try:
            app.status_label.set_text(
                app.tr("Downmix activé")
                if app.audio_downmix
                else app.tr("Downmix désactivé")
            )
        except Exception:
            pass

    dm_sw.connect("notify::active", _on_downmix)
    dm_row.pack_start(dm_sw, False, False, 0)
    main.pack_start(dm_row, False, False, 0)

    bal_lbl = Gtk.Label(
        label=app.tr("Balance gauche / droite"), xalign=0
    )
    main.pack_start(bal_lbl, False, False, 0)
    bal_scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.01
    )
    bal_scale.set_digits(2)
    bal_scale.set_draw_value(True)
    bal_scale.set_value_pos(Gtk.PositionType.RIGHT)
    bal_scale.set_hexpand(True)
    try:
        bal_scale.set_value(float(getattr(app, "audio_balance", 0.0) or 0.0))
    except Exception:
        bal_scale.set_value(0.0)
    bal_scale.add_mark(-1.0, Gtk.PositionType.BOTTOM, app.tr("Gauche"))
    bal_scale.add_mark(0.0, Gtk.PositionType.BOTTOM, "L=R")
    bal_scale.add_mark(1.0, Gtk.PositionType.BOTTOM, app.tr("Droite"))

    def _on_bal(s):
        try:
            prev = float(getattr(app, "audio_balance", 0.0) or 0.0)
        except Exception:
            prev = 0.0
        try:
            app.audio_balance = max(-1.0, min(1.0, float(s.get_value())))
        except Exception:
            app.audio_balance = 0.0

        need_prev = abs(prev) > 0.001
        need_now = abs(app.audio_balance) > 0.001
        if need_prev != need_now:
            try:
                app.rebuild_audio_filter(force=True, restart=True)
            except Exception:
                pass
        else:
            try:
                app._apply_balance_value()
            except Exception:
                pass

    bal_scale.connect("value-changed", _on_bal)
    main.pack_start(bal_scale, False, False, 0)

    hint = Gtk.Label(
        label=app.tr(
            "Downmix convertit le multi-canaux (ex. 5.1) en stéréo. "
            "Mono mélange les canaux. La balance décale la stéréo "
            "vers la gauche ou la droite."
        ),
        xalign=0,
    )
    hint.set_line_wrap(True)
    try:
        hint.get_style_context().add_class("status")
    except Exception:
        pass
    main.pack_start(hint, False, False, 0)

    btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_box.set_halign(Gtk.Align.END)
    main.pack_start(btn_box, False, False, 0)
    reset_btn = Gtk.Button(label=app.tr("Réinitialiser"))

    def _on_reset(_b):
        need = (
            bool(getattr(app, "audio_mono", False))
            or bool(getattr(app, "audio_downmix", False))
            or abs(float(getattr(app, "audio_balance", 0.0) or 0.0)) > 0.001
        )
        app.audio_mono = False
        app.audio_downmix = False
        app.audio_balance = 0.0
        try:
            mono_sw.handler_block_by_func(_on_mono)
        except Exception:
            pass
        try:
            dm_sw.handler_block_by_func(_on_downmix)
        except Exception:
            pass
        try:
            mono_sw.set_active(False)
        except Exception:
            pass
        try:
            dm_sw.set_active(False)
        except Exception:
            pass
        try:
            bal_scale.set_value(0.0)
        except Exception:
            pass
        try:
            mono_sw.handler_unblock_by_func(_on_mono)
        except Exception:
            pass
        try:
            dm_sw.handler_unblock_by_func(_on_downmix)
        except Exception:
            pass
        if need:
            try:
                app._apply_sound_settings()
            except Exception:
                pass

    reset_btn.connect("clicked", _on_reset)
    btn_box.pack_start(reset_btn, False, False, 0)
    close_btn = Gtk.Button(label=app.tr("Fermer"))
    close_btn.connect("clicked", lambda b: win.destroy())
    btn_box.pack_start(close_btn, False, False, 0)
    try:
        app._style_app_dialog(win)
    except Exception:
        pass
    win.show_all()


def show_equalizer(app, *args):
    if app.equalizer is None:
        dialog = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("Égaliseur non disponible")
        )
        dialog.format_secondary_text(
            app.tr("L'élément GStreamer « equalizer-10bands » n'est pas installé.")
        )
        dialog.run()
        dialog.destroy()
        return
    if app.eq_window is not None:
        app.eq_window.present()
        return
    win = Gtk.Window(title=app.tr("Égaliseur graphique"))
    win.set_transient_for(app)
    win.set_default_size(app._ui_s(520), app._ui_s(320))
    win.set_resizable(True)
    win.set_border_width(12)
    app.eq_window = win
    app.eq_scales = []
    app.eq_preset_combo = None
    def on_eq_destroy(*args):
        app.eq_window = None
        app.eq_scales = []
        app.eq_preset_combo = None
    win.connect("destroy", on_eq_destroy)
    main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    win.add(main_box)
    bands_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    bands_box.set_homogeneous(True)
    main_box.pack_start(bands_box, True, True, 0)

    pre_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    try:
        pre_db = float(getattr(app, "eq_preamp_db", 0.0) or 0.0)
    except Exception:
        pre_db = 0.0
    pre_db = max(-12.0, min(12.0, pre_db))
    pre_value_label = Gtk.Label(label=f"{pre_db:+.1f}")
    pre_value_label.set_width_chars(5)
    pre_col.pack_start(pre_value_label, False, False, 0)
    pre_scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.VERTICAL, -12.0, 12.0, 0.5
    )
    pre_scale.set_value(pre_db)
    pre_scale.set_draw_value(False)
    pre_scale.set_inverted(True)
    pre_scale.set_size_request(-1, app._ui_s(160))
    pre_scale.set_vexpand(True)
    def _on_preamp(s, lab=pre_value_label):
        try:
            db = float(s.get_value())
        except Exception:
            db = 0.0
        app.eq_preamp_db = max(-12.0, min(12.0, db))
        lab.set_text(f"{app.eq_preamp_db:+.1f}")
        try:
            app._apply_preamp_gain()
        except Exception:
            pass
    pre_scale.connect("value-changed", _on_preamp)
    pre_col.pack_start(pre_scale, True, True, 0)
    pre_freq = Gtk.Label(label=app.tr("Préampli"))
    pre_freq.set_xalign(0.5)
    try:
        pre_freq.get_style_context().add_class("status")
    except Exception:
        pass
    pre_col.pack_start(pre_freq, False, False, 0)
    bands_box.pack_start(pre_col, True, True, 0)
    app.eq_preamp_scale = pre_scale
    for i in range(EQ_BANDS):
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        try:
            current = app.equalizer.get_property(f"band{i}")
        except Exception:
            current = 0.0
        value_label = Gtk.Label(label=f"{current:+.1f}")
        value_label.set_width_chars(5)
        col.pack_start(value_label, False, False, 0)
        scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.VERTICAL,
            EQ_MIN_DB,
            EQ_MAX_DB,
            0.5
        )
        scale.set_value(current)
        scale.set_draw_value(False)
        scale.set_inverted(True)
        scale.set_size_request(-1, app._ui_s(160))
        scale.set_vexpand(True)
        def make_callback(index, label):
            def callback(s):
                gain = s.get_value()
                try: app.equalizer.set_property(f"band{index}", gain)
                except Exception: pass
                label.set_text(f"{gain:+.1f}")
            return callback
        scale.connect("value-changed", make_callback(i, value_label))
        col.pack_start(scale, True, True, 0)
        freq_label = Gtk.Label(label=EQ_FREQS[i])
        freq_label.set_xalign(0.5)
        freq_label.get_style_context().add_class("status")
        col.pack_start(freq_label, False, False, 0)
        bands_box.pack_start(col, True, True, 0)
        app.eq_scales.append(scale)
    presets_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    main_box.pack_start(presets_box, False, False, 0)
    presets_label = Gtk.Label(label=app.tr("Préréglage :"))
    presets_box.pack_start(presets_label, False, False, 0)
    app.eq_preset_combo = Gtk.ComboBoxText()
    app.eq_preset_combo.set_hexpand(True)
    for preset in app.eq_presets:
        app.eq_preset_combo.append_text(app.tr(preset["name"]))
    presets_box.pack_start(app.eq_preset_combo, True, True, 0)
    apply_preset_btn = Gtk.Button(label=app.tr("Appliquer"))
    apply_preset_btn.connect("clicked", app.apply_eq_preset)
    presets_box.pack_start(apply_preset_btn, False, False, 0)
    save_preset_btn = Gtk.Button(label=app.tr("Enregistrer"))
    save_preset_btn.connect("clicked", app.save_eq_preset)
    presets_box.pack_start(save_preset_btn, False, False, 0)
    delete_preset_btn = Gtk.Button(label=app.tr("Supprimer"))
    delete_preset_btn.connect("clicked", app.delete_eq_preset)
    presets_box.pack_start(delete_preset_btn, False, False, 0)
    button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    button_box.set_halign(Gtk.Align.END)
    main_box.pack_start(button_box, False, False, 0)
    eq_mute_btn = Gtk.Button(label=app.tr("Bypass EQ"))
    eq_mute_btn.connect("clicked", app.toggle_eq_mute)
    app.eq_mute_btn = eq_mute_btn
    button_box.pack_start(eq_mute_btn, False, False, 0)
    reset_btn = Gtk.Button(label=app.tr("Réinitialiser"))
    reset_btn.connect("clicked", app.reset_equalizer)
    button_box.pack_start(reset_btn, False, False, 0)
    close_btn = Gtk.Button(label=app.tr("Fermer"))
    close_btn.connect("clicked", lambda b: win.destroy())
    button_box.pack_start(close_btn, False, False, 0)
    app._style_app_dialog(win)
    win.show_all()


def show_colorimetry(app, *args):
    if not app._colorimetry_allowed():
        app.status_label.set_text(
            app.tr("Colorimétrie") + " — " + app.tr("vidéo uniquement")
        )
        return
    if not bool(getattr(app, "colorimetry_enabled", False)):
        app.status_label.set_text(
            app.tr("Colorimétrie désactivée")
        )
        return
    if app.colorimetry_window is not None:
        app.colorimetry_window.present()
        return
    win = Gtk.Window(title=app.tr("Colorimétrie"))
    win.set_transient_for(app)
    win.set_default_size(app._ui_s(400), app._ui_s(260))
    win.set_resizable(False)
    win.set_border_width(14)
    app.colorimetry_window = win
    def on_destroy(*_a):
        app.colorimetry_window = None
    win.connect("destroy", on_destroy)
    main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    win.add(main)
    def _row(label, lo, hi, step, value, on_change):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lab = Gtk.Label(label=label, xalign=0)
        lab.set_size_request(app._ui_s(110), -1)
        box.pack_start(lab, False, False, 0)
        scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, lo, hi, step
        )
        scale.set_value(value)
        scale.set_hexpand(True)
        scale.set_draw_value(True)
        scale.set_digits(2)
        scale.connect("value-changed", on_change)
        box.pack_start(scale, True, True, 0)
        main.pack_start(box, False, False, 0)
        return scale
    def on_bri(s):
        app.color_brightness = float(s.get_value())
        app._apply_video_colorimetry()
    def on_con(s):
        app.color_contrast = float(s.get_value())
        app._apply_video_colorimetry()
    def on_sat(s):
        app.color_saturation = float(s.get_value())
        app._apply_video_colorimetry()
    def on_gam(s):
        app.color_gamma = float(s.get_value())
        app._apply_video_colorimetry()
    app._color_bri_scale = _row(
        app.tr("Luminosité"), -1.0, 1.0, 0.01,
        float(getattr(app, "color_brightness", 0.0)), on_bri,
    )
    app._color_con_scale = _row(
        app.tr("Contraste"), 0.0, 2.0, 0.01,
        float(getattr(app, "color_contrast", 1.0)), on_con,
    )
    app._color_sat_scale = _row(
        app.tr("Saturation"), 0.0, 2.0, 0.01,
        float(getattr(app, "color_saturation", 1.0)), on_sat,
    )
    app._color_gam_scale = _row(
        app.tr("Gamma"), 0.30, 3.0, 0.01,
        float(getattr(app, "color_gamma", 1.0)), on_gam,
    )
    btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_box.set_halign(Gtk.Align.END)
    main.pack_start(btn_box, False, False, 0)
    def on_reset(_b):
        app.color_brightness = 0.0
        app.color_contrast = 1.0
        app.color_saturation = 1.0
        app.color_gamma = 1.0
        for scale, val in (
            (app._color_bri_scale, 0.0),
            (app._color_con_scale, 1.0),
            (app._color_sat_scale, 1.0),
            (app._color_gam_scale, 1.0),
        ):
            try: scale.set_value(val)
            except Exception: pass
        app._apply_video_colorimetry()
        app.status_label.set_text(app.tr("Colorimétrie réinitialisée"))
    reset_btn = Gtk.Button(label=app.tr("Réinitialiser"))
    reset_btn.connect("clicked", on_reset)
    btn_box.pack_start(reset_btn, False, False, 0)
    close_btn = Gtk.Button(label=app.tr("Fermer"))
    close_btn.connect("clicked", lambda b: win.destroy())
    btn_box.pack_start(close_btn, False, False, 0)
    try: app._style_app_dialog(win)
    except Exception: pass
    win.show_all()


def show_speed(app, *args):
    if not app._is_speed_media():
        try:
            app.status_label.set_text(
                app.tr("Vitesse") + " — " + app.tr("vidéo uniquement")
            )
        except Exception: pass
        return
    if getattr(app, "speed_window", None) is not None:
        try: app.speed_window.present()
        except Exception: pass
        return
    win = Gtk.Window(title=app.tr("Vitesse"))
    win.set_transient_for(app)
    win.set_default_size(app._ui_s(320), app._ui_s(260))
    win.set_resizable(False)
    win.set_border_width(0)
    app.speed_window = win
    def on_speed_destroy(*a):
        app.speed_window = None
    win.connect("destroy", on_speed_destroy)
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.add(outer)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    try:
        content.set_margin_start(app._ui_s(14))
        content.set_margin_end(app._ui_s(14))
        content.set_margin_top(app._ui_s(10))
        content.set_margin_bottom(app._ui_s(12))
    except Exception: pass
    outer.pack_start(content, True, True, 0)
    info = Gtk.Label(
        label=app.tr("Vitesse de lecture")
    )
    info.set_xalign(0)
    try: info.get_style_context().add_class("status")
    except Exception: pass
    content.pack_start(info, False, False, 0)
    rates = PLAYBACK_RATES
    cur = float(getattr(app, "playback_rate", 1.0) or 1.0)
    group = None
    def _rate_label(r):
        s = ("%.2f" % float(r)).rstrip("0").rstrip(".")
        lab = "x " + s
        if abs(float(r) - 1.0) < 0.001:
            lab = "x 1.0  (%s)" % app.tr("normal")
        return lab
    for r in rates:
        label = _rate_label(r)
        item = Gtk.RadioButton.new_with_label_from_widget(group, label)
        if group is None:
            group = item
        item.set_active(abs(cur - r) < 0.001)
        def _on_toggled(btn, rate=r):
            if btn.get_active():
                app.set_playback_rate(rate)
        item.connect("toggled", _on_toggled)
        content.pack_start(item, False, False, 0)
    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    content.pack_start(btn_row, False, False, 0)
    close_btn = Gtk.Button(label=app.tr("Fermer"))
    close_btn.connect("clicked", lambda b: win.destroy())
    btn_row.pack_end(close_btn, False, False, 0)
    try: app._style_app_dialog(win)
    except Exception: pass
    win.show_all()


def show_pitch_tempo(app, *args):
    if not is_pure_audio_file(getattr(app, "current_path", None)):
        app.status_label.set_text(
            app.tr("Pitch / Tempo") + " — " + app.tr("audio uniquement")
        )
        return
    if app.pitch is None:
        try:
            app.pitch = Gst.ElementFactory.make("pitch", "pitch")
        except Exception:
            app.pitch = None
    if app.pitch is None:
        dialog = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("Pitch / Tempo non disponible")
        )
        dialog.format_secondary_text(
            app.tr("L'élément GStreamer « pitch » (plugin SoundTouch) n'est pas installé.") + "\n" +
            app.tr("Installez gstreamer1.0-plugins-bad pour l'activer.")
        )
        dialog.run()
        dialog.destroy()
        return
    if app.pitch_window is not None:
        app.pitch_window.present()
        return
    win = Gtk.Window(title=app.tr("Pitch / Tempo"))
    win.set_transient_for(app)
    win.set_default_size(app._ui_s(380), app._ui_s(150))
    win.set_resizable(False)
    win.set_border_width(14)
    app.pitch_window = win
    def on_pitch_destroy(*args):
        app.pitch_window = None
        app.pitch_scale = None
        app.tempo_scale = None
    win.connect("destroy", on_pitch_destroy)
    main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    win.add(main_box)
    pitch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    main_box.pack_start(pitch_row, False, False, 0)
    pitch_label = Gtk.Label(label=app.tr("Pitch"))
    pitch_label.set_width_chars(7)
    pitch_label.set_xalign(0)
    pitch_row.pack_start(pitch_label, False, False, 0)
    app.pitch_scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL, 0.50, 2.00, 0.01
    )
    app.pitch_scale.set_value(app.pitch_value)
    app.pitch_scale.set_draw_value(True)
    app.pitch_scale.set_value_pos(Gtk.PositionType.RIGHT)
    app.pitch_scale.set_digits(2)
    app.pitch_scale.set_hexpand(True)
    app.pitch_scale.connect("value-changed", app.on_pitch_changed)
    pitch_row.pack_start(app.pitch_scale, True, True, 0)
    tempo_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    main_box.pack_start(tempo_row, False, False, 0)
    tempo_label = Gtk.Label(label=app.tr("Tempo"))
    tempo_label.set_width_chars(7)
    tempo_label.set_xalign(0)
    tempo_row.pack_start(tempo_label, False, False, 0)
    app.tempo_scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL, 0.50, 2.00, 0.01
    )
    app.tempo_scale.set_value(app.tempo_value)
    app.tempo_scale.set_draw_value(True)
    app.tempo_scale.set_value_pos(Gtk.PositionType.RIGHT)
    app.tempo_scale.set_digits(2)
    app.tempo_scale.set_hexpand(True)
    app.tempo_scale.connect("value-changed", app.on_tempo_changed)
    tempo_row.pack_start(app.tempo_scale, True, True, 0)
    button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    button_box.set_halign(Gtk.Align.END)
    main_box.pack_start(button_box, False, False, 0)
    reset_btn = Gtk.Button(label=app.tr("Réinitialiser"))
    reset_btn.connect("clicked", app.reset_pitch_tempo)
    button_box.pack_start(reset_btn, False, False, 0)
    close_btn = Gtk.Button(label=app.tr("Fermer"))
    close_btn.connect("clicked", lambda b: win.destroy())
    button_box.pack_start(close_btn, False, False, 0)
    app._style_app_dialog(win)
    win.show_all()

# Apparence et spectre
def show_transparency_settings(app, *args):
    dialog = Gtk.Dialog(
        title=app.tr("Réglages de transparence"),
        parent=app,
        flags=0,
    )
    dialog.add_button(Gtk.STOCK_CLOSE, Gtk.ResponseType.CLOSE)
    app._style_app_dialog(dialog)
    try: dialog.set_default_size(app._ui_s(360), app._ui_s(140))
    except Exception: pass
    box = dialog.get_content_area()
    box.set_spacing(8)
    box.set_border_width(12)
    label = Gtk.Label(
        label=app.tr("Opacité du fond de la playlist"),
        xalign=0,
    )
    box.pack_start(label, False, False, 0)
    adj = Gtk.Adjustment(
        value=float(getattr(app, "playlist_transparency_opacity", 0.35)) * 100.0,
        lower=0.0,
        upper=100.0,
        step_increment=1.0,
        page_increment=5.0,
    )
    scale = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=adj)
    scale.set_digits(0)
    scale.set_hexpand(True)
    scale.set_draw_value(True)
    scale.set_value_pos(Gtk.PositionType.RIGHT)
    def _on_change(sc):
        try:
            app.playlist_transparency_opacity = max(
                0.0, min(1.0, float(sc.get_value()) / 100.0)
            )
        except Exception:
            return
        tid = getattr(app, "_transparency_css_timeout_id", 0) or 0
        if tid:
            try: GLib.source_remove(tid)
            except Exception: pass
        def _apply_debounced():
            app._transparency_css_timeout_id = 0
            try: app.build_css()
            except Exception: pass
            if getattr(app, "playlist_transparency", False):
                try: app._apply_playlist_transparency()
                except Exception: pass
            try: app.save_state()
            except Exception: pass
            return False
        app._transparency_css_timeout_id = GLib.timeout_add(120, _apply_debounced)
    scale.connect("value-changed", _on_change)
    box.pack_start(scale, False, False, 0)
    hint = Gtk.Label(
        label=app.tr("0 % = transparent, 100 % = opaque")
        + "\n"
        + app.tr(
            "Nécessite la composition XFCE (Peaufinage des fenêtres). "
            "Compton/Picom optionnel."
        ),
        xalign=0,
    )
    try: hint.get_style_context().add_class("status")
    except Exception: pass
    box.pack_start(hint, False, False, 0)
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def show_spectrum_colors(app, *args):
    dialog = Gtk.ColorChooserDialog(
        title=app.tr("Couleur des barres"),
        parent=app,
    )
    try: dialog.set_use_alpha(False)
    except Exception: pass
    try:
        r, g, b = getattr(app, "spectrum_bar_color", (0.31, 0.71, 0.94))
        rgba = Gdk.RGBA()
        rgba.red = float(r)
        rgba.green = float(g)
        rgba.blue = float(b)
        rgba.alpha = 1.0
        dialog.set_rgba(rgba)
    except Exception: pass
    try: app._style_app_dialog(dialog)
    except Exception: pass
    try: app._translate_dialog_action_buttons(dialog)
    except Exception: pass
    try: dialog.show_all()
    except Exception: pass
    try: app._translate_color_chooser_labels(dialog)
    except Exception: pass
    resp = dialog.run()
    if resp == Gtk.ResponseType.OK:
        try:
            rgba = dialog.get_rgba()
            app.spectrum_bar_color = (
                float(rgba.red),
                float(rgba.green),
                float(rgba.blue),
            )
            try: app.save_state()
            except Exception: pass
            try:
                if getattr(app, "visualizer", None) is not None:
                    app.visualizer.queue_draw()
            except Exception: pass
            try: app.status_label.set_text(app.tr("Couleur du spectre"))
            except Exception: pass
        except Exception as e:
            print("spectrum color:", e, file=sys.stderr)
    dialog.destroy()


def _translate_color_chooser_labels(app, dialog):
    if dialog is None: return
    def _norm(text):
        return (text or "").replace("_", "").strip().casefold()
    targets = {
        "personnalisée": "Personnalisée",
        "personnalisee": "Personnalisée",
        "custom": "Personnalisée",
        "palette": "Palette",
        "color": "Couleur",
        "couleur": "Couleur",
        "color name": "Nom de la couleur",
        "nom de la couleur": "Nom de la couleur",
        "hue": "Teinte",
        "teinte": "Teinte",
        "saturation": "Saturation",
        "value": "Valeur",
        "valeur": "Valeur",
        "red": "Rouge",
        "rouge": "Rouge",
        "green": "Vert",
        "vert": "Vert",
        "blue": "Bleu",
        "bleu": "Bleu",
    }
    for msgid, our_key in (
        ("Custom", "Personnalisée"),
        ("_Custom", "Personnalisée"),
        ("Palette", "Palette"),
        ("_Palette", "Palette"),
        ("Color Name", "Nom de la couleur"),
        ("Hue", "Teinte"),
        ("Saturation", "Saturation"),
        ("Value", "Valeur"),
        ("Red", "Rouge"),
        ("Green", "Vert"),
        ("Blue", "Bleu"),
    ):
        try:
            native = GLib.dgettext("gtk30", msgid)
            if native:
                targets[_norm(native)] = our_key
        except Exception: pass
        targets[_norm(msgid)] = our_key
    def _apply_label(widget):
        try:
            if isinstance(widget, Gtk.Label):
                raw = widget.get_text() or ""
                key = targets.get(_norm(raw))
                if key:
                    widget.set_text(app.tr(key))
                    return
                try:
                    m = widget.get_label() or ""
                    key2 = targets.get(_norm(m))
                    if key2:
                        widget.set_label(app.tr(key2))
                except Exception: pass
            elif isinstance(widget, Gtk.Button):
                lab = widget.get_label() or ""
                key = targets.get(_norm(lab))
                if key:
                    widget.set_label(app.tr(key))
        except Exception: pass
    def _walk(w):
        if w is None: return
        _apply_label(w)
        try:
            if isinstance(w, Gtk.Notebook):
                n = w.get_n_pages()
                for i in range(n):
                    tab = w.get_tab_label(w.get_nth_page(i))
                    if tab is not None:
                        _walk(tab)
        except Exception: pass
        try:
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    _walk(c)
        except Exception: pass
    try: _walk(dialog)
    except Exception: pass
    def _deferred():
        try: _walk(dialog)
        except Exception: pass
        return False
    try: GLib.idle_add(_deferred)
    except Exception: pass


def show_spectrum_sync(app, *args):
    if getattr(app, "spectrum_sync_window", None) is not None:
        try: app.spectrum_sync_window.present()
        except Exception: pass
        return
    win = Gtk.Window(title=app.tr("Synchro spectre"))
    win.set_transient_for(app)
    win.set_default_size(app._ui_s(420), app._ui_s(200))
    win.set_resizable(False)
    win.set_border_width(14)
    app.spectrum_sync_window = win
    def _on_destroy(*_a):
        app.spectrum_sync_window = None
        try: app.save_state()
        except Exception: pass
    win.connect("destroy", _on_destroy)
    main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    win.add(main)
    info = Gtk.Label(
        label=app.tr(
            "Positif : retarde le spectre. Négatif : l'avance."
        ),
        xalign=0,
    )
    info.set_line_wrap(True)
    try: info.get_style_context().add_class("status")
    except Exception: pass
    main.pack_start(info, False, False, 0)
    hint = Gtk.Label(
        label=app.tr(
            "La synchronisation suit l'horloge audio du pipeline. "
            "Utilisez ce curseur pour un écart résiduel (ex. Bluetooth)."
        ),
        xalign=0,
    )
    hint.set_line_wrap(True)
    try: hint.get_style_context().add_class("status")
    except Exception: pass
    main.pack_start(hint, False, False, 0)
    scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL,
        SPECTRUM_SYNC_OFFSET_MIN_MS,
        SPECTRUM_SYNC_OFFSET_MAX_MS,
        10,
    )
    scale.set_digits(0)
    scale.set_draw_value(True)
    scale.set_value_pos(Gtk.PositionType.RIGHT)
    scale.set_hexpand(True)
    scale.set_value(int(getattr(app, "spectrum_sync_offset_ms", 0) or 0))
    scale.add_mark(0, Gtk.PositionType.BOTTOM, "0 ms")
    def _on_change(s):
        try:
            app.spectrum_sync_offset_ms = int(round(s.get_value()))
        except Exception:
            app.spectrum_sync_offset_ms = 0
        try:
            app.status_label.set_text(
                app.tr("Synchro spectre")
                + " : %+d ms" % app.spectrum_sync_offset_ms
            )
        except Exception: pass
    scale.connect("value-changed", _on_change)
    main.pack_start(scale, False, False, 0)
    btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_box.set_halign(Gtk.Align.END)
    main.pack_start(btn_box, False, False, 0)
    reset_btn = Gtk.Button(label=app.tr("Réinitialiser"))
    reset_btn.connect("clicked", lambda b: scale.set_value(0))
    btn_box.pack_start(reset_btn, False, False, 0)
    close_btn = Gtk.Button(label=app.tr("Fermer"))
    close_btn.connect("clicked", lambda b: win.destroy())
    btn_box.pack_start(close_btn, False, False, 0)
    try: app._style_app_dialog(win)
    except Exception: pass
    win.show_all()

# Scrobbling, minuteur d'arrêt, sortie audio, crossfade
def show_scrobbling_dialog(app, *args):
    import urllib.parse
    dialog = Gtk.Dialog(
        title=app.tr("Scrobbling"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.add_button(app.tr("Annuler"), Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("Enregistrer"), Gtk.ResponseType.OK)
    dialog.set_default_size(app._ui_s(480), app._ui_s(440))
    dialog.set_border_width(0)
    box = dialog.get_content_area()
    box.set_spacing(8)
    try:
        box.set_margin_start(app._ui_s(14))
        box.set_margin_end(app._ui_s(14))
        box.set_margin_top(app._ui_s(10))
        box.set_margin_bottom(app._ui_s(8))
    except Exception:
        box.set_border_width(12)
    enable = Gtk.CheckButton(label=app.tr("Activer le scrobbling"))
    enable.set_active(bool(getattr(app, "scrobble_enabled", False)))
    box.pack_start(enable, False, False, 0)
    svc_lab = Gtk.Label(label=app.tr("Service :"), xalign=0)
    box.pack_start(svc_lab, False, False, 0)
    svc_store = Gtk.ListStore(str, str)
    svc_store.append(["listenbrainz", "ListenBrainz"])
    svc_store.append(["lastfm", "Last.fm"])
    svc_combo = Gtk.ComboBox.new_with_model(svc_store)
    cell = Gtk.CellRendererText()
    svc_combo.pack_start(cell, True)
    svc_combo.add_attribute(cell, "text", 1)
    cur = str(getattr(app, "scrobble_service", "listenbrainz") or "listenbrainz")
    svc_combo.set_active(0 if cur != "lastfm" else 1)
    box.pack_start(svc_combo, False, False, 0)
    lfm_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    lfm_box.set_no_show_all(True)
    key_lab = Gtk.Label(label=app.tr("Clé API Last.fm :"), xalign=0)
    lfm_box.pack_start(key_lab, False, False, 0)
    key_entry = Gtk.Entry()
    key_entry.set_text(str(getattr(app, "scrobble_api_key", "") or ""))
    lfm_box.pack_start(key_entry, False, False, 0)
    sec_lab = Gtk.Label(label=app.tr("Secret partagé Last.fm :"), xalign=0)
    lfm_box.pack_start(sec_lab, False, False, 0)
    secret_entry = Gtk.Entry()
    secret_entry.set_visibility(False)
    secret_entry.set_text(str(getattr(app, "scrobble_api_secret", "") or ""))
    lfm_box.pack_start(secret_entry, False, False, 0)
    lfm_btn = Gtk.Button(label=app.tr("Se connecter à Last.fm"))
    lfm_box.pack_start(lfm_btn, False, False, 0)
    lfm_status = Gtk.Label(label="", xalign=0)
    lfm_status.set_line_wrap(True)
    try: lfm_status.get_style_context().add_class("status")
    except Exception: pass
    lfm_box.pack_start(lfm_status, False, False, 0)
    box.pack_start(lfm_box, False, False, 0)
    user_lab = Gtk.Label(label=app.tr("Nom d'utilisateur :"), xalign=0)
    box.pack_start(user_lab, False, False, 0)
    user_entry = Gtk.Entry()
    user_entry.set_text(str(getattr(app, "scrobble_username", "") or ""))
    box.pack_start(user_entry, False, False, 0)
    tok_lab = Gtk.Label(
        label=app.tr("Jeton / Session key :"),
        xalign=0,
    )
    box.pack_start(tok_lab, False, False, 0)
    tok_entry = Gtk.Entry()
    tok_entry.set_visibility(False)
    tok_entry.set_text(str(getattr(app, "scrobble_token", "") or ""))
    box.pack_start(tok_entry, False, False, 0)
    hint = Gtk.Label(
        label=app.tr(
            "ListenBrainz : créez un jeton sur listenbrainz.org (Settings → Music). "
            "Last.fm : utilisez une session key (API). "
            "Le scrobble est envoyé après ~50 % du titre ou 4 minutes."
        ),
        xalign=0,
    )
    hint.set_line_wrap(True)
    try: hint.get_style_context().add_class("status")
    except Exception: pass
    box.pack_start(hint, False, False, 0)
    lfm_state = {"token": None, "alive": True}
    dialog.connect(
        "destroy", lambda *_a: lfm_state.__setitem__("alive", False)
    )
    def _lfm_reset_button():
        lfm_state["token"] = None
        lfm_btn.set_label(app.tr("Se connecter à Last.fm"))
    def _lfm_token_done(tok, err, key):
        if not lfm_state["alive"]: return False
        lfm_btn.set_sensitive(True)
        if err is not None or not tok:
            lfm_status.set_text(app.tr("Échec") + " : " + str(err))
            return False
        lfm_state["token"] = tok
        url = "https://www.last.fm/api/auth/?api_key=%s&token=%s" % (
            urllib.parse.quote(key, safe=""),
            urllib.parse.quote(tok, safe=""),
        )
        try:
            Gtk.show_uri_on_window(dialog, url, Gdk.CURRENT_TIME)
        except Exception:
            try:
                subprocess.Popen(
                    ["xdg-open", url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except Exception: pass
        lfm_btn.set_label(app.tr("Terminer la connexion"))
        lfm_status.set_text(
            app.tr("Autorisez Myostoox dans le navigateur, puis cliquez sur « Terminer la connexion ».")
        )
        return False
    def _lfm_session_done(res, err):
        if not lfm_state["alive"]: return False
        lfm_btn.set_sensitive(True)
        if err is not None:
            lfm_status.set_text(app.tr("Échec") + " : " + str(err))
            return False
        sess = res.get("session") if isinstance(res, dict) else None
        if isinstance(sess, dict) and sess.get("key"):
            tok_entry.set_text(str(sess["key"]))
            name = str(sess.get("name") or "")
            if name:
                user_entry.set_text(name)
            _lfm_reset_button()
            lfm_status.set_text(
                app.tr("Connecté") + (" : " + name if name else "")
                + " — " + app.tr("cliquez sur Enregistrer")
            )
            return False
        code = res.get("error") if isinstance(res, dict) else None
        msg = res.get("message") if isinstance(res, dict) else None
        if code in (4, 15):
            _lfm_reset_button()
        lfm_status.set_text(
            app.tr("Échec") + " : " + str(msg or code or "?")
        )
        return False
    def _lfm_worker_token(key, secret):
        try:
            res = app._lastfm_call(
                {"method": "auth.getToken", "api_key": key}, secret
            )
            tok = res.get("token") if isinstance(res, dict) else None
            err = None if tok else (
                (res.get("message") if isinstance(res, dict) else None)
                or "auth.getToken"
            )
            GLib.idle_add(_lfm_token_done, tok, err, key)
        except Exception as exc:
            GLib.idle_add(_lfm_token_done, None, exc, key)
    def _lfm_worker_session(key, secret, tok):
        try:
            res = app._lastfm_call(
                {"method": "auth.getSession", "api_key": key, "token": tok},
                secret,
            )
            GLib.idle_add(_lfm_session_done, res, None)
        except Exception as exc:
            GLib.idle_add(_lfm_session_done, None, exc)
    def _lfm_on_click(btn):
        key = key_entry.get_text().strip()
        secret = secret_entry.get_text().strip()
        if not key or not secret:
            lfm_status.set_text(app.tr("Clé API et secret requis"))
            return
        btn.set_sensitive(False)
        lfm_status.set_text("…")
        if lfm_state["token"] is None:
            target, args = _lfm_worker_token, (key, secret)
        else:
            target, args = _lfm_worker_session, (key, secret, lfm_state["token"])
        try:
            threading.Thread(target=target, args=args, daemon=True).start()
        except Exception as exc:
            btn.set_sensitive(True)
            lfm_status.set_text(str(exc))
    lfm_btn.connect("clicked", _lfm_on_click)
    def _sync_service_ui(*_a):
        it = svc_combo.get_active_iter()
        is_lfm = bool(it is not None and svc_store[it][0] == "lastfm")
        if is_lfm:
            lfm_box.set_no_show_all(False)
            lfm_box.show_all()
        else:
            lfm_box.hide()
            lfm_box.set_no_show_all(True)
    svc_combo.connect("changed", _sync_service_ui)
    try: app._style_app_dialog(dialog)
    except Exception: pass
    try: app._translate_dialog_action_buttons(dialog)
    except Exception: pass
    dialog.show_all()
    _sync_service_ui()
    resp = dialog.run()
    if resp == Gtk.ResponseType.OK:
        app.scrobble_enabled = enable.get_active()
        it = svc_combo.get_active_iter()
        if it is not None:
            app.scrobble_service = svc_store[it][0]
        app.scrobble_username = user_entry.get_text().strip()
        app.scrobble_token = tok_entry.get_text().strip()
        app.scrobble_api_key = key_entry.get_text().strip()
        app.scrobble_api_secret = secret_entry.get_text().strip()
        try: app.save_state()
        except Exception: pass
        incomplete = bool(
            app.scrobble_enabled
            and app.scrobble_service == "lastfm"
            and not (
                app.scrobble_api_key
                and app.scrobble_api_secret
                and app.scrobble_token
            )
        )
        try:
            if incomplete:
                app.status_label.set_text(
                    app.tr("Last.fm : clé API, secret et session key requis")
                )
            else:
                app.status_label.set_text(
                    app.tr("Scrobbling activé")
                    if app.scrobble_enabled
                    else app.tr("Scrobbling désactivé")
                )
        except Exception: pass
    dialog.destroy()


def show_sleep_timer_dialog(app, *args):
    dialog = Gtk.Dialog(
        title=app.tr("Minuteur d'arrêt"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.add_button(app.tr("Annuler"), Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("Appliquer"), Gtk.ResponseType.OK)
    dialog.set_default_size(app._ui_s(360), app._ui_s(240))
    dialog.set_border_width(0)
    box = dialog.get_content_area()
    box.set_spacing(8)
    try:
        box.set_margin_start(app._ui_s(14))
        box.set_margin_end(app._ui_s(14))
        box.set_margin_top(app._ui_s(10))
        box.set_margin_bottom(app._ui_s(8))
    except Exception:
        box.set_border_width(12)
    info = Gtk.Label(
        label=app.tr("Arrêter la lecture après :"),
        xalign=0,
    )
    try: info.get_style_context().add_class("status")
    except Exception: pass
    box.pack_start(info, False, False, 0)
    store = Gtk.ListStore(str, int)
    store.append([app.tr("Désactiver"), -1])
    for m in SLEEP_PRESETS_MIN:
        store.append(["%d min" % m, m])
    store.append([app.tr("Fin du titre en cours"), 0])
    combo = Gtk.ComboBox.new_with_model(store)
    cell = Gtk.CellRendererText()
    combo.pack_start(cell, True)
    combo.add_attribute(cell, "text", 0)
    if app.sleep_end_of_track:
        combo.set_active(len(SLEEP_PRESETS_MIN) + 1)
    elif app.sleep_timer_minutes > 0:
        try:
            idx = 1 + list(SLEEP_PRESETS_MIN).index(app.sleep_timer_minutes)
            combo.set_active(idx)
        except Exception:
            combo.set_active(0)
    else:
        combo.set_active(0)
    box.pack_start(combo, False, False, 0)
    remaining = Gtk.Label(xalign=0)
    try: remaining.get_style_context().add_class("status")
    except Exception: pass
    if app.sleep_timer_end > 0:
        left = max(0, int(app.sleep_timer_end - time.monotonic()))
        remaining.set_text(
            app.tr("Temps restant") + " : %d:%02d" % (left // 60, left % 60)
        )
    elif app.sleep_end_of_track:
        remaining.set_text(app.tr("Arrêt à la fin du titre"))
    else:
        remaining.set_text("")
    box.pack_start(remaining, False, False, 0)
    try: app._style_app_dialog(dialog)
    except Exception: pass
    try: app._translate_dialog_action_buttons(dialog)
    except Exception: pass
    dialog.show_all()
    resp = dialog.run()
    if resp == Gtk.ResponseType.OK:
        it = combo.get_active_iter()
        if it is not None:
            minutes = store[it][1]
            if minutes < 0:
                app.cancel_sleep_timer()
            elif minutes == 0:
                app.set_sleep_timer(end_of_track=True)
            else:
                app.set_sleep_timer(minutes=minutes)
    dialog.destroy()


def show_audio_device_dialog(app, *args):
    dialog = Gtk.Dialog(
        title=app.tr("Sortie audio"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.add_button(app.tr("Annuler"), Gtk.ResponseType.CANCEL)
    dialog.add_button(app.tr("Appliquer"), Gtk.ResponseType.OK)
    dialog.set_default_size(app._ui_s(420), app._ui_s(280))
    dialog.set_border_width(0)
    box = dialog.get_content_area()
    box.set_spacing(8)
    try:
        box.set_margin_start(app._ui_s(14))
        box.set_margin_end(app._ui_s(14))
        box.set_margin_top(app._ui_s(10))
        box.set_margin_bottom(app._ui_s(8))
    except Exception:
        box.set_border_width(12)
    lab = Gtk.Label(
        label=app.tr("Périphérique de sortie :"),
        xalign=0,
    )
    box.pack_start(lab, False, False, 0)
    sinks = app._list_pulse_sinks()
    store = Gtk.ListStore(str, str)  # name, label
    active = 0
    for i, (name, label) in enumerate(sinks):
        store.append([name, label])
        if name == getattr(app, "audio_sink_name", ""):
            active = i
    combo = Gtk.ComboBox.new_with_model(store)
    cell = Gtk.CellRendererText()
    combo.pack_start(cell, True)
    combo.add_attribute(cell, "text", 1)
    combo.set_active(active)
    box.pack_start(combo, False, False, 0)
    hint = Gtk.Label(
        label=app.tr(
            "Nécessite PulseAudio ou PipeWire (pactl). "
            "Le changement peut nécessiter une reprise de lecture."
        ),
        xalign=0,
    )
    hint.set_line_wrap(True)
    try: hint.get_style_context().add_class("status")
    except Exception: pass
    box.pack_start(hint, False, False, 0)
    try: app._style_app_dialog(dialog)
    except Exception: pass
    try: app._translate_dialog_action_buttons(dialog)
    except Exception: pass
    dialog.show_all()
    resp = dialog.run()
    if resp == Gtk.ResponseType.OK:
        it = combo.get_active_iter()
        if it is not None:
            name = store[it][0]
            was_playing = app.is_playing and not app.is_paused
            pos = 0.0
            try:
                ok, p = app.player.query_position(Gst.Format.TIME)
                if ok:
                    pos = p / Gst.SECOND
            except Exception: pass
            app.player.set_state(Gst.State.NULL)
            app._apply_audio_sink(name)
            if app.current_path:
                try:
                    app.player.set_property(
                        "uri", path_to_uri(app.current_path)
                    )
                except Exception: pass
                if was_playing:
                    app.player.set_state(Gst.State.PLAYING)
                else:
                    app.player.set_state(Gst.State.PAUSED)
                if pos > 0.05:
                    GLib.timeout_add(80, lambda: (app.seek_to(pos), False)[1])
            try:
                app.status_label.set_text(
                    app.tr("Sortie audio") + " : " + (name or app.tr("Automatique"))
                )
            except Exception: pass
    dialog.destroy()


def show_crossfade_dialog(app, *args):
    dialog = Gtk.Dialog(
        title=app.tr("Crossfade / Gapless"),
        parent=app,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.add_button(app.tr("Fermer"), Gtk.ResponseType.CLOSE)
    dialog.set_default_size(app._ui_s(400), app._ui_s(240))
    dialog.set_border_width(0)
    box = dialog.get_content_area()
    box.set_spacing(10)
    try:
        box.set_margin_start(app._ui_s(14))
        box.set_margin_end(app._ui_s(14))
        box.set_margin_top(app._ui_s(10))
        box.set_margin_bottom(app._ui_s(8))
    except Exception:
        box.set_border_width(12)
    gap = Gtk.CheckButton(label=app.tr("Lecture gapless (sans silence)"))
    gap.set_active(bool(getattr(app, "gapless_enabled", False)))
    gap.connect(
        "toggled",
        lambda b: app.set_gapless_enabled(b.get_active()),
    )
    box.pack_start(gap, False, False, 0)
    lab = Gtk.Label(
        label=app.tr("Durée du crossfade (0 = désactivé) :"),
        xalign=0,
    )
    box.pack_start(lab, False, False, 0)
    scale = Gtk.Scale.new_with_range(
        Gtk.Orientation.HORIZONTAL, 0.0, CROSSFADE_MAX_S, 0.5
    )
    scale.set_digits(1)
    scale.set_value(float(getattr(app, "crossfade_seconds", 0.0) or 0.0))
    scale.set_draw_value(True)
    scale.add_mark(0, Gtk.PositionType.BOTTOM, "0")
    scale.add_mark(3, Gtk.PositionType.BOTTOM, "3 s")
    scale.add_mark(6, Gtk.PositionType.BOTTOM, "6 s")
    def _on_cf(s):
        app.set_crossfade_seconds(s.get_value())
    scale.connect("value-changed", _on_cf)
    box.pack_start(scale, False, False, 0)
    hint = Gtk.Label(
        label=app.tr(
            "Le crossfade effectue un fondu du volume avant le titre suivant. "
            "Le gapless tente d'enchaîner sans trou (fichiers locaux)."
        ),
        xalign=0,
    )
    hint.set_line_wrap(True)
    box.pack_start(hint, False, False, 0)
    try: app._style_app_dialog(dialog)
    except Exception: pass
    try: app._translate_dialog_action_buttons(dialog)
    except Exception: pass
    dialog.show_all()
    dialog.run()
    dialog.destroy()

# À propos
def _translate_about_dialog_buttons(app, dialog):
    def _norm(text):
        return (text or "").replace("_", "").strip().casefold()
    def _native(msgid):
        try:
            return _norm(GLib.dgettext("gtk30", msgid))
        except Exception:
            return ""
    known = {
        "Crédits": {"credits", "crédits", _native("C_redits")},
        "Licence": {"license", "licence", _native("_License")},
        "Fermer":  {"close", "fermer", _native("_Close")},
    }
    for names in known.values():
        names.discard("")
    buttons = []
    def _collect(widget):
        if isinstance(widget, Gtk.Button):
            buttons.append(widget)
        elif isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                _collect(child)
    _collect(dialog)
    try:
        close_widget = dialog.get_widget_for_response(
            Gtk.ResponseType.DELETE_EVENT
        )
    except Exception:
        close_widget = None
    for btn in buttons:
        try:
            key = "Fermer" if btn is close_widget else next(
                (k for k, names in known.items()
                 if _norm(btn.get_label()) in names),
                None,
            )
            if key:
                btn.set_label(app.tr(key))
        except Exception: pass


def _hide_about_license_button(app, dialog):
    def _norm(text):
        return (text or "").replace("_", "").strip().casefold()
    names = {"license", "licence"}
    for msgid in ("_License", "_Licence"):
        try: names.add(_norm(GLib.dgettext("gtk30", msgid)))
        except Exception: pass
    names.discard("")
    found = []
    def _walk(widget):
        if isinstance(widget, Gtk.Button):
            if _norm(widget.get_label()) in names:
                found.append(widget)
            return
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                _walk(child)
    _walk(dialog)
    if not found:
        try:
            action = dialog.get_action_area()
            secondary = [
                c for c in action.get_children()
                if isinstance(c, Gtk.Button)
                and action.get_child_secondary(c)
            ]
            if len(secondary) >= 2:
                found.append(secondary[-1])
        except Exception: pass
    for btn in found:
        btn.set_no_show_all(True)
        btn.hide()


def show_about(app, *args):
    dialog = Gtk.AboutDialog(parent=app)
    dialog.get_style_context().add_class("about-black")
    try:
        logo_path = os.path.join(
            os.path.dirname(app._script_path()), "logo.png"
        )
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(logo_path, 92, 92)
        dialog.set_logo(pixbuf)
    except Exception: pass
    dialog.set_program_name(APP_NAME)
    dialog.set_version("1.6.6")
    dialog.set_comments(
        app.tr("Un lecteur audio complet en GTK3 et GStreamer")
    )
    try: dialog.set_copyright("© 2026 O. Fraisse")
    except Exception: pass
    try:
        dialog.add_credit_section(
            app.tr("Créé par"),
            [
                "O. Fraisse",
                app.tr("avec l'assistance de Grok (IA)"),
            ],
        )
        dialog.add_credit_section(
            app.tr("Remerciements"),
            [
                "Dr. Mary D. — "
                + app.tr("pour avoir restauré mon audition")
            ],
        )
        dialog.add_credit_section(
            app.tr("Inspirations"),
            [
                "AIMP",
                "Winamp",
                "Audacious",
                "DeaDBeeF",
                "VLC",
                "mpv",
                "SMPlayer",
            ],
        )
        dialog.add_credit_section(
            app.tr("Bibliothèques"),
            [
                "Python 3 (PSF License)",
                "GTK 3 / PyGObject (GNU LGPL)",
                "GStreamer (GNU LGPL)",
                "GdkPixbuf (GNU LGPL)",
                "Cairo (GNU LGPL / MPL)",
                "Pango (GNU LGPL)",
                "Mutagen (GNU GPL v2)",
                "libnotify (GNU LGPL)",
            ],
        )
    except Exception: pass
    dialog.show_all()
    app._hide_about_license_button(dialog)
    app._translate_about_dialog_buttons(dialog)
    def _find_labels(widget, acc):
        if isinstance(widget, Gtk.Label):
            acc.append(widget)
        if hasattr(widget, "get_children"):
            for child in widget.get_children():
                _find_labels(child, acc)
    labels = []
    _find_labels(dialog.get_content_area(), labels)
    target = app.tr("Un lecteur audio complet en GTK3 et GStreamer")
    gpl_url = "https://www.gnu.org/licenses/gpl-3.0.html"
    for lab in labels:
        try:
            if lab.get_text().strip().startswith(target.strip()):
                lab.set_markup(
                    GLib.markup_escape_text(target)
                    + "\n\n<i>"
                    + GLib.markup_escape_text(
                        app.tr("... mais un peu lecteur vidéo aussi.")
                    )
                    + "</i>\n\n\n"
                    + GLib.markup_escape_text(
                        app.tr("Logiciel libre sous")
                    )
                    + ' <a href="%s">GNU GPL v3</a>.'
                    % GLib.markup_escape_text(gpl_url)
                )
                break
        except Exception: pass
    dialog.set_title(app.tr("À propos de") + " " + APP_NAME)
    dialog.run()
    dialog.destroy()
