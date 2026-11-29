#!/usr/bin/env python3
"""ScreenStream - latency bench v2.

Measures the real latency (console framebuffer -> frame at the receiver on
this PC) with a pure color marker, which is immune to artifacts: it doesn't
depend on the container's timestamps or on the receiver's buffer.

What's new compared with tools/latency-bench.sh:
  - the encoder command is built with the daemon's own build_command:
    it measures what ships, not a copy;
  - EmulationStation is stopped ONCE for the whole session (not per variant);
  - each variant is repeated N rounds (median, minimum and maximum);
  - axes: timestamps (ts), Wi-Fi power save (ps), priority (nice), CPU load
    on the console (load: N busy loops, like an emulator), mode, preset,
    fps/gop and receiver (rx);
  - receivers: ffmpeg as is (comparable to the old bench), ffmpeg in low
    latency (the same as ffplay), VLC (through its scene filter, the moment
    before displaying) and mpv (--vo=image, each frame it presents).

    python3 tools/bench.py --dry-run
    SCREENSTREAM_PASS=linux python3 tools/bench.py --host 192.168.100.212 --rounds 3
    python3 tools/bench.py --variants "udp:ts=capture;http:mode=http" --json out.json

Variants: "name:key=value,key=value", separated by ';'. Keys:
  ts=capture|frames  ps=on|off  nice=-20..19  load=0..4  mode=udp|http|tcp|rtp
  preset=<x264>  fps=N  gop=N  rx=ffmpeg|lowlat|vlc|mpv

IMPORTANT: it stops EmulationStation and the production stream for the whole
session (it asks for confirmation; --yes skips it). On finishing it restores ES,
Wi-Fi power save and the stream if it was on.
"""

import argparse
import glob
import importlib.util
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, os.path.join(RAIZ, "console"))

import screencastd  # noqa: E402
import sscfg  # noqa: E402

# The marker detector: the same tolerances as the old bench (the console's
# framebuffer delivers red as 253, not 255).
_spec = importlib.util.spec_from_file_location("red_detector", os.path.join(AQUI, "red-detector.py"))
_red = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_red)
is_red = _red.is_red

ANCHO, ALTO = 640, 480
PUERTO = 8009            # outside production's (8008/8010) and inside the usual firewall range
SDP_CONSOLA = "/tmp/bench.sdp"
PROGRESO = "/tmp/bench-progress.txt"

DEFAULTS = {"ts": "capture", "ps": None, "nice": 0, "load": 0, "mode": "udp",
            "preset": "ultrafast", "fps": 30, "gop": sscfg.DEFAULT_CONFIG["gop"], "rx": "ffmpeg"}
RECEPTORES = ("ffmpeg", "lowlat", "paced", "vlc", "mpv")
RELOJ_PUERTO = 8098      # UDP probe of the console's clock (the console has no firewall)

# The session's matrix (plan, task 6). Without ps the variant runs with the state
# KNULLI leaves (on): the production stream is stopped first, and the daemon restores it.
DEFAULT_VARIANTS = [
    # 1. timestamps, with the old bench's receiver (comparable)
    "udp-antiguo:ts=frames", "udp-nuevo:ts=capture",
    "http-antiguo:mode=http,ts=frames", "http-nuevo:mode=http",
    "tcp-antiguo:mode=tcp,ts=frames", "tcp-nuevo:mode=tcp",
    # 1b. the same with a receiver that keeps time by the timestamps, like a player (VLC):
    #     the ffmpeg receiver decodes as fast as data arrives and doesn't inherit the
    #     delay. (mpv --vo=image doesn't keep time even without --untimed: measured.)
    "http-antiguo-paced:mode=http,ts=frames,rx=paced", "http-nuevo-paced:mode=http,rx=paced",
    "udp-nuevo-paced:rx=paced",
    # 2. receivers (new pipeline). VLC isn't measured automatically: its scene
    #    filter with a dummy vout drops frames by itself (measured: 14 of 30 fps,
    #    "Failed to create video converter").
    "rx-lowlat:rx=lowlat", "rx-mpv:rx=mpv",
    "rtp-lowlat:mode=rtp,rx=lowlat", "rtp-mpv:mode=rtp,rx=mpv",
    # 3. Wi-Fi power save (in UDP almost no traffic goes to the console; in HTTP, TCP's ACKs)
    "ps-on:rx=lowlat,ps=on", "ps-off:rx=lowlat,ps=off",
    "ps-on-http:mode=http,rx=lowlat,ps=on", "ps-off-http:mode=http,rx=lowlat,ps=off",
    # 4. priority under load (3 busy loops = an emulator taking 3 cores)
    "carga-nice0:rx=lowlat,load=3,nice=0", "carga-nice5:rx=lowlat,load=3,nice=-5",
    "carga-nice10:rx=lowlat,load=3,nice=-10",
    # 5. the panel's presets (smooth = rx-lowlat)
    "equilibrada:rx=lowlat,fps=24,gop=12", "ligera:rx=lowlat,fps=20,gop=10",
]

