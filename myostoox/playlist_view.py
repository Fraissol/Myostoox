# -*- coding: utf-8 -*-
"""Vue playlist de Myostoox : colonnes, filtre, tri, glisser-déposer,
réorganisation, persistance, ajout / suppression de médias, import / export,
playlist du nano-lecteur et file « Lire ensuite ».

Construction et gestion de la vue uniquement. Les actions de lecture restent
sur l'objet fenêtre : chaque fonction reçoit l'instance de Myostoox en
premier argument (`app`), exactement comme dans menus.py.

Les constantes et fonctions utilitaires définies dans le module principal
(PLAYLIST_FILE, is_stream, format_time, ...) sont injectées par
bind(globals()) au chargement du main : cela évite un import circulaire et
garantit que ce module utilise les mêmes objets que le main.
"""

import os
import sys
import json
import time
import threading

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gdk", "3.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk, GLib, Pango


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
PLAYLIST_FILE = None
PLAYLIST_COUNTDOWN_ENABLED = None
PLAYLIST_COUNTDOWN_PREFIX = None
trim_memory = None
atomic_write_json = None
is_stream = None
is_cdda = None
is_dvd = None
is_bluray = None
is_special_source = None
is_audio_file = None
is_video_file = None
is_pure_audio_file = None
format_time = None

