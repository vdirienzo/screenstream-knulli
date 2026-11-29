#!/usr/bin/env python3
"""ScreenStream - latency seen on the PC's screen (glass-to-glass).

The console paints its clock as a barcode (tools/glass_painter.py) and the
production stream sends it as always. On this PC the real players are opened
(with a window) and each one is asked for a screenshot of the frame it's
SHOWING: latency = PC time of the screenshot - console time in the frame,
corrected by the clock offset (measured over UDP, ~1.5 ms).

Receivers:
  ffmpeg      decodes and that's it (capture + encoding + network + decoding,
              with no player buffer)
  mpv         mpv as it comes (`mpv URL`)
  mpv-lowlat  mpv --profile=low-latency --untimed
  vlc         VLC as it comes (network-caching 1000 ms)
  vlc-100     VLC --network-caching=100

    SCREENSTREAM_PASS=linux python3 tools/glass.py --seconds 10
    python3 tools/glass.py --selftest          # local emitter, without the console

It stops EmulationStation while it measures (the clock has to be the only thing on
screen) and restores it at the end, along with the stream if it had to turn it on.
"""

import argparse
import base64
import bisect
import glob
import json
import operator
import os
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import bench  # noqa: E402
import glass_painter as gp  # noqa: E402

RECEPTORES = ("ffmpeg", "mpv", "mpv-lowlat", "vlc", "vlc-100")
VLC_DIR = os.path.expanduser("~/.var/app/org.videolan.VLC/cache/glass")
VLC_HTTP = 9099          # default; each measurement uses its own port (see medir)


def _vlc():
    return ["vlc"] if shutil.which("vlc") else ["flatpak", "run", "org.videolan.VLC"]


# Thumbnails for frame matching (real game): 32x24 gray, area average.
MINI_W, MINI_H = 64, 48
MINI = MINI_W * MINI_H
MAX_SAD = MINI * 20        # mean difference > 20 levels per pixel: it isn't the same frame


def _sad(a, b):
    return sum(map(abs, map(operator.sub, a, b)))


def normalizar(mini):
    """Zero mean and fixed spread: the console's thumbnail (full-range RGB) and the PC's
    (decoded video, limited range 16-235) differ in brightness and contrast, not in content."""
    media = sum(mini) / float(len(mini))
    sd = statistics.pstdev(mini) or 1.0
    return bytes(max(0, min(255, int(128 + (x - media) * 50.0 / sd))) for x in mini)


def emparejar(mini, t_pc, ref, offset, max_lat=3.0, normalizado=False):
    """Console time of the frame the player shows at t_pc, or None.

    ref: [(console time, thumbnail)] in order. The frame can only be one the console
    showed between max_lat s before and now (latency 0..max_lat). It's accepted only if
    the best one stands out: clearly better than any other one more than 0.1 s away
    (on a still screen they're all the same and there's no knowing which it is).
    """
    if not normalizado:
        mini = normalizar(mini)
        ref = [(t, normalizar(m)) for t, m in ref]
    hasta = t_pc + offset
    desde = hasta - max_lat
    i0 = bisect.bisect_left(ref, (desde, b""))
    candidatos = []
    for t, m in ref[i0:]:
        if t > hasta:
            break
        candidatos.append((_sad(mini, m), t))
    if not candidatos:
        return None
    mejor, t_mejor = min(candidatos)
    otros = [d for d, t in candidatos if abs(t - t_mejor) > 0.1]
    segundo = min(otros) if otros else None
    if mejor > MAX_SAD or segundo is None or segundo == 0 or mejor > 0.6 * segundo:
        return None
    # a still screen comes out flat when normalized: nothing to tell it apart
    if statistics.pstdev(mini) < 5:
        return None
    return t_mejor


def preparar_ref(ref):
    """The console's reference as numpy arrays (times, normalized thumbnails)."""
    import numpy as np
    tiempos = np.array([t for t, _ in ref], dtype=np.float64)
    minis = np.frombuffer(b"".join(normalizar(m) for _, m in ref), dtype=np.uint8)
    return tiempos, minis.reshape(len(ref), MINI).astype(np.int16)