_VALIDOS = {
    "ts": lambda v: v if v in ("capture", "frames") else None,
    "ps": lambda v: v if v in ("on", "off") else None,
    "nice": lambda v: int(v) if _es_entero(v) and -20 <= int(v) <= 19 else None,
    "load": lambda v: int(v) if _es_entero(v) and 0 <= int(v) <= 4 else None,
    "mode": lambda v: v if v in sscfg.MODES else None,
    "preset": lambda v: v if v in sscfg.PRESETS else None,
    "fps": lambda v: int(v) if _es_entero(v) and sscfg.FPS_RANGE[0] <= int(v) <= sscfg.FPS_RANGE[1] else None,
    "gop": lambda v: int(v) if _es_entero(v) and sscfg.GOP_RANGE[0] <= int(v) <= sscfg.GOP_RANGE[1] else None,
    "rx": lambda v: v if v in RECEPTORES else None,
}


def _es_entero(v):
    try:
        int(v)
        return True
    except (TypeError, ValueError):
        return False


# --- pure part ------------------------------------------------------------------

def parse_variant(text):
    """'name:key=value,...' -> dict with all the keys (DEFAULTS + the given ones)."""
    text = text.strip()
    nombre, _, claves = text.partition(":") if ":" in text else ("", "", text)
    if "=" not in claves and not nombre:
        nombre, claves = claves, ""
    v = dict(DEFAULTS, name=nombre or claves)
    for par in [p for p in claves.split(",") if p.strip()]:
        clave, igual, valor = par.partition("=")
        clave, valor = clave.strip(), valor.strip()
        if not igual or clave not in _VALIDOS:
            raise ValueError("unknown key or no value in %r: %r" % (text, par))
        bueno = _VALIDOS[clave](valor)
        if bueno is None:
            raise ValueError("invalid value in %r: %s=%s" % (text, clave, valor))
        v[clave] = bueno
    return v


def encoder_argv(variant, target_ip, port, progress_path=PROGRESO, sdp_path=SDP_CONSOLA):
    """The ffmpeg command for the variant: the daemon's build_command."""
    cfg = dict(sscfg.DEFAULT_CONFIG, mode=variant["mode"], target=target_ip, port=port,
               fps=variant["fps"], gop=variant["gop"], preset=variant["preset"])
    return screencastd.build_command(cfg, progress_path, tuning={"timestamps": variant["ts"]},
                                     sdp_path=sdp_path)


def receiver_url(mode, host, port, sdp_path):
    if mode == "udp":
        return "udp://@:%d" % port
    if mode == "http":
        return "http://%s:%d/stream.ts" % (host, port)
    if mode == "tcp":
        return "tcp://%s:%d" % (host, port)
    return sdp_path


