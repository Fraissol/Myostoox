# -*- coding: utf-8 -*-
"""Menus for Myostoox: main menu, submenus, playlist context menu.

UI construction only. Actions stay on the window object.
"""

import os
import sys


def format_time(seconds):
    """Même rendu que format_time du module principal (non injecté ici :
    sans lui le menu Chapitres lève NameError dès qu'il y a des chapitres)."""
    try:
        seconds = int(seconds)
    except Exception:
        seconds = 0
    seconds = max(0, seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
try:
    from myostoox.playlist import is_stream, is_cdda
except Exception:
    try:
        from playlist import is_stream, is_cdda
    except Exception:
        def is_stream(p): return False
        def is_cdda(p): return False

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, Gdk, GLib, Pango
except Exception:
    Gtk = Gdk = GLib = None

ASSOCIABLE_FORMATS = [
    ('.mp3', ['audio/mpeg', 'audio/mp3']),
    ('.flac', ['audio/flac', 'audio/x-flac']),
    ('.ogg', ['audio/ogg', 'audio/vorbis']),
    ('.oga', ['audio/ogg']),
    ('.opus', ['audio/opus', 'audio/ogg']),
    ('.wav', ['audio/wav', 'audio/x-wav', 'audio/vnd.wave']),
    ('.aac', ['audio/aac', 'audio/x-aac']),
    ('.m4a', ['audio/mp4', 'audio/x-m4a']),
    ('.wma', ['audio/x-ms-wma', 'audio/wma']),
    ('.mp4', ['video/mp4', 'audio/mp4']),
    ('.mkv', ['video/x-matroska', 'video/mkv']),
    ('.avi', ['video/x-msvideo', 'video/avi']),
    ('.mpeg', ['video/mpeg']),
    ('.mpg', ['video/mpeg']),
    ('.webm', ['video/webm', 'audio/webm']),
    ('.ac3', ['audio/ac3']),
    ('.dts', ['audio/vnd.dts', 'audio/dts']),
    ('.aiff', ['audio/x-aiff', 'audio/aiff']),
    ('.aif', ['audio/x-aiff']),
    ('.wv', ['audio/x-wavpack']),
    ('.mov', ['video/quicktime', 'video/x-quicktime']),
    ('.m4v', ['video/x-m4v', 'video/mp4']),
    ('.ts', ['video/mp2t', 'video/mpegts']),
    ('.wmv', ['video/x-ms-wmv', 'video/x-ms-asf']),
    ('.flv', ['video/x-flv', 'video/flv']),
    ('.ogv', ['video/ogg', 'video/x-ogg']),
    ('.mka', ['audio/x-matroska', 'audio/matroska']),
]

LANGUAGES = (
    "English", "Français", "Deutsch", "Castellano", "Italiano",
    "Nederlands", "Português", "Polski", "Svenska", "Русский",
    "简体中文", "한국어", "日本語",
)


SUGGESTED_MEDIA_CATEGORIES = (
    "Infos", "Sport", "Météo", "Documentaires", "Musique",
    "Musique Jazz", "Musique Rock", "Culture", "Jeunesse", "Local",
)


def _cat_text(app, raw):
    raw = (raw or "").strip()
    if not raw:
        return ""
    if raw in SUGGESTED_MEDIA_CATEGORIES:
        return app.tr(raw)
    return raw




def _clear_item_label_bg(app, item):
    """Fond transparent et couleur du menu sur le label d'une entrée."""
    try:
        from myostoox.themes import THEME_PALETTES
        pal = THEME_PALETTES.get(getattr(app, "theme_name", "sombre"))
    except Exception:
        pal = None
    if not pal:
        return
    fg = pal.get("menu_fg", "#ffffff")
    css = (
        "label { background-color: transparent; background-image: none; color: %s; }"
    ) % fg
    try:
        prov = Gtk.CssProvider()
        prov.load_from_data(css.encode("utf-8"))
    except Exception:
        return
    def _walk(w):
        if isinstance(w, Gtk.Label):
            try:
                w.get_style_context().add_provider(
                    prov, Gtk.STYLE_PROVIDER_PRIORITY_USER
                )
            except Exception:
                pass
        if hasattr(w, "get_children"):
            for c in w.get_children():
                _walk(c)
    try:
        _walk(item)
    except Exception:
        pass


def _media_row_item(app, entry, on_play, cat_chars):
    item = Gtk.MenuItem()
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    box.set_hexpand(True)
    name = Gtk.Label()
    name.set_markup("<b>" + GLib.markup_escape_text(entry.get("name") or "") + "</b>")
    name.set_xalign(0)
    name.set_hexpand(True)
    name.set_ellipsize(Pango.EllipsizeMode.END)
    box.pack_start(name, True, True, 0)
    country = (entry.get("country") or "").strip().upper()
    code = Gtk.Label(label=country)
    code.set_xalign(1)
    try:
        code.set_width_chars(2)
        code.get_style_context().add_class("dim-label")
    except Exception:
        pass
    box.pack_end(code, False, False, 0)
    clabel = _cat_text(app, entry.get("category"))
    cat = Gtk.Label(label=clabel)
    cat.set_xalign(1)
    try:
        cat.set_width_chars(max(cat_chars, 1))
        cat.set_ellipsize(Pango.EllipsizeMode.END)
        cat.get_style_context().add_class("dim-label")
    except Exception:
        pass
    box.pack_end(cat, False, False, 0)
    item.add(box)
    try:
        pal = None
        try:
            from myostoox.themes import THEME_PALETTES
            pal = THEME_PALETTES.get(getattr(app, "theme_name", "sombre"))
        except Exception:
            pal = None
        if pal:
            fg = pal.get("menu_fg", "#ffffff")
            css = (
                "label { background-color: transparent; background-image: none; color: %s; }"
            ) % fg
            prov = Gtk.CssProvider()
            prov.load_from_data(css.encode("utf-8"))
            for w in (name, code, cat):
                w.get_style_context().add_provider(
                    prov, Gtk.STYLE_PROVIDER_PRIORITY_USER
                )
    except Exception:
        pass
    item.connect("activate", lambda *_a, e=entry: on_play(e))
    return item


def _fill_media_submenu(app, submenu, items, on_play, manage_text, manage_cb, filter_key):
    """Sous-menu : sélecteur de catégorie en tête, nom + catégorie, puis Gérer."""
    for child in list(submenu.get_children()):
        submenu.remove(child)

    cats = []
    seen = set()
    has_plain = False
    for it in items or []:
        cat = str(it.get("category") or "").strip()
        if not cat:
            has_plain = True
            continue
        if cat not in seen:
            seen.add(cat)
            cats.append(cat)
    cats.sort(key=lambda c: _cat_text(app, c).lower())
    choices = [("all", app.tr("Toutes"))]
    if has_plain:
        choices.append(("__plain__", app.tr("Divers")))
    for cat in cats:
        choices.append((cat, _cat_text(app, cat)))
    cat_chars = 1
    for _cid, label in choices:
        cat_chars = max(cat_chars, len(label))
    for it in items or []:
        cat_chars = max(cat_chars, len(_cat_text(app, it.get("category"))))
    cat_chars = min(cat_chars, 16)

    current = "all"

    def _label_for(cid):
        for i, lab in choices:
            if i == cid:
                return lab
        return app.tr("Toutes")

    rows = []
    for it in items or []:
        row = _media_row_item(app, it, on_play, cat_chars)
        rows.append((row, str(it.get("category") or "").strip()))

    MAX_VISIBLE = 12
    use_scrolled = len(rows) > MAX_VISIBLE

    # Target menu for category filter and items
    if use_scrolled:
        target = Gtk.Menu()
        scrolled_item = Gtk.MenuItem(label=app.tr("Liste") + "…")
        scrolled_item.set_submenu(target)
        submenu.append(scrolled_item)
    else:
        target = submenu

    # Category filter header (in target menu)
    header = Gtk.MenuItem(label=app.tr("Catégorie :") + "  " + _label_for(current))
    cat_menu = Gtk.Menu()
    header.set_submenu(cat_menu)
    target.append(header)
    target.append(Gtk.SeparatorMenuItem())

    # Items
    for row, cat in rows:
        target.append(row)
    if not rows:
        empty = Gtk.MenuItem(label=app.tr("Aucune entrée"))
        empty.set_sensitive(False)
        target.append(empty)

    # Afficher dans Playlist and Gérer stay in the main submenu
    submenu.append(Gtk.SeparatorMenuItem())
    show_pl = Gtk.MenuItem(label=app.tr("Afficher dans Playlist"))
    def _show_in_playlist(*_a, its=items, is_radio=(filter_key == "radio")):
        _load_media_into_playlist(app, its, is_radio)
    show_pl.connect("activate", _show_in_playlist)
    submenu.append(show_pl)

    submenu.append(Gtk.SeparatorMenuItem())
    manage = Gtk.MenuItem()
    manage_label = Gtk.Label()
    manage_label.set_markup(
        "<i>" + GLib.markup_escape_text(manage_text) + "</i>"
    )
    manage_label.set_xalign(0)
    manage.add(manage_label)
    manage.connect("activate", lambda *_a: manage_cb())
    submenu.append(manage)

    cat_items = []

    def _matches(cat, wanted):
        if wanted in ("all", ""):
            return True
        if wanted == "__plain__":
            return not cat
        return cat == wanted

    def _apply(cid, save=True):
        header.set_label(app.tr("Catégorie :") + "  " + _label_for(cid))
        any_shown = False
        for row, cat in rows:
            show = _matches(cat, cid)
            row.set_visible(show)
            if show:
                any_shown = True
        for item, icid in cat_items:
            mark = "⮜  " if icid == cid else "    "
            item.set_label(mark + _label_for(icid))

    for cid, lab in choices:
        item = Gtk.MenuItem(label=("⮜  " if cid == current else "    ") + lab)
        def _on_select(w, c=cid):
            _apply(c)
        item.connect("select", _on_select)
        cat_menu.append(item)
        cat_items.append((item, cid))

    _apply(current)
    submenu.show_all()
    if use_scrolled:
        target.show_all()
    _apply(current)
    try:
        for child in submenu.get_children():
            _clear_item_label_bg(app, child)
        for child in cat_menu.get_children():
            _clear_item_label_bg(app, child)
        if use_scrolled:
            for child in target.get_children():
                _clear_item_label_bg(app, child)
    except Exception:
        pass



def _load_media_into_playlist(app, items, is_radio):
    """Charge les radios ou TV dans la playlist avec métadonnées appropriées."""
    try:
        app.dismiss_bouquet_playlist()
    except Exception:
        pass
    try:
        app._playlist_views_detach_clear_reattach(clear_cache=False)
    except Exception:
        try:
            app.playlist.clear()
        except Exception:
            pass
    for it in items or []:
        url = it.get("url") or ""
        if not url:
            continue
        name = it.get("name") or ""
        category = it.get("category") or ""
        country = it.get("country") or ""
        # Title = name, Artist = category, Album = country
        try:
            app.playlist.append([
                url,
                name,
                category,
                country,
                "",
                0.0,
            ])
        except Exception:
            pass
    try:
        if getattr(app, "playlist_filter", None) is not None:
            app.playlist_filter.refilter()
    except Exception:
        pass
    try:
        app.status_label.set_text(
            app.tr("Radios chargées") if is_radio else app.tr("Chaînes TV chargées")
        )
    except Exception:
        pass


def show_menu(app, button):
    old = getattr(app, "_main_popup_menu", None)
    if old is not None:
        try: old.popdown()
        except Exception: pass
        try: old.destroy()
        except Exception: pass
        app._main_popup_menu = None
    menu = Gtk.Menu()
    app._main_popup_menu = menu
    radios_menu = Gtk.Menu()
    radios_item = Gtk.MenuItem(label=app.tr("Radios"))
    radios_item.set_submenu(radios_menu)
    _fill_media_submenu(
        app, radios_menu, list(app.radios or []),
        lambda it: app.play_radio(it.get("url")),
        app.tr("Gérer les radios…"), app.manage_radios,
        "radio",
    )
    menu.append(radios_item)
    tvs_menu = Gtk.Menu()
    tvs_item = Gtk.MenuItem(label=app.tr("TV"))
    tvs_item.set_submenu(tvs_menu)
    _fill_media_submenu(
        app, tvs_menu, list(app.tvs or []),
        lambda it: app.play_tv(it.get("url"), it.get("name")),
        app.tr("Gérer la TV…"), app.manage_tvs,
        "tv",
    )
    menu.append(tvs_item)
    bouquets_menu = Gtk.Menu()
    bouquets_item = Gtk.MenuItem(label=app.tr("Bouquet vidéos"))
    bouquets_item.set_submenu(bouquets_menu)
    if app.bouquets:
        for bouquet in app.bouquets:
            item = Gtk.MenuItem()
            blabel = Gtk.Label()
            blabel.set_markup("<b>" + GLib.markup_escape_text(bouquet.get("name") or "") + "</b>")
            blabel.set_xalign(0)
            item.add(blabel)
            item.connect(
                "activate",
                lambda w, u=bouquet["url"]: app.load_bouquet(u),
            )
            bouquets_menu.append(item)
        bouquets_menu.append(Gtk.SeparatorMenuItem())
    manage_bouquet_item = Gtk.MenuItem()
    manage_bouquet_label = Gtk.Label()
    manage_bouquet_label.set_markup(
        "<i>"
        + GLib.markup_escape_text(app.tr("Gérer les bouquets…"))
        + "</i>"
    )
    manage_bouquet_label.set_xalign(0)
    manage_bouquet_item.add(manage_bouquet_label)
    manage_bouquet_item.connect("activate", app.manage_bouquets)
    bouquets_menu.append(manage_bouquet_item)
    menu.append(bouquets_item)
    menu.append(Gtk.SeparatorMenuItem())
    flux_menu = Gtk.Menu()
    flux_root = Gtk.MenuItem(label=app.tr("Flux et playlists"))
    flux_root.set_submenu(flux_menu)
    url_item = Gtk.MenuItem(label=app.tr("Ouvrir une URL de flux…"))
    url_item.connect("activate", app.open_stream_url)
    flux_menu.append(url_item)
    import_pl = Gtk.MenuItem(label=app.tr("Importer une playlist…"))
    import_pl.connect("activate", app.import_playlist_file)
    flux_menu.append(import_pl)
    export_pl = Gtk.MenuItem(label=app.tr("Exporter la playlist…"))
    export_pl.connect("activate", app.export_playlist_file)
    flux_menu.append(export_pl)
    menu.append(flux_root)
    discs_root = Gtk.MenuItem(label=app.tr("Disques"))
    discs_menu = Gtk.Menu()
    discs_root.set_submenu(discs_menu)
    tray_item = Gtk.MenuItem()
    tray_lbl = Gtk.Label()
    tray_lbl.set_markup(
        "<i>%s</i>" % GLib.markup_escape_text(app.tr("Ouvrir/Fermer tiroir"))
    )
    tray_lbl.set_xalign(0.0)
    try:
        tray_lbl.set_halign(Gtk.Align.START)
    except Exception:
        pass
    tray_item.add(tray_lbl)
    tray_item.connect("activate", app.toggle_disc_tray)
    discs_menu.append(tray_item)
    discs_menu.append(Gtk.SeparatorMenuItem())
    cd_item = Gtk.MenuItem(label=app.tr("Lire le CD audio…"))
    cd_item.connect("activate", app.add_cd)
    discs_menu.append(cd_item)
    dvd_item = Gtk.MenuItem(label=app.tr("Lire le DVD…"))
    dvd_item.connect("activate", app.add_dvd)
    discs_menu.append(dvd_item)
    bd_item = Gtk.MenuItem(label=app.tr("Lire le Blu-Ray…"))
    bd_item.connect("activate", app.add_bluray)
    discs_menu.append(bd_item)
    menu.append(discs_root)
    menu.append(Gtk.SeparatorMenuItem())
    mode_lecteur_root = Gtk.MenuItem(label=app.tr("Mode lecteur"))
    try:
        mode_lecteur_root.set_submenu(app._build_player_mode_submenu())
    except Exception as e:
        print("mode lecteur menu:", e, file=sys.stderr)
    menu.append(mode_lecteur_root)
    menu.append(Gtk.SeparatorMenuItem())
    remote_item = Gtk.MenuItem(label=app.tr("Télécommande…"))
    remote_item.connect("activate", app.show_remote_dialog)
    menu.append(remote_item)
    menu.append(Gtk.SeparatorMenuItem())
    audio_opts_root = Gtk.MenuItem(label=app.tr("Options audio"))
    try:
        audio_opts_root.set_submenu(app._build_audio_options_submenu())
    except Exception as e:
        print("audio options menu:", e, file=sys.stderr)
    menu.append(audio_opts_root)
    try:
        menu.append(app._build_spectrum_menu_item())
    except Exception as e:
        print("spectrum menu:", e, file=sys.stderr)
    try:
        for _mi in app._build_media_track_menu_items():
            menu.append(_mi)
    except Exception as e:
        print("tracks menu:", e, file=sys.stderr)
    try:
        menu.append(app._build_colorimetry_menu_item())
    except Exception as e:
        print("colorimetry menu:", e, file=sys.stderr)
    menu.append(Gtk.SeparatorMenuItem())
    try:
        appearance_item = app._build_appearance_menu_item()
        if appearance_item is not None:
            menu.append(appearance_item)
    except Exception as e:
        print("appearance menu:", e, file=sys.stderr)
    perf_item = Gtk.MenuItem(label=app.tr("Performances…"))
    perf_item.connect("activate", app.show_performance_dialog)
    menu.append(perf_item)
    menu.append(Gtk.SeparatorMenuItem())
    prefs_menu = Gtk.Menu()
    prefs_root = Gtk.MenuItem(label=app.tr("Préférences"))
    prefs_root.set_submenu(prefs_menu)
    assoc_menu = Gtk.Menu()
    assoc_item = Gtk.MenuItem(label=app.tr("Associer les formats"))
    assoc_item.set_submenu(assoc_menu)
    app._building_assoc_menu = True
    all_item = Gtk.MenuItem(label=app.tr("Tout sélectionner"))
    all_item.connect("activate", app.associate_all_formats)
    assoc_menu.append(all_item)
    assoc_menu.append(Gtk.SeparatorMenuItem())
    for ext, _mimes in ASSOCIABLE_FORMATS:
        label = ext.lstrip(".").upper()
        check = Gtk.CheckMenuItem(label=label)
        check.set_active(app.is_format_associated(ext))
        check.connect("toggled", app.toggle_format_association, ext)
        assoc_menu.append(check)
    app._building_assoc_menu = False
    prefs_menu.append(assoc_item)
    autostart_item = Gtk.CheckMenuItem(label=app.tr("Au démarrage"))
    try:
        autostart_item.set_active(
            bool(app._is_autostart_enabled())
            or bool(getattr(app, "autostart_enabled", False))
        )
    except Exception:
        autostart_item.set_active(bool(getattr(app, "autostart_enabled", False)))
    autostart_item.connect("toggled", app.toggle_autostart)
    prefs_menu.append(autostart_item)
    placement_item = Gtk.MenuItem(label=app.tr("Placement"))
    placement_item.connect("activate", app.show_window_placement_dialog)
    prefs_menu.append(placement_item)
    layer_menu = Gtk.Menu()
    layer_root = Gtk.MenuItem(label=app.tr("Plan de la fenêtre"))
    layer_root.set_submenu(layer_menu)
    cur_layer = str(getattr(app, "window_layer", "normal") or "normal")
    if cur_layer == "above":
        cur_layer = "normal"
    radio_normal = Gtk.RadioMenuItem.new_with_label(
        None, app.tr("Plan normal")
    )
    radio_below = Gtk.RadioMenuItem.new_with_label_from_widget(
        radio_normal, app.tr("Toujours en arrière-plan")
    )
    radio_normal.set_active(cur_layer != "below")
    radio_below.set_active(cur_layer == "below")
    def _on_layer_normal(mi):
        if mi.get_active():
            if getattr(app, "playlist_only_maximized", False):
                return
            app.set_window_layer("normal")
    def _on_layer_below(mi):
        if mi.get_active():
            app.set_window_layer("below")
    radio_normal.connect("toggled", _on_layer_normal)
    radio_below.connect("toggled", _on_layer_below)
    if getattr(app, "playlist_only_maximized", False):
        radio_normal.set_sensitive(False)
        radio_below.set_active(True)
    layer_menu.append(radio_normal)
    layer_menu.append(radio_below)
    prefs_menu.append(layer_root)
    shortcuts_item = Gtk.MenuItem(label=app.tr("Raccourcis clavier"))
    shortcuts_item.connect("activate", app.show_keyboard_shortcuts)
    prefs_menu.append(shortcuts_item)
    notifications_item = Gtk.CheckMenuItem(label=app.tr("Notifications"))
    notifications_item.set_active(
        bool(getattr(app, "desktop_notifications", True))
    )
    notifications_item.connect("toggled", app.toggle_desktop_notifications)
    prefs_menu.append(notifications_item)
    resume_item = Gtk.CheckMenuItem(label=app.tr("Reprise de lecture"))
    resume_item.set_active(bool(getattr(app, "resume_enabled", False)))
    resume_item.connect("toggled", app.toggle_resume_enabled)
    prefs_menu.append(resume_item)
    clear_resume_item = Gtk.MenuItem(label=app.tr("Effacer les positions mémorisées"))
    clear_resume_item.connect("activate", app.clear_resume_positions)
    prefs_menu.append(clear_resume_item)
    menu.append(prefs_root)
    recent_menu = Gtk.Menu()
    recent_root = Gtk.MenuItem(label=app.tr("Historique récent"))
    recent_root.set_submenu(recent_menu)
    recents = getattr(app, "recent_files", None) or []
    if recents:
        for rpath in recents:
            try:
                label = os.path.basename(rpath) or rpath
                if len(label) > 48:
                    label = label[:45] + "…"
                if (
                    not is_stream(rpath)
                    and not is_cdda(rpath)
                    and not os.path.isfile(rpath)
                ):
                    label = "⚠ " + label
                item = Gtk.MenuItem(label=label)
                item.set_tooltip_text(rpath)
                item.connect(
                    "activate",
                    lambda w, p=rpath: app._play_recent_file(p),
                )
                recent_menu.append(item)
            except Exception: pass
        recent_menu.append(Gtk.SeparatorMenuItem())
        clear_r = Gtk.MenuItem()
        clear_label = Gtk.Label()
        clear_label.set_markup(
            "<i>" + GLib.markup_escape_text(app.tr("Vider l'historique")) + "</i>"
        )
        clear_label.set_xalign(0)
        clear_r.add(clear_label)
        clear_r.connect("activate", app.clear_recent_files)
        recent_menu.append(clear_r)
    else:
        empty_r = Gtk.MenuItem(label=app.tr("Historique vide"))
        empty_r.set_sensitive(False)
        recent_menu.append(empty_r)
    menu.append(recent_root)
    menu.append(Gtk.SeparatorMenuItem())
    about_item = Gtk.MenuItem()
    about_label = Gtk.Label()
    about_label.set_markup("<i>" + GLib.markup_escape_text(app.tr("À propos")) + "</i>")
    about_label.set_xalign(0)
    about_item.add(about_label)
    about_item.connect("activate", app.show_about)
    menu.append(about_item)
    menu.append(Gtk.SeparatorMenuItem())
    quit_item = Gtk.MenuItem(label=app.tr("Quitter"))
    quit_item.connect("activate", lambda item: app.close())
    menu.append(quit_item)
    def _on_deact(m):
        try: app._on_menu_deactivate(m)
        except Exception: pass
        if getattr(app, "_main_popup_menu", None) is m:
            app._main_popup_menu = None
        try:
            GLib.idle_add(m.destroy)
        except Exception:
            try: m.destroy()
            except Exception: pass
        return False
    menu.connect("deactivate", _on_deact)
    def _style_tree(m):
        try:
            for child in m.get_children():
                _clear_item_label_bg(app, child)
                sub = child.get_submenu() if hasattr(child, "get_submenu") else None
                if sub is not None:
                    _style_tree(sub)
        except Exception:
            pass
    try:
        _style_tree(menu)
    except Exception:
        pass
    menu.show_all()
    try:
        if button is not None:
            menu.popup_at_widget(
                button,
                Gdk.Gravity.SOUTH_WEST,
                Gdk.Gravity.NORTH_WEST,
                None,
            )
        else:
            menu.popup_at_pointer(None)
    except Exception:
        try:
            menu.popup(None, None, None, None, 0, Gtk.get_current_event_time())
        except Exception:
            pass


def _on_menu_deactivate(app, menu):
    if not app.current_is_video: return
    app._nudge_video_redraw()
    try:
        if app.video_area is not None and app.is_paused:
            app.video_area.queue_draw()
    except Exception: pass


def _language_menu_toggled(app, menuitem, language):
    if menuitem.get_active() and language != app.language:
        app.set_language(language)


def _performance_menu_toggled(app, menuitem, mode):
    if menuitem.get_active():
        app.set_performance_mode(mode)


def _build_spectrum_menu_item(app):
    root = Gtk.MenuItem(label=app.tr("Spectre"))
    sub = Gtk.Menu()
    root.set_submenu(sub)
    it = Gtk.CheckMenuItem(label=app.tr("Spectre"))
    it.set_active(bool(getattr(app, "spectrum_enabled", True)))
    it.connect("toggled", app.toggle_spectrum)
    sub.append(it)
    c = Gtk.MenuItem(label=app.tr("Couleurs"))
    c.connect("activate", app.show_spectrum_colors)
    sub.append(c)
    s = Gtk.MenuItem(label=app.tr("Synchronisation…"))
    s.connect("activate", app.show_spectrum_sync)
    sub.append(s)
    sub.append(Gtk.SeparatorMenuItem())
    try:
        style_allowed = app._spectrum_style_allowed()
    except Exception:
        style_allowed = True
    cur = str(getattr(app, "spectrum_style", "pixel") or "pixel").lower()
    group = None
    for sid, slabel in (("bars", "Barres"), ("oscilloscope", "Oscilloscope"), ("pixel", "Pixel")):
        item = Gtk.RadioMenuItem.new_with_label_from_widget(group, app.tr(slabel))
        item.set_active(sid == cur)
        if group is None:
            group = item
        if sid != "bars" and not style_allowed:
            item.set_sensitive(False)
        item.connect("toggled", lambda m, name=sid: app.set_spectrum_style(name) if m.get_active() else None)
        sub.append(item)
    return root


def _build_media_track_menu_items(app):
    items = []
    audio_menu = Gtk.Menu()
    audio_root = Gtk.MenuItem(label=app.tr("Pistes audio"))
    audio_root.set_submenu(audio_menu)
    if app.audio_tracks:
        group = None
        for idx, label in app.audio_tracks:
            item = Gtk.RadioMenuItem.new_with_label_from_widget(group, label)
            item.set_active(idx == app.current_audio_index)
            item.connect("toggled", lambda m, i=idx: app.set_audio_track(i) if m.get_active() else None)
            audio_menu.append(item)
            if group is None:
                group = item
    else:
        empty = Gtk.MenuItem(label=app.tr("Aucune piste disponible"))
        empty.set_sensitive(False)
        audio_menu.append(empty)
    items.append(audio_root)
    ch_menu = Gtk.Menu()
    ch_root = Gtk.MenuItem(label=app.tr("Chapitres"))
    ch_root.set_submenu(ch_menu)
    if app.chapters:
        for i, (start, title) in enumerate(app.chapters):
            lab = f"{title}  ({format_time(start)})"
            item = Gtk.MenuItem(label=lab)
            item.connect("activate", lambda w, idx=i: app.seek_to_chapter(idx))
            ch_menu.append(item)
    else:
        empty = Gtk.MenuItem(label=app.tr("Aucun chapitre"))
        empty.set_sensitive(False)
        ch_menu.append(empty)
    items.append(ch_root)
    sub_menu = Gtk.Menu()
    sub_root = Gtk.MenuItem(label=app.tr("Sous-titres"))
    sub_root.set_submenu(sub_menu)
    sub_on = Gtk.CheckMenuItem(label=app.tr("Activer les sous-titres"))
    sub_on.set_active(bool(getattr(app, "subtitles_enabled", False)))
    sub_on.connect("toggled", app.toggle_subtitles)
    sub_menu.append(sub_on)
    if app.subtitle_tracks:
        sub_menu.append(Gtk.SeparatorMenuItem())
        none_item = Gtk.RadioMenuItem.new_with_label_from_widget(None, app.tr("Aucun"))
        none_item.set_active(app.current_subtitle_index < 0)
        none_item.connect("toggled", lambda m: app.set_subtitle_track(-1) if m.get_active() else None)
        sub_menu.append(none_item)
        group = none_item
        for list_idx, track in enumerate(app.subtitle_tracks):
            label = track.get("label") if isinstance(track, dict) else str(track)
            item = Gtk.RadioMenuItem.new_with_label_from_widget(group, label)
            item.set_active(list_idx == app.current_subtitle_index)
            item.connect("toggled", lambda m, i=list_idx: app.set_subtitle_track(i) if m.get_active() else None)
            sub_menu.append(item)
    else:
        empty = Gtk.MenuItem(label=app.tr("Aucune piste disponible"))
        empty.set_sensitive(False)
        sub_menu.append(empty)
    items.append(sub_root)
    lyrics_root = Gtk.MenuItem(label=app.tr("Paroles"))
    lyrics_sub = Gtk.Menu()
    lyrics_item = Gtk.CheckMenuItem(label=app.tr("Activer"))
    lyrics_item.set_active(bool(getattr(app, "lyrics_enabled", False)))
    lyrics_item.connect("toggled", app.toggle_lyrics)
    lyrics_sub.append(lyrics_item)
    lyrics_tr = Gtk.CheckMenuItem(label=app.tr("Fond transparent"))
    lyrics_tr.set_active(bool(getattr(app, "lyrics_transparent_bg", False)))
    lyrics_tr.connect("toggled", app._on_lyrics_transparent_toggled)
    lyrics_sub.append(lyrics_tr)
    lyrics_root.set_submenu(lyrics_sub)
    items.append(lyrics_root)
    return items


def _build_colorimetry_menu_item(app):
    color_root = Gtk.MenuItem(label=app.tr("Colorimétrie"))
    color_sub = Gtk.Menu()
    color_check = Gtk.CheckMenuItem(label=app.tr("Activer"))
    # Jamais HDR et colorimétrie cochés ensemble (le HDR l'emporte au démarrage).
    if getattr(app, "colorimetry_enabled", False) and getattr(app, "hdr_tonemap_enabled", False):
        app.colorimetry_enabled = False
    color_check.set_active(bool(getattr(app, "colorimetry_enabled", False)))
    try:
        color_check.set_sensitive(app._colorimetry_allowed())
    except Exception:
        color_check.set_sensitive(False)
    color_check.connect("toggled", app.toggle_colorimetry_enabled)
    color_sub.append(color_check)
    color_adj = Gtk.MenuItem(label=app.tr("Ajuster la colorimétrie…"))
    try:
        color_adj.set_sensitive(
            app._colorimetry_allowed() and bool(getattr(app, "colorimetry_enabled", False))
        )
    except Exception:
        color_adj.set_sensitive(False)
    try:
        color_adj.set_tooltip_text(app.tr(
            "En mode Logiciel (surtout en 4K), la colorimétrie est "
            "coûteuse : décodage CPU + filtres vidéo, et le pipeline "
            "peut être reconstruit. Préférez le mode Matériel."
        ))
    except Exception: pass
    color_adj.connect("activate", app.show_colorimetry)
    color_sub.append(color_adj)
    color_root.set_submenu(color_sub)
    app.colorimetry_menu_item = color_root
    app.colorimetry_check_item = color_check
    app.colorimetry_adjust_item = color_adj
    return color_root


def _build_audio_options_submenu(app):
    audio_opts = Gtk.Menu()
    eq_item = Gtk.MenuItem(label=app.tr("Égaliseur…"))
    eq_item.connect("activate", app.show_equalizer)
    audio_opts.append(eq_item)
    sound_item = Gtk.MenuItem(label=app.tr("Réglages son…"))
    sound_item.connect("activate", app.show_sound_settings)
    audio_opts.append(sound_item)
    pitch_item = Gtk.MenuItem(label=app.tr("Pitch / Tempo…"))
    pitch_item.connect("activate", app.show_pitch_tempo)
    app.pitch_menu_item = pitch_item
    try: app._update_pitch_menu_sensitivity()
    except Exception: pass
    audio_opts.append(pitch_item)
    speed_item = Gtk.MenuItem(label=app.tr("Vitesse…"))
    speed_item.connect("activate", app.show_speed)
    app.speed_menu_item = speed_item
    try: speed_item.set_sensitive(app._is_speed_media())
    except Exception: pass
    audio_opts.append(speed_item)
    audio_opts.append(Gtk.SeparatorMenuItem())
    rg_root = Gtk.MenuItem(label=app.tr("Normalisation"))
    rg_sub = Gtk.Menu()
    rg_root.set_submenu(rg_sub)
    rg_group = None
    cur_rg = str(getattr(app, "replaygain_mode", "off") or "off")
    for mid, mlab in (
        ("off", "Désactivé"),
        ("track", "Piste"),
        ("album", "Album"),
        ("auto", "Auto"),
    ):
        item = Gtk.RadioMenuItem.new_with_label_from_widget(
            rg_group, app.tr(mlab)
        )
        item.set_active(mid == cur_rg)
        if rg_group is None:
            rg_group = item
        item.connect(
            "toggled",
            lambda m, mode=mid: (
                app.set_replaygain_mode(mode) if m.get_active() else None
            ),
        )
        rg_sub.append(item)
    audio_opts.append(rg_root)
    cf_item = Gtk.MenuItem(label=app.tr("Crossfade / Gapless…"))
    cf_item.connect("activate", app.show_crossfade_dialog)
    audio_opts.append(cf_item)
    sleep_item = Gtk.MenuItem(label=app.tr("Minuteur d'arrêt…"))
    sleep_item.connect("activate", app.show_sleep_timer_dialog)
    audio_opts.append(sleep_item)
    audio_dev_item = Gtk.MenuItem(label=app.tr("Sortie audio…"))
    audio_dev_item.connect("activate", app.show_audio_device_dialog)
    audio_opts.append(audio_dev_item)
    audio_opts.append(Gtk.SeparatorMenuItem())
    scrobble_item = Gtk.MenuItem(label=app.tr("Scrobbling…"))
    scrobble_item.connect("activate", app.show_scrobbling_dialog)
    audio_opts.append(scrobble_item)
    return audio_opts


def _build_appearance_menu_item(app):
    appearance_menu = Gtk.Menu()
    appearance_item = Gtk.MenuItem(label=app.tr("Apparence"))
    appearance_item.set_submenu(appearance_menu)
    language_menu = Gtk.Menu()
    language_item = Gtk.MenuItem(
        label="Language" if app.language == "English" else app.tr("Langue")
    )
    language_item.set_submenu(language_menu)
    language_group = None
    for language in LANGUAGES:
        item = Gtk.RadioMenuItem.new_with_label_from_widget(
            language_group, language
        )
        item.set_active(language == app.language)
        if language_group is None:
            language_group = item
        item.connect("toggled", app._language_menu_toggled, language)
        language_menu.append(item)
    appearance_menu.append(language_item)
    themes_menu = Gtk.Menu()
    themes_item = Gtk.MenuItem(label=app.tr("Thèmes"))
    themes_item.set_submenu(themes_menu)
    theme_group = None
    theme_labels = (
        ("aqua", "Aqua"),
        ("sombre", "Sombre"),
        ("clair", "Clair"),
        ("sang", "Sang"),
        ("nature", "Nature"),
        ("kawai", "Kawai"),
        ("ciel", "Ciel"),
        ("bigtron", "BigTron"),
        ("lantern", "Lantern"),
        ("crusher", "Crusher"),
        ("gdalf", "Gdalf"),
        ("darth", "Darth"),
        ("fremen", "Fremen"),
        ("bigmegatron", "BigMegatron"),
    )
    for tid, tlabel in theme_labels:
        item = Gtk.RadioMenuItem.new_with_label_from_widget(
            theme_group, app.tr(tlabel)
        )
        item.set_active(tid == getattr(app, "theme_name", "sombre"))
        if theme_group is None:
            theme_group = item
        item.connect(
            "toggled",
            lambda m, name=tid: app.set_theme(name) if m.get_active() else None,
        )
        themes_menu.append(item)
    appearance_menu.append(themes_item)
    appearance_menu.append(Gtk.SeparatorMenuItem())
    borders_item = Gtk.CheckMenuItem(label=app.tr("Bordures"))
    borders_item.set_active(bool(getattr(app, "window_borders", True)))
    borders_item.connect("toggled", app.toggle_window_borders)
    appearance_menu.append(borders_item)
    transparency_root = Gtk.MenuItem(label=app.tr("Transparence"))
    transparency_sub = Gtk.Menu()
    transparency_check = Gtk.CheckMenuItem(label=app.tr("Activer"))
    transparency_check.set_active(
        bool(getattr(app, "playlist_transparency", False))
    )
    transparency_check.connect("toggled", app._on_transparency_menu_toggled)
    transparency_sub.append(transparency_check)
    transparency_settings = Gtk.MenuItem(label=app.tr("Réglages…"))
    transparency_settings.connect("activate", app.show_transparency_settings)
    transparency_sub.append(transparency_settings)
    transparency_root.set_submenu(transparency_sub)
    appearance_menu.append(transparency_root)
    metadata_item = Gtk.CheckMenuItem(label=app.tr("Métadonnées"))
    metadata_item.set_active(bool(getattr(app, "show_metadata_panel", True)))
    metadata_item.connect("toggled", app._on_metadata_panel_menu_toggled)
    appearance_menu.append(metadata_item)
    reset_appearance = Gtk.MenuItem(label=app.tr("Réinitialisation"))
    reset_appearance.connect("activate", app.reset_appearance_defaults)
    appearance_menu.append(reset_appearance)
    return appearance_item


def _build_player_mode_submenu(app):
    menu = Gtk.Menu()
    hide_pl_item = Gtk.CheckMenuItem(label=app.tr("Pure vidéo"))
    hide_pl_item.set_active(bool(getattr(app, "hide_playlist_mode", False)))
    hide_pl_item.connect("toggled", app._on_hide_playlist_menu_toggled)
    menu.append(hide_pl_item)
    pure_sp_menu = Gtk.Menu()
    pure_sp_root = Gtk.MenuItem(label=app.tr("Pure spectre"))
    pure_sp_root.set_submenu(pure_sp_menu)
    pure_sp_item = Gtk.CheckMenuItem(label=app.tr("Activer"))
    pure_sp_item.set_active(bool(getattr(app, "pure_spectrum_mode", False)))
    pure_sp_item.connect("toggled", app._on_pure_spectrum_menu_toggled)
    pure_sp_menu.append(pure_sp_item)
    size_menu = Gtk.Menu()
    size_root = Gtk.MenuItem(label=app.tr("Taille"))
    size_root.set_submenu(size_menu)
    cur_sz = str(getattr(app, "pure_spectrum_size", "medium") or "medium").lower()
    radio_group = []
    for key, label in (
        ("compact", app.tr("Compacte")),
        ("medium", app.tr("Medium")),
        ("large", app.tr("Large")),
    ):
        it = Gtk.RadioMenuItem.new_with_label(radio_group, label)
        radio_group = it.get_group()
        it.set_active(cur_sz == key)
        def _on_sz(mi, k=key):
            if mi.get_active():
                try:
                    app.set_pure_spectrum_size(k)
                except Exception:
                    pass
        it.connect("toggled", _on_sz)
        size_menu.append(it)
    pure_sp_menu.append(size_root)
    menu.append(pure_sp_root)
    mini_menu = Gtk.Menu()
    mini_root = Gtk.MenuItem(label=app.tr("Mini-lecteur"))
    mini_root.set_submenu(mini_menu)
    mini_item = Gtk.CheckMenuItem(label=app.tr("Activer le mini-lecteur"))
    mini_item.set_active(bool(getattr(app, "mini_player_mode", False)))
    def _on_mini_toggled(mi):
        want = mi.get_active()
        if want != bool(getattr(app, "mini_player_mode", False)):
            app.toggle_mini_player()
    mini_item.connect("toggled", _on_mini_toggled)
    mini_menu.append(mini_item)
    mini_banner_item = Gtk.CheckMenuItem(label=app.tr("Bannière défilante"))
    mini_banner_item.set_active(bool(getattr(app, "mini_banner_enabled", True)))
    def _on_mini_banner_toggled(mi):
        want = mi.get_active()
        if want != bool(getattr(app, "mini_banner_enabled", True)):
            app.toggle_mini_banner()
    mini_banner_item.connect("toggled", _on_mini_banner_toggled)
    mini_menu.append(mini_banner_item)
    menu.append(mini_root)
    nano_menu = Gtk.Menu()
    nano_root = Gtk.MenuItem(label=app.tr("Nano-lecteur"))
    nano_root.set_submenu(nano_menu)
    nano_item = Gtk.CheckMenuItem(label=app.tr("Activer le nano-lecteur"))
    nano_item.set_active(bool(getattr(app, "nano_player_mode", False)))
    def _on_nano_toggled(mi):
        want = mi.get_active()
        if want != bool(getattr(app, "nano_player_mode", False)):
            app.toggle_nano_player()
    nano_item.connect("toggled", _on_nano_toggled)
    nano_menu.append(nano_item)
    nano_playlist_item = Gtk.CheckMenuItem(label=app.tr("Playlist"))
    nano_playlist_item.set_active(
        bool(getattr(app, "nano_playlist_enabled", False))
    )
    def _on_nano_playlist_toggled(mi):
        want = mi.get_active()
        if want != bool(getattr(app, "nano_playlist_enabled", False)):
            app.toggle_nano_playlist()
    nano_playlist_item.connect("toggled", _on_nano_playlist_toggled)
    nano_menu.append(nano_playlist_item)
    nano_vertical_menu = Gtk.Menu()
    nano_vertical_root = Gtk.MenuItem(label=app.tr("Vertical"))
    nano_vertical_root.set_submenu(nano_vertical_menu)
    nano_vertical_item = Gtk.CheckMenuItem(label=app.tr("Activer le mode vertical"))
    nano_vertical_item.set_active(bool(getattr(app, "nano_vertical", False)))
    def _on_nano_vertical_toggled(mi):
        want = mi.get_active()
        if want != bool(getattr(app, "nano_vertical", False)):
            app.toggle_nano_vertical()
    nano_vertical_item.connect("toggled", _on_nano_vertical_toggled)
    nano_vertical_menu.append(nano_vertical_item)
    nano_vertical_menu.append(Gtk.SeparatorMenuItem())
    side = getattr(app, "nano_playlist_side", "right") or "right"
    radio_right = Gtk.RadioMenuItem.new_with_label(
        None, app.tr("Playlist droite")
    )
    radio_left = Gtk.RadioMenuItem.new_with_label_from_widget(
        radio_right, app.tr("Playlist gauche")
    )
    radio_right.set_active(side != "left")
    radio_left.set_active(side == "left")
    def _on_side_right(mi):
        if mi.get_active():
            app.set_nano_playlist_side("right")
    def _on_side_left(mi):
        if mi.get_active():
            app.set_nano_playlist_side("left")
    radio_right.connect("toggled", _on_side_right)
    radio_left.connect("toggled", _on_side_left)
    nano_vertical_menu.append(radio_right)
    nano_vertical_menu.append(radio_left)
    nano_menu.append(nano_vertical_root)
    menu.append(nano_root)
    playlist_only_root = Gtk.MenuItem(label=app.tr("Sans lecteur"))
    playlist_only_sub = Gtk.Menu()
    playlist_only_root.set_submenu(playlist_only_sub)
    playlist_only_check = Gtk.CheckMenuItem(label=app.tr("Activer"))
    playlist_only_check.set_active(
        bool(getattr(app, "playlist_only_mode", False))
    )
    playlist_only_check.connect(
        "toggled", app._on_playlist_only_menu_toggled
    )
    playlist_only_sub.append(playlist_only_check)
    playlist_only_max = Gtk.CheckMenuItem(label=app.tr("Maximiser"))
    playlist_only_max.set_active(
        bool(getattr(app, "playlist_only_maximized", False))
    )
    playlist_only_max.set_sensitive(
        bool(getattr(app, "playlist_only_mode", False))
    )
    playlist_only_max.connect(
        "toggled", app._on_playlist_only_maximize_toggled
    )
    playlist_only_sub.append(playlist_only_max)
    menu.append(playlist_only_root)
    return menu


def _build_playlist_context_menu(app, filename=None, multi=False):
    old = getattr(app, "_playlist_context_menu", None)
    if old is not None:
        try: old.popdown()
        except Exception: pass
        try: old.destroy()
        except Exception: pass
        app._playlist_context_menu = None
    menu = Gtk.Menu()
    app._playlist_context_menu = menu
    add_files = Gtk.MenuItem(label=app.tr("Ajouter des fichiers"))
    add_files.connect("activate", lambda item: app._add_files_dialog())
    menu.append(add_files)
    add_folder = Gtk.MenuItem(label=app.tr("Ajouter un dossier"))
    add_folder.connect("activate", lambda item: app._add_folder_dialog())
    menu.append(add_folder)
    menu.append(Gtk.SeparatorMenuItem())
    if filename:
        play = Gtk.MenuItem(label=app.tr("Lire"))
        play.connect(
            "activate", lambda item, p=filename: app.play_file(p)
        )
        menu.append(play)
    stop_item = Gtk.MenuItem(label=app.tr("Stop"))
    stop_item.connect("activate", lambda item: app.stop())
    menu.append(stop_item)
    if filename and not multi:
        play_next_item = Gtk.MenuItem(label=app.tr("Lire ensuite"))
        play_next_item.connect(
            "activate",
            lambda item, p=filename: app.play_next_add(p),
        )
        menu.append(play_next_item)
    rep_track = Gtk.CheckMenuItem(label=app.tr("Répéter morceau"))
    rep_track.set_active(app.repeat_track_path is not None)
    def _on_rep_track(m, p=filename):
        try:
            if m.get_active():
                # Préférer le morceau actuellement en lecture si le clic droit
                # est sur lui (ou si aucun fichier précis n'est fourni).
                cur = getattr(app, "current_path", None)
                target = p or cur
                if cur and p:
                    def _norm(x):
                        if not isinstance(x, str): return x
                        if x.startswith(("http://", "https://", "cdda://", "dvd://", "bluray://")): return x
                        try: return os.path.abspath(x)
                        except Exception: return x
                    if _norm(p) == _norm(cur):
                        target = cur
                app.set_repeat_track_mode(True, target)
            else:
                if app.repeat_track_path is not None:
                    app.set_repeat_track_mode(False)
        except Exception:
            pass
    rep_track.connect("toggled", _on_rep_track)
    menu.append(rep_track)
    rep_pl = Gtk.CheckMenuItem(label=app.tr("Répéter playlist"))
    rep_pl.set_active(
        bool(app.repeat_mode) and app.repeat_track_path is None
    )
    def _on_rep_pl(m):
        try:
            if m.get_active():
                app.set_repeat_playlist_mode(True)
            else:
                if app.repeat_mode and app.repeat_track_path is None:
                    app.set_repeat_playlist_mode(False)
        except Exception:
            pass
    rep_pl.connect("toggled", _on_rep_pl)
    menu.append(rep_pl)
    if filename and not multi:
        metadata = Gtk.MenuItem(label=app.tr("Informations"))
        metadata.connect(
            "activate",
            lambda item, p=filename: app.show_metadata(p),
        )
        menu.append(metadata)
    menu.append(Gtk.SeparatorMenuItem())
    radios_sub = Gtk.Menu()
    radios_root = Gtk.MenuItem(label=app.tr("Radios"))
    radios_root.set_submenu(radios_sub)
    _fill_media_submenu(
        app, radios_sub, list(getattr(app, "radios", None) or []),
        lambda it: app.play_radio(it.get("url")),
        app.tr("Gérer les radios…"), app.manage_radios,
        "radio",
    )
    menu.append(radios_root)
    tvs_sub = Gtk.Menu()
    tvs_root = Gtk.MenuItem(label=app.tr("TV"))
    tvs_root.set_submenu(tvs_sub)
    _fill_media_submenu(
        app, tvs_sub, list(getattr(app, "tvs", None) or []),
        lambda it: app.play_tv(it.get("url"), it.get("name")),
        app.tr("Gérer la TV…"), app.manage_tvs,
        "tv",
    )
    menu.append(tvs_root)
    bouquets_root = Gtk.MenuItem(label=app.tr("Bouquet vidéos"))
    bouquets_sub = Gtk.Menu()
    bouquets_root.set_submenu(bouquets_sub)
    bouquets = getattr(app, "bouquets", None) or []
    if bouquets:
        for bouquet in bouquets:
            try:
                name = bouquet.get("name") or bouquet.get("url") or "?"
                url = bouquet.get("url") or ""
                item = Gtk.MenuItem(label=name)
                if url:
                    item.connect(
                        "activate",
                        lambda w, u=url: app.load_bouquet(u),
                    )
                bouquets_sub.append(item)
            except Exception: pass
        bouquets_sub.append(Gtk.SeparatorMenuItem())
    manage_bq = Gtk.MenuItem(label=app.tr("Gérer les bouquets…"))
    manage_bq.connect("activate", app.manage_bouquets)
    bouquets_sub.append(manage_bq)
    menu.append(bouquets_root)
    menu.append(Gtk.SeparatorMenuItem())
    mode_lecteur_root = Gtk.MenuItem(label=app.tr("Mode lecteur"))
    try:
        mode_lecteur_root.set_submenu(app._build_player_mode_submenu())
    except Exception as e:
        print("mode lecteur ctx:", e, file=sys.stderr)
    menu.append(mode_lecteur_root)
    menu.append(Gtk.SeparatorMenuItem())
    audio_opts_root = Gtk.MenuItem(label=app.tr("Options audio"))
    try:
        audio_opts_root.set_submenu(app._build_audio_options_submenu())
    except Exception as e:
        print("audio options menu:", e, file=sys.stderr)
    menu.append(audio_opts_root)
    try:
        menu.append(app._build_spectrum_menu_item())
    except Exception as e:
        print("spectrum menu:", e, file=sys.stderr)
    menu.append(Gtk.SeparatorMenuItem())
    try:
        for _mi in app._build_media_track_menu_items():
            menu.append(_mi)
    except Exception as e:
        print("tracks menu:", e, file=sys.stderr)
    menu.append(Gtk.SeparatorMenuItem())
    try:
        appearance_item = app._build_appearance_menu_item()
        if appearance_item is not None:
            menu.append(appearance_item)
    except Exception as e:
        print("playlist ctx appearance:", e, file=sys.stderr)
    menu.append(Gtk.SeparatorMenuItem())
    if filename:
        if multi:
            remove = Gtk.MenuItem(label=app.tr("Supprimer la sélection"))
            remove.connect("activate", lambda item: app.remove_selected())
            menu.append(remove)
        else:
            remove = Gtk.MenuItem(label=app.tr("Supprimer de la playlist"))
            remove.connect(
                "activate",
                lambda item, p=filename: app.remove_file(p),
            )
            menu.append(remove)
    clear = Gtk.MenuItem(label=app.tr("Vider la playlist"))
    clear.connect("activate", lambda item: app.clear_playlist())
    menu.append(clear)
    menu.append(Gtk.SeparatorMenuItem())
    quit_item = Gtk.MenuItem(label=app.tr("Quitter"))
    quit_item.connect("activate", lambda item: app.close())
    menu.append(quit_item)
    def _ctx_deact(m):
        if getattr(app, "_playlist_context_menu", None) is m:
            app._playlist_context_menu = None
        try:
            GLib.idle_add(m.destroy)
        except Exception:
            try: m.destroy()
            except Exception: pass
        return False
    menu.connect("deactivate", _ctx_deact)
    return menu


def _popup_playlist_menu_from_shortcut(app):
    tree = None
    if getattr(app, "nano_player_mode", False) and getattr(
        app, "nano_playlist_enabled", False
    ):
        tree = getattr(app, "nano_playlist_tree", None)
    if tree is None:
        tree = getattr(app, "tree", None)
    filename = None
    multi = False
    try:
        if tree is not None:
            model = tree.get_model()
            selection = tree.get_selection()
            paths = []
            try:
                _m, paths = selection.get_selected_rows()
            except Exception:
                paths = []
            multi = len(paths) > 1
            if paths:
                try:
                    it = model.get_iter(paths[0])
                    filename = model[it][app.COL_PATH]
                except Exception:
                    filename = None
            elif model is not None:
                try:
                    it = model.get_iter_first()
                    if it is not None:
                        filename = model[it][app.COL_PATH]
                        selection.unselect_all()
                        selection.select_iter(it)
                except Exception: pass
    except Exception: pass
    menu = app._build_playlist_context_menu(
        filename=filename, multi=multi
    )
    if menu is None: return
    menu.show_all()
    try:
        menu.popup_at_pointer(None)
    except Exception:
        try:
            target = tree if tree is not None else app
            menu.popup_at_widget(
                target,
                Gdk.Gravity.CENTER,
                Gdk.Gravity.NORTH_WEST,
                None,
            )
        except Exception:
            try:
                menu.popup(
                    None, None, None, None, 0, Gtk.get_current_event_time()
                )
            except Exception as e:
                print("playlist menu shortcut:", e, file=sys.stderr)


def _popup_add_media_menu(app, widget=None):
    old = getattr(app, "_add_media_menu", None)
    if old is not None:
        try: old.popdown()
        except Exception: pass
        try: old.destroy()
        except Exception: pass
        app._add_media_menu = None
    menu = Gtk.Menu()
    app._add_media_menu = menu
    item_files = Gtk.MenuItem(label=app.tr("Fichiers…"))
    item_files.connect(
        "activate", lambda *a: app._add_files_dialog()
    )
    menu.append(item_files)
    item_folder = Gtk.MenuItem(label=app.tr("Dossier…"))
    item_folder.connect(
        "activate", lambda *a: app._add_folder_dialog()
    )
    menu.append(item_folder)
    def _on_deactivate(m):
        if getattr(app, "_add_media_menu", None) is m:
            app._add_media_menu = None
        try:
            GLib.idle_add(m.destroy)
        except Exception:
            try: m.destroy()
            except Exception: pass
        return False
    menu.connect("deactivate", _on_deactivate)
    menu.show_all()
    try:
        if widget is not None:
            menu.popup_at_widget(
                widget,
                Gdk.Gravity.SOUTH_WEST,
                Gdk.Gravity.NORTH_WEST,
                None,
            )
        else:
            menu.popup_at_pointer(None)
    except Exception:
        try:
            menu.popup(None, None, None, None, 0, Gtk.get_current_event_time())
        except Exception as exc:
            print("add media menu:", exc, file=sys.stderr)