_MAIN_NAMES = (
    "PLAYLIST_FILE",
    "PLAYLIST_COUNTDOWN_ENABLED",
    "PLAYLIST_COUNTDOWN_PREFIX",
    "trim_memory",
    "atomic_write_json",
    "is_stream",
    "is_cdda",
    "is_dvd",
    "is_bluray",
    "is_special_source",
    "is_audio_file",
    "is_video_file",
    "is_pure_audio_file",
    "format_time",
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
# Colonnes, rendu des cellules, compte à rebours
# ----------------------------------------------------------------------

def create_columns(app):
    definitions = [
        (app.tr("Titre"), app.COL_TITLE, 330),
        (app.tr("Artiste"), app.COL_ARTIST, 190),
        (app.tr("Album"), app.COL_ALBUM, 280),
        (app.tr("Durée"), app.COL_DURATION, 60),
    ]
    for title, sort_id, width in definitions:
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn(title, renderer)
        if sort_id == app.COL_DURATION:
            column.set_cell_data_func(
                renderer, app._playlist_cell_data, app.COL_DURATION_TEXT
            )
            renderer.set_property("xalign", 1.0)
        else:
            column.set_cell_data_func(
                renderer, app._playlist_cell_data, sort_id
            )
        column.set_resizable(True)
        column.set_min_width(50 if sort_id != app.COL_DURATION else 55)
        column.set_fixed_width(width)
        if sort_id == app.COL_DURATION:
            column.set_alignment(1.0)
            renderer.set_property("xpad", 2)
        column.set_sort_column_id(sort_id)
        column.connect("clicked", app.on_column_clicked)
        app.tree.append_column(column)


def _refresh_playlist_current_style(app):
    try:
        if getattr(app, "tree", None) is not None:
            app.tree.queue_draw()
    except Exception: pass
    try:
        nt = getattr(app, "nano_playlist_tree", None)
        if nt is not None and nt.get_visible():
            nt.queue_draw()
    except Exception: pass


def _path_is_missing(app, path):
    if not path or not isinstance(path, str) or is_special_source(path): return False
    now = time.monotonic()
    hit = getattr(app, "_missing_cache", {}).get(path)
    if hit and now - hit[1] < 5.0: return hit[0]
    missing = not os.path.isfile(path)
    if not hasattr(app, "_missing_cache") or app._missing_cache is None:
        app._missing_cache = {}
    app._missing_cache[path] = (missing, now)
    if len(app._missing_cache) > 1500:
        try:
            drop = len(app._missing_cache) // 4
            for _ in range(drop):
                app._missing_cache.pop(next(iter(app._missing_cache)))
        except Exception:
            app._missing_cache.clear()
    return missing


def _playlist_cell_data(app, column, cell, model, iterator, col_id):
    try:
        path = model.get_value(iterator, app.COL_PATH)
        missing = app._path_is_missing(path)
        text = model.get_value(iterator, col_id)
        text = "" if text is None else str(text)
        if missing and col_id == app.COL_TITLE:
            text = "⚠ " + text
        if col_id == app.COL_DURATION_TEXT and not missing and PLAYLIST_COUNTDOWN_ENABLED:
            try:
                remaining = app._playlist_countdown_seconds(path)
                if remaining is not None:
                    text = PLAYLIST_COUNTDOWN_PREFIX + format_time(remaining)
            except Exception:
                pass
        cell.set_property("text", text)
        is_current = (
            path
            and path == getattr(app, "current_path", None)
            and bool(getattr(app, "is_playing", False) or getattr(app, "is_paused", False))
        )
        try:
            cell.set_property(
                "weight",
                Pango.Weight.BOLD if is_current else Pango.Weight.NORMAL,
            )
        except Exception:
            try:
                cell.set_property(
                    "weight",
                    700 if is_current else 400,
                )
            except Exception: pass
        if missing:
            cell.set_property("foreground", "#a06060")
            try: cell.set_property("style", Pango.Style.ITALIC)
            except Exception: pass
        else:
            cell.set_property("foreground-set", False)
            try: cell.set_property("style", Pango.Style.NORMAL)
            except Exception: pass
    except Exception: pass


def _playlist_countdown_seconds(app, path):
    """Secondes restantes si `path` est la piste audio locale en cours
        (lecture ou pause). Ne modifie pas le ListStore."""
    try:
        if not PLAYLIST_COUNTDOWN_ENABLED:
            return None
        if not path or path != getattr(app, "current_path", None):
            return None
        if not (
            getattr(app, "is_playing", False)
            or getattr(app, "is_paused", False)
        ):
            return None
        if not is_pure_audio_file(path):
            return None
        duration = float(getattr(app, "current_duration", 0) or 0)
        if duration <= 0:
            return None
        position = max(
            0.0, float(getattr(app, "_last_known_position", 0.0) or 0.0)
        )
        return max(0, int(duration) - int(position))
    except Exception:
        return None


def _playlist_countdown_tick(app):
    """Demande un redessin de la playlist uniquement quand la seconde affichée change."""
    path = getattr(app, "current_path", None)
    rem = app._playlist_countdown_seconds(path)
    key = (path, rem) if rem is not None else None
    if key == getattr(app, "_pl_countdown_key", None):
        return
    app._pl_countdown_key = key
    app._refresh_playlist_current_style()

# ----------------------------------------------------------------------
# Filtre et recherche
# ----------------------------------------------------------------------

def playlist_filter_func(app, model, iterator, data):
    if not app.search_text: return True
    title = (model[iterator][app.COL_TITLE] or "").lower()
    artist = (model[iterator][app.COL_ARTIST] or "").lower()
    album = (model[iterator][app.COL_ALBUM] or "").lower()
    return (
        app.search_text in title
        or app.search_text in artist
        or app.search_text in album
    )


def on_search_changed(app, entry):
    app.search_text = entry.get_text().strip().lower()
    app.playlist_filter.refilter()


def _clear_playlist_search(app):
    app.search_text = ""
    entry = getattr(app, "search_entry", None)
    if entry is None: return
    try:
        entry.handler_block_by_func(app.on_search_changed)
    except Exception:
        try: entry.set_text("")
        except Exception: pass
        return
    try: entry.set_text("")
    except Exception: pass
    try: entry.handler_unblock_by_func(app.on_search_changed)
    except Exception: pass


def focus_search_entry(app):
    entry = getattr(app, "search_entry", None)
    if entry is None: return
    try:
        row = getattr(app, "search_row", None)
        if row is not None:
            row.show()
        entry.show()
    except Exception: pass
    try:
        entry.grab_focus()
        try: entry.select_region(0, -1)
        except Exception: pass
    except Exception as exc:
        print("focus_search:", exc, file=sys.stderr)

# ----------------------------------------------------------------------
# Tri
# ----------------------------------------------------------------------

def compare_text_values(app, value1, value2):
    value1 = app.normalize_sort_text(value1)
    value2 = app.normalize_sort_text(value2)
    if value1 < value2: return -1
    if value1 > value2: return 1
    return 0


def compare_title(app, model, iterator1, iterator2, data):
    return app.compare_text_values(
        model[iterator1][app.COL_TITLE],
        model[iterator2][app.COL_TITLE]
    )


def compare_artist(app, model, iterator1, iterator2, data):
    return app.compare_text_values(
        model[iterator1][app.COL_ARTIST],
        model[iterator2][app.COL_ARTIST]
    )


def compare_album(app, model, iterator1, iterator2, data):
    return app.compare_text_values(
        model[iterator1][app.COL_ALBUM],
        model[iterator2][app.COL_ALBUM]
    )


def compare_duration(app, model, iterator1, iterator2, data):
    duration1 = float(model[iterator1][app.COL_DURATION] or 0)
    duration2 = float(model[iterator2][app.COL_DURATION] or 0)
    if duration1 < duration2: return -1
    if duration1 > duration2: return 1
    return 0


def on_column_clicked(app, column):
    column_id = column.get_sort_column_id()
    if column_id == app.sort_column:
        app.sort_ascending = not app.sort_ascending
    else:
        app.sort_column = column_id
        app.sort_ascending = True
    order = (
        Gtk.SortType.ASCENDING
        if app.sort_ascending
        else Gtk.SortType.DESCENDING
    )
    app.playlist.set_sort_column_id(column_id, order)
    for current_column in app.tree.get_columns():
        current_column.set_sort_indicator(False)
    column.set_sort_indicator(True)
    column.set_sort_order(order)
    app.playlist_filter.refilter()

# ----------------------------------------------------------------------
# Glisser-déposer et réorganisation
# ----------------------------------------------------------------------

def setup_drag_and_drop(app):
    targets = [Gtk.TargetEntry.new("text/uri-list", 0, 0)]
    app.drag_dest_set(Gtk.DestDefaults.ALL, targets, Gdk.DragAction.COPY)
    app.connect("drag-data-received", app.on_drag_data_received)
    app._setup_playlist_reorder()


def on_drag_data_received(app, widget, context, x, y, selection, info, timestamp):
    try:
        app._clear_playlist_search()
    except Exception:
        app.search_text = ""
    try:
        uris = selection.get_uris() or []
    except Exception:
        uris = []
    for uri in uris:
        try:
            path = GLib.filename_from_uri(uri)[0]
        except Exception:
            if is_stream(uri):
                app.add_file(uri)
            continue
        if os.path.isdir(path):
            app.add_directory(path)
        elif is_audio_file(path) or is_video_file(path):
            app.add_file(path)
    try: context.finish(True, False, timestamp)
    except Exception: pass


def _setup_playlist_reorder(app):
    if not hasattr(app, "tree") or app.tree is None: return
    app._pl_src_child_index = None
    app._pl_src_indices = []
    app._pl_drag_armed = False
    app._pl_start_y = 0.0
    app._pl_suppress_select = False
    try:
        app.tree.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.BUTTON1_MOTION_MASK
        )
        app.tree.connect(
            "button-release-event", app._on_playlist_reorder_release
        )
        app.tree.connect(
            "motion-notify-event", app._on_playlist_reorder_motion
        )
    except Exception as e:
        print("Playlist reorder setup:", e, file=sys.stderr)


