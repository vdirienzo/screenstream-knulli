#!/usr/bin/env python3
"""ScreenStream - reference capture on the console (latency with a real game).

    python3 glass_ref.py --seconds 30 --out /tmp/glass-ref.bin

Saves, for each frame of the screen (30 Hz), the console time and a 64x48 gray
thumbnail (area average): on the PC the frame the player shows is matched
against these thumbnails. It also samples the CPU once a second (console
total, emulator, encoder and this capture itself, so its cost is visible) into
<out>.cpu.json.

Standard library + the console's ffmpeg.
"""

import argparse
import json
import os
import struct
import subprocess
import time

MINI = 64 * 48


def _ticks(pid):
    try:
        campos = open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()
        return int(campos[11]) + int(campos[12])
    except (OSError, IndexError, ValueError):
        return 0


def _pids(patrones):
    vistos = {}
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            c = open("/proc/%s/cmdline" % p, "rb").read().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        for nombre, patron in patrones.items():
            if patron in c:
                vistos.setdefault(nombre, []).append(int(p))
    return vistos


def _cpu_total():
    campos = open("/proc/stat").readline().split()[1:]
    valores = [int(x) for x in campos]
    inactivo = valores[3] + (valores[4] if len(valores) > 4 else 0)
    return sum(valores) - inactivo, sum(valores)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--out", default="/tmp/glass-ref.bin")
    a = ap.parse_args()
    # -flush_packets 1: each 768-byte thumbnail goes out as soon as it's ready. Without it
    # ffmpeg waits to fill ~32 KB (~40 frames) and the times come out late.
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-fflags", "+nobuffer",
                          "-f", "fbdev", "-framerate", "30", "-i", "/dev/fb0",
                          "-vf", "scale=64:48:flags=area,format=gray",
                          "-flush_packets", "1", "-f", "rawvideo", "pipe:1"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    # the panel is measured too: it used to be invisible to the bench (the
    # gap analysis G10: "coste de CPU de la UI sobre fb0, sin medir")
    patrones = {"emulador": "retroarch", "encoder": "screenstream-progress",
                "panel": "screenstream/ui.py"}
    muestras = []
    previo = None
    n = 0
    with open(a.out, "wb") as out:
        fin = time.time() + a.seconds
        siguiente = time.time() + 1
        while time.time() < fin:
            d = p.stdout.read(MINI)
            if len(d) < MINI:
                break
            out.write(struct.pack("<d", time.time()) + d)
            n += 1
            if time.time() >= siguiente:
                siguiente += 1
                pids = _pids(patrones)
                actual = {"t": time.time(), "total": _cpu_total(), "ref": _ticks(p.pid),
                          "procesos": {k: sum(_ticks(x) for x in v) for k, v in pids.items()}}
                if previo:
                    dt = actual["t"] - previo["t"]
                    ocupado = actual["total"][0] - previo["total"][0]
                    total = actual["total"][1] - previo["total"][1]
                    muestras.append({
                        "consola": 400.0 * ocupado / total if total else 0.0,
                        "referencia": (actual["ref"] - previo["ref"]) / dt,
                        **{k: (actual["procesos"].get(k, 0) - previo["procesos"].get(k, 0)) / dt
                           for k in patrones}})
                previo = actual
    p.kill()
    with open(a.out + ".cpu.json", "w") as fh:
        json.dump({"frames": n, "muestras": muestras}, fh)
    print("frames: %d" % n)


if __name__ == "__main__":
    main()
