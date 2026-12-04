# -*- coding: utf-8 -*-
"""Colorimétrie et filtres vidéo pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
Les helpers du module principal sont injectés par bind(globals()).
"""

import os
import sys

import gi
for _ns, _ver in (("Gst", "1.0"), ("GLib", "2.0")):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gst, GLib


def _false(_path=None):
    return False


# Helpers du module principal, injectés par bind(globals()). Valeurs par défaut
# sûres : sans elles, _rebuild_video_color_filter lève NameError dès qu'un
# fichier est en lecture et l'activation de la colorimétrie échoue.
is_pure_audio_file = _false
is_cdda = _false
is_dvd = _false
is_bluray = _false
is_stream = _false

_MAIN_NAMES = (
    "is_pure_audio_file",
    "is_cdda",
    "is_dvd",
    "is_bluray",
    "is_stream",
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


def _video_is_4k(app):
    """True si la vidéo courante est en 4K (coût de la colorimétrie trop élevé)."""
    dims = getattr(app, "_current_video_dims", None)
    try:
        if dims is not None and len(dims) >= 2:
            w = int(dims[0] or 0)
            h = int(dims[1] or 0)
            return w >= 3840 or h >= 2160
    except Exception:
        pass
    return False


def _hdr_option_on(app):
    return bool(getattr(app, "hdr_tonemap_enabled", False))


def _color_blocked(app):
    """Raison pour laquelle la colorimétrie ne doit PAS être appliquée :
    '4k', 'hdr' (case HDR cochée : exclusion mutuelle) ou None."""
    if _video_is_4k(app):
        return "4k"
    if _hdr_option_on(app):
        return "hdr"
    return None


def _set_check_quiet(app, item, active):
    """Coche/décoche une case sans déclencher son gestionnaire (drapeau busy)."""
    if item is None or not hasattr(item, "set_active"):
        return
    prev = getattr(app, "_hdr_color_busy", False)
    app._hdr_color_busy = True
    try:
        if bool(item.get_active()) != bool(active):
            item.set_active(bool(active))
    except Exception:
        pass
    finally:
        app._hdr_color_busy = prev


def _set_hdr_option(app, on):
    """Change l'option « Tone mapping HDR » (état, variable d'env, case)."""
    app.hdr_tonemap_enabled = bool(on)
    try:
        os.environ["MYOSTOOX_HDR_TONEMAP"] = "auto" if on else "off"
    except Exception:
        pass
    try:
        app._need_playbin_rebind = True
    except Exception:
        pass
    _set_check_quiet(app, getattr(app, "hdr_tonemap_item", None), on)


def _apply_vpp_tonemap_filter(app):
    """HDR tone mapping in playbin video-filter, before subtitle composition.

    vapostproc is set but does not tone-map here (needs VA memory it does
    not get). Use the GL shader, then gldownload so textoverlay can composite.
    """
    if getattr(app, "_custom_pipeline", None) is not None:
        return
    if bool(getattr(app, "colorimetry_enabled", False)):
        return
    dbg = bool(os.environ.get("MYOSTOOX_DEBUG", "").strip())
    try:
        from player import _make_hdr_tonemap_chain
    except Exception:
        try:
            from myostoox.player import _make_hdr_tonemap_chain
        except Exception:
            _make_hdr_tonemap_chain = None
    chain = None
    if _make_hdr_tonemap_chain is not None:
        try:
            chain = _make_hdr_tonemap_chain()
        except Exception:
            chain = None
    if not chain:
        if dbg:
            print("hdr filter: shader chain unavailable", file=sys.stderr)
        return
    try:
        download = Gst.ElementFactory.make("gldownload", "hdr-download")
    except Exception:
        download = None
    if download is None:
        if dbg:
            print("hdr filter: gldownload unavailable", file=sys.stderr)
        return
    try:
        bin_ = Gst.Bin.new("hdr-tonemap-bin")
        for el in chain:
            bin_.add(el)
        bin_.add(download)
        for a, b in zip(chain, chain[1:]):
            if not a.link(b):
                raise RuntimeError("hdr link")
        if not chain[-1].link(download):
            raise RuntimeError("hdr download link")
        sink_pad = chain[0].get_static_pad("sink")
        src_pad = download.get_static_pad("src")
        if not bin_.add_pad(Gst.GhostPad.new("sink", sink_pad)):
            raise RuntimeError("ghost sink")
        if not bin_.add_pad(Gst.GhostPad.new("src", src_pad)):
            raise RuntimeError("ghost src")
        app.player.set_property("video-filter", bin_)
        app._hdr_tonemap_active = True
        if dbg:
            print("Myostoox: tone mapping HDR via glshader", file=sys.stderr)
    except Exception as e:
        if dbg:
            print("hdr filter:", e, file=sys.stderr)
        try:
            app.player.set_property("video-filter", None)
        except Exception:
            pass
        app._hdr_tonemap_active = False

def _rebuild_video_color_filter(app, restore_playback=True):
    """Rebuild playbin video-filter (colorimetry panel only)."""
    is_video = bool(getattr(app, "current_is_video", False))
    pref_on = bool(getattr(app, "colorimetry_enabled", False))
    # Jamais appliquée en 4K, ni si la case HDR est cochée (exclusion mutuelle).
    color_on = pref_on and not (is_video and _color_blocked(app))

    if (
        not is_video
        and not color_on
        and app._video_color_bin is None
    ):
        return True
    if pref_on and not color_on and app._video_color_bin is None:
        return True  # supprimée et aucun filtre à retirer : ne pas relancer

    if getattr(app, "_custom_pipeline", None) is not None:
        app._video_balance = None
        app._video_gamma = None
        app._video_color_bin = None
        try:
            app.player.set_property("video-filter", None)
        except Exception:
            pass
        return True

    was_playing = bool(
        getattr(app, "is_playing", False)
        and not getattr(app, "is_paused", False)
    )
    was_paused = bool(getattr(app, "is_paused", False))
    pos = float(getattr(app, "_last_known_position", 0) or 0)
    path = getattr(app, "current_path", None)
    need_restore = bool(
        restore_playback
        and path
        and (was_playing or was_paused)
        and not is_pure_audio_file(path)
    )

    try:
        try:
            app.player.set_state(Gst.State.NULL)
            app.player.get_state(int(2 * Gst.SECOND))
        except Exception:
            pass

        app._video_balance = None
        app._video_gamma = None
        app._video_color_bin = None

        try:
            app.player.set_property("video-filter", None)
        except Exception:
            pass

        # Tone mapping HDR (GL, 10 bits) et colorimétrie (video-filter 8 bits)
        # sont exclusifs (hdr_tonemap_wanted) : le pipeline étant en NULL, on
        # réaligne le sink sur l'état courant (chaîne HDR retirée ou remise).
        if is_video:
            try:
                app._ensure_video_sink()
                app._apply_video_overlay_handle()
            except Exception as e:
                print("color filter sink:", e, file=sys.stderr)
            # Flags playbin recalculés pour l'état courant (jamais NATIVE_VIDEO
            # avec un video-filter : playsink doit convertir avant le filtre).
            try:
                app._configure_playbin_buffers(audio_only=False)
            except Exception as e:
                print("color filter flags:", e, file=sys.stderr)

        ok = True

        if is_video and color_on:
            elements = []
            vb = Gst.ElementFactory.make(
                "videobalance", "play-vbalance"
            )
            gm = Gst.ElementFactory.make(
                "gamma", "play-vgamma"
            )
            if vb is None and gm is None:
                raise RuntimeError("videobalance/gamma indisponibles")
            app._apply_color_props_to(vb, gm)
            elements.extend(el for el in (vb, gm) if el is not None)

            bin_ = Gst.Bin.new("video-color-bin")
            for el in elements:
                bin_.add(el)
            for first, second in zip(elements, elements[1:]):
                if not first.link(second):
                    raise RuntimeError(
                        "liaison impossible dans video-filter"
                    )
            sink_pad = elements[0].get_static_pad("sink")
            src_pad = elements[-1].get_static_pad("src")
            if sink_pad is None or src_pad is None:
                raise RuntimeError("pad vidéo indisponible")
            if not bin_.add_pad(Gst.GhostPad.new("sink", sink_pad)):
                raise RuntimeError("ghost pad sink impossible")
            if not bin_.add_pad(Gst.GhostPad.new("src", src_pad)):
                raise RuntimeError("ghost pad src impossible")
            app.player.set_property("video-filter", bin_)
            app._video_balance = vb
            app._video_gamma = gm
            app._video_color_bin = bin_
        if need_restore and path:
            try:
                if (
                    is_cdda(path)
                    or is_stream(path)
                    or is_dvd(path)
                    or is_bluray(path)
                ):
                    uri = path
                else:
                    uri = GLib.filename_to_uri(
                        os.path.abspath(path), None
                    )
                app.player.set_property("uri", uri)
            except Exception as e:
                print("color filter re-uri:", e, file=sys.stderr)

            try:
                app.player.set_state(Gst.State.PAUSED)
                app.player.get_state(int(3 * Gst.SECOND))
            except Exception:
                pass

            if pos > 0.4:
                try:
                    app.player.seek_simple(
                        Gst.Format.TIME,
                        Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                        int(pos * Gst.SECOND),
                    )
                    app.player.get_state(int(2 * Gst.SECOND))
                except Exception:
                    pass

            if was_playing:
                try:
                    app.player.set_state(Gst.State.PLAYING)
                    app.is_playing = True
                    app.is_paused = False
                    app.play_button.set_label("❚❚")
                except Exception:
                    pass
            elif was_paused:
                app.is_playing = True
                app.is_paused = True
                app.play_button.set_label("▶")

        return ok

    except Exception as e:
        print("rebuild video color:", e, file=sys.stderr)
        return False

def _link_through_video_color(app, pipe, prev, sink):
    if not bool(getattr(app, "colorimetry_enabled", False)) or _color_blocked(app):
        app._custom_vbalance = None
        app._custom_vgamma = None
        try:
            return bool(prev.link(sink))
        except Exception:
            return False
    vb = Gst.ElementFactory.make("videobalance", "mkv-vbalance")
    gm = Gst.ElementFactory.make("gamma", "mkv-vgamma")
    if vb is None and gm is None:
        app._custom_vbalance = None
        app._custom_vgamma = None
        try:
            return bool(prev.link(sink))
        except Exception:
            return False
    app._custom_vbalance = vb
    app._custom_vgamma = gm
    app._apply_color_props_to(vb, gm)
    chain = [el for el in (vb, gm) if el is not None]
    if not chain:
        try:
            return bool(prev.link(sink))
        except Exception:
            return False
    for el in chain:
        pipe.add(el)
        try: el.sync_state_with_parent()
        except Exception: pass
    try:
        if not prev.link(chain[0]): return bool(prev.link(sink))
        for i in range(len(chain) - 1):
            if not chain[i].link(chain[i + 1]):
                chain[0].link(sink)
                return True
        return bool(chain[-1].link(sink))
    except Exception as e:
        print("custom color link:", e, file=sys.stderr)
        try:
            return bool(prev.link(sink))
        except Exception:
            return False

def _apply_colorimetry_state(app):
    """Applique l'état courant (filtre posé ou retiré) au pipeline en cours."""
    ok = True
    try:
        custom = getattr(app, "_custom_pipeline", None) is not None
        path = getattr(app, "current_path", None)
        pos = float(getattr(app, "_last_known_position", 0) or 0)
        was_playing = app.is_playing and not app.is_paused
        was_paused = app.is_paused
        if custom and path and getattr(app, "current_is_video", False):
            try:
                if not app._play_file_custom_mkv(path):
                    ok = False
                else:
                    if pos > 0.5:
                        GLib.timeout_add(
                            500,
                            lambda p=pos: (app.seek_to(p) or False),
                        )
                    if not was_playing and was_paused:
                        GLib.timeout_add(
                            600,
                            lambda: (
                                app._active_pipeline().set_state(
                                    Gst.State.PAUSED
                                )
                                or False
                            ),
                        )
            except Exception as e:
                print("colorimetry apply custom:", e, file=sys.stderr)
                ok = False
            try: app._rebuild_video_color_filter(restore_playback=False)
            except Exception: pass
        else:
            ok = bool(app._rebuild_video_color_filter(restore_playback=True))
    except Exception as e:
        print("colorimetry apply:", e, file=sys.stderr)
        ok = False
    return ok


def _finish_colorimetry_change(app):
    try: app._update_colorimetry_menu_sensitivity()
    except Exception: pass
    try: app.save_state()
    except Exception: pass
    if not app.colorimetry_enabled:
        win = getattr(app, "colorimetry_window", None)
        if win is not None:
            try: win.destroy()
            except Exception: pass


def enforce_hdr_over_colorimetry(app):
    """La case HDR vient d'être cochée : la colorimétrie est décochée et son
    filtre retiré (exclusion mutuelle, sans rappeler toggle_colorimetry_enabled
    donc sans boucle)."""
    if not bool(getattr(app, "colorimetry_enabled", False)):
        return
    app.colorimetry_enabled = False
    _set_check_quiet(app, getattr(app, "colorimetry_check_item", None), False)
    _apply_colorimetry_state(app)
    try:
        app.status_label.set_text(
            app.tr("Tone mapping HDR activé") + " — " + app.tr("colorimétrie désactivée")
        )
    except Exception:
        pass
    _finish_colorimetry_change(app)


def disable_colorimetry_after_failure(app):
    """Le pipeline a échoué avec la colorimétrie : on la désactive (l'appelant
    relance ensuite la lecture sans filtre)."""
    app.colorimetry_enabled = False
    _set_check_quiet(app, getattr(app, "colorimetry_check_item", None), False)
    try:
        app.status_label.set_text(
            app.tr("Colorimétrie") + " — " + app.tr("échec, désactivée")
        )
    except Exception:
        pass
    _finish_colorimetry_change(app)


def toggle_colorimetry_enabled(app, menuitem=None):
    if getattr(app, "_hdr_color_busy", False):
        return  # changement programmatique de case : ignorer
    if menuitem is not None and hasattr(menuitem, "get_active"):
        want = bool(menuitem.get_active())
    else:
        want = not bool(getattr(app, "colorimetry_enabled", False))
    item = menuitem if menuitem is not None else getattr(app, "colorimetry_check_item", None)
    swapped_hdr = False
    if want:
        if _video_is_4k(app):
            # 4K : colorimétrie impossible (coût trop élevé).
            _set_check_quiet(app, item, False)
            try:
                app.status_label.set_text(
                    app.tr("Colorimétrie") + " — " + app.tr("indisponible en 4K")
                )
            except Exception:
                pass
            try: app._update_colorimetry_menu_sensitivity()
            except Exception: pass
            return
        if _hdr_option_on(app):
            # Exclusion mutuelle : cocher la colorimétrie décoche le HDR.
            _set_hdr_option(app, False)
            swapped_hdr = True
    app.colorimetry_enabled = want
    ok = _apply_colorimetry_state(app)
    if not ok and want:
        app.colorimetry_enabled = False
        _set_check_quiet(app, item, False)
        if swapped_hdr:
            _set_hdr_option(app, True)
        try: app._rebuild_video_color_filter(restore_playback=True)
        except Exception: pass
        app.status_label.set_text(
            app.tr("Colorimétrie")
            + " — "
            + app.tr("échec, désactivée")
        )
    else:
        msg = (
            app.tr("Colorimétrie activée")
            if app.colorimetry_enabled
            else app.tr("Colorimétrie désactivée")
        )
        if swapped_hdr:
            msg += " — " + app.tr("tone mapping HDR désactivé")
        app.status_label.set_text(msg)
    _finish_colorimetry_change(app)