def emparejar_rapido(mini, t_pc, tabla, offset, max_lat=3.0):
    """The same as emparejar, vectorized with numpy (the 64x48 thumbnails in pure
    Python take minutes per measurement)."""
    import numpy as np
    tiempos, minis = tabla
    m = normalizar(mini)
    if statistics.pstdev(m) < 5:
        return None
    hasta = t_pc + offset
    i0 = int(np.searchsorted(tiempos, hasta - max_lat, side="left"))
    i1 = int(np.searchsorted(tiempos, hasta, side="right"))
    if i1 <= i0:
        return None
    vec = np.frombuffer(m, dtype=np.uint8).astype(np.int16)
    sad = np.abs(minis[i0:i1] - vec).sum(axis=1)
    k = int(np.argmin(sad))
    mejor, t_mejor = int(sad[k]), float(tiempos[i0 + k])
    lejos = np.abs(tiempos[i0:i1] - t_mejor) > 0.1
    if not lejos.any():
        return None
    segundo = int(sad[lejos].min())
    if mejor > MAX_SAD or segundo == 0 or mejor > 0.6 * segundo:
        return None
    return t_mejor


def parse_receptor(spec):
    """'vlc-100+--clock-jitter=0+--x' -> (name, base receiver, [extra flags])."""
    partes = spec.split("+")
    base, extra = partes[0], [p for p in partes[1:] if p]
    if base not in RECEPTORES:
        raise ValueError("unknown receiver: %s" % base)
    return spec, base, extra


def sdp_argv(host, port, audio=False):
    """watch.sh line that prints the SDP of the console's RTP stream (with the sound
    session if the console sends it)."""
    argv = ["bash", os.path.join(AQUI, "watch.sh"), "--mode", "rtp", "--host", host,
            "--port", str(port), "--print-sdp"]
    return argv + (["--audio"] if audio else [])


def aplicar_variante(argv, cambios):
    """An encoder variant: {option: value} replaces the value, None removes the option,
    and a new one goes in before the output (the last argument)."""
    argv = list(argv)
    for opcion, valor in cambios.items():
        if opcion in argv:
            i = argv.index(opcion)
            if valor is None:
                del argv[i:i + 2]
            else:
                argv[i + 1] = str(valor)
        elif valor is not None:
            argv[-1:-1] = [opcion, str(valor)]
    return argv


def fluidez(llegadas, hueco=0.1):
    """Smoothness from (instant, frame identifier) in order of arrival: distinct frames
    per second, jitter (std dev of the interval between distinct ones), gaps > hueco s
    and repeated ones (the same frame again)."""
    distintos, repetidos, anterior = [], 0, None
    for t, ident in llegadas:
        if ident == anterior:
            repetidos += 1
            continue
        distintos.append(t)
        anterior = ident
    if len(distintos) < 3:
        return {"fps": 0.0, "jitter_ms": 0.0, "huecos": 0, "repetidos": repetidos}
    intervalos = [b - a for a, b in zip(distintos, distintos[1:])]
    dur = distintos[-1] - distintos[0]
    return {"fps": (len(distintos) - 1) / dur if dur > 0 else 0.0,
            "jitter_ms": statistics.pstdev(intervalos) * 1000,
            "huecos": sum(1 for x in intervalos if x > hueco),
            "repetidos": repetidos}


def receiver_argv(rx, url, mode, trabajo, pw, http_port=VLC_HTTP, extra=()):
    rtp = mode == "rtp"
    extra = list(extra)
    if rx == "ffmpeg":
        argv = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer",
                "-flags", "low_delay", "-probesize", "500000", "-analyzeduration", "500000"]
        if rtp:
            argv += ["-protocol_whitelist", "file,udp,rtp"]
        return argv + extra + ["-i", url, "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    if rx.startswith("mpv"):
        argv = ["mpv", "--no-config", "--no-audio", "--title=ScreenStream glass " + rx,
                "--input-ipc-server=" + os.path.join(trabajo, "mpv.sock")]
        if rx == "mpv-lowlat":
            argv += ["--profile=low-latency", "--untimed"]
        if rtp:
            argv.append("--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]")
        return argv + extra + [url]
    if rx.startswith("vlc"):
        argv = _vlc() + ["--no-one-instance", "--no-audio", "--extraintf=http",
                         "--http-host=127.0.0.1", "--http-port=%d" % http_port,
                         "--http-password=" + pw, "--snapshot-path=" + VLC_DIR,
                         "--snapshot-format=png", "--snapshot-prefix=g",
                         "--meta-title=ScreenStream glass " + rx]
        if rx == "vlc-100":
            argv.append("--network-caching=100")
        return argv + extra + [url]
    raise ValueError(rx)


def _png_ms(ruta):
    from PIL import Image
    with Image.open(ruta) as im:
        im = im.convert("RGB")
        if im.size != (gp.ANCHO, gp.ALTO):
            im = im.resize((gp.ANCHO, gp.ALTO))
        return gp.leer_rgb(im.tobytes(), gp.ANCHO)


def _mpv_ipc(sock_path, cmd):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(2)
    s.connect(sock_path)
    s.sendall((json.dumps({"command": cmd}) + "\n").encode())
    try:
        s.recv(4096)
    except OSError:
        pass
    s.close()


def _vlc_cmd(pw, query, port=VLC_HTTP):
    req = urllib.request.Request("http://127.0.0.1:%d/requests/status.json?%s" % (port, query))
    req.add_header("Authorization", "Basic " + base64.b64encode((":" + pw).encode()).decode())
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read().decode())