def receiver_argv(rx, url, mode, out_dir):
    """How each receiver is launched. ffmpeg/lowlat deliver RGB24 to stdout; vlc and
    mpv leave a small PNG for each frame in out_dir."""
    rtp = mode == "rtp"
    if rx in ("ffmpeg", "lowlat", "paced"):
        argv = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
        if rx == "paced":
            # it reads at the timestamps' pace, like a player: if the stream's timeline
            # runs ahead (the old catch-up), it falls behind and inherits that delay
            argv += ["-readrate", "1", "-fflags", "nobuffer",
                     "-probesize", "500000", "-analyzeduration", "500000"]
        if rx == "lowlat":
            # what ffplay uses in low latency: no demuxer buffer and decoder
            # without delay. Probing: joining a stream that's already running, with
            # -probesize 32 ffmpeg doesn't see an SPS and starts with no size (the raw
            # video comes out garbage); probing more only delays the start.
            argv += ["-fflags", "nobuffer", "-flags", "low_delay",
                     "-probesize", "500000", "-analyzeduration", "500000"]
        if rtp:
            argv += ["-protocol_whitelist", "file,udp,rtp"]
        return argv + ["-i", url, "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    if rx == "vlc":
        vlc = ["vlc"] if shutil.which("vlc") else ["flatpak", "run", "--command=vlc",
                                                    "org.videolan.VLC"]
        return vlc + ["-I", "dummy", "--no-one-instance", "--no-audio", "--avcodec-hw=none",
                      "--vout=dummy", "--video-filter=scene", "--scene-format=png",
                      "--scene-ratio=1", "--scene-width=16", "--scene-height=12",
                      "--scene-prefix=f", "--scene-path=" + out_dir,
                      "--network-caching=100", url]
    if rx == "mpv":
        # each frame as soon as it's decoded. (--vo=image never waits for the timestamps)
        argv = ["mpv", "--no-config", "--profile=low-latency", "--untimed", "--no-audio",
                "--vo=image", "--vo-image-format=png", "--vo-image-outdir=" + out_dir,
                "--vf=scale=16:12"]
        if rtp:
            argv.append("--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]")
        return argv + [url]
    raise ValueError("unknown receiver: %r" % rx)


def receiver_dir(rx, trabajo, vlc_flatpak=None, home=None):
    """Where the receiver leaves its frames. The VLC flatpak has its own /tmp: it
    has to write inside its own folder in the home directory, which the PC does see."""
    if vlc_flatpak is None:
        vlc_flatpak = shutil.which("vlc") is None
    if rx == "vlc" and vlc_flatpak:
        base = os.path.join(home or os.path.expanduser("~"), ".var", "app", "org.videolan.VLC",
                            "cache", "screenstream-bench")
    else:
        base = trabajo
    os.makedirs(base, exist_ok=True)
    return tempfile.mkdtemp(prefix="rx-", dir=base)


def summarize(samples):
    if not samples:
        return {"n": 0, "median": None, "min": None, "max": None}
    return {"n": len(samples), "median": statistics.median(samples),
            "min": min(samples), "max": max(samples)}


def latency(t0_console, arrival_pc, offset):
    """offset = console clock - PC clock."""
    return arrival_pc - t0_console + offset


def best_offset(probes):
    """probes: (pc_before, console, pc_after). The one with the smallest round trip wins."""
    antes, consola, despues = min(probes, key=lambda p: p[2] - p[0])
    return consola - (antes + despues) / 2.0


def probe_rtt(probes):
    """The round trip of the best probe: how far the clock offset can be trusted."""
    return min(p[2] - p[0] for p in probes)


def cpu_percent(ticks0, ticks1, seconds, hz=100):
    """None if the process wasn't alive (0 ticks or going backwards): it isn't made up."""
    if seconds <= 0 or ticks0 <= 0 or ticks1 <= 0 or ticks1 < ticks0:
        return None
    return 100.0 * (ticks1 - ticks0) / hz / seconds


# --- the console ----------------------------------------------------------------

AGENTE = r'''
import hashlib, json, os, signal, socket, subprocess, sys, time
sys.path.insert(0, "/userdata/screenstream")
EST = "/tmp/bench-agent"
os.makedirs(EST, exist_ok=True)
FB_BYTES = 640 * 960 * 4

def daemon(cmd):
    try:
        s = socket.socket(socket.AF_UNIX); s.settimeout(10); s.connect("/var/run/screenstream.sock")
        s.sendall((json.dumps({"cmd": cmd}) + "\n").encode())
        return json.loads(s.recv(65536).decode().split("\n")[0])
    except OSError:
        return {}

def procesos(patron):
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                c = open("/proc/%s/cmdline" % p, "rb").read().replace(b"\0", b" ").decode()
            except OSError:
                continue
            if patron in c and str(os.getpid()) != p:
                yield int(p)

def matar(pid, sig=signal.SIGKILL):
    try:
        os.killpg(os.getpgid(pid), sig)
    except OSError:
        try: os.kill(pid, sig)
        except OSError: pass

def ticks(pid):
    try:
        campos = open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()
        return int(campos[11]) + int(campos[12])
    except (OSError, IndexError, ValueError):
        return 0

a = sys.argv[1:]
if a[0] == "clock":
    print("%.6f" % time.time())
elif a[0] == "clock-server":
    # answers each UDP datagram with the clock: a probe costs one network round trip
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("0.0.0.0", int(a[1]))); s.settimeout(0.5)
    fin = time.time() + float(a[2])
    while time.time() < fin:
        try:
            d, quien = s.recvfrom(64)
        except socket.timeout:
            continue
        s.sendto(("%.6f" % time.time()).encode(), quien)
elif a[0] == "status":
    print(json.dumps(daemon("status")))
elif a[0] == "daemon":
    print(json.dumps(daemon(a[1])))
elif a[0] == "es":
    if a[1] == "kill":
        for patron in ("emulationstation", "screenstream/ui.py"):
            for pid in procesos(patron): matar(pid)
    else:
        subprocess.Popen(["sh", "-c", "/etc/init.d/S31emulationstation restart"],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("ok")
elif a[0] == "ps":
    import sswifi
    iface = sswifi.wireless_iface()
    if a[1] == "get":
        print({True: "on", False: "off"}.get(sswifi.get_power_save(iface) if iface else None, "?"))
    else:
        print("ok" if iface and sswifi.set_power_save(iface, a[2] == "on") else "fallo")
elif a[0] == "quiet":
    def h():
        with open("/dev/fb0", "rb") as f: return hashlib.md5(f.read(FB_BYTES)).hexdigest()
    x = h(); time.sleep(1.0); print("quiet" if h() == x else "busy")
elif a[0] == "round-start":
    # black, load, encoder
    with open("/dev/fb0", "wb") as f: f.write(bytes([0, 0, 0, 255]) * (640 * 960))
    nice, carga, argv = int(a[1]), int(a[2]), json.loads(a[3])
    pids = [subprocess.Popen(["sh", "-c", "while :; do :; done"], start_new_session=True).pid
            for _ in range(carga)]
    open(EST + "/load", "w").write(" ".join(map(str, pids)))
    try: os.unlink("/tmp/bench-progress.txt")
    except OSError: pass
    p = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL,
                         stderr=open("/tmp/bench-ffmpeg.log", "w"),
                         preexec_fn=(lambda: os.nice(nice)) if nice else None)
    open(EST + "/enc", "w").write(str(p.pid))
    print(p.pid)
elif a[0] == "red":
    pid = int(open(EST + "/enc").read())
    t_ticks = ticks(pid); t_mono = time.time()
    t0 = time.time()
    with open("/dev/fb0", "wb") as f: f.write(bytes([0, 0, 255, 255]) * (640 * 960))
    print(json.dumps({"t0": t0, "ticks": t_ticks, "t": t_mono}))
elif a[0] == "ticks":
    pid = int(open(EST + "/enc").read())
    print(json.dumps({"ticks": ticks(pid), "t": time.time()}))
elif a[0] == "round-end":
    pid = int(open(EST + "/enc").read())
    out = {"ticks": ticks(pid), "t": time.time(), "alive": os.path.exists("/proc/%d" % pid)}
    try:
        for linea in open("/tmp/bench-progress.txt"):
            k, _, v = linea.strip().partition("=")
            out[k] = v
    except OSError:
        pass
    try: out["log"] = open("/tmp/bench-ffmpeg.log").read()[-300:]
    except OSError: pass
    matar(pid)
    for x in open(EST + "/load").read().split():
        matar(int(x))
    print(json.dumps(out))
elif a[0] == "cleanup":
    for patron in ("bench-progress.txt",):
        for pid in procesos(patron): matar(pid)
    for f in ("load",):
        try:
            for x in open(EST + "/" + f).read().split(): matar(int(x))
        except OSError: pass
    for f in ("/tmp/bench-progress.txt", "/tmp/bench-ffmpeg.log", "/tmp/bench.sdp"):
        try: os.unlink(f)
        except OSError: pass
    print("ok")
'''

SSH_OPTS = ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ConnectTimeout=15", "-o", "PreferredAuthentications=password,keyboard-interactive",
            "-o", "PubkeyAuthentication=no", "-o", "LogLevel=ERROR"]