def _filter_path_to_child_index(app, fpath):
    if fpath is None: return None
    try:
        cpath = app.playlist_filter.convert_path_to_child_path(fpath)
        if cpath is None: return None
        return cpath.get_indices()[0]
    except Exception:
        return None


def _playlist_collect_selected_indices(app, tree, prefer_idx=None):
    indices = []
    try:
        _model, paths = tree.get_selection().get_selected_rows()
        for p in paths:
            ci = app._filter_path_to_child_index(p)
            if ci is not None:
                indices.append(int(ci))
    except Exception:
        indices = []
    if prefer_idx is not None:
        prefer_idx = int(prefer_idx)
        if prefer_idx not in indices:
            indices = [prefer_idx]
    return sorted(set(indices))


def _playlist_left_button_press(app, tree, event):
    app._pl_src_child_index = None
    app._pl_src_indices = []
    app._pl_drag_armed = False
    app._pl_start_y = float(event.y)
    app._pl_suppress_select = False
    hit = tree.get_path_at_pos(int(event.x), int(event.y))
    if hit is None: return False
    path = hit[0]
    idx = app._filter_path_to_child_index(path)
    ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
    shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
    sel = tree.get_selection()
    if ctrl or shift:
        if idx is not None:
            app._pl_src_child_index = int(idx)
            app._pl_src_indices = app._playlist_collect_selected_indices(
                tree, prefer_idx=idx
            )
        return False
    try:
        _model, paths = sel.get_selected_rows()
        multi = len(paths) > 1
        already = sel.path_is_selected(path)
    except Exception:
        multi = False
        already = False
    if already and multi:
        app._pl_src_child_index = int(idx) if idx is not None else None
        app._pl_src_indices = app._playlist_collect_selected_indices(
            tree, prefer_idx=idx
        )
        app._pl_suppress_select = True
        return True
    if not already:
        try:
            sel.unselect_all()
            sel.select_path(path)
            tree.set_cursor(path)
        except Exception: pass
    if idx is not None:
        app._pl_src_child_index = int(idx)
        app._pl_src_indices = [int(idx)]
    return False


def _on_playlist_reorder_motion(app, tree, event):
    if not (event.state & Gdk.ModifierType.BUTTON1_MASK): return False
    if app._pl_src_child_index is None and not app._pl_src_indices: return False
    if abs(float(event.y) - app._pl_start_y) <= 8: return False
    if not app._pl_drag_armed:
        try:
            app._pl_src_indices = app._playlist_collect_selected_indices(
                tree, prefer_idx=app._pl_src_child_index
            )
        except Exception: pass
        app._pl_drag_armed = True
    return False


def _on_playlist_reorder_release(app, tree, event):
    if event.button != 1: return False
    src = app._pl_src_child_index
    src_indices = list(app._pl_src_indices or [])
    armed = app._pl_drag_armed
    app._pl_src_child_index = None
    app._pl_src_indices = []
    app._pl_drag_armed = False
    app._pl_suppress_select = False
    if not armed: return False
    if not src_indices and src is not None:
        src_indices = [int(src)]
    if not src_indices: return False
    hit = tree.get_path_at_pos(int(event.x), int(event.y))
    if hit is None: return False
    dest = app._filter_path_to_child_index(hit[0])
    if dest is None: return False
    try:
        cell_y = hit[3] if len(hit) > 3 else 0
        col = hit[1]
        cell_h = 24
        if col is not None:
            cell_h = max(1, tree.get_background_area(hit[0], col).height)
        if cell_y >= cell_h / 2:
            dest = dest + 1
    except Exception: pass
    if len(src_indices) == 1 and dest in (
        src_indices[0],
        src_indices[0] + 1,
    ):
        return False
    GLib.idle_add(app._playlist_move_indices, list(src_indices), int(dest))
    return False


def _playlist_move_indices(app, src_indices, dest_idx):
    try:
        n = app.playlist.iter_n_children(None)
        if n <= 1: return False
        src_set = {int(i) for i in src_indices if 0 <= int(i) < n}
        src_indices = sorted(src_set)
        if not src_indices: return False
        dest_idx = max(0, min(int(dest_idx), n))
        rows = []
        it = app.playlist.get_iter_first()
        while it is not None:
            rows.append([app.playlist.get_value(it, c) for c in range(6)])
            it = app.playlist.iter_next(it)
        moving = [rows[i] for i in src_indices]
        remaining = [rows[i] for i in range(n) if i not in src_set]
        removed_before = sum(1 for i in src_indices if i < dest_idx)
        insert_at = max(0, min(dest_idx - removed_before, len(remaining)))
        new_rows = remaining[:insert_at] + moving + remaining[insert_at:]
        try:
            unsorted = getattr(
                Gtk, "TREE_SORTABLE_UNSORTED_SORT_COLUMN_ID", -2
            )
            app.playlist.set_sort_column_id(
                unsorted, Gtk.SortType.ASCENDING
            )
        except Exception: pass
        _sel = app.tree.get_selection()
        _blocked = False
        try:
            _sel.handler_block_by_func(app.selection_changed)
            _blocked = True
        except Exception: pass
        try:
            app.playlist.clear()
            for row in new_rows:
                app.playlist.append(row)
        finally:
            if _blocked:
                try: _sel.handler_unblock_by_func(app.selection_changed)
                except Exception: pass
        try:
            sel = app.tree.get_selection()
            sel.unselect_all()
            for offset in range(len(moving)):
                path = Gtk.TreePath.new_from_indices([insert_at + offset])
                fpath = app.playlist_filter.convert_child_path_to_path(path)
                if fpath is not None:
                    sel.select_path(fpath)
            first = Gtk.TreePath.new_from_indices([insert_at])
            ffirst = app.playlist_filter.convert_child_path_to_path(first)
            if ffirst is not None:
                app.tree.scroll_to_cell(ffirst, None, False, 0, 0)
        except Exception: pass
        try: app.save_playlist()
        except Exception: pass
    except Exception as e:
        print("Playlist move:", e, file=sys.stderr)
    return False