def medir(rx, url, mode, offset, segundos, calentar, trabajo):
    """[latencies in s] seen by the receiver. medir.diagnostico explains a failure."""
    medir.diagnostico = ""
    pw = base64.urlsafe_b64encode(os.urandom(9)).decode()
    # its own control port and password: if a VLC from the previous measurement is
    # still alive, its screenshots aren't confused with this one's (it happened: frozen
    # frames from a stream that no longer existed)
    puerto_http = 9100 + int.from_bytes(os.urandom(2), "big") % 800
    os.makedirs(VLC_DIR, exist_ok=True)
    for f in glob.glob(os.path.join(VLC_DIR, "g*.png")):
        os.unlink(f)
    log = open(os.path.join(trabajo, "rx-%s.log" % rx), "w")
    argv = receiver_argv(rx, url, mode, trabajo, pw, puerto_http)
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE if rx == "ffmpeg" else subprocess.DEVNULL,
                            stderr=log, start_new_session=True)
    lat = []
    try:
        if rx == "ffmpeg":
            fin = [time.time() + calentar + segundos]

            def leer():
                n = gp.ANCHO * gp.ALTO * 3
                while time.time() < fin[0]:
                    d = proc.stdout.read(n)
                    if len(d) < n:
                        return
                    t = time.time()
                    ms = gp.leer_rgb(d, gp.ANCHO)
                    if ms is not None and t > fin[0] - segundos:
                        lat.append(gp.latencia(t, gp.hora_completa(ms, t + offset), offset))
            h = threading.Thread(target=leer, daemon=True)
            h.start()
            h.join(calentar + segundos + 5)
            return lat
        time.sleep(calentar)
        if rx.startswith("vlc"):
            # this VLC has to be answering before measuring
            listo = time.time() + 10
            while time.time() < listo:
                try:
                    _vlc_cmd(pw, "", puerto_http)
                    break
                except OSError:
                    time.sleep(0.3)
        pedidos = []
        fin = time.time() + segundos
        i = 0
        while time.time() < fin:
            t = time.time()
            try:
                if rx.startswith("mpv"):
                    ruta = os.path.join(trabajo, "mpv-%04d.png" % i)
                    _mpv_ipc(os.path.join(trabajo, "mpv.sock"),
                             ["screenshot-to-file", ruta, "video"])
                    pedidos.append((t, ruta))
                else:
                    antes = set(glob.glob(os.path.join(VLC_DIR, "g*.png")))
                    _vlc_cmd(pw, "command=snapshot", puerto_http)
                    limite = time.time() + 1.5
                    nuevo = None
                    while time.time() < limite and nuevo is None:
                        nuevos = set(glob.glob(os.path.join(VLC_DIR, "g*.png"))) - antes
                        nuevo = sorted(nuevos)[0] if nuevos else None
                        time.sleep(0.01)
                    if nuevo:
                        pedidos.append((t, nuevo))
            except OSError:
                pass
            i += 1
            time.sleep(max(0.0, 0.33 - (time.time() - t)))
        time.sleep(0.5)            # the last screenshots finish getting written
        ilegibles = 0
        for t, ruta in pedidos:
            try:
                ms = _png_ms(ruta)
            except OSError:
                continue
            if ms is not None:
                lat.append(gp.latencia(t, gp.hora_completa(ms, t + offset), offset))
            else:
                ilegibles += 1
        medir.diagnostico = "%d screenshots, %d with no readable code" % (len(pedidos), ilegibles)
        return lat
    finally:
        if not lat:
            log.flush()
            try:
                cola = open(log.name, errors="replace").read().strip().splitlines()[-3:]
            except OSError:
                cola = []
            medir.diagnostico += " | log: " + " / ".join(cola)
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                pass
        log.close()


def resumen(lat):
    if not lat:
        return "no samples (look at the receiver's log)"
    s = sorted(lat)
    p = lambda q: s[min(len(s) - 1, int(q * len(s)))]  # noqa: E731
    return "median %.3f s  p10 %.3f  p90 %.3f  (n=%d, %.3f-%.3f)" % (
        statistics.median(s), p(0.1), p(0.9), len(s), s[0], s[-1])


