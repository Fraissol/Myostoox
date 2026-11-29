# -*- coding: utf-8 -*-
"""Affichage maintenant en lecture pour Myostoox."""


def bind(ns):
    return []


def _clear_now_playing_display(app, reset_time=False):
    try: app.bottom_title.set_text(app.tr("Aucun morceau sélectionné"))
    except Exception: pass
    try: app.bottom_artist.set_text("")
    except Exception: pass
    try: app.bottom_album.set_text("")
    except Exception: pass
    try: app.set_default_cover()
    except Exception: pass
    if reset_time:
        app.current_duration = 0
        app._last_known_position = 0.0
        try:
            app.position_scale.set_range(0, 1)
            app.position_scale.set_value(0)
        except Exception: pass
        try: app.time_label.set_text("0:00 • 0:00")
        except Exception: pass
    try: app._update_mini_title()
    except Exception: pass
    try: app._update_nano_tooltip()
    except Exception: pass
def _refresh_bottom_after_selection_cleared(app):
    path = getattr(app, "current_path", None)
    if path:
        try:
            still_there = path in app.get_paths()
        except Exception:
            still_there = False
        if still_there:
            try: app.update_information(path)
            except Exception: pass
            return
        app.current_path = None
    app._clear_now_playing_display(reset_time=True)