# ----------------------------------------------------------------------
# Persistance de la playlist
# ----------------------------------------------------------------------

def save_playlist(app):
    if getattr(app, "bouquet_active", False): return
    try:
        atomic_write_json(PLAYLIST_FILE, app.get_paths())
    except Exception as exc:
        print("Impossible de sauvegarder la playlist :", exc, file=sys.stderr)


def load_playlist(app):
    try:
        restored = app._restore_playlist_from_disk(quiet=False)
    except Exception as e:
        print("Impossible de charger la playlist :", e, file=sys.stderr)
        restored = 0
    if restored:
        try:
            app.status_label.set_text(
                f"{restored}" + app.tr(" fichier(s) restauré(s)")
            )
        except Exception: pass


def _restore_playlist_from_disk(app, quiet=True):
    if not os.path.isfile(PLAYLIST_FILE): return 0
    try:
        with open(PLAYLIST_FILE, "r", encoding="utf-8") as file:
            paths = json.load(file)
    except Exception as e:
        print("Impossible de lire la playlist :", e, file=sys.stderr)
        return 0
    if not isinstance(paths, list): return 0
    usable = [
        p for p in paths
        if isinstance(p, str) and p.strip()
    ]
    restored = 0
    prev_flag = getattr(app, "_restoring_playlist", False)
    app._restoring_playlist = True
    try:
        for filename in usable:
            try:
                app._playlist_append_path(filename)
                restored += 1
            except Exception as exc:
                print("restore path:", filename, exc, file=sys.stderr)
    finally:
        app._restoring_playlist = prev_flag
    if not quiet and restored:
        try:
            app.status_label.set_text(
                f"{restored}" + app.tr(" fichier(s) restauré(s)")
            )
        except Exception: pass
    return restored


def _playlist_append_path(app, filename):
    title, artist, album, year, duration, cover, technical = \
        app.get_metadata(filename, load_cover=False)
    return app.playlist.append([
        filename,
        title,
        artist,
        album,
        format_time(duration),
        float(duration),
    ])


def _playlist_views_detach_clear_reattach(app, clear_cache=True):
    tree = getattr(app, "tree", None)
    nano = getattr(app, "nano_playlist_tree", None)
    flt = getattr(app, "playlist_filter", None)
    for t in (tree, nano):
        if t is not None:
            try: t.set_model(None)
            except Exception: pass
    try: app.playlist.clear()
    except Exception: pass
    if clear_cache:
        try: app.metadata_cache.clear()
        except Exception: pass
        try:
            if isinstance(getattr(app, "_missing_cache", None), dict):
                app._missing_cache.clear()
        except Exception: pass
        try:
            cache = getattr(app, "_cover_pixbuf_cache", None)
            if cache is not None and hasattr(cache, "clear"):
                cache.clear()
        except Exception: pass
    if tree is not None:
        try:
            tree.set_model(flt if flt is not None else app.playlist)
        except Exception as e:
            print("rebind tree:", e, file=sys.stderr)
    if nano is not None:
        try: nano.set_model(app.playlist)
        except Exception: pass
    try:
        if flt is not None:
            flt.refilter()
    except Exception: pass
    try:
        sc = getattr(app, "playlist_scroll", None)
        if sc is not None:
            sc.get_vadjustment().set_value(0)
            sc.get_hadjustment().set_value(0)
    except Exception: pass

# ----------------------------------------------------------------------
# Ajout de médias
# ----------------------------------------------------------------------

def _ingest_media_paths(app, paths):
    try:
        app._clear_playlist_search()
    except Exception:
        app.search_text = ""
    added_files = []
    directories = []
    for raw in paths:
        if not raw: continue
        try:
            p = (
                os.path.abspath(os.path.expanduser(raw))
                if not is_stream(raw)
                else raw
            )
        except Exception:
            p = raw
        try:
            if is_stream(p):
                app.add_file(p, save=False, scroll_to=False)
                added_files.append(p)
            elif os.path.isdir(p):
                directories.append(p)
            elif is_audio_file(p) or is_video_file(p):
                app.add_file(p, save=False, scroll_to=False)
                added_files.append(p)
        except Exception: pass
    for directory in directories:
        try: app.add_directory(directory)
        except Exception: pass
    if added_files:
        try: app.save_playlist()
        except Exception: pass
        try:
            GLib.idle_add(app._refresh_playlist_scroll_adjustments)
            GLib.idle_add(app._scroll_playlist_to_end)
        except Exception: pass
        if len(added_files) == 1 and not directories:
            try: app.play_file(added_files[0])
            except Exception: pass