# --- local emitter (--selftest) ----------------------------------------------

def _emisor_local(puerto, mode, segundos):
    """Generates the code on the PC itself and sends it as the console would (x264)."""
    salida = (["-f", "rtp", "rtp://127.0.0.1:%d?pkt_size=1200" % puerto] if mode == "rtp" else
              ["-f", "mpegts", "udp://127.0.0.1:%d?pkt_size=1316" % puerto])
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-s", "%dx%d" % (gp.ANCHO, gp.ALTO), "-framerate", "30",
                          "-use_wallclock_as_timestamps", "1", "-i", "pipe:0",
                          "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
                          "-tune", "zerolatency", "-g", "6", "-x264opts", "repeat-headers"] + salida,
                         stdin=subprocess.PIPE, start_new_session=True)

    def bucle():
        fin = time.time() + segundos
        base = bytearray(gp.ANCHO * gp.ALTO * 3)
        try:
            while time.time() < fin:
                t = time.time()
                img = bytearray(base)
                for y, fila in gp.filas_codigo(int(t * 1000)):
                    img[y * gp.ANCHO * 3:(y + 1) * gp.ANCHO * 3] = bytes(v for v in fila for _ in range(3))
                p.stdin.write(img)
                p.stdin.flush()
                time.sleep(max(0.0, 1 / 30.0 - (time.time() - t)))
        except (BrokenPipeError, OSError):
            pass
        try:
            p.stdin.close()
        except OSError:
            pass
    threading.Thread(target=bucle, daemon=True).start()
    return p


# --- with a real game: frame matching --------------------------------------

def _mini_png(ruta):
    from PIL import Image
    with Image.open(ruta) as im:
        return im.convert("L").resize((MINI_W, MINI_H), Image.BOX).tobytes()


def capturar(spec, url, mode, segundos, calentar, trabajo):
    """[(PC time, thumbnail)] of the frames the receiver shows, and player stats."""
    _, rx, extra = parse_receptor(spec)
    pw = base64.urlsafe_b64encode(os.urandom(9)).decode()
    puerto_http = 9100 + int.from_bytes(os.urandom(2), "big") % 800
    os.makedirs(VLC_DIR, exist_ok=True)
    for f in glob.glob(os.path.join(VLC_DIR, "g*.png")):
        os.unlink(f)
    argv = receiver_argv(rx, url, mode, trabajo, pw, puerto_http, extra)
    if rx == "ffmpeg":
        # the thumbnail is made by ffmpeg itself: 32x24 gray, area average (like the console)
        # -flush_packets 1: a 768-byte thumbnail doesn't fill ffmpeg's pipe buffer and
        # would arrive in bursts (measured: 15 fps with 48 ms of jitter, latencies too low)
        argv = argv[:-5] + ["-vf", "scale=%d:%d:flags=area,format=gray" % (MINI_W, MINI_H),
                            "-flush_packets", "1", "-f", "rawvideo", "pipe:1"]
    log = open(os.path.join(trabajo, "rx-%s.log" % rx), "w")
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE if rx == "ffmpeg" else subprocess.DEVNULL,
                            stderr=log, start_new_session=True)
    frames, stats = [], {}
    try:
        if rx == "ffmpeg":
            fin = time.time() + calentar + segundos
            while time.time() < fin:
                d = proc.stdout.read(MINI)
                if len(d) < MINI:
                    break
                t = time.time()
                if t > fin - segundos:
                    frames.append((t, d))
            return frames, stats
        time.sleep(calentar)
        if rx.startswith("vlc"):
            listo = time.time() + 10
            while time.time() < listo:
                try:
                    _vlc_cmd(pw, "", puerto_http)
                    break
                except OSError:
                    time.sleep(0.3)
            try:
                s0 = _vlc_cmd(pw, "", puerto_http).get("stats", {})
                t0 = time.time()
            except OSError:
                s0 = None
        pedidos = []
        fin = time.time() + segundos
        i = 0
        while time.time() < fin:
            t = time.time()
            try:
                if rx.startswith("mpv"):
                    ruta = os.path.join(trabajo, "mpv-%04d.png" % i)
                    _mpv_ipc(os.path.join(trabajo, "mpv.sock"), ["screenshot-to-file", ruta, "video"])
                    pedidos.append((t, ruta))
                else:
                    antes = set(glob.glob(os.path.join(VLC_DIR, "g*.png")))
                    _vlc_cmd(pw, "command=snapshot", puerto_http)
                    limite = time.time() + 1.5
                    nuevo = None
                    while time.time() < limite and nuevo is None:
                        nuevos = set(glob.glob(os.path.join(VLC_DIR, "g*.png"))) - antes
                        nuevo = sorted(nuevos)[0] if nuevos else None
                        time.sleep(0.01)
                    if nuevo:
                        pedidos.append((t, nuevo))
            except OSError:
                pass
            i += 1
            time.sleep(max(0.0, 0.25 - (time.time() - t)))
        if rx.startswith("vlc") and s0 is not None:
            try:
                s1 = _vlc_cmd(pw, "", puerto_http).get("stats", {})
                dt = time.time() - t0
                stats = {"mostrados_fps": (s1.get("displayedpictures", 0) - s0.get("displayedpictures", 0)) / dt,
                         "perdidos": s1.get("lostpictures", 0) - s0.get("lostpictures", 0)}
            except OSError:
                pass
        time.sleep(0.5)
        for t, ruta in pedidos:
            try:
                frames.append((t, _mini_png(ruta)))
            except OSError:
                pass
        return frames, stats
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                pass
        log.close()


