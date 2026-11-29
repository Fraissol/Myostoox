# -*- coding: utf-8 -*-
"""Détection des lecteurs optiques pour Myostoox.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`).
"""

import os


def bind(ns):
    return []


def _find_optical_devices(app):
    devices = []
    seen = set()
    for n in range(0, 16):
        path = "/dev/sr%d" % n
        if path not in seen and os.path.exists(path):
            devices.append(path)
            seen.add(path)
    for alias in ("/dev/cdrom", "/dev/dvd", "/dev/bd", "/dev/cdrw"):
        if alias not in seen and os.path.exists(alias):
            try:
                real = os.path.realpath(alias)
            except Exception:
                real = alias
            if real not in seen:
                devices.append(alias)
                seen.add(alias)
                seen.add(real)
    return devices