def add_directory(app, directory):
    try:
        app._clear_playlist_search()
    except Exception:
        app.search_text = ""
    app.status_label.set_text(app.tr("Analyse du dossier…"))
    def worker():
        files = []
        try:
            for root, dirs, names in os.walk(directory):
                for name in names:
                    path = os.path.join(root, name)
                    if is_audio_file(path) or is_video_file(path):
                        files.append(path)
            files.sort(key=lambda p: p.lower())
        except Exception as e:
            msg = str(e)
            GLib.idle_add(
                lambda: app.status_label.set_text(msg) or False
            )
            return
        GLib.idle_add(app._add_directory_files, files)
    threading.Thread(target=worker, daemon=True, name="myostoox-scan-dir").start()


def _add_directory_files(app, files):
    for path in files:
        try: app.add_file(path, save=False, scroll_to=False)
        except Exception: pass
    if files:
        try: app.save_playlist()
        except Exception: pass
        try:
            GLib.idle_add(app._refresh_playlist_scroll_adjustments)
            GLib.idle_add(app._scroll_playlist_to_end)
        except Exception: pass
    app.status_label.set_text(
        f"{len(files)}" + app.tr(" fichier(s) ajouté(s)")
    )
    return False


def add_file(app, filename, save=True, scroll_to=True):
    if not getattr(app, "_restoring_playlist", False):
        try: app.dismiss_bouquet_playlist()
        except Exception: pass
    tree_iter = app._playlist_append_path(filename)
    if save and not getattr(app, "bouquet_active", False):
        app.save_playlist()
    try:
        if getattr(app, "playlist_filter", None) is not None:
            app.playlist_filter.refilter()
    except Exception: pass
    try:
        tree = getattr(app, "tree", None)
        if tree is not None:
            tree.queue_draw()
    except Exception: pass
    if scroll_to:
        try:
            child_path = app.playlist.get_path(tree_iter)
        except Exception:
            child_path = None
        def _after_add():
            try: app._refresh_playlist_scroll_adjustments()
            except Exception: pass
            if child_path is not None:
                try:
                    app._scroll_playlist_to_path(child_path)
                except Exception:
                    try: app._scroll_playlist_to_end()
                    except Exception: pass
            return False
        GLib.idle_add(_after_add)


def get_paths(app):
    paths = []
    iterator = app.playlist.get_iter_first()
    while iterator is not None:
        paths.append(app.playlist[iterator][app.COL_PATH])
        iterator = app.playlist.iter_next(iterator)
    return paths

# ----------------------------------------------------------------------
# Sélection, activation, défilement
# ----------------------------------------------------------------------

def selection_changed(app, selection):
    model, paths = selection.get_selected_rows()
    if not paths:
        app._refresh_bottom_after_selection_cleared()
        return
    try:
        cursor_path, _col = app.tree.get_cursor()
    except Exception:
        cursor_path = None
    path = cursor_path if cursor_path is not None else paths[-1]
    try:
        iterator = model.get_iter(path)
    except Exception:
        return
    if iterator is None: return
    filename = model[iterator][app.COL_PATH]
    app._pending_selection_path = filename
    try:
        app._info_generation = int(getattr(app, "_info_generation", 0)) + 1
    except Exception:
        app._info_generation = 1
    try:
        cache = getattr(app, "_cover_pixbuf_cache", None) or {}
        if filename in cache:
            app.cover.set_from_pixbuf(cache[filename])
    except Exception: pass
    tid = getattr(app, "_selection_info_timeout_id", 0) or 0
    if tid:
        try: GLib.source_remove(tid)
        except Exception: pass
    app._selection_info_timeout_id = GLib.timeout_add(
        120, app._selection_info_timeout
    )


def _selection_info_timeout(app):
    app._selection_info_timeout_id = 0
    filename = getattr(app, "_pending_selection_path", None)
    app._pending_selection_path = None
    if filename:
        try: app.update_information(filename)
        except Exception: pass
    return False


def row_activated(app, tree, path, column):
    model = tree.get_model()
    iterator = model.get_iter(path)
    if iterator is None: return
    filename = model[iterator][app.COL_PATH]
    try:
        sel = tree.get_selection()
        sel.unselect_all()
        sel.select_path(path)
        tree.set_cursor(path)
    except Exception: pass
    app.play_file(filename)


def _refresh_playlist_scroll_adjustments(app):
    scroll = getattr(app, "playlist_scroll", None)
    tree = getattr(app, "tree", None)
    if scroll is None or tree is None: return False
    try:
        tree.queue_resize()
        scroll.queue_resize()
    except Exception: pass
    try:
        vadj = scroll.get_vadjustment()
        if vadj is not None:
            vadj.changed()
            upper = float(vadj.get_upper() or 0)
            page = float(vadj.get_page_size() or 0)
            value = float(vadj.get_value() or 0)
            if upper > page and value + page >= upper - 4.0:
                vadj.set_value(max(0.0, upper - page))
    except Exception: pass
    return False


def _scroll_playlist_to_path(app, child_path):
    try:
        if child_path is None or getattr(app, "tree", None) is None: return False
        fpath = child_path
        try:
            if getattr(app, "playlist_filter", None) is not None:
                converted = app.playlist_filter.convert_child_path_to_path(
                    child_path
                )
                if converted is not None:
                    fpath = converted
        except Exception: pass
        if fpath is None: return False
        app.tree.scroll_to_cell(fpath, None, True, 1.0, 0.0)
        try: app.tree.set_cursor(fpath, None, False)
        except Exception: pass
    except Exception: pass
    return False