def leer_ref(ruta):
    """[(console time, thumbnail)] of glass_ref.py."""
    import struct
    ref = []
    with open(ruta, "rb") as fh:
        datos = fh.read()
    paso = 8 + MINI
    for i in range(0, len(datos) - paso + 1, paso):
        t = struct.unpack_from("<d", datos, i)[0]
        ref.append((t, datos[i + 8:i + paso]))
    return ref


def analizar(frames, ref, offset):
    """Latencies and smoothness: each PC frame matched against the console's."""
    lat, llegadas, sin = [], [], 0
    if not ref:
        return lat, fluidez([]), len(frames)
    tabla = preparar_ref(ref)
    for t, mini in frames:
        tc = emparejar_rapido(mini, t, tabla, offset)
        if tc is None:
            sin += 1
            continue
        lat.append(latencia(t, tc, offset))
        llegadas.append((t, round(tc, 3)))
    return lat, fluidez(llegadas), sin


def _cpu(ruta):
    try:
        d = json.load(open(ruta))
    except (OSError, ValueError):
        return ""
    m = d.get("muestras") or []
    if not m:
        return ""
    med = lambda k: statistics.median(x.get(k, 0) for x in m)  # noqa: E731
    # the panel is only there if it was running (it is optional)
    extra = ""
    if any("panel" in x for x in m):
        extra += " | panel %.0f%%" % med("panel")
    return ("CPU: console %.0f%% of 400 | emulator %.0f%% | encoder %.0f%% | ref %.0f%%%s"
            % (med("consola"), med("emulador"), med("encoder"), med("referencia"), extra))


def latencia(t_pc, t_consola, offset):
    return gp.latencia(t_pc, t_consola, offset)


JUEGO = "/userdata/roms/mame/aliens.7z"

# Encoder variants (research: ffmpeg 7.1 and x264 source), applied to the daemon's
# own command with aplicar_variante. "antes" is the pipeline before the 2026-11-29
# tuning (fps filter, a keyframe every 6 frames, no VBV): to check that the gain
# still holds. Measured and discarded: -muxdelay 0.05 -pcr_period 20 (VLC drops to
# 12 fps) and -threads 3 (it doesn't save CPU).
ENCODERS = {
    "actual": {},
    "antes": {"-vf": "fps=30,format=yuv420p", "-g": "6", "-intra-refresh": None,
              "-maxrate": None, "-bufsize": None},
    "sin-vbv": {"-maxrate": None, "-bufsize": None},
    "refresco-6": {"-g": "6"},
}


def _es(consola, ruta, datos=None):
    argv = ["curl", "-s", "-m", "10", "http://127.0.0.1:1234" + ruta]
    if datos is not None:
        argv[1:1] = ["-X", "POST", "-d", datos]
    return consola.ssh(*argv)


def _hay_emulador(consola):
    # by process name (/proc/<pid>/comm), not by text: the text matches the shell itself
    return "retroarch" in consola.ssh("sh", "-c", "cat /proc/[0-9]*/comm 2>/dev/null | sort -u")


