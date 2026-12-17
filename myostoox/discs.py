# -*- coding: utf-8 -*-
"""CD audio, DVD et Blu-ray pour Myostoox (liste des titres, ouverture du tiroir,
ajout à la playlist).

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys
import subprocess

import gi
for _ns, _ver in (("Gtk", "3.0"), ("Gst", "1.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, GLib, Gst


is_cdda = None
is_dvd = None
is_bluray = None
get_cdda_track_number = None


def format_time(seconds):
    """Repli identique à celui du module principal ; bind() le remplace."""
    try:
        seconds = max(0, int(seconds))
    except Exception:
        seconds = 0
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


_MAIN_NAMES = (
    "is_cdda",
    "is_dvd",
    "is_bluray",
    "get_cdda_track_number",
    "format_time",
)


def bind(ns):
    """Reçoit les globales du module principal (appeler avec globals())."""
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


def list_cd_tracks(app):
    src = Gst.ElementFactory.make("cdiocddasrc", "cdsrc")
    if src is None:
        src = Gst.ElementFactory.make("cdparanoiasrc", "cdsrc")
    if src is None: return None
    ret = src.set_state(Gst.State.READY)
    if ret == Gst.StateChangeReturn.FAILURE:
        src.set_state(Gst.State.NULL)
        return None
    src.get_state(Gst.CLOCK_TIME_NONE)
    track_fmt = Gst.Format.get_by_nick("track")
    if track_fmt == Gst.Format.UNDEFINED:
        src.set_state(Gst.State.NULL)
        return None
    ok, n_tracks = src.query_duration(track_fmt)
    if not ok or n_tracks < 1:
        src.set_state(Gst.State.NULL)
        return None
    tracks = []
    for i in range(1, int(n_tracks) + 1):
        src.seek_simple(
            track_fmt,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
            i
        )
        src.get_state(Gst.CLOCK_TIME_NONE)
        ok, dur = src.query_duration(Gst.Format.TIME)
        duration = (dur / Gst.SECOND) if ok else 0.0
        uri = f"cdda://{i}"
        title = f"Piste {i:02d}"
        tracks.append((uri, title, duration))
    src.set_state(Gst.State.NULL)
    return tracks


def toggle_disc_tray(app, *args):
    """Ouvre ou ferme le tiroir du lecteur optique (eject -T)."""
    devices = []
    try:
        devices = app._find_optical_devices()
    except Exception:
        devices = []
    if not devices:
        msg = app.tr("Aucun lecteur de disque détecté")
        try:
            app.status_label.set_text(msg)
        except Exception:
            pass
        try:
            app.show_osd(msg)
        except Exception:
            pass
        return
    targets = [d for d in devices if d.startswith("/dev/sr")] or list(devices)
    last_err = None
    for dev in targets:
        for cmd in (
            ["eject", "-T", dev],
            ["eject", "--tray-toggle", dev],
            ["eject", dev],
        ):
            try:
                r = subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=8,
                )
                if r.returncode == 0:
                    try:
                        app.status_label.set_text(
                            app.tr("Ouvrir/Fermer tiroir") + " — " + dev
                        )
                    except Exception:
                        pass
                    return
            except FileNotFoundError:
                last_err = "eject"
                break
            except Exception as e:
                last_err = e
                continue
        if last_err == "eject":
            break
    if last_err == "eject":
        msg = app.tr("Commande « eject » introuvable")
    else:
        msg = app.tr("Impossible d'ouvrir/fermer le tiroir")
    try:
        app.status_label.set_text(msg)
    except Exception:
        pass
    try:
        app.show_osd(msg)
    except Exception:
        pass


def add_cd(app, *args):
    app.dismiss_bouquet_playlist()
    app.status_label.set_text(app.tr("Lecture de la table des matières du CD…"))
    while Gtk.events_pending():
        Gtk.main_iteration()
    tracks = app.list_cd_tracks()
    if tracks is None:
        dialog = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("Aucun CD audio détecté")
        )
        dialog.format_secondary_text(
            app.tr(
                "Vérifiez qu’un CD audio est inséré et que les plugins\n"
                "gstreamer1.0-plugins-ugly + libcdio sont installés."
            )
        )
        try:
            app._style_app_dialog(dialog)
        except Exception:
            pass
        dialog.run()
        dialog.destroy()
        app.status_label.set_text(app.tr("Prêt"))
        return
    added = 0
    first_uri = None
    for uri, title, duration in tracks:
        app.playlist.append([
            uri,
            title,
            app.tr("CD Audio"),
            app.tr("CD Audio"),
            format_time(duration),
            float(duration)
        ])
        if first_uri is None:
            first_uri = uri
        added += 1
    app.save_playlist()
    app.status_label.set_text(f"{added}" + app.tr(" piste(s) CD ajoutée(s)"))
    if first_uri:
        app.play_file(first_uri)


def list_dvd_titles(app):
    src = Gst.ElementFactory.make("dvdreadsrc", "dvdsrc")
    if src is None: return None
    ret = src.set_state(Gst.State.READY)
    if ret == Gst.StateChangeReturn.FAILURE:
        src.set_state(Gst.State.NULL)
        return None
    state_ret, state, _pending = src.get_state(2 * Gst.SECOND)
    if state_ret == Gst.StateChangeReturn.FAILURE or state < Gst.State.READY:
        src.set_state(Gst.State.NULL)
        return None
    title_fmt = Gst.Format.get_by_nick("title")
    if title_fmt == Gst.Format.UNDEFINED:
        src.set_state(Gst.State.NULL)
        if not any(
            os.path.exists(p)
            for p in ("/dev/dvd", "/dev/sr0", "/dev/cdrom", "/dev/sr1")
        ):
            return None
        return [("dvd://", app.tr("DVD") + " — 1", 0.0)]
    ok, n_titles = src.query_duration(title_fmt)
    if not ok or n_titles < 1:
        src.set_state(Gst.State.NULL)
        return None
    titles = []
    for i in range(1, int(n_titles) + 1):
        duration = 0.0
        try:
            src.seek_simple(
                title_fmt,
                Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                i,
            )
            src.get_state(Gst.CLOCK_TIME_NONE)
            ok_d, dur = src.query_duration(Gst.Format.TIME)
            if ok_d and dur > 0:
                duration = dur / Gst.SECOND
        except Exception: pass
        uri = f"dvd://{i}"
        title = f"{app.tr('DVD')} — {i:02d}"
        titles.append((uri, title, duration))
    src.set_state(Gst.State.NULL)
    return titles if titles else None


def add_dvd(app, *args):
    app.dismiss_bouquet_playlist()
    app.status_label.set_text(app.tr("Lecture de la table des matières du DVD…"))
    while Gtk.events_pending():
        Gtk.main_iteration()
    titles = app.list_dvd_titles()
    if titles is None:
        dialog = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("Aucun DVD détecté"),
        )
        dialog.format_secondary_text(
            app.tr(
                "Vérifiez qu’un DVD est inséré et que les plugins\n"
                "gstreamer1.0-plugins-ugly + libdvdread sont installés."
            )
        )
        try:
            app._style_app_dialog(dialog)
        except Exception:
            pass
        dialog.run()
        dialog.destroy()
        app.status_label.set_text(app.tr("Prêt"))
        return
    added = 0
    first_uri = None
    for uri, title, duration in titles:
        app.playlist.append([
            uri,
            title,
            app.tr("DVD"),
            app.tr("DVD"),
            format_time(duration) if duration > 0 else "",
            float(duration),
        ])
        if first_uri is None:
            first_uri = uri
        added += 1
    app.save_playlist()
    app.status_label.set_text(f"{added}" + app.tr(" titre(s) DVD ajouté(s)"))
    if first_uri:
        app._prefer_video = True
        app.play_file(first_uri)


def list_bluray_titles(app):
    disc_paths = (
        "/dev/sr0",
        "/dev/sr1",
        "/dev/bd",
        "/media/cdrom",
    )
    titles = []
    src = Gst.ElementFactory.make("bluraysrc", "bdsrc")
    if src is not None:
        for dev in disc_paths:
            if not os.path.exists(dev): continue
            try: src.set_property("device", dev)
            except Exception: pass
            try:
                src.set_state(Gst.State.PAUSED)
                src.get_state(3 * Gst.SECOND)
            except Exception:
                try: src.set_state(Gst.State.NULL)
                except Exception: pass
                continue
            n = 1
            for prop in ("title", "titles", "num-titles"):
                try: pass
                except Exception: pass
            try: src.set_state(Gst.State.NULL)
            except Exception: pass
            titles.append(
                (f"bluray://{dev}", app.tr("Blu-Ray") + f" — {dev}", 0.0)
            )
            break
    if not titles:
        titles.append(
            ("bluray://", app.tr("Blu-Ray") + " — 1", 0.0)
        )
    return titles


def add_bluray(app, *args):
    app.dismiss_bouquet_playlist()
    app.status_label.set_text(
        app.tr("Lecture de la table des matières du Blu-Ray…")
    )
    while Gtk.events_pending():
        Gtk.main_iteration()
    has_bd = (
        Gst.ElementFactory.find("bluraysrc") is not None
        or Gst.ElementFactory.find("blurayparse") is not None
    )
    if not has_bd:
        dialog = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("Aucun lecteur Blu-Ray détecté"),
        )
        dialog.format_secondary_text(
            app.tr(
                "Vérifiez qu’un disque Blu-Ray est inséré et que le "
                "plugin GStreamer bluray (gstreamer1.0-libav / "
                "libbluray) est installé."
            )
        )
        try:
            app._style_app_dialog(dialog)
        except Exception:
            pass
        dialog.run()
        dialog.destroy()
        app.status_label.set_text(app.tr("Prêt"))
        return
    titles = app.list_bluray_titles()
    if not titles:
        dialog = Gtk.MessageDialog(
            parent=app,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text=app.tr("Aucun Blu-Ray détecté"),
        )
        try:
            app._style_app_dialog(dialog)
        except Exception:
            pass
        dialog.run()
        dialog.destroy()
        app.status_label.set_text(app.tr("Prêt"))
        return
    added = 0
    first_uri = None
    for uri, title, duration in titles:
        app.playlist.append([
            uri,
            title,
            app.tr("Blu-Ray"),
            app.tr("Blu-Ray"),
            format_time(duration) if duration > 0 else "",
            float(duration),
        ])
        if first_uri is None:
            first_uri = uri
        added += 1
    app.save_playlist()
    app.status_label.set_text(
        f"{added}" + app.tr(" titre(s) Blu-Ray ajouté(s)")
    )
    if first_uri:
        app._prefer_video = True
        app.play_file(first_uri)


def seek_to_cdda_track(app, track_num):
    fmt = Gst.Format.get_by_nick("track")
    if fmt == Gst.Format.UNDEFINED: return False
    try:
        return app.player.seek_simple(
            fmt,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
            track_num
        )
    except Exception:
        return False