def _scroll_playlist_to_end(app):
    try:
        filt = getattr(app, "playlist_filter", None)
        if filt is None: return False
        n = filt.iter_n_children(None)
        if n <= 0: return False
        path = Gtk.TreePath.new_from_indices([n - 1])
        app.tree.scroll_to_cell(path, None, True, 1.0, 0.0)
        app._refresh_playlist_scroll_adjustments()
    except Exception:
        try: app._refresh_playlist_scroll_adjustments()
        except Exception: pass
    return False


def _selected_playlist_path(app):
    try:
        selection = app.tree.get_selection()
        model, paths = selection.get_selected_rows()
        if not paths:
            return None
        try:
            cursor_path, _ = app.tree.get_cursor()
        except Exception:
            cursor_path = None
        path = cursor_path if cursor_path is not None else paths[0]
        iterator = model.get_iter(path)
        if iterator is not None:
            return model[iterator][app.COL_PATH]
    except Exception:
        pass
    return None


def _active_playlist_tree(app):
    try:
        if (
            getattr(app, "nano_player_mode", False)
            and getattr(app, "nano_playlist_enabled", False)
        ):
            nt = getattr(app, "nano_playlist_tree", None)
            if nt is not None: return nt
    except Exception: pass
    return getattr(app, "tree", None)


def move_playlist_selection(app, direction):
    tree = app._active_playlist_tree()
    if tree is None: return
    model = tree.get_model()
    if model is None: return
    selection = tree.get_selection()
    try:
        current_path, current_column = tree.get_cursor()
    except Exception:
        current_path, current_column = None, None
    if current_path is None:
        try:
            model_sel, paths = selection.get_selected_rows()
            if paths:
                current_path = paths[0]
        except Exception: pass
    if current_path is None:
        target_path = Gtk.TreePath.new_first()
    else:
        target_path = current_path.copy()
        if direction < 0:
            if not target_path.prev(): return
        else:
            target_path.next()
    try:
        model.get_iter(target_path)
    except (ValueError, TypeError):
        return
    try:
        selection.unselect_all()
        selection.select_path(target_path)
        tree.set_cursor(target_path, current_column, False)
        tree.scroll_to_cell(target_path, None, True, 0.5, 0)
    except Exception: pass


def _update_playlist_duration(app, filename, duration):
    try:
        iterator = app.playlist.get_iter_first()
        while iterator is not None:
            if app.playlist[iterator][app.COL_PATH] == filename:
                old = float(app.playlist[iterator][app.COL_DURATION] or 0)
                if old <= 0 or abs(old - duration) > 1.0:
                    app.playlist[iterator][app.COL_DURATION_TEXT] = format_time(duration)
                    app.playlist[iterator][app.COL_DURATION] = float(duration)
                    if filename in app.metadata_cache:
                        app.metadata_cache[filename]["duration"] = duration
                        try:
                            app._disk_meta_store(filename, app.metadata_cache[filename])
                        except Exception: pass
                return
            iterator = app.playlist.iter_next(iterator)
    except Exception: pass

# ----------------------------------------------------------------------
# Suppression
# ----------------------------------------------------------------------

def on_tree_button_press(app, tree, event):
    if event.button == 1: return app._playlist_left_button_press(tree, event)
    if event.button != 3: return False
    result = tree.get_path_at_pos(int(event.x), int(event.y))
    filename = None
    multi = False
    selection = tree.get_selection()
    model = tree.get_model()
    if result is not None:
        path = result[0]
        if not selection.path_is_selected(path):
            selection.unselect_all()
            selection.select_path(path)
        try:
            iterator = model.get_iter(path)
            if iterator is not None:
                filename = model[iterator][app.COL_PATH]
        except Exception:
            filename = None
        try:
            _m, sel_paths = selection.get_selected_rows()
            multi = len(sel_paths) > 1
        except Exception:
            multi = False
    else:
        try:
            selection.unselect_all()
        except Exception:
            pass
    menu = app._build_playlist_context_menu(
        filename=filename, multi=multi
    )
    if menu is None: return False
    menu.show_all()
    menu.popup_at_pointer(event)
    return True


def remove_selected(app):
    selection = app.tree.get_selection()
    model, paths = selection.get_selected_rows()
    if not paths: return
    filenames = []
    for path in paths:
        try:
            it = model.get_iter(path)
            if it is not None:
                filenames.append(model[it][app.COL_PATH])
        except Exception: pass
    for filename in filenames:
        app.remove_file(filename)


def remove_file(app, filename):
    iterator = app.playlist.get_iter_first()
    while iterator is not None:
        if app.playlist[iterator][app.COL_PATH] == filename:
            was_current = (filename == app.current_path)
            if was_current:
                app.stop()
                app.current_path = None
            app.playlist.remove(iterator)
            try:
                if filename in app.metadata_cache:
                    del app.metadata_cache[filename]
            except Exception: pass
            try:
                if getattr(app, "_missing_cache", None) is not None:
                    app._missing_cache.pop(filename, None)
            except Exception: pass
            try:
                if getattr(app, "_cover_pixbuf_cache", None) is not None:
                    app._cover_pixbuf_cache.pop(filename, None)
            except Exception: pass
            app.save_playlist()
            if was_current or len(app.playlist) == 0:
                app._clear_now_playing_display(reset_time=(was_current or len(app.playlist) == 0))
                if len(app.playlist) == 0:
                    try: app.status_label.set_text(app.tr("Playlist vide"))
                    except Exception: pass
            return
        iterator = app.playlist.iter_next(iterator)