def lanzar_juego(consola, rom):
    """Launches the ROM. Returns True if it stopped ES (it has to be restored at the end).

    First through ES's API (as the menu does). If ES doesn't launch it (measured: /launch
    answers 200 and sometimes launches nothing), with ES stopped and emulatorlauncher,
    the same command ES runs.
    """
    if _hay_emulador(consola):
        return False
    consola.ssh("sh", "-c", "for p in $(pidof python3); do grep -q screenstream/ui.py /proc/$p/cmdline "
                "2>/dev/null && kill $p; done; true")
    time.sleep(3)
    _es(consola, "/launch", rom)
    limite = time.time() + 25
    while time.time() < limite:
        if _hay_emulador(consola):
            time.sleep(15)       # the core loads and the game reaches its demo with motion
            return False
        time.sleep(2)
    consola.ssh("sh", "-c", "for p in $(pidof emulationstation) $(pidof emulationstation-standalone); "
                "do kill -KILL $p; done; sleep 2; cd /userdata && setsid nohup emulatorlauncher "
                "-system mame -rom %s >/tmp/glass-launch.log 2>&1 &" % rom)
    limite = time.time() + 40
    while time.time() < limite:
        if _hay_emulador(consola):
            time.sleep(15)
            return True
        time.sleep(2)
    raise SystemExit("glass: the game didn't start (%s)" % rom)


def _encoder_variante(consola, nombre, mode, mi_ip, port, trabajo):
    """Stops the production encoder and launches the variant (the daemon's command + changes)."""
    sys.path.insert(0, os.path.join(AQUI, "..", "console"))
    import screencastd
    import sscfg
    cfg = dict(sscfg.DEFAULT_CONFIG, mode=mode, target=mi_ip, port=port)
    argv = aplicar_variante(screencastd.build_command(
        cfg, "/tmp/screenstream-progress-glass.txt", sdp_path="/tmp/glass.sdp"), ENCODERS[nombre])
    ruta = os.path.join(trabajo, "argv.json")
    with open(ruta, "w") as fh:
        json.dump(argv, fh)
    consola.subir(ruta, "/tmp/glass-argv.json")
    consola.ssh("python3", "-c", "import json,subprocess;subprocess.Popen(['timeout','300']+"
                "json.load(open('/tmp/glass-argv.json')),start_new_session=True,"
                "stdout=subprocess.DEVNULL,stderr=open('/tmp/glass-enc.log','w'))")
    time.sleep(3)


def _parar_variante(consola):
    consola.ssh("sh", "-c", "for p in $(pidof ffmpeg); do grep -q screenstream-progress-glass "
                "/proc/$p/cmdline 2>/dev/null && kill $p; done; rm -f /tmp/glass-argv.json; true")


