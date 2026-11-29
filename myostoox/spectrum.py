# -*- coding: utf-8 -*-
"""Spectre audio de Myostoox : analyse des messages GStreamer (magnitudes,
synchronisation, AGC, pics), animation et dessin du visualiseur (barres,
oscilloscope, pixels) et mode « spectre pur » de la fenêtre.

Chaque fonction reçoit l'instance de Myostoox en premier argument (`app`),
exactement comme dans menus.py, dialogs.py et playlist_view.py.

Les constantes et fonctions utilitaires définies dans le module principal
(SPECTRUM_*, is_stream, ...) sont injectées par bind(globals()) au chargement
du main : cela évite un import circulaire et garantit que ce module utilise
les mêmes objets que le main.
"""

import os
import re
import sys
import math
import time
from collections import deque

import cairo
import gi
for _ns, _ver in (
    ("Gtk", "3.0"), ("Gdk", "3.0"), ("Gst", "1.0"), ("GdkPixbuf", "2.0"),
):
    try:
        gi.require_version(_ns, _ver)
    except Exception:
        pass
from gi.repository import Gtk, Gdk, Gst, GdkPixbuf, GLib


# ----------------------------------------------------------------------
# Globales du module principal (injectées par bind)
# ----------------------------------------------------------------------
DEBUG_MYOSTOOX = None
SPECTRUM_AGC_ATTACK = None
SPECTRUM_AGC_CEILING_MIN_DB = None
SPECTRUM_AGC_RELEASE = None
SPECTRUM_BANDS = None
SPECTRUM_BROKEN_AFTER = None
SPECTRUM_DEBUG = None
SPECTRUM_FALLBACK_DELAY_S = None
SPECTRUM_HIGH_DB = None
SPECTRUM_LOW_CUT = None
SPECTRUM_LOW_DB = None
SPECTRUM_MAX_LEAD_S = None
SPECTRUM_PEAK_FALL = None
SPECTRUM_PEAK_HOLD_SECONDS = None
SPECTRUM_PEAK_RISE = None
SPECTRUM_QUEUE_MAX = None
SPECTRUM_REFERENCE_DT = None
SPECTRUM_SOURCE_BANDS = None
SPECTRUM_SPREAD_EXPONENT = None
SPECTRUM_VERTICAL_COMPRESSION = None
SPECTRUM_VISUAL_FLOOR = None
VISUALIZER_INTERVAL_MS = None
is_bluray = None
is_cdda = None
is_dvd = None
is_special_source = None
is_stream = None
is_video_file = None

