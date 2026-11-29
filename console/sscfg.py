#!/usr/bin/env python3
"""ScreenStream - configuracion en config.json.

Vive en la consola en: /userdata/screenstream/config.json

Reglas:
  - cargar nunca lanza: si el fichero falta o esta corrupto se devuelven los
    defaults y una lista de avisos (la consola se queda sin stream pero
    explica por que).
  - guardar es atomico (fichero temporal + os.replace): un corte de luz a
    mitad de la escritura no deja un config.json a medias.
  - validate() solo se queja de las claves que vienen Y son invalidas: una
    clave ausente toma su valor por defecto sin que eso sea un error.
"""

import json
import os

DEFAULT_CONFIG = {
    # 2: gop is the period of the intra refresh, no longer the distance between
    # keyframes (see screencastd.build_command). A version-1 file is migrated.
    "version": 2,
    "mode": "udp",
    "target": "",
    "port": 8008,
    "fps": 30,
    # half a second at 30 fps: with intra refresh, 15 beat 6 (Aliens, alternating)
    "gop": 15,
    "preset": "ultrafast",
    "swap_ab": False,
    # idioma del panel: "auto" sigue al de la consola (knulli.conf)
    "language": "auto",
    # turn off Wi-Fi power save while streaming. Measured (bench, 2026-11-29,
    # static screen): in UDP the latency is the same (0.183 vs 0.179 s); in HTTP it
    # saves ~22 ms and doubles TCP throughput. Opt-in: it costs battery.
    "wifi_powersave_off": False,
    # encoder priority (nice): negative = more priority than the game.
    # Measured with 3 cores busy: raising it didn't improve the latency
    # (0.345 / 0.438 / 0.451 s with 0 / -5 / -10). Default 0: the game keeps its CPU.
    "encoder_nice": 0,
    # also send the game's sound. Opt-in: the player syncs the picture to the
    # sound and keeps a bigger buffer for it (more delay); TCP never carries it.
    "audio": False,
}

MODES = ("udp", "http", "tcp", "rtp")
PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow")
PORT_RANGE = (1, 65535)
FPS_RANGE = (5, 60)
GOP_RANGE = (1, 60)
NICE_RANGE = (-20, 19)
# los mismos que i18n.SUPPORTED, mas "auto" (un test lo comprueba)
LANGUAGES = ("auto", "en", "es-419", "pt-BR", "fr", "it", "de", "ru")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_ipv4(text):
    parts = str(text).split(".")
    if len(parts) != 4:
        return False
    for part in parts:
        if not part.isdigit() or len(part) > 3:
            return False
        if not 0 <= int(part) <= 255:
            return False
    return True


# version 1 -> 2: the presets of the panel had a keyframe every 6 frames; with
# intra refresh the same presets refresh the whole picture every half second.
# A gop chosen by hand is kept.
_GOP_V1_A_V2 = {(30, 6): 15, (24, 6): 12}


def _de_la_version_1(cfg):
    cfg = dict(cfg)
    nuevo = _GOP_V1_A_V2.get((cfg.get("fps", 30), cfg.get("gop", 6)))
    if nuevo is not None:
        cfg["gop"] = nuevo
    cfg["version"] = DEFAULT_CONFIG["version"]
    return cfg


def validate(cfg):
    """Devuelve (config saneada, lista de errores)."""
    out = dict(DEFAULT_CONFIG)
    errors = []

    if not isinstance(cfg, dict):
        return out, ["la configuracion no es un objeto JSON"]

    if cfg.get("version") == 1:
        cfg = _de_la_version_1(cfg)
    elif "version" in cfg and cfg["version"] != DEFAULT_CONFIG["version"]:
        errors.append("version desconocida: %r" % (cfg["version"],))
    out["version"] = DEFAULT_CONFIG["version"]

    mode = cfg.get("mode", out["mode"])
    if mode not in MODES:
        errors.append("mode invalido: %r" % (mode,))
        mode = out["mode"]
    out["mode"] = mode

    # el destino puede estar vacio: el daemon espera al primer anuncio
    target = cfg.get("target", out["target"])
    if target != "" and not _is_ipv4(target):
        errors.append("target invalido: %r" % (target,))
        target = out["target"]
    out["target"] = target

    port = cfg.get("port", out["port"])
    if not _is_int(port) or not (PORT_RANGE[0] <= port <= PORT_RANGE[1]):
        errors.append("port invalido: %r" % (port,))
        port = out["port"]
    out["port"] = port

    fps = cfg.get("fps", out["fps"])
    if not _is_int(fps) or not (FPS_RANGE[0] <= fps <= FPS_RANGE[1]):
        errors.append("fps invalido: %r" % (fps,))
        fps = out["fps"]
    out["fps"] = fps

    gop = cfg.get("gop", out["gop"])
    if not _is_int(gop) or not (GOP_RANGE[0] <= gop <= GOP_RANGE[1]):
        errors.append("gop invalido: %r" % (gop,))
        gop = out["gop"]
    out["gop"] = gop

    preset = cfg.get("preset", out["preset"])
    if preset not in PRESETS:
        errors.append("preset invalido: %r" % (preset,))
        preset = out["preset"]
    out["preset"] = preset

    swap_ab = cfg.get("swap_ab", out["swap_ab"])
    if not isinstance(swap_ab, bool):
        errors.append("swap_ab no es booleano: %r" % (swap_ab,))
        swap_ab = out["swap_ab"]
    out["swap_ab"] = swap_ab

    wifi_ps = cfg.get("wifi_powersave_off", out["wifi_powersave_off"])
    if not isinstance(wifi_ps, bool):
        errors.append("wifi_powersave_off no es booleano: %r" % (wifi_ps,))
        wifi_ps = out["wifi_powersave_off"]
    out["wifi_powersave_off"] = wifi_ps

    nice = cfg.get("encoder_nice", out["encoder_nice"])
    if not _is_int(nice) or not (NICE_RANGE[0] <= nice <= NICE_RANGE[1]):
        errors.append("encoder_nice invalido: %r" % (nice,))
        nice = out["encoder_nice"]
    out["encoder_nice"] = nice

    audio = cfg.get("audio", out["audio"])
    if not isinstance(audio, bool):
        errors.append("audio no es booleano: %r" % (audio,))
        audio = out["audio"]
    out["audio"] = audio

    language = cfg.get("language", out["language"])
    if language not in LANGUAGES:
        errors.append("language invalido: %r" % (language,))
        language = out["language"]
    out["language"] = language

    return out, errors


def load_config(path):
    """Devuelve (config saneada, lista de avisos). Nunca lanza."""
    try:
        with open(path) as fh:
            raw = fh.read()
    except FileNotFoundError:
        return dict(DEFAULT_CONFIG), []
    except OSError as exc:
        return dict(DEFAULT_CONFIG), ["no se pudo leer %s: %s" % (path, exc)]

    try:
        data = json.loads(raw)
    except ValueError as exc:
        return dict(DEFAULT_CONFIG), ["json invalido en %s: %s" % (path, exc)]

    return validate(data)


def save_config(path, cfg):
    """Guarda la config de forma atomica. Los valores invalidos se sustituyen
    por su default, de modo que nunca se escribe un config.json invalido."""
    clean, _ = validate(cfg)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(clean, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)
