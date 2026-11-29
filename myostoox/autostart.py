# -*- coding: utf-8 -*-
"""Lancement au démarrage pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os
import sys


APP_NAME = None
AUTOSTART_DESKTOP_PATH = None
AUTOSTART_DIR = None

_MAIN_NAMES = ("APP_NAME", "AUTOSTART_DESKTOP_PATH", "AUTOSTART_DIR")


def bind(ns):
    g = globals()
    missing = []
    for name in _MAIN_NAMES:
        if name in ns:
            g[name] = ns[name]
        else:
            missing.append(name)
    return missing


def _is_autostart_enabled(app):
    try:
        return os.path.isfile(AUTOSTART_DESKTOP_PATH)
    except Exception:
        return False


def _set_autostart_enabled(app, enabled):
    """Crée ou retire le .desktop dans ~/.config/autostart."""
    enabled = bool(enabled)
    app.autostart_enabled = enabled
    try:
        if enabled:
            os.makedirs(AUTOSTART_DIR, exist_ok=True)
            script = app._script_path().replace('"', '\\"')
            interpreter = sys.executable.replace('"', '\\"')
            exec_line = f'"{interpreter}" "{script}"'
            content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                f"Name={APP_NAME}\n"
                "Comment=Lecteur audio et vidéo\n"
                f"Exec={exec_line}\n"
                "Icon=myostoox\n"
                "Terminal=false\n"
                "Categories=AudioVideo;Player;Audio;Video;\n"
                "X-GNOME-Autostart-enabled=true\n"
                "StartupNotify=false\n"
            )
            with open(AUTOSTART_DESKTOP_PATH, "w", encoding="utf-8") as f:
                f.write(content)
            try:
                os.chmod(AUTOSTART_DESKTOP_PATH, 0o755)
            except Exception:
                pass
        else:
            try:
                if os.path.isfile(AUTOSTART_DESKTOP_PATH):
                    os.unlink(AUTOSTART_DESKTOP_PATH)
            except Exception:
                pass
    except Exception as e:
        print("autostart:", e, file=sys.stderr)
    try:
        app.save_state()
    except Exception:
        pass


def toggle_autostart(app, menuitem):
    try:
        enabled = bool(menuitem.get_active())
    except Exception:
        return
    app._set_autostart_enabled(enabled)
    try:
        app.status_label.set_text(
            app.tr("Lancement au démarrage activé")
            if enabled
            else app.tr("Lancement au démarrage désactivé")
        )
    except Exception:
        pass