_MAIN_NAMES = (
    "DEBUG_MYOSTOOX",
    "SPECTRUM_AGC_ATTACK",
    "SPECTRUM_AGC_CEILING_MIN_DB",
    "SPECTRUM_AGC_RELEASE",
    "SPECTRUM_BANDS",
    "SPECTRUM_BROKEN_AFTER",
    "SPECTRUM_DEBUG",
    "SPECTRUM_FALLBACK_DELAY_S",
    "SPECTRUM_HIGH_DB",
    "SPECTRUM_LOW_CUT",
    "SPECTRUM_LOW_DB",
    "SPECTRUM_MAX_LEAD_S",
    "SPECTRUM_PEAK_FALL",
    "SPECTRUM_PEAK_HOLD_SECONDS",
    "SPECTRUM_PEAK_RISE",
    "SPECTRUM_QUEUE_MAX",
    "SPECTRUM_REFERENCE_DT",
    "SPECTRUM_SOURCE_BANDS",
    "SPECTRUM_SPREAD_EXPONENT",
    "SPECTRUM_VERTICAL_COMPRESSION",
    "SPECTRUM_VISUAL_FLOOR",
    "VISUALIZER_INTERVAL_MS",
    "is_bluray",
    "is_cdda",
    "is_dvd",
    "is_special_source",
    "is_stream",
    "is_video_file",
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
# Analyse des données du spectre (messages GStreamer)
# ----------------------------------------------------------------------

def _extract_magnitudes(app, structure):
    method = getattr(app, "_spectrum_mag_method", None)
    def _via_list():
        ok, value_array = structure.get_list("magnitude")
        if not ok or value_array is None: return None
        n = value_array.n_values
        magnitudes = []
        for i in range(n):
            try:
                magnitudes.append(value_array.get_nth(i))
            except Exception:
                break
        return magnitudes or None
    def _via_value():
        raw = structure.get_value("magnitude")
        if raw is None: return None
        if isinstance(raw, (list, tuple)):
            magnitudes = [float(x) for x in raw]
            return magnitudes or None
        if hasattr(raw, "n_values") and hasattr(raw, "get_nth"):
            magnitudes = [raw.get_nth(i) for i in range(raw.n_values)]
            return magnitudes or None
        return None
    def _via_regex():
        s = structure.to_string()
        m = re.search(r"magnitude=\(float\)\{([^}]*)\}", s)
        if not m: return None
        magnitudes = [
            float(x.strip())
            for x in m.group(1).split(",")
            if x.strip()
        ]
        return magnitudes or None
    order = []
    if method == "list":
        order = [_via_list, _via_value, _via_regex]
    elif method == "value":
        order = [_via_value, _via_list, _via_regex]
    elif method == "regex":
        order = [_via_regex, _via_list, _via_value]
    else:
        order = [_via_list, _via_value, _via_regex]
    names = {_via_list: "list", _via_value: "value", _via_regex: "regex"}
    for fn in order:
        try:
            magnitudes = fn()
            if magnitudes:
                app._spectrum_mag_method = names[fn]
                return magnitudes
        except Exception: pass
    return None


def _build_spectrum_ranges(app, source_count):
    if source_count < 2: return []
    cached = getattr(app, "_spectrum_ranges_cache", None)
    if isinstance(cached, tuple) and cached[0] == source_count: return cached[1]
    low = max(0.0, min(0.90, SPECTRUM_LOW_CUT))
    exponent = max(1.0, SPECTRUM_SPREAD_EXPONENT)
    ranges = []
    for i in range(SPECTRUM_BANDS):
        p0 = i / SPECTRUM_BANDS
        p1 = (i + 1) / SPECTRUM_BANDS
        t0 = p0 ** exponent
        t1 = p1 ** exponent
        pos0 = low + ((1.0 - low) * t0)
        pos1 = low + ((1.0 - low) * t1)
        start = int(source_count * pos0)
        end = int(source_count * pos1)
        start = max(0, min(source_count - 1, start))
        end = max(start + 1, min(source_count, end))
        ranges.append((start, end))
    app._spectrum_ranges_cache = (source_count, ranges)
    return ranges


def _spectrum_message_running_time(app, structure):
    if structure is None: return None
    try:
        ok, val = structure.get_uint64("running-time")
        if ok: return int(val)
    except Exception: pass
    try:
        val = structure.get_value("running-time")
        if val is not None: return int(val)
    except Exception: pass
    for key in ("stream-time", "timestamp"):
        try:
            ok, val = structure.get_uint64(key)
            if ok: return int(val)
        except Exception: pass
        try:
            val = structure.get_value(key)
            if val is not None: return int(val)
        except Exception: pass
    try:
        s = structure.to_string()
        m = re.search(r"running-time=\(guint64\)(\d+)", s)
        if m: return int(m.group(1))
    except Exception: pass
    return None


def _spectrum_playback_running_time_ns(app):
    try:
        pipe = app._active_pipeline()
    except Exception:
        pipe = getattr(app, "player", None)
    if pipe is None: return None
    try:
        _ret, state, _pending = pipe.get_state(0)
        if state != Gst.State.PLAYING: return None
    except Exception:
        return None
    try:
        ok, pos = pipe.query_position(Gst.Format.TIME)
        if ok and pos is not None and int(pos) >= 0: return int(pos)
    except Exception: pass
    try:
        clock = pipe.get_clock()
        if clock is None: return None
        base = pipe.get_base_time()
        now = clock.get_time()
        if (
            base == Gst.CLOCK_TIME_NONE
            or now == Gst.CLOCK_TIME_NONE
            or now < base
        ):
            return None
        return int(now - base)
    except Exception:
        return None


def _spectrum_enqueue(app, rt_ns, targets):
    q = getattr(app, "_spectrum_delay_queue", None)
    if q is None:
        q = app._spectrum_delay_queue = deque()
    epoch = int(getattr(app, "_spectrum_epoch", 0) or 0)
    if (
        rt_ns is not None
        and q
        and q[-1][0] is not None
        and rt_ns + 50_000_000 < q[-1][0]
    ):
        q.clear()
        app._spectrum_stale_count = 0
        app._spectrum_use_fallback = False
        app._spectrum_ok_count = 0
    try:
        mono_ns = time.monotonic_ns()
    except Exception:
        mono_ns = int(time.monotonic() * 1e9)
    q.append((rt_ns, mono_ns, list(targets), epoch))
    while len(q) > SPECTRUM_QUEUE_MAX:
        q.popleft()


def _flush_spectrum_delay(app):
    q = getattr(app, "_spectrum_delay_queue", None)
    if not q: return
    if getattr(app, "is_paused", False) or not getattr(app, "is_playing", False): return
    try:
        offset_ns = int(getattr(app, "spectrum_sync_offset_ms", 0) or 0) * 1000000
    except Exception:
        offset_ns = 0
    cur_epoch = int(getattr(app, "_spectrum_epoch", 0) or 0)
    use_fb = bool(getattr(app, "_spectrum_use_fallback", False))
    probe_rt = app._spectrum_playback_running_time_ns()
    now_rt = None if use_fb else probe_rt
    try:
        mono_now = time.monotonic_ns()
    except Exception:
        mono_now = int(time.monotonic() * 1e9)
    fb_ns = int(SPECTRUM_FALLBACK_DELAY_S * 1e9)
    max_lead_ns = int(SPECTRUM_MAX_LEAD_S * 1e9)
    max_skew_ns = int(3.0 * 1e9)
    applied = None
    while q:
        item = q[0]
        if len(item) >= 4:
            rt_ns, mono_ns, targets, epoch = item[0], item[1], item[2], item[3]
        else:
            rt_ns, mono_ns, targets = item[0], item[1], item[2]
            epoch = cur_epoch
        if epoch != cur_epoch:
            q.popleft()
            continue
        if use_fb and rt_ns is not None and probe_rt is not None:
            skew = abs((rt_ns + offset_ns) - probe_rt)
            if skew <= max_skew_ns and (rt_ns + offset_ns) - probe_rt <= max_lead_ns:
                app._spectrum_ok_count = (
                    getattr(app, "_spectrum_ok_count", 0) + 1
                )
                if app._spectrum_ok_count >= 12:
                    app._spectrum_use_fallback = False
                    use_fb = False
                    now_rt = probe_rt
                    app._spectrum_stale_count = 0
                    if SPECTRUM_DEBUG or DEBUG_MYOSTOOX:
                        print(
                            "[spectrum-sync] retour synchro position",
                            file=sys.stderr,
                        )
            else:
                app._spectrum_ok_count = 0
        if rt_ns is None or now_rt is None:
            due = (mono_ns + fb_ns + offset_ns) <= mono_now
        else:
            lead = rt_ns + offset_ns - now_rt
            if lead > max_lead_ns:
                q.popleft()
                app._spectrum_stale_count = (
                    getattr(app, "_spectrum_stale_count", 0) + 1
                )
                app._spectrum_ok_count = 0
                if app._spectrum_stale_count >= SPECTRUM_BROKEN_AFTER:
                    app._spectrum_use_fallback = True
                    use_fb = True
                    if SPECTRUM_DEBUG or DEBUG_MYOSTOOX:
                        print(
                            "[spectrum-sync] timeline incohérente "
                            "→ repli horloge murale",
                            file=sys.stderr,
                        )
                    now_rt = None
                    continue
                continue
            lag = now_rt - (rt_ns + offset_ns)
            if lag > max_skew_ns:
                q.popleft()
                app._spectrum_stale_count = (
                    getattr(app, "_spectrum_stale_count", 0) + 1
                )
                app._spectrum_ok_count = 0
                if app._spectrum_stale_count >= SPECTRUM_BROKEN_AFTER:
                    app._spectrum_use_fallback = True
                    use_fb = True
                    now_rt = None
                continue
            app._spectrum_stale_count = 0
            due = (rt_ns + offset_ns) <= now_rt
        if not due: break
        applied = q.popleft()
    if applied is not None:
        targets = applied[2]
        for i in range(min(SPECTRUM_BANDS, len(targets))):
            app.spectrum_targets[i] = targets[i]
    if SPECTRUM_DEBUG or DEBUG_MYOSTOOX:
        t = time.monotonic()
        if t - getattr(app, "_spectrum_dbg_t", 0.0) > 1.0:
            app._spectrum_dbg_t = t
            head_rt = q[0][0] if q else None
            print(
                "[spectrum-sync] now_rt=%s head_rt=%s file=%d "
                "fallback=%s stale=%d epoch=%d"
                % (
                    "None" if now_rt is None else "%.0f ms" % (now_rt / 1e6),
                    "None" if head_rt is None else "%.0f ms" % (head_rt / 1e6),
                    len(q),
                    use_fb or now_rt is None,
                    getattr(app, "_spectrum_stale_count", 0),
                    cur_epoch,
                ),
                file=sys.stderr,
            )


def process_spectrum(app, structure):
    if not app.spectrum_enabled: return
    if bool(getattr(app, "_window_obscured", False)): return
    if bool(getattr(app, "current_is_video", False)): return
    if getattr(app, "is_paused", False): return
    try:
        magnitudes = app._extract_magnitudes(structure)
        if not magnitudes: return
        source_count = min(SPECTRUM_SOURCE_BANDS, len(magnitudes))
        if source_count < 20: return
        db_values = []
        for i in range(source_count):
            try:
                db = float(magnitudes[i])
            except Exception:
                db = -80.0
            db = max(-80.0, min(0.0, db))
            db_values.append(db)
        ranges = app._build_spectrum_ranges(source_count)
        if len(ranges) != SPECTRUM_BANDS: return
        raw = [0.0] * SPECTRUM_BANDS
        band_dbs = [None] * SPECTRUM_BANDS
        if app.spectrum_agc_enabled:
            high_reference = app.spectrum_agc_ceiling
        else:
            high_reference = SPECTRUM_HIGH_DB
        for i, (start, end) in enumerate(ranges):
            segment = db_values[start:end]
            if not segment: continue
            db = max(segment)
            band_dbs[i] = db
            value = (
                db - SPECTRUM_LOW_DB
            ) / (
                high_reference
                -
                SPECTRUM_LOW_DB
            )
            value = max(
                0.0,
                min(
                    1.0,
                    value
                )
            )
            value = math.pow(
                value,
                0.72
            )
            raw[i] = value
        compensation = (
            0.82,
            0.88,
            0.93,
            0.97,
            1.00,
            1.02,
            1.04,
            1.05,
            1.06,
            1.07,
            1.08,
            1.09,
        )
        for i in range(SPECTRUM_BANDS):
            value = (
                raw[i]
                *
                compensation[i]
            )
            value = max(
                0.0,
                min(
                    1.0,
                    value
                )
            )
            if value < 0.030:
                app.spectrum_quiet[i] += 1
                if app.spectrum_quiet[i] >= 2:
                    value = 0.0
            else:
                app.spectrum_quiet[i] = 0
            if value <= SPECTRUM_VISUAL_FLOOR:
                value = 0.0
            else:
                value = (
                    value
                    -
                    SPECTRUM_VISUAL_FLOOR
                ) / (
                    1.0
                    -
                    SPECTRUM_VISUAL_FLOOR
                )
            value = max(
                0.0,
                min(
                    1.0,
                    value
                )
            )
            if value > 0.0:
                value = math.pow(
                    value,
                    SPECTRUM_VERTICAL_COMPRESSION
                )
            value = max(
                0.0,
                min(
                    1.0,
                    value
                )
            )
            raw[i] = value * (7.0 / 11.0)
        try:
            app._spectrum_enqueue(
                app._spectrum_message_running_time(structure), raw
            )
        except Exception:
            for i in range(SPECTRUM_BANDS):
                app.spectrum_targets[i] = raw[i]
        if app.spectrum_agc_enabled:
            observed = [d for d in band_dbs if d is not None]
            if observed:
                frame_max_db = max(observed)
                if frame_max_db > app.spectrum_agc_ceiling:
                    app.spectrum_agc_ceiling += (
                        (frame_max_db - app.spectrum_agc_ceiling)
                        * SPECTRUM_AGC_ATTACK
                    )
                else:
                    app.spectrum_agc_ceiling += (
                        (frame_max_db - app.spectrum_agc_ceiling)
                        * SPECTRUM_AGC_RELEASE
                    )
                app.spectrum_agc_ceiling = max(
                    SPECTRUM_AGC_CEILING_MIN_DB,
                    min(
                        SPECTRUM_HIGH_DB,
                        app.spectrum_agc_ceiling
                    )
                )
    except Exception as e:
        print(
            "Erreur spectre:",
            e,
            file=sys.stderr
        )


def reset_spectrum(app):
    app.spectrum_values = [0.0] * SPECTRUM_BANDS
    app.spectrum_targets = [0.0] * SPECTRUM_BANDS
    app.spectrum_peaks = [0.0] * SPECTRUM_BANDS
    app.spectrum_quiet = [0] * SPECTRUM_BANDS
    app.spectrum_peak_hold = [0.0] * SPECTRUM_BANDS
    app.spectrum_agc_ceiling = SPECTRUM_AGC_CEILING_MIN_DB
    try:
        q = getattr(app, "_spectrum_delay_queue", None)
        if q is not None:
            q.clear()
    except Exception:
        app._spectrum_delay_queue = deque()
    app._spectrum_stale_count = 0
    app._spectrum_use_fallback = False
    app._spectrum_ok_count = 0
    try:
        app._spectrum_epoch = int(getattr(app, "_spectrum_epoch", 0) or 0) + 1
    except Exception:
        app._spectrum_epoch = 1


# ----------------------------------------------------------------------
# Animation et dessin
# ----------------------------------------------------------------------

def update_visualizer(app):
    if getattr(app, "_app_closing", False):
        app._visualizer_timeout_id = 0
        return False
    if not app._visualizer_should_animate():
        try:
            if all(v <= 0.001 for v in app.spectrum_values) and all(
                t <= 0.001 for t in app.spectrum_targets
            ):
                app._visualizer_timeout_id = 0
                return False
        except Exception:
            app._visualizer_timeout_id = 0
            return False
    if not getattr(app, "is_playing", False):
        try:
            if all(v <= 0.001 for v in app.spectrum_values) and all(
                t <= 0.001 for t in app.spectrum_targets
            ):
                app._visualizer_timeout_id = 0
                return False
        except Exception: pass
    try: app._flush_spectrum_delay()
    except Exception: pass
    now = time.monotonic()
    if app._visualizer_last_tick is None:
        dt = SPECTRUM_REFERENCE_DT
    else:
        dt = now - app._visualizer_last_tick
        dt = max(0.0, min(dt, 0.25))
    app._visualizer_last_tick = now
    time_scale = dt / SPECTRUM_REFERENCE_DT
    for i in range(SPECTRUM_BANDS):
        current = app.spectrum_values[i]
        target = app.spectrum_targets[i]
        difference = (
            target
            -
            current
        )
        if difference > 0:
            if difference > 0.45:
                speed = 0.92
            elif difference > 0.25:
                speed = 0.84
            elif difference > 0.10:
                speed = 0.74
            else:
                speed = 0.62
        else:
            falling = abs(difference)
            if falling > 0.45:
                speed = 0.55
            elif falling > 0.25:
                speed = 0.48
            elif falling > 0.10:
                speed = 0.40
            else:
                speed = 0.32
        effective_speed = 1.0 - pow(
            max(0.0, 1.0 - speed),
            time_scale
        )
        current += difference * effective_speed
        if abs(
            target - current
        ) < 0.002:
            current = target
        if (
            target <= 0.0
            and current < 0.008
        ):
            current = 0.0
        current = max(
            0.0,
            min(
                1.0,
                current
            )
        )
        app.spectrum_values[i] = current
        peak = app.spectrum_peaks[i]
        hold = app.spectrum_peak_hold[i]
        if current > peak:
            effective_rise = 1.0 - pow(
                max(0.0, 1.0 - SPECTRUM_PEAK_RISE),
                time_scale
            )
            peak += (
                current - peak
            ) * effective_rise
            hold = SPECTRUM_PEAK_HOLD_SECONDS
        elif hold > 0.0:
            hold = max(0.0, hold - dt)
        else:
            peak *= pow(
                SPECTRUM_PEAK_FALL,
                time_scale
            )
            if peak < 0.008:
                peak = 0.0
        app.spectrum_peaks[i] = max(
            0.0,
            min(
                1.0,
                peak
            )
        )
        app.spectrum_peak_hold[i] = hold
    if not app.is_playing:
        fade_values = pow(0.64, time_scale)
        fade_targets = pow(0.48, time_scale)
        fade_peaks = pow(0.76, time_scale)
        for i in range(
            SPECTRUM_BANDS
        ):
            app.spectrum_values[i] *= fade_values
            app.spectrum_targets[i] *= fade_targets
            app.spectrum_peaks[i] *= fade_peaks
            if app.spectrum_values[i] < 0.003:
                app.spectrum_values[i] = 0.0
            if app.spectrum_targets[i] < 0.003:
                app.spectrum_targets[i] = 0.0
            if app.spectrum_peaks[i] < 0.003:
                app.spectrum_peaks[i] = 0.0
    state = (tuple(app.spectrum_values), tuple(app.spectrum_peaks))
    if state == getattr(app, "_viz_last_state", None): return True
    app._viz_last_state = state
    app.visualizer.queue_draw()
    try:
        if getattr(app, "pure_spectrum_mode", False):
            d = getattr(app, "pure_spectrum_draw", None)
            if d is not None:
                d.queue_draw()
    except Exception:
        pass
    return True


def _spectrum_base_color(app):
    try:
        br, bg, bb = getattr(app, "spectrum_bar_color", (0.31, 0.71, 0.94))
        return float(br), float(bg), float(bb)
    except Exception:
        return 0.31, 0.71, 0.94


def _draw_spectrum_bars(app, cr, width, height, us):
    count = SPECTRUM_BANDS
    bottom_margin = 4.0 * us
    top_margin = 5.0 * us
    usable_height = max(1.0, height - bottom_margin - top_margin)
    ref_h = max(1.0, 34.0 * us)
    scale = max(1.0, min(usable_height / ref_h, 6.0))
    gap = 4.5 * us * scale
    bar_width = 8.0 * us * scale
    total_width = count * bar_width + (count - 1) * gap
    if total_width > width * 0.96 and total_width > 1.0:
        fit = (width * 0.96) / total_width
        gap *= fit
        bar_width *= fit
        total_width = count * bar_width + (count - 1) * gap
    start_x = (width - total_width) / 2.0
    br, bg, bb = app._spectrum_base_color()
    lr = min(1.0, br * 0.55 + 0.45)
    lg = min(1.0, bg * 0.55 + 0.45)
    lb = min(1.0, bb * 0.55 + 0.45)
    dr = max(0.0, br * 0.35)
    dg = max(0.0, bg * 0.35)
    db = max(0.0, bb * 0.35)
    for i in range(count):
        value = max(0.0, min(1.0, app.spectrum_values[i]))
        peak = max(0.0, min(1.0, app.spectrum_peaks[i]))
        minimum_height = 1.0
        bar_height = minimum_height + value * (usable_height - minimum_height)
        x = start_x + i * (bar_width + gap)
        y = height - bottom_margin - bar_height
        pattern = cairo.LinearGradient(0, y, 0, height - bottom_margin)
        pattern.add_color_stop_rgba(0.0, lr, lg, lb, 1.0)
        pattern.add_color_stop_rgba(0.42, br, bg, bb, 1.0)
        pattern.add_color_stop_rgba(1.0, dr, dg, db, 1.0)
        cr.rectangle(x, y, bar_width, bar_height)
        cr.set_source(pattern)
        cr.fill()
        cr.set_source_rgba(lr, lg, lb, 0.84)
        cr.rectangle(x, y, bar_width, 1.0)
        cr.fill()
        if peak > 0.08:
            peak_y = height - bottom_margin - peak * usable_height
            peak_y = min(peak_y, y)
            cr.set_source_rgba(lr, lg, lb, 0.56)
            cr.rectangle(x, peak_y, bar_width, 1.0)
            cr.fill()


def _draw_spectrum_oscilloscope(app, cr, width, height, us):
    br, bg, bb = app._spectrum_base_color()
    lr = min(1.0, br * 0.55 + 0.45)
    lg = min(1.0, bg * 0.55 + 0.45)
    lb = min(1.0, bb * 0.55 + 0.45)
    bottom_margin = 3.0 * us
    top_margin = 3.0 * us
    usable_height = max(1.0, height - bottom_margin - top_margin)
    mid_y = top_margin + usable_height * 0.5
    count = SPECTRUM_BANDS
    vals = [
        max(0.0, min(1.0, app.spectrum_values[i]))
        for i in range(count)
    ]
    samples = max(48, int(width))
    points = []
    for s in range(samples):
        t = s / max(1, samples - 1)
        fidx = t * (count - 1)
        i0 = int(fidx)
        i1 = min(count - 1, i0 + 1)
        frac = fidx - i0
        v = vals[i0] * (1.0 - frac) + vals[i1] * frac
        amp = (v - 0.5) * 1.6
        amp = max(-0.95, min(0.95, amp))
        x = t * (width - 1)
        y = mid_y - amp * (usable_height * 0.48)
        points.append((x, y))
    if len(points) < 2: return
    cr.move_to(points[0][0], mid_y)
    for x, y in points:
        cr.line_to(x, y)
    cr.line_to(points[-1][0], mid_y)
    cr.close_path()
    fill = cairo.LinearGradient(0, top_margin, 0, height - bottom_margin)
    fill.add_color_stop_rgba(0.0, lr, lg, lb, 0.55)
    fill.add_color_stop_rgba(0.5, br, bg, bb, 0.28)
    fill.add_color_stop_rgba(1.0, br, bg, bb, 0.05)
    cr.set_source(fill)
    cr.fill()
    cr.set_line_width(max(1.2, 1.6 * us))
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.move_to(points[0][0], points[0][1])
    for x, y in points[1:]:
        cr.line_to(x, y)
    stroke = cairo.LinearGradient(0, 0, width, 0)
    stroke.add_color_stop_rgba(0.0, lr, lg, lb, 0.95)
    stroke.add_color_stop_rgba(0.5, br, bg, bb, 1.0)
    stroke.add_color_stop_rgba(1.0, lr, lg, lb, 0.95)
    cr.set_source(stroke)
    cr.stroke()
    cr.set_source_rgba(br, bg, bb, 0.18)
    cr.set_line_width(1.0)
    cr.move_to(0, mid_y)
    cr.line_to(width, mid_y)
    cr.stroke()


def _draw_spectrum_pixel(app, cr, width, height, us):
    pixel_cols = 36
    gap = max(1.0, 1.2 * us)
    bar_width = max(2.0, (width - (pixel_cols - 1) * gap) / float(pixel_cols))
    total_width = pixel_cols * bar_width + (pixel_cols - 1) * gap
    start_x = (width - total_width) / 2.0
    bottom_margin = 2.0 * us
    top_margin = 2.0 * us
    usable_height = max(1.0, height - bottom_margin - top_margin)
    cell = max(2.0, 3.0 * us)
    br, bg, bb = app._spectrum_base_color()
    lr = min(1.0, br * 0.55 + 0.45)
    lg = min(1.0, bg * 0.55 + 0.45)
    lb = min(1.0, bb * 0.55 + 0.45)
    base_count = SPECTRUM_BANDS
    for col in range(pixel_cols):
        t = col / max(1, pixel_cols - 1)
        fidx = t * (base_count - 1)
        i0 = int(fidx)
        i1 = min(base_count - 1, i0 + 1)
        frac = fidx - i0
        value = (
            max(0.0, min(1.0, app.spectrum_values[i0])) * (1.0 - frac)
            + max(0.0, min(1.0, app.spectrum_values[i1])) * frac
        )
        cascade = 0.08 * math.sin(col * 0.7 + time.time() * 3.5)
        value = max(0.0, min(1.0, value + cascade * 0.15))
        n_cells = max(1, int(round(value * (usable_height / cell))))
        x = start_x + col * (bar_width + gap)
        for c in range(n_cells):
            y = height - bottom_margin - (c + 1) * cell
            k = c / max(1, n_cells - 1)
            r = lr * (1.0 - k) + br * k
            g = lg * (1.0 - k) + bg * k
            b = lb * (1.0 - k) + bb * k
            alpha = 0.55 + 0.45 * (1.0 - abs(k - 0.35))
            cr.set_source_rgba(r, g, b, alpha)
            cr.rectangle(x, y + 0.5, bar_width, max(1.0, cell - 1.0))
            cr.fill()


def draw_visualizer(app, widget, cr):
    allocation = widget.get_allocation()
    width = allocation.width
    height = allocation.height
    if width <= 0 or height <= 0: return False
    try:
        us = float(getattr(app, "ui_scale", 1.0) or 1.0)
    except Exception:
        us = 1.0
    style = str(getattr(app, "spectrum_style", "pixel") or "pixel").lower()
    if style in ("oscilloscope", "pixel"):
        if not app._spectrum_style_allowed():
            style = "bars"
    if style == "oscilloscope":
        app._draw_spectrum_oscilloscope(cr, width, height, us)
    elif style == "pixel":
        app._draw_spectrum_pixel(cr, width, height, us)
    else:
        app._draw_spectrum_bars(cr, width, height, us)
    return False


# ----------------------------------------------------------------------
# Style et activité du spectre
# ----------------------------------------------------------------------

def _spectrum_style_allowed(app):
    try:
        if getattr(app, "current_is_video", False):
            path = getattr(app, "current_path", None)
            if is_cdda(path) or is_stream(path):
                if getattr(app, "current_tv_name", None): return False
                return True
            return False
        return True
    except Exception:
        return True


def set_spectrum_style(app, style):
    style = str(style or "bars").lower()
    if style not in ("bars", "oscilloscope", "pixel"):
        style = "bars"
    if style in ("oscilloscope", "pixel") and not app._spectrum_style_allowed():
        style = "bars"
    app.spectrum_style = style
    try: app.save_state()
    except Exception: pass
    try:
        if getattr(app, "visualizer", None) is not None:
            app.visualizer.queue_draw()
    except Exception: pass
    labels = {
        "bars": app.tr("Barres"),
        "oscilloscope": app.tr("Oscilloscope"),
        "pixel": app.tr("Pixel"),
    }
    try:
        app.status_label.set_text(
            app.tr("Spectre") + " : " + labels.get(style, style)
        )
    except Exception: pass


def toggle_spectrum(app, menuitem):
    app.spectrum_enabled = menuitem.get_active()
    try:
        app._sync_spectrum_activity()
    except Exception:
        app._set_spectrum_active_for_media(app.current_is_video)
    if app.spectrum_enabled:
        app.status_label.set_text(app.tr("Spectre activé"))
    else:
        app.reset_spectrum()
        try:
            if getattr(app, "visualizer", None) is not None:
                app.visualizer.queue_draw()
        except Exception: pass
        app.status_label.set_text(app.tr("Spectre désactivé"))


def _set_spectrum_active_for_media(app, is_video):
    try:
        if is_video is not None: pass
        app._sync_spectrum_activity()
    except Exception: pass


def _spectrum_messages_wanted(app):
    if app.spectrum is None: return False
    if not bool(getattr(app, "spectrum_enabled", True)): return False
    if bool(getattr(app, "current_is_video", False)): return False
    if bool(getattr(app, "_window_obscured", False)): return False
    if bool(getattr(app, "_app_closing", False)): return False
    if not bool(getattr(app, "is_playing", False)): return False
    if bool(getattr(app, "is_paused", False)): return False
    return True


def _visualizer_should_animate(app):
    if bool(getattr(app, "_app_closing", False)):
        return False
    if not bool(getattr(app, "spectrum_enabled", True)):
        return False
    if bool(getattr(app, "_window_obscured", False)):
        return False
    pure = bool(getattr(app, "pure_spectrum_mode", False))
    if not pure and bool(getattr(app, "current_is_video", False)):
        return False
    if pure:
        draw = getattr(app, "pure_spectrum_draw", None)
        if draw is not None:
            try:
                if not draw.get_mapped():
                    return False
            except Exception:
                pass
        return True
    viz = getattr(app, "visualizer", None)
    if viz is not None:
        try:
            if not viz.get_mapped():
                return False
        except Exception:
            pass
    return True


def _sync_spectrum_activity(app):
    if app.spectrum is None: return
    want = app._spectrum_messages_wanted()
    try:
        app.spectrum.set_property("post-messages", bool(want))
        if want:
            app.spectrum.set_property("interval", 20000000)  # 20 ms
    except Exception: pass
    try: app._ensure_visualizer_timer()
    except Exception: pass


def _ensure_visualizer_timer(app):
    tid = getattr(app, "_visualizer_timeout_id", 0) or 0
    need = app._visualizer_should_animate()
    if not need:
        try:
            vals = getattr(app, "spectrum_values", None) or []
            tars = getattr(app, "spectrum_targets", None) or []
            if any(v > 0.001 for v in vals) or any(t > 0.001 for t in tars):
                need = True
        except Exception: pass
    if need and not tid:
        try:
            app._visualizer_timeout_id = GLib.timeout_add(
                VISUALIZER_INTERVAL_MS, app.update_visualizer
            )
        except Exception:
            app._visualizer_timeout_id = 0


# ----------------------------------------------------------------------
# Mode spectre pur (fenêtre)
# ----------------------------------------------------------------------

def _pure_spectrum_media_allowed(app, path=None):
    path = path if path is not None else getattr(app, "current_path", None)
    if not path:
        return True
    try:
        if is_cdda(path) or is_dvd(path) or is_bluray(path):
            return False
    except Exception:
        pass
    try:
        if is_video_file(path):
            return False
    except Exception:
        pass
    try:
        if getattr(app, "current_tv_name", None):
            return False
    except Exception:
        pass
    try:
        if bool(getattr(app, "current_is_video", False)):
            return False
    except Exception:
        pass
    return True


def _restore_geometry_after_pure_spectrum(app):
    try:
        app.set_size_request(-1, -1)
    except Exception:
        pass
    prev = getattr(app, "_pure_spectrum_prev_geom", None)
    if not prev or len(prev) < 2:
        prev = getattr(app, "_pure_spectrum_prev_size", None)
    if not prev or len(prev) < 2:
        return False
    try:
        w, h = int(prev[0]), int(prev[1])
        x = int(prev[2]) if len(prev) > 2 else None
        y = int(prev[3]) if len(prev) > 3 else None
    except Exception:
        return False
    try:
        screen = app.get_screen()
        win = app.get_window()
        mon = screen.get_monitor_at_window(win) if win is not None else 0
        geo = screen.get_monitor_geometry(mon)
        margin = 24
        w = max(200, min(w, int(geo.width) - margin))
        h = max(120, min(h, int(geo.height) - margin))
        if x is not None and y is not None:
            x = max(int(geo.x), min(x, int(geo.x + geo.width - w)))
            y = max(int(geo.y), min(y, int(geo.y + geo.height - h)))
            app.move(x, y)
        app.resize(w, h)
    except Exception:
        try:
            app.resize(int(prev[0]), int(prev[1]))
        except Exception:
            pass
    return False


def _pure_spectrum_target_size(app):
    size = str(getattr(app, "pure_spectrum_size", "medium") or "medium").lower()
    if size not in ("compact", "medium", "large"):
        size = "medium"
    try:
        screen = app.get_screen()
        mon = screen.get_monitor_at_window(app.get_window()) if app.get_window() else 0
        geo = screen.get_monitor_geometry(mon)
        sw, sh = int(geo.width), int(geo.height)
    except Exception:
        try:
            sw = int(app.get_screen().get_width())
            sh = int(app.get_screen().get_height())
        except Exception:
            sw, sh = 1280, 720
    us = app._ui_s
    if size == "compact":
        return max(us(240), 200), max(us(56), 48)
    if size == "large":
        return max(int(sw * 0.92), us(640)), max(int(sh * 0.28), us(180))

    return max(int(sw * 0.28), us(360)), max(int(sh * 0.18), us(140))


def set_pure_spectrum_size(app, size):
    size = str(size or "medium").lower()
    if size not in ("compact", "medium", "large"):
        size = "medium"
    app.pure_spectrum_size = size
    if bool(getattr(app, "pure_spectrum_mode", False)):
        try:
            w, h = app._pure_spectrum_target_size()
            app.resize(int(w), int(h))
        except Exception:
            pass
        try:
            app._apply_pure_spectrum_mode()
        except Exception:
            pass
    try:
        app.save_state()
    except Exception:
        pass
    labels = {
        "compact": app.tr("Compacte"),
        "medium": app.tr("Medium"),
        "large": app.tr("Large"),
    }
    try:
        app.status_label.set_text(
            app.tr("Taille") + " : " + labels.get(size, size)
        )
    except Exception:
        pass


def set_pure_spectrum_mode(app, enabled):
    enabled = bool(enabled)
    if enabled and not app._pure_spectrum_media_allowed():
        try:
            app.status_label.set_text(
                app.tr("Pure spectre indisponible pour la vidéo")
            )
        except Exception:
            pass
        return
    if enabled == bool(getattr(app, "pure_spectrum_mode", False)):
        try:
            app._apply_pure_spectrum_mode()
        except Exception:
            pass
        return
    if enabled:
        try:
            if bool(getattr(app, "hide_playlist_mode", False)):
                app.hide_playlist_mode = False
                app._apply_hide_playlist_mode()
        except Exception:
            pass
        try:
            if bool(getattr(app, "playlist_only_mode", False)):
                app.playlist_only_mode = False
                app._apply_playlist_only_mode()
        except Exception:
            pass
        try:
            if bool(getattr(app, "mini_player_mode", False)):
                app.mini_player_mode = False
                app._apply_compact_player_mode()
        except Exception:
            pass
        try:
            if bool(getattr(app, "nano_player_mode", False)):
                app.nano_player_mode = False
                app._apply_compact_player_mode()
        except Exception:
            pass
        try:
            if app.is_fullscreen:
                app.unfullscreen()
                app.is_fullscreen = False
        except Exception:
            pass
        try:
            sz = app.get_size()
            pos = app.get_position()
            app._pure_spectrum_prev_geom = (
                int(sz[0]), int(sz[1]), int(pos[0]), int(pos[1])
            )
            app._pure_spectrum_prev_size = (int(sz[0]), int(sz[1]))
        except Exception:
            app._pure_spectrum_prev_geom = None
            app._pure_spectrum_prev_size = None
        app.pure_spectrum_mode = True
        try:
            app.spectrum_enabled = True
            app._sync_spectrum_activity()
        except Exception:
            pass
        try:
            app._apply_pure_spectrum_mode()
        except Exception as e:
            print("pure spectrum apply:", e, file=sys.stderr)
        try:
            w, h = app._pure_spectrum_target_size()
            app.resize(int(w), int(h))
        except Exception:
            pass
        try:
            app.status_label.set_text(app.tr("Pure spectre activé"))
        except Exception:
            pass
    else:
        app.pure_spectrum_mode = False
        try:
            app._hide_pure_spectrum_hover()
        except Exception:
            pass
        try:
            app.set_size_request(-1, -1)
        except Exception:
            pass
        try:
            app._apply_pure_spectrum_mode()
        except Exception:
            pass
        try:
            GLib.idle_add(app._restore_geometry_after_pure_spectrum)
            GLib.timeout_add(120, app._restore_geometry_after_pure_spectrum)
        except Exception:
            try:
                app._restore_geometry_after_pure_spectrum()
            except Exception:
                pass
        try:
            app.status_label.set_text(app.tr("Pure spectre désactivé"))
        except Exception:
            pass
    try:
        app.save_state()
    except Exception:
        pass


def _on_pure_spectrum_menu_toggled(app, menuitem):
    try:
        want = bool(menuitem.get_active())
        if want and not app._pure_spectrum_media_allowed():
            try:
                menuitem.handler_block_by_func(app._on_pure_spectrum_menu_toggled)
            except Exception:
                pass
            try:
                menuitem.set_active(False)
            except Exception:
                pass
            try:
                menuitem.handler_unblock_by_func(app._on_pure_spectrum_menu_toggled)
            except Exception:
                pass
            try:
                app.status_label.set_text(
                    app.tr("Pure spectre indisponible pour la vidéo")
                )
            except Exception:
                pass
            return
        app.set_pure_spectrum_mode(want)

        try:
            active = bool(getattr(app, "pure_spectrum_mode", False))
            if menuitem.get_active() != active:
                menuitem.handler_block_by_func(app._on_pure_spectrum_menu_toggled)
                menuitem.set_active(active)
                menuitem.handler_unblock_by_func(app._on_pure_spectrum_menu_toggled)
        except Exception:
            pass
    except Exception as e:
        print("pure spectrum toggle:", e, file=sys.stderr)


def _apply_pure_spectrum_mode(app):
    enabled = bool(getattr(app, "pure_spectrum_mode", False))
    stage = getattr(app, "pure_spectrum_stage", None)
    draw = getattr(app, "pure_spectrum_draw", None)
    if enabled:
        for attr in (
            "content_paned",
            "bottom_bar_wrap",
            "bottom_bar",
            "top_bar_wrap",
            "top_bar",
            "mini_title_area",
            "nano_playlist_box",
        ):
            w = getattr(app, attr, None)
            if w is None:
                continue
            try:
                w.set_no_show_all(True)
                w.hide()
            except Exception:
                pass
        if stage is not None:
            try:
                stage.set_no_show_all(False)
                stage.show()
                if draw is not None:
                    draw.show()
                stage.show_all()
            except Exception:
                pass
        try:
            app.spectrum_enabled = True
        except Exception:
            pass
        try:
            app._sync_spectrum_activity()
        except Exception:
            pass
        try:
            app._ensure_visualizer_timer()
        except Exception:
            pass
        if draw is not None:
            try:
                draw.queue_draw()
            except Exception:
                pass
        try:
            w, h = app._pure_spectrum_target_size()
            app.set_size_request(-1, -1)
            app.resize(int(w), int(h))
        except Exception:
            pass
        try:
            GLib.idle_add(app._ensure_visualizer_timer)
            GLib.timeout_add(80, app._pure_spectrum_kick_draw)
        except Exception:
            pass
    else:
        if stage is not None:
            try:
                stage.hide()
                stage.set_no_show_all(True)
            except Exception:
                pass
        for attr in (
            "content_paned",
            "bottom_bar_wrap",
            "bottom_bar",
            "top_bar_wrap",
            "top_bar",
        ):
            w = getattr(app, attr, None)
            if w is None:
                continue
            try:
                w.set_no_show_all(False)
                w.show()
            except Exception:
                pass
        try:
            app.set_size_request(-1, -1)
        except Exception:
            pass
        try:
            app._apply_playlist_only_mode()
        except Exception:
            pass
        try:
            app._apply_hide_playlist_mode()
        except Exception:
            pass
        try:
            app._apply_compact_player_mode()
        except Exception:
            pass
    try:
        app.queue_resize()
    except Exception:
        pass


def _pure_spectrum_kick_draw(app):
    if not bool(getattr(app, "pure_spectrum_mode", False)):
        return False
    try:
        app._ensure_visualizer_timer()
    except Exception:
        pass
    try:
        d = getattr(app, "pure_spectrum_draw", None)
        if d is not None:
            d.queue_draw()
    except Exception:
        pass
    try:
        w, h = app._pure_spectrum_target_size()
        app.resize(int(w), int(h))
    except Exception:
        pass
    return False


def _on_pure_spectrum_button_press(app, widget, event):
    try:
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        if int(getattr(event, "button", 0) or 0) != 3:
            return False
    except Exception:
        return False
    try:
        app._hide_pure_spectrum_hover()
    except Exception:
        pass
    try:
        path = getattr(app, "current_path", None)
        menu = app._build_playlist_context_menu(
            filename=path if path else None, multi=False
        )
        if menu is None:
            return True
        menu.show_all()
        try:
            menu.popup_at_pointer(event)
        except Exception:
            try:
                menu.popup(
                    None, None, None, None,
                    int(event.button),
                    int(getattr(event, "time", 0) or 0),
                )
            except Exception:
                pass
        return True
    except Exception as e:
        print("pure spectrum context:", e, file=sys.stderr)
        return True


def _pure_spectrum_now_playing_label(app):
    path = getattr(app, "current_path", None)
    if not path:
        return app.tr("Aucun morceau sélectionné"), None
    title = artist = None
    try:
        if getattr(app, "current_radio_name", None):
            title = app.current_radio_name
        elif getattr(app, "current_tv_name", None):
            title = app.current_tv_name
        elif getattr(app, "icy_title", None):
            title = app.icy_title
            artist = getattr(app, "icy_artist", None) or None
    except Exception:
        pass
    if not title:
        try:
            t, a, *_rest = app.get_metadata(path, load_cover=False)
            title = t or os.path.basename(path)
            artist = a
        except Exception:
            title = os.path.basename(str(path))
    line = title or os.path.basename(str(path))
    if artist:
        line = "%s — %s" % (artist, line)
    cover = None
    try:
        cache = getattr(app, "_cover_pixbuf_cache", None) or {}
        cover = cache.get(path)
        if cover is None and not is_special_source(path):
            app.get_metadata(path, load_cover=True)
            cache = getattr(app, "_cover_pixbuf_cache", None) or {}
            cover = cache.get(path)
    except Exception:
        cover = None
    return line, cover


def _hide_pure_spectrum_hover(app):
    win = getattr(app, "_pure_spectrum_hover", None)
    if win is None:
        return
    try:
        win.destroy()
    except Exception:
        pass
    app._pure_spectrum_hover = None


def _show_pure_spectrum_hover(app, x_root=None, y_root=None):
    if not bool(getattr(app, "pure_spectrum_mode", False)):
        return
    try:
        app._hide_pure_spectrum_hover()
    except Exception:
        pass
    label, cover = app._pure_spectrum_now_playing_label()
    try:
        win = Gtk.Window(type=Gtk.WindowType.POPUP)
        win.set_type_hint(Gdk.WindowTypeHint.TOOLTIP)
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_border_width(8)
        try:
            win.get_style_context().add_class("app-dialog")
        except Exception:
            pass
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        win.add(box)
        if cover is not None:
            try:
                img = Gtk.Image.new_from_pixbuf(
                    cover.scale_simple(
                        app._ui_s(64),
                        app._ui_s(64),
                        GdkPixbuf.InterpType.BILINEAR,
                    )
                )
                box.pack_start(img, False, False, 0)
            except Exception:
                pass
        lab = Gtk.Label(label=label)
        lab.set_max_width_chars(42)
        lab.set_line_wrap(True)
        lab.set_xalign(0)
        box.pack_start(lab, True, True, 0)
        win.show_all()
        try:
            if x_root is not None and y_root is not None:
                win.move(int(x_root) + 16, int(y_root) + 16)
        except Exception:
            pass
        app._pure_spectrum_hover = win
    except Exception as e:
        print("pure spectrum hover:", e, file=sys.stderr)


def _on_pure_spectrum_enter(app, widget, event):
    try:
        app._show_pure_spectrum_hover(
            getattr(event, "x_root", None),
            getattr(event, "y_root", None),
        )
    except Exception:
        pass
    return False


def _on_pure_spectrum_leave(app, widget, event):
    try:
        if getattr(event, "detail", None) == Gdk.NotifyType.INFERIOR:
            return False
    except Exception:
        pass
    try:
        app._hide_pure_spectrum_hover()
    except Exception:
        pass
    return False


def _on_pure_spectrum_motion(app, widget, event):
    win = getattr(app, "_pure_spectrum_hover", None)
    if win is None:
        return False
    try:
        win.move(int(event.x_root) + 16, int(event.y_root) + 16)
    except Exception:
        pass
    return False