def clear_playlist(app):
    if getattr(app, "bouquet_active", False):
        app.dismiss_bouquet_playlist()
        app.status_label.set_text(app.tr("Playlist vide"))
        return
    app.bouquet_active = False
    try: app.stop()
    except Exception: pass
    try:
        for attr in ("_video_probe_cache", "_mkv_probe_cache", "_sub_lang_cache", "_discover_info_cache"):
            c = getattr(app, attr, None)
            if c is not None:
                c.clear()
    except Exception:
        pass
    try:
        trim_memory(force=True, full=True)
    except Exception:
        pass
    app.current_path = None
    app.current_duration = 0
    app._last_known_position = 0.0
    try:
        app.position_scale.set_range(0, 1)
        app.position_scale.set_value(0)
    except Exception: pass
    try: app.time_label.set_text("0:00 • 0:00")
    except Exception: pass
    try:
        app._clear_playlist_search()
    except Exception:
        app.search_text = ""
    try:
        app._playlist_views_detach_clear_reattach(clear_cache=True)
    except Exception as e:
        print("clear_playlist:", e, file=sys.stderr)
    try: app.save_playlist()
    except Exception: pass
    try: app._clear_now_playing_display(reset_time=True)
    except Exception: pass
    try: app.status_label.set_text(app.tr("Playlist vide"))
    except Exception: pass
    try: GLib.idle_add(lambda: (trim_memory(force=True, full=True), False)[1])
    except Exception: pass

# ----------------------------------------------------------------------
# Playlist du nano-lecteur
# ----------------------------------------------------------------------

def _build_nano_playlist_panel(app, main):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    try:
        box.get_style_context().add_class("nano-playlist-box")
        box.get_style_context().add_class("playlist-box")
    except Exception: pass
    box.set_no_show_all(True)
    box.hide()
    app.nano_playlist_box = box
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    try: scroll.set_overlay_scrolling(False)
    except Exception: pass
    try:
        scroll.get_style_context().add_class("playlist-scroll")
        scroll.get_style_context().add_class("nano-playlist-scroll")
    except Exception: pass
    scroll.set_no_show_all(True)
    app.nano_playlist_scroll = scroll
    tree = Gtk.TreeView(model=app.playlist)
    tree.set_headers_visible(False)
    tree.set_enable_search(False)
    tree.set_no_show_all(True)
    try: tree.get_selection().set_mode(Gtk.SelectionMode.SINGLE)
    except Exception: pass
    try: tree.get_style_context().add_class("nano-playlist-tree")
    except Exception: pass
    for col_id in (app.COL_TITLE, app.COL_ARTIST):
        col = Gtk.TreeViewColumn()
        cell = Gtk.CellRendererText()
        try: cell.set_property("ellipsize", Pango.EllipsizeMode.END)
        except Exception: pass
        col.pack_start(cell, True)
        col.set_cell_data_func(cell, app._playlist_cell_data, col_id)
        col.set_expand(True)
        tree.append_column(col)
    tree.set_can_focus(True)
    tree.connect("row-activated", app._nano_playlist_row_activated)
    tree.connect("key-press-event", app._on_nano_playlist_key_press)
    app.nano_playlist_tree = tree
    scroll.add(tree)
    box.pack_start(scroll, True, True, 0)
    main.pack_start(box, False, False, 0)


def _nano_playlist_row_activated(app, tree, path, column):
    try:
        if path is None or tree is None: return
        model = tree.get_model()
        if model is None: return
        try:
            it = model.get_iter(path)
        except Exception:
            return
        if it is None: return
        filename = model.get_value(it, app.COL_PATH)
        if not filename or not isinstance(filename, str): return
        app.play_file(filename)
    except Exception as e:
        print("nano playlist activate:", e, file=sys.stderr)


def _on_nano_playlist_key_press(app, tree, event):
    try:
        key = Gdk.keyval_name(Gdk.keyval_to_lower(event.keyval)) or ""
    except Exception:
        key = ""
    if key in ("up", "kp_up"):
        app.move_playlist_selection(-1)
        return True
    if key in ("down", "kp_down"):
        app.move_playlist_selection(1)
        return True
    if key in ("return", "kp_enter"):
        try:
            model, paths = tree.get_selection().get_selected_rows()
            if paths and model is not None:
                it = model.get_iter(paths[0])
                filename = model.get_value(it, app.COL_PATH)
                if filename:
                    app.play_file(filename)
                    return True
        except Exception: pass
    return False


def _hide_nano_playlist_panel(app):
    box = getattr(app, "nano_playlist_box", None)
    if box is None: return
    for w in (
        box,
        getattr(app, "nano_playlist_scroll", None),
        getattr(app, "nano_playlist_tree", None),
    ):
        if w is None: continue
        try: w.set_no_show_all(True)
        except Exception: pass
        try: w.hide()
        except Exception: pass
    try: box.set_size_request(-1, 0)
    except Exception: pass

# ----------------------------------------------------------------------
# Import / export
# ----------------------------------------------------------------------