def sesion_juego(a, rxs, trabajo):
    consola = bench.Consola(a.host, os.environ.get("SCREENSTREAM_PASS", ""), trabajo)
    with open(os.path.join(trabajo, "agent.py"), "w") as fh:
        fh.write(bench.AGENTE)
    consola.subir(os.path.join(trabajo, "agent.py"), "/tmp/bench-agent.py")
    consola.subir(os.path.join(AQUI, "glass_ref.py"), "/tmp/glass_ref.py")
    offset, rtt = bench._medir_reloj(consola, a.host)
    estado = json.loads(consola.agente("status") or "{}")
    modo_original, encendido = estado.get("mode"), estado.get("state") == "on"
    modos = [m for m in a.modes.split(",") if m] or [modo_original]
    print("# game %s | console %s (%s, port %s) | offset %+.3f s (probe %.1f ms)" % (
        a.juego, a.host, modo_original, estado.get("port"), offset, rtt * 1000), flush=True)
    variantes = [v for v in a.encoders.split(",") if v] or [None]
    para_es = False
    try:
        para_es = lanzar_juego(consola, a.juego)
        if variantes != [None]:
            consola.agente("daemon", "stop")       # the variants replace the production encoder
        elif not encendido:
            consola.agente("daemon", "start")
        mi_ip = bench._mi_ip(a.host)
        for variante, mode in [(v, m) for v in variantes for m in modos]:
            if variante:
                _parar_variante(consola)
                _encoder_variante(consola, variante, mode, mi_ip, int(estado.get("port") or 8008), trabajo)
            if not variante and mode != estado.get("mode"):
                _set_modo(consola, mode)
                estado["mode"] = mode
                time.sleep(3)
            port = int(estado.get("port") or 8008)
            sdp = os.path.join(VLC_DIR, "stream.sdp")
            os.makedirs(VLC_DIR, exist_ok=True)
            with open(sdp, "w") as fh:
                fh.write(subprocess.run(sdp_argv(a.host, port, bool(estado.get("audio"))),
                                        capture_output=True, text=True).stdout)
            url = bench.receiver_url(mode, a.host, port, sdp)
            for spec in rxs:
                dur = int(a.warmup + a.seconds + 6)
                consola.ssh("sh", "-c", "rm -f /tmp/glass-ref.bin*; setsid nohup python3 /tmp/glass_ref.py "
                            "--seconds %d --out /tmp/glass-ref.bin >/dev/null 2>&1 &" % dur)
                inicio = time.time()
                frames, stats = capturar(spec, url, mode, a.seconds, a.warmup, trabajo)
                time.sleep(max(0.0, dur + 1 - (time.time() - inicio)))
                local = os.path.join(trabajo, "ref.bin")
                bench.subprocess.run(["setsid", "-w", "scp"] + bench.SSH_OPTS +
                                     ["root@%s:/tmp/glass-ref.bin" % a.host,
                                      "root@%s:/tmp/glass-ref.bin.cpu.json" % a.host, trabajo + "/"],
                                     capture_output=True, timeout=60, env=consola.env,
                                     stdin=subprocess.DEVNULL)
                os.replace(os.path.join(trabajo, "glass-ref.bin"), local) if os.path.exists(
                    os.path.join(trabajo, "glass-ref.bin")) else None
                ref = leer_ref(local) if os.path.exists(local) else []
                lat, fl, sin = analizar(frames, ref, offset)
                extra = ""
                if stats:
                    extra = " | VLC shows %.1f fps, %d lost" % (stats["mostrados_fps"], stats["perdidos"])
                elif spec.startswith("ffmpeg") and fl["fps"]:
                    extra = " | arrive %.1f fps, jitter %.0f ms, %d gaps > 100 ms" % (
                        fl["fps"], fl["jitter_ms"], fl["huecos"])
                etiqueta = "%s[%s]" % (mode, variante) if variante else mode
                print("%-4s %-34s %s (unmatched: %d/%d)%s" % (etiqueta, spec, resumen(lat), sin,
                                                         len(frames), extra), flush=True)
                print("     %s" % _cpu(os.path.join(trabajo, "glass-ref.bin.cpu.json")), flush=True)
                if mode in ("http", "tcp"):
                    time.sleep(3)
    finally:
        if variantes != [None]:
            bench._paso("variant", _parar_variante, consola)
            if encendido:
                bench._paso("stream", consola.agente, "daemon", "start")
        bench._paso("game", _es, consola, "/emukill")
        bench._paso("game", consola.ssh, "sh", "-c", "for p in $(pidof retroarch); do kill $p; done; true")
        if para_es:
            bench._paso("emulationstation", consola.agente, "es", "restart")
        if modo_original and estado.get("mode") != modo_original:
            bench._paso("mode", _set_modo, consola, modo_original)
        if not encendido and variantes == [None]:
            bench._paso("stream", consola.agente, "daemon", "stop")
        bench._paso("files", consola.ssh, "rm", "-rf", "/tmp/bench-agent.py", "/tmp/bench-agent",
                    "/tmp/glass_ref.py", "/tmp/glass-ref.bin", "/tmp/glass-ref.bin.cpu.json")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--host", default=os.environ.get("SCREENSTREAM_HOST", "192.168.100.212"))
    ap.add_argument("--receivers", default=",".join(RECEPTORES))
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--warmup", type=float, default=5)
    ap.add_argument("--modes", default="", help="udp,rtp...: modes to test (default: the current one)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--encoders", default="",
                    help="encoder variants to compare (with --juego): " + ",".join(ENCODERS))
    ap.add_argument("--juego", nargs="?", const=JUEGO, default="",
                    help="measure with a real game (frame matching) instead of the painted clock")
    ap.add_argument("--external", default="",
                    help="MODE:PORT: measure a stream that's already arriving (doesn't touch the daemon)")
    a = ap.parse_args(argv)
    rxs = [r for r in a.receivers.split(",") if r]
    for r in rxs:
        try:
            parse_receptor(r)
        except ValueError as exc:
            ap.error(str(exc))
    trabajo = tempfile.mkdtemp(prefix="screenstream-glass-")
    try:
        if a.selftest:
            for mode in (a.modes or "udp").split(","):
                puerto = 8011
                sdp = os.path.join(VLC_DIR, "local.sdp")
                os.makedirs(VLC_DIR, exist_ok=True)
                with open(sdp, "w") as fh:
                    fh.write(subprocess.run(["bash", os.path.join(AQUI, "watch.sh"), "--mode", "rtp",
                                             "--host", "127.0.0.1", "--port", str(puerto),
                                             "--print-sdp"], capture_output=True, text=True).stdout)
                url = "udp://@:%d" % puerto if mode == "udp" else sdp
                for rx in rxs:
                    em = _emisor_local(puerto, mode, a.warmup + a.seconds + 4)
                    lat = medir(rx, url, mode, 0.0, a.seconds, a.warmup, trabajo)
                    em.kill()
                    print("selftest %-4s %-11s %s" % (mode, rx, resumen(lat)))
            return 0
        if a.juego:
            return sesion_juego(a, rxs, trabajo)
        return sesion(a, rxs, trabajo)
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)


