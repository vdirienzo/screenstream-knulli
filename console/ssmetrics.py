#!/usr/bin/env python3
"""ScreenStream - metricas del encoder.

Las lee del fichero que ffmpeg escribe con `-progress`: ahi estan los
numeros reales del encoder (frame, fps, bitrate, frames duplicados y
descartados). No hay que estimar nada ni meter el daemon en el camino de los
datos.

    ffmpeg ... -progress /tmp/screenstream-progress.txt ...

Vive en la consola en: /userdata/screenstream/ssmetrics.py
"""


def _to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _bitrate_kbps(value):
    """'3058.5kbits/s' -> 3058.5 ; '3058500bits/s' -> 3058.5 ; 'N/A' -> 0.0"""
    text = str(value).strip()
    if not text or text == "N/A":
        return 0.0
    try:
        if text.endswith("kbits/s"):
            return float(text[: -len("kbits/s")])
        if text.endswith("bits/s"):
            return float(text[: -len("bits/s")]) / 1000.0
        return float(text) / 1000.0
    except ValueError:
        return 0.0


def parse_progress_text(text):
    """Convierte el contenido de un fichero -progress en un diccionario."""
    out = {
        "frame": 0,
        "fps": 0.0,
        "bitrate_kbps": 0.0,
        "dup_frames": 0,
        "drop_frames": 0,
        "out_time_us": 0,
    }
    for line in str(text).splitlines():
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        value = value.strip()
        if key == "frame":
            out["frame"] = _to_int(value)
        elif key == "fps":
            out["fps"] = _to_float(value)
        elif key == "bitrate":
            out["bitrate_kbps"] = _bitrate_kbps(value)
        elif key == "dup_frames":
            out["dup_frames"] = _to_int(value)
        elif key == "drop_frames":
            out["drop_frames"] = _to_int(value)
        elif key == "out_time_us":
            out["out_time_us"] = _to_int(value)
    return out


def read_progress(path):
    """Lee el fichero -progress. Devuelve {} si no existe todavia."""
    try:
        with open(path) as fh:
            return parse_progress_text(fh.read())
    except OSError:
        return {}