def import_playlist_file(app, *args):
    dialog = Gtk.FileChooserDialog(
        title=app.tr("Importer une playlist…"),
        parent=app,
        action=Gtk.FileChooserAction.OPEN,
    )
    dialog.add_button(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL)
    dialog.add_button(Gtk.STOCK_OPEN, Gtk.ResponseType.OK)
    filt = Gtk.FileFilter()
    filt.set_name("M3U / PLS")
    filt.add_pattern("*.m3u")
    filt.add_pattern("*.m3u8")
    filt.add_pattern("*.pls")
    dialog.add_filter(filt)
    resp = dialog.run()
    path = dialog.get_filename()
    dialog.destroy()
    if resp != Gtk.ResponseType.OK or not path: return
    try:
        paths = app._parse_playlist_file(path)
    except Exception as e:
        print("import playlist:", e, file=sys.stderr)
        paths = []
    added = 0
    for p in paths:
        if not p: continue
        if (
            is_stream(p)
            or is_cdda(p)
            or is_dvd(p)
            or is_bluray(p)
            or os.path.isfile(p)
        ):
            try:
                app.add_file(p, save=False)
                added += 1
            except Exception: pass
    if added:
        app.save_playlist()
        app.status_label.set_text(
            f"{added} "
            + app.tr("fichier(s) ajouté(s)")
            + " — "
            + app.tr("Playlist importée")
        )
        try: app.tree.queue_draw()
        except Exception: pass
    else:
        app.status_label.set_text(
            app.tr("Aucun fichier valide dans la playlist")
        )


def export_playlist_file(app, *args):
    paths = app.get_paths()
    if not paths:
        app.status_label.set_text(
            app.tr("Aucun fichier valide dans la playlist")
        )
        return
    dialog = Gtk.FileChooserDialog(
        title=app.tr("Exporter la playlist…"),
        parent=app,
        action=Gtk.FileChooserAction.SAVE,
    )
    dialog.add_button(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL)
    dialog.add_button(Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
    dialog.set_current_name("playlist.m3u")
    dialog.set_do_overwrite_confirmation(True)
    filt = Gtk.FileFilter()
    filt.set_name("M3U")
    filt.add_pattern("*.m3u")
    filt.add_pattern("*.m3u8")
    dialog.add_filter(filt)
    filt2 = Gtk.FileFilter()
    filt2.set_name("PLS")
    filt2.add_pattern("*.pls")
    dialog.add_filter(filt2)
    resp = dialog.run()
    out = dialog.get_filename()
    dialog.destroy()
    if resp != Gtk.ResponseType.OK or not out: return
    try:
        low = out.lower()
        if low.endswith(".pls"):
            app._write_pls(out, paths)
        else:
            if not (low.endswith(".m3u") or low.endswith(".m3u8")):
                out = out + ".m3u"
            app._write_m3u(out, paths)
        app.status_label.set_text(
            app.tr("Playlist exportée")
            + " — "
            + os.path.basename(out)
        )
    except Exception as e:
        print("export playlist:", e, file=sys.stderr)
        app.status_label.set_text(str(e))


def _parse_playlist_file(app, path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    base = os.path.dirname(os.path.abspath(path))
    low = path.lower()
    results = []
    if low.endswith(".pls"):
        entries = {}
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("[") or "=" not in line: continue
            k, v = line.split("=", 1)
            entries[k.strip().lower()] = v.strip()
        for i in range(1, len(entries) + 2):
            key = "file%d" % i
            if key in entries:
                results.append(entries[key])
    else:
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#"): continue
            results.append(line)
    resolved = []
    for p in results:
        p = p.strip().strip('"')
        if not p: continue
        if is_stream(p) or "://" in p:
            resolved.append(p)
        elif os.path.isabs(p):
            resolved.append(p)
        else:
            resolved.append(os.path.normpath(os.path.join(base, p)))
    return resolved


def _write_m3u(app, path, paths):
    with open(path, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for p in paths:
            title = os.path.basename(p)
            try:
                t, a, *_rest = app.get_metadata(p, load_cover=False)
                if t:
                    title = t if not a else "%s - %s" % (a, t)
            except Exception: pass
            f.write("#EXTINF:-1,%s\n" % title.replace("\n", " "))
            f.write("%s\n" % p)


def _write_pls(app, path, paths):
    with open(path, "w", encoding="utf-8") as f:
        f.write("[playlist]\n")
        f.write("NumberOfEntries=%d\n" % len(paths))
        for i, p in enumerate(paths, 1):
            f.write("File%d=%s\n" % (i, p))
            title = os.path.basename(p)
            try:
                t, a, *_rest = app.get_metadata(p, load_cover=False)
                if t:
                    title = t if not a else "%s - %s" % (a, t)
            except Exception: pass
            f.write("Title%d=%s\n" % (i, title.replace("\n", " ")))
        f.write("Version=2\n")

# ----------------------------------------------------------------------
# File « Lire ensuite »
# ----------------------------------------------------------------------

def play_next_add(app, path):
    if not path or not isinstance(path, str): return
    q = getattr(app, "play_next_queue", None)
    if q is None:
        app.play_next_queue = []
        q = app.play_next_queue
    if q and q[0] == path: return
    q.insert(0, path)
    try:
        base = os.path.basename(path)
        app.status_label.set_text(
            app.tr("Lire ensuite") + " : " + base
        )
    except Exception: pass


def play_next_pop(app):
    q = getattr(app, "play_next_queue", None) or []
    if not q: return None
    path = q.pop(0)
    app.play_next_queue = q
    return path


def _next_with_play_next_queue(app, auto=True):
    path = app.play_next_pop()
    if path:
        try:
            found = False
            for row in app.playlist:
                if row[app.COL_PATH] == path:
                    found = True
                    break
            if not found:
                app.add_file(path, save=False)
        except Exception: pass
        app.play_file(path, resume=not auto)
        return True
    return False