class Consola:
    def __init__(self, host, password, trabajo):
        self.host = host
        self.env = dict(os.environ)
        if password:
            askpass = os.path.join(trabajo, "askpass.sh")
            with open(askpass, "w") as fh:
                fh.write("#!/bin/sh\nprintf '%s\\n' " + _sh_quote(password) + "\n")
            os.chmod(askpass, 0o700)
            self.env.update(SSH_ASKPASS=askpass, SSH_ASKPASS_REQUIRE="force",
                            DISPLAY=self.env.get("DISPLAY", ":0"))

    def ssh(self, *argv, timeout=60):
        r = subprocess.run(["setsid", "-w", "ssh"] + SSH_OPTS + ["root@" + self.host]
                           + [" ".join(_sh_quote(x) for x in argv)],
                           capture_output=True, text=True, timeout=timeout, env=self.env,
                           stdin=subprocess.DEVNULL)
        return r.stdout.strip()

    def agente(self, *argv, timeout=60):
        return self.ssh("python3", "/tmp/bench-agent.py", *argv, timeout=timeout)

    def subir(self, local, remoto):
        subprocess.run(["setsid", "-w", "scp"] + SSH_OPTS + [local, "root@%s:%s" % (self.host, remoto)],
                       capture_output=True, timeout=60, env=self.env, stdin=subprocess.DEVNULL)