def _set_modo(consola, mode):
    return consola.ssh("python3", "-c",
                       "import json,socket;s=socket.socket(socket.AF_UNIX);s.settimeout(15);"
                       "s.connect('/var/run/screenstream.sock');"
                       "s.sendall((json.dumps({'cmd':'set','values':{'mode':%r}})+chr(10)).encode());"
                       "print(s.recv(4096).decode().strip())" % mode)


def sesion(a, rxs, trabajo):
    consola = bench.Consola(a.host, os.environ.get("SCREENSTREAM_PASS", ""), trabajo)
    with open(os.path.join(trabajo, "agent.py"), "w") as fh:
        fh.write(bench.AGENTE)
    consola.subir(os.path.join(trabajo, "agent.py"), "/tmp/bench-agent.py")
    consola.subir(os.path.join(AQUI, "glass_painter.py"), "/tmp/glass_painter.py")
    offset, rtt = bench._medir_reloj(consola, a.host)
    estado = json.loads(consola.agente("status") or "{}")
    mi_ip = bench._mi_ip(a.host)
    modo_original = estado.get("mode")
    print("# console %s (%s, port %s, destination %s) | PC %s | offset %+.3f s (probe %.1f ms)" % (
        a.host, modo_original, estado.get("port"), estado.get("target"), mi_ip, offset, rtt * 1000))
    modos = [m for m in a.modes.split(",") if m] or [modo_original]
    encendido = estado.get("state") == "on"
    if a.external:
        # an encoder launched by hand: neither the daemon nor its mode are touched
        modo_ext, puerto_ext = a.external.split(":")
        modos, encendido, modo_original = [modo_ext], True, None
        estado = dict(estado, mode=modo_ext, port=int(puerto_ext))
    total = len(modos) * len(rxs) * (a.warmup + a.seconds + 6) + 20
    try:
        consola.agente("es", "kill")
        consola.ssh("sh", "-c", "setsid nohup python3 /tmp/glass_painter.py --seconds %d "
                    ">/tmp/glass.log 2>&1 &" % total)
        if not encendido:
            consola.agente("daemon", "start")
        time.sleep(3)
        for mode in modos:
            if mode != estado.get("mode"):
                _set_modo(consola, mode)
                estado["mode"] = mode
                time.sleep(3)
            port = int(estado.get("port") or 8008)
            sdp = os.path.join(VLC_DIR, "stream.sdp")
            os.makedirs(VLC_DIR, exist_ok=True)
            with open(sdp, "w") as fh:
                fh.write(subprocess.run(["bash", os.path.join(AQUI, "watch.sh"), "--mode", "rtp",
                                         "--host", a.host, "--port", str(port), "--print-sdp"],
                                        capture_output=True, text=True).stdout)
            url = bench.receiver_url(mode, a.host, port, sdp)
            for rx in rxs:
                lat = medir(rx, url, mode, offset, a.seconds, a.warmup, trabajo)
                print("%-4s %-11s %s" % (mode, rx, resumen(lat)), flush=True)
                if not lat:
                    print("     %s" % medir.diagnostico[:400], flush=True)
                if mode in ("http", "tcp"):
                    time.sleep(3)        # ffmpeg -listen exits when the client goes away: let it come back
    finally:
        for patron in ("glass_painter.py",):
            bench._paso("painter", consola.ssh, "sh", "-c",
                        "for p in /proc/[0-9]*; do grep -q %s $p/cmdline 2>/dev/null && kill ${p#/proc/}; "
                        "done; true" % patron)
        if modo_original and estado.get("mode") != modo_original:
            bench._paso("mode", _set_modo, consola, modo_original)
        if not encendido:
            bench._paso("stream", consola.agente, "daemon", "stop")
        bench._paso("emulationstation", consola.agente, "es", "restart")
        bench._paso("files", consola.ssh, "rm", "-rf", "/tmp/bench-agent.py", "/tmp/bench-agent",
                    "/tmp/glass_painter.py", "/tmp/glass.log")
    return 0


if __name__ == "__main__":
    sys.exit(main())
