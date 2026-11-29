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
import glob
import json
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


def receiver_argv(rx, url, mode, trabajo, pw, http_port=VLC_HTTP):
    rtp = mode == "rtp"
    if rx == "ffmpeg":
        argv = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer",
                "-flags", "low_delay", "-probesize", "500000", "-analyzeduration", "500000"]
        if rtp:
            argv += ["-protocol_whitelist", "file,udp,rtp"]
        return argv + ["-i", url, "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    if rx.startswith("mpv"):
        argv = ["mpv", "--no-config", "--no-audio", "--title=ScreenStream glass " + rx,
                "--input-ipc-server=" + os.path.join(trabajo, "mpv.sock")]
        if rx == "mpv-lowlat":
            argv += ["--profile=low-latency", "--untimed"]
        if rtp:
            argv.append("--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]")
        return argv + [url]
    if rx.startswith("vlc"):
        argv = _vlc() + ["--no-one-instance", "--no-audio", "--extraintf=http",
                         "--http-host=127.0.0.1", "--http-port=%d" % http_port,
                         "--http-password=" + pw, "--snapshot-path=" + VLC_DIR,
                         "--snapshot-format=png", "--snapshot-prefix=g",
                         "--meta-title=ScreenStream glass " + rx]
        if rx == "vlc-100":
            argv.append("--network-caching=100")
        return argv + [url]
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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--host", default=os.environ.get("SCREENSTREAM_HOST", "192.168.100.212"))
    ap.add_argument("--receivers", default=",".join(RECEPTORES))
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--warmup", type=float, default=5)
    ap.add_argument("--modes", default="", help="udp,rtp...: modes to test (default: the current one)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--external", default="",
                    help="MODE:PORT: measure a stream that's already arriving (doesn't touch the daemon)")
    a = ap.parse_args(argv)
    rxs = [r for r in a.receivers.split(",") if r]
    for r in rxs:
        if r not in RECEPTORES:
            ap.error("unknown receiver: %s" % r)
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