def _sh_quote(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


class Receptor:
    """Launches the receiver and notes the PC instant in which the marker arrives."""

    def __init__(self, argv, rx, out_dir, log_path):
        self.rx, self.out_dir, self.llegada = rx, out_dir, None
        self._fin = threading.Event()
        self._log = open(log_path, "w")
        raw = rx in ("ffmpeg", "lowlat", "paced")   # the others leave PNGs in out_dir
        self.proc = subprocess.Popen(argv, stdout=subprocess.PIPE if raw else subprocess.DEVNULL,
                                     stderr=self._log, start_new_session=True)
        objetivo = self._leer_crudo if raw else self._mirar_imagenes
        self._hilo = threading.Thread(target=objetivo, daemon=True)
        self._hilo.start()

    def _leer_crudo(self):
        n = ANCHO * ALTO * 3
        puntos = [(ANCHO // 2, ALTO // 2), (ANCHO // 4, ALTO // 4), (3 * ANCHO // 4, 3 * ALTO // 4)]
        while not self._fin.is_set():
            data = self.proc.stdout.read(n)
            if len(data) < n:
                return
            if all(is_red(data[(y * ANCHO + x) * 3:(y * ANCHO + x) * 3 + 3]) for x, y in puntos):
                self.llegada = time.time()
                return

    def _mirar_imagenes(self):
        try:
            from PIL import Image
        except ImportError:
            sys.stderr.write("bench: rx=%s needs PIL (python3-pil)\n" % self.rx)
            return
        vistos = set()
        while not self._fin.is_set():
            for ruta in sorted(glob.glob(os.path.join(self.out_dir, "*.png"))):
                if ruta in vistos:
                    continue
                try:
                    mtime = os.stat(ruta).st_mtime_ns / 1e9
                    with Image.open(ruta) as im:
                        px = im.convert("RGB").getpixel((im.width // 2, im.height // 2))
                except (OSError, ValueError):
                    continue          # half-written: next pass
                vistos.add(ruta)
                if is_red(px):
                    self.llegada = mtime
                    return
            time.sleep(0.005)

    def esperar(self, timeout):
        fin = time.time() + timeout
        while self.llegada is None and time.time() < fin and self._hilo.is_alive():
            time.sleep(0.01)
        return self.llegada

    def parar(self):
        self._fin.set()
        try:
            os.killpg(os.getpgid(self.proc.pid), 15)
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(self.proc.pid), 9)
        self._log.close()


def _mi_ip(host):
    r = subprocess.run(["ip", "route", "get", host], capture_output=True, text=True)
    partes = r.stdout.split()
    return partes[partes.index("src") + 1] if "src" in partes else None


def _ronda(consola, v, mi_ip, host, port, trabajo, offset, espera_cliente, asentar):
    argv = encoder_argv(v, mi_ip, port)
    sdp_local = os.path.join(trabajo, "bench.sdp")
    if v["mode"] == "rtp":
        with open(sdp_local, "w") as fh:
            fh.write(subprocess.run(["bash", os.path.join(AQUI, "watch.sh"), "--mode", "rtp",
                                     "--host", host, "--port", str(port), "--print-sdp"],
                                    capture_output=True, text=True).stdout)
    out_dir = receiver_dir(v["rx"], trabajo)
    url = receiver_url(v["mode"], host, port, sdp_local)
    consola.agente("round-start", str(v["nice"]), str(v["load"]), json.dumps(argv))
    # in http/tcp the player arrives later: that's where the old pipeline built up delay
    time.sleep(espera_cliente if v["mode"] in ("http", "tcp") else 0.5)
    rx = Receptor(receiver_argv(v["rx"], url, v["mode"], out_dir), v["rx"], out_dir,
                  os.path.join(trabajo, "rx-%s.log" % v["name"]))
    roja, llegada, cpu = {}, None, None
    try:
        # encoder CPU: a fixed 2 s window while settling (the encoder alive and
        # streaming), not around the marker
        time.sleep(max(0.0, asentar - 2.5))
        a0 = json.loads(consola.agente("ticks") or "{}")
        time.sleep(2.0)
        a1 = json.loads(consola.agente("ticks") or "{}")
        if a0.get("t") and a1.get("t"):
            cpu = cpu_percent(a0["ticks"], a1["ticks"], a1["t"] - a0["t"])
        roja = json.loads(consola.agente("red") or "{}")
        llegada = rx.esperar(15)
    finally:
        rx.parar()
        fin = json.loads(consola.agente("round-end") or "{}")
        shutil.rmtree(out_dir, ignore_errors=True)
    r = {"bitrate": fin.get("bitrate", "").replace("kbits/s", ""), "fps": fin.get("fps", ""),
         "drop": fin.get("drop_frames", ""), "dup": fin.get("dup_frames", "")}
    if cpu is not None:
        r["cpu"] = round(cpu, 1)
    if llegada is None or not roja:
        r["error"] = "the marker didn't arrive" + ("" if fin.get("alive", True) else
                                                 " (ffmpeg died: %s)" % fin.get("log", "").strip()[-120:])
        return r
    r["lat"] = round(latency(roja["t0"], llegada, offset), 3)
    return r


def _tabla(resultados):
    lineas = ["%-16s %8s %15s %7s %6s %5s %6s" % ("variant", "median", "min-max", "kbps", "fps",
                                                  "drop", "cpu%")]
    for nombre, d in resultados.items():
        s = d["resumen"]
        ult = d["rondas"][-1] if d["rondas"] else {}
        cpus = [x["cpu"] for x in d["rondas"] if "cpu" in x]
        if s["n"]:
            lineas.append("%-16s %7.3fs %6.3f-%6.3fs %7s %6s %5s %6s" % (
                nombre, s["median"], s["min"], s["max"], ult.get("bitrate", "")[:7],
                ult.get("fps", "")[:6], ult.get("drop", ""),
                "%.0f" % statistics.median(cpus) if cpus else "-"))
        else:
            err = next((x.get("error") for x in d["rondas"] if x.get("error")), "no data")
            lineas.append("%-16s  ERROR: %s" % (nombre, err))
    return "\n".join(lineas)


def _medir_reloj(consola, host, n=30):
    """Console clock - PC clock, with UDP probes (a single network round trip each).
    If the UDP probe doesn't answer, it falls back to ssh (it skews ~0.2 s: it's flagged)."""
    consola.ssh("sh", "-c", "setsid nohup python3 /tmp/bench-agent.py clock-server %d 8 "
                ">/dev/null 2>&1 &" % RELOJ_PUERTO)
    time.sleep(1.5)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.3)
    sondas = []
    for _ in range(n):
        antes = time.time()
        try:
            s.sendto(b"t", (host, RELOJ_PUERTO))
            d, _ = s.recvfrom(64)
            sondas.append((antes, float(d.decode()), time.time()))
        except (OSError, ValueError):
            pass
        time.sleep(0.05)
    s.close()
    if not sondas:
        sys.stderr.write("bench: the UDP clock probe didn't answer; using ssh (less accurate)\n")
        for _ in range(5):
            antes = time.time()
            sondas.append((antes, float(consola.agente("clock") or "nan"), time.time()))
        sondas = [x for x in sondas if x[1] == x[1]]
    return best_offset(sondas), probe_rtt(sondas)


def _paso(nombre, funcion, *args):
    """A cleanup step: if one fails, the rest still run (ES above all)."""
    try:
        return funcion(*args)
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("bench: cleanup '%s' failed: %s\n" % (nombre, exc))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--host", default=os.environ.get("SCREENSTREAM_HOST", "192.168.100.212"))
    ap.add_argument("--port", type=int, default=PUERTO)
    ap.add_argument("--variants", default=";".join(DEFAULT_VARIANTS))
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--client-wait", type=float, default=4.0,
                    help="seconds before connecting in http/tcp (the old bench used 4)")
    ap.add_argument("--settle", type=float, default=4.0)
    ap.add_argument("--json")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)

    variantes = [parse_variant(t) for t in a.variants.split(";") if t.strip()]
    if a.dry_run:
        for v in variantes:
            print("%-16s rx=%-6s ps=%-4s nice=%-3s load=%s\n    %s" % (
                v["name"], v["rx"], v["ps"] or "-", v["nice"], v["load"],
                " ".join(encoder_argv(v, "<PC>", a.port))))
        return 0

    if not a.yes:
        print("The bench STOPS EmulationStation and the production stream for the whole session\n"
              "(~%d s). It restores them at the end." % (len(variantes) * a.rounds * 15))
        if input("Continue? [y/N] ").strip().lower() not in ("s", "si", "sí", "y", "yes"):
            return 1

    mi_ip = _mi_ip(a.host)
    trabajo = tempfile.mkdtemp(prefix="screenstream-bench-")
    consola = Consola(a.host, os.environ.get("SCREENSTREAM_PASS", ""), trabajo)
    with open(os.path.join(trabajo, "agent.py"), "w") as fh:
        fh.write(AGENTE)
    consola.subir(os.path.join(trabajo, "agent.py"), "/tmp/bench-agent.py")

    offset, rtt = _medir_reloj(consola, a.host)
    print("# console %s, PC %s, port %d, clock offset %+.3f s (probe of %.1f ms)" % (
        a.host, mi_ip, a.port, offset, rtt * 1000))

    estado = json.loads(consola.agente("status") or "{}")
    ps_original = consola.agente("ps", "get")
    resultados = {}
    try:
        if estado.get("state") == "on":
            consola.agente("daemon", "stop")
        consola.agente("es", "kill")
        time.sleep(2)
        print("# screen still: %s" % consola.agente("quiet"))
        for v in variantes:
            if v["ps"]:
                consola.agente("ps", "set", v["ps"])
            elif ps_original in ("on", "off"):
                consola.agente("ps", "set", ps_original)
            rondas = []
            for i in range(a.rounds):
                r = _ronda(consola, v, mi_ip, a.host, a.port, trabajo, offset,
                           a.client_wait, a.settle)
                rondas.append(r)
                print("  %-16s round %d: %s" % (v["name"], i + 1,
                                                 "%.3f s" % r["lat"] if "lat" in r else r["error"]))
            resultados[v["name"]] = {"variante": v, "rondas": rondas,
                                     "resumen": summarize([r["lat"] for r in rondas if "lat" in r])}
    finally:
        _paso("encoders", consola.agente, "cleanup")
        if ps_original in ("on", "off"):
            _paso("power save", consola.agente, "ps", "set", ps_original)
        _paso("emulationstation", consola.agente, "es", "restart")
        if estado.get("state") == "on":
            _paso("stream", consola.agente, "daemon", "start")
        _paso("agent", consola.ssh, "rm", "-rf", "/tmp/bench-agent.py", "/tmp/bench-agent")
        shutil.rmtree(trabajo, ignore_errors=True)

    print()
    print(_tabla(resultados))
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"offset": offset, "host": a.host, "resultados": resultados}, fh, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
