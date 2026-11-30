#!/usr/bin/env python3
"""ScreenStream - daemon.

Es el dueno del encoder: arranca ffmpeg, lo vigila, lo reconfigura y expone
un socket de control con un protocolo JSON. La interfaz (pygame) es un
cliente de ese socket, y el daemon sobrevive a que la interfaz se cierre:
el stream sigue emitiendo cuando el usuario vuelve a EmulationStation.

Importante: el daemon NO esta en el camino de los datos. ffmpeg escribe
directo al transporte (udp/http/tcp) y el daemon solo lo vigila y lee sus
metricas del fichero -progress. Asi no se anade búfer ni se corre riesgo de
corromper el MPEG-TS.

Vive en la consola en: /userdata/screenstream/screencastd.py
"""

import collections
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time

import sscfg
import ssclients
import sswifi
import ssmetrics
import ssproto

CONFIG_PATH = "/userdata/screenstream/config.json"
SOCK_PATH = "/var/run/screenstream.sock"
LOCK_PATH = "/var/run/screenstream.pid"
PROGRESS_PATH = "/tmp/screenstream-progress.txt"
# RTP mode: ffmpeg writes the session description here (players need it
# to know the codec and the port). It's in the folder that KNULLI shares over SMB.
SDP_PATH = "/userdata/screenstream/stream.sdp"
# Modes in which the console sends to an IP (they need a destination).
PUSH_MODES = ("udp", "rtp")
DISCOVER_PORT = 8007
METRICS_INTERVAL = 0.5
BACKOFF = (1, 2, 4, 8, 30)
# a run of the encoder longer than this was fine: the backoff starts over
STABLE_RUN = 10.0


def siguiente_espera(indice, duracion, estable=STABLE_RUN):
    """(seconds to wait, next index) after the encoder dies.

    Exponential by POSITION in BACKOFF (1, 2, 4, 8, 30, 30...), and back to the
    start if the run lasted more than `estable`: in HTTP/TCP ffmpeg exits every
    time a player disconnects, and whoever comes next shouldn't wait 30 s.
    """
    if duracion >= estable:
        indice = 0
    return BACKOFF[min(indice, len(BACKOFF) - 1)], indice + 1
# claves de config que cambian el flujo de video: cambiarlas reinicia ffmpeg
STREAM_KEYS = ("mode", "target", "port", "fps", "gop", "preset", "audio")

# The game's sound: the monitor of PipeWire's default output (what the speaker or
# the HDMI is playing, whichever is in use), through its PulseAudio server.
#   -fragment_size 3840: 20 ms of 48 kHz stereo s16. By default PipeWire hands the
#     recording over in big blocks, and the muxer would hold the picture back
#     waiting for the sound.
#   -isync 0: ffmpeg puts each input at zero on its own, and PipeWire starts a
#     moment after the screen: the sound came out "behind" by that difference and
#     ffmpeg 7 held the picture back to keep them together (measured with Aliens:
#     0.85 s and 1.7 fps). Both are wall-clock times: this aligns the sound with
#     input 0, the screen (0 duplicated frames instead of ~100 in 8 s).
#   -use_wallclock_as_timestamps 1: each block stamped with the instant it's read,
#     like the screen. The pulse input subtracts the latency PipeWire reports for
#     the monitor (~0.4 s: what's left until the speaker plays it, not how old the
#     sound is) and the picture waited for it (measured: 0.46 s instead of 0.07 s).
AUDIO_INPUT = ["-isync", "0", "-f", "pulse", "-use_wallclock_as_timestamps", "1",
               # +nobuffer, like the screen's input: without it the pulse input
               # keeps the blocks it reads while probing, and their timestamps
               # arrive out of order (measured in HTTP: several PES with the
               # same timestamp and jumps of seconds, and mpv reported
               # "A-V: -4,8 s")
               "-fflags", "+nobuffer",
               "-fragment_size", "3840", "-i", "@DEFAULT_MONITOR@"]
# Opus: the codec with the least delay (5-20 ms; AAC adds ~50 ms), and the one
# WebRTC uses. lowdelay: the music mode only, without the speech look-ahead.
# -vbr off: constant 240-byte packets every 20 ms. In silence VBR makes packets of
# a few bytes, and the TS muxer gathers small ones for up to 100 ms (measured: the
# sound arrived 88 ms after the picture of the same instant, and VLC took it as late).
AUDIO_CODEC = ["-c:a", "libopus", "-b:a", "96k", "-vbr", "off", "-application", "lowdelay",
               "-frame_duration", "20"]
# How long the MPEG-TS muxer may hold a picture waiting for its sound (in
# microseconds). It was 100 ms and the picture waited that long: the players
# that sync picture and sound took it as late. 40 ms covers the audio of one
# frame (an Opus packet is 20 ms) and the picture stops waiting.
MAX_INTERLEAVE_DELTA = 40000


def _pid_alive(pid):
    return os.path.exists("/proc/%d" % int(pid))


def acquire_lock(lock_path=LOCK_PATH):
    """Solo puede haber un daemon: si el lock lo tiene un proceso vivo, se
    devuelve False y este proceso no debe arrancar.

    Sin esto, dos daemons se pelean por el socket: el segundo lo rebinda
    (y el primero se queda con el encoder), el panel habla con el que no
    tiene el encoder y muestra 'off' mientras se esta emitiendo.
    """
    try:
        with open(lock_path) as fh:
            pid = int((fh.read() or "0").strip())
    except (OSError, ValueError):
        pid = 0
    if pid and _pid_alive(pid):
        return False
    with open(lock_path, "w") as fh:
        fh.write(str(os.getpid()))
    return True


def release_lock(lock_path=LOCK_PATH):
    try:
        os.unlink(lock_path)
    except OSError:
        pass


def build_command(cfg, progress_path=PROGRESS_PATH, tuning=None, sdp_path=SDP_PATH):
    """Builds the ffmpeg line. It's a list of arguments: it never goes
    through a shell.

    tuning: only for the bench, to compare against the old pipeline
    ({"timestamps": "frames"}). The daemon never passes it.
    """
    tuning = tuning or {}
    fps = int(cfg["fps"])
    gop = int(cfg["gop"])
    port = int(cfg["port"])
    mode = cfg["mode"]
    # TCP sends raw H.264: there's nowhere to put the sound
    audio = bool(cfg.get("audio")) and mode != "tcp"

    # Timestamps from the capture clock. Before, setpts=N/fps stamped each
    # frame 1/fps after the previous one, however long it actually took: in
    # HTTP/TCP ffmpeg probes the framebuffer, waits for the player and the
    # capture catches up faster than real time (measured: 15.9 s of video in
    # 9.5 s after waiting 8 s), and the player inherited the wait as delay.
    # The same thing happened after any encoder stall (a heavy game).
    #   -fflags +nobuffer: the frames read while probing are discarded (they
    #     are stale by the time the player arrives).
    #   -use_wallclock_as_timestamps 1: each frame carries the instant it
    #     was captured.
    #   -r N (output): keeps a constant rate and discards the catch-up frames
    #     that fall into the same slot. Not the fps=N filter: it only lets a frame
    #     out when the next one arrives (to decide whether to drop it), one frame
    #     of delay. Measured with Aliens running, 3 alternating rounds: VLC
    #     0.241 -> 0.204 s.
    # No `realtime` filter: the bench gave ~130 ms less latency without it.
    if tuning.get("timestamps") == "frames":
        entrada = []
        filt = "settb=AVTB,setpts=N/%d/TB,fps=%d,format=yuv420p" % (fps, fps)
    else:
        entrada = ["-fflags", "+nobuffer", "-use_wallclock_as_timestamps", "1"]
        filt = "format=yuv420p"

    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning",
    ] + entrada + [
        "-f", "fbdev", "-framerate", str(fps), "-i", "/dev/fb0",
    ] + (AUDIO_INPUT + ["-map", "0:v"] + ([] if mode == "rtp" else ["-map", "1:a"])
         if audio else []) + [
        "-vf", filt,
        "-c:v", "libx264", "-preset", str(cfg["preset"]),
        "-tune", "zerolatency", "-bf", "0", "-g", str(gop), "-r", str(fps),
        # Periodic intra refresh instead of keyframes: a column of intra blocks
        # sweeps the picture every gop frames, so every frame weighs about the same
        # (a keyframe is 5-10x a frame: a burst that the Wi-Fi and the player have to
        # absorb). VBV of ~1.5 frames at 6 Mbit/s: a scene change can't go out as one
        # burst either. Measured with Aliens running, alternating (3 rounds): the same
        # latency in VLC (0.213 vs 0.210 s on average) and no lost frames in any round;
        # arrival jitter 49 -> 34 ms (median, noisy). With refresh, gop 15 beats 6
        # (VLC p90 0.25 vs 0.53 s).
        "-intra-refresh", "1", "-maxrate", "6M", "-bufsize", "300k",
        # repeat-headers: sin esto un cliente que entra con el stream ya
        # iniciado se queda sin SPS/PPS y no decodifica nunca.
        "-x264opts", "repeat-headers",
        "-profile:v", "baseline", "-pix_fmt", "yuv420p",
        "-flush_packets", "1", "-muxpreload", "0",
        "-progress", str(progress_path),
    ]

    # Each change of setting restarts the encoder and the timestamps start
    # over from zero while the player keeps playing: the discontinuity is marked
    # in the first packets so that it resynchronizes instead of taking them as late.
    # -muxdelay 0.2: the MPEG-TS clock (PCR) goes 200 ms ahead of the frames. With 0
    # the decoder has no margin (T-STD) and VLC, which syncs to the PCR, takes
    # everything as late: with a short buffer it freezes the picture (measured with
    # tools/glass.py: with 0 and 0.1, latency growing 1 s per second; with 0.2, 0.37 s
    # stable). mpv/ffplay in low latency don't change.
    # Over HTTP (TCP) VLC is stable with 0 (0.324 s) and 0.2 only adds delay (0.546 s).
    def mpegts(muxdelay):
        sonido = []
        if audio:
            # the muxer interleaves by timestamp: it never holds a frame more than
            # MAX_INTERLEAVE_DELTA waiting for the sound (by default, up to 10 s).
            # It was 100 ms; 40 ms is enough for the audio of a frame (an Opus
            # packet is 20 ms). Note that the muxer is NOT the reason for the
            # delay with sound: the video packets arrive on the PC with
            # "arrival - timestamp = 0 +- 9 ms" and the audio and the video
            # inside the TS are 10-20 ms apart (measured 2026-11-29). The delay
            # comes from the player holding the picture until the audio catches
            # up (mpv: 1,36 s by default, 0,21 s with --video-sync=desync).
            sonido = AUDIO_CODEC + ["-max_interleave_delta", str(MAX_INTERLEAVE_DELTA),
                                    # each Opus packet in its own PES, as soon as it's
                                    # encoded: by default the TS muxer gathers ~2.9 KB of
                                    # audio, and the sound arrived 88 ms after the picture
                                    # of the same instant (VLC took it as late)
                                    "-pes_payload_size", "0"]
        return sonido + ["-muxdelay", muxdelay, "-f", "mpegts",
                         "-mpegts_flags", "+initial_discontinuity"]
    if mode == "udp":
        cmd += mpegts("0.2") + ["udp://%s:%d?pkt_size=1316&flush_packets=1" % (cfg["target"], port)]
    elif mode == "http":
        cmd += ["-listen", "1"] + mpegts("0") + ["http://0.0.0.0:%d/stream.ts" % port]
    elif mode == "tcp":
        cmd += ["-muxdelay", "0", "-listen", "1", "-f", "h264",
                "tcp://0.0.0.0:%d?listen=1" % port]
    elif mode == "rtp":
        # raw H.264 over RTP: no MPEG-TS (no PCR or demuxer buffer), the
        # lowest delay with mpv/ffplay. 1200 bytes fit in any MTU.
        cmd += ["-muxdelay", "0", "-f", "rtp", "-sdp_file", sdp_path,
                "rtp://%s:%d?pkt_size=1200" % (cfg["target"], port)]
        if audio:
            # RTP carries one stream per session: the sound goes in a second
            # output, two ports up (the next one is the video's RTCP), and the
            # same SDP describes both
            cmd += ["-map", "1:a"] + AUDIO_CODEC + [
                "-muxdelay", "0", "-f", "rtp",
                "rtp://%s:%d?pkt_size=1200" % (cfg["target"], port + 2)]
    else:
        raise ValueError("modo desconocido: %r" % (mode,))
    return cmd


def port_in_use(port):
    """True si el puerto ya esta ocupado (no lo abre el daemon)."""
    try:
        out = subprocess.run(["ss", "-lnt"], capture_output=True, text=True,
                             timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return (":%d " % int(port)) in out.replace("\t", " ")


# what makes an ffmpeg that reads the screen an emitter: a network output
_SALIDAS_DE_RED = ("udp://", "rtp://", "http://", "tcp://")


def encoder_pids(proc_root="/proc"):
    """PIDs of the ffmpeg that read fbdev AND emit over the network.

    In UDP mode ffmpeg doesn't open any local port (it sends to destination:port),
    so looking at the ports doesn't work: you have to look at the processes. Only
    the ones that emit count: a capture of the screen to a pipe or a file (a
    screenshot, the latency meter's reference) doesn't compete for the
    destination, and it used to block the relaunches with "another encoder running".
    """
    pids = []
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return pids
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(os.path.join(proc_root, entry, "cmdline"), "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if "ffmpeg" in cmd and "fbdev" in cmd and any(x in cmd for x in _SALIDAS_DE_RED):
            pids.append(entry)
    return sorted(pids, key=int)


def detect_console_ip():
    """IP de la consola en la red (para las URLs que se le enseñan al
    usuario)."""
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 4:
            return parts[3].split("/")[0]
    return ""


class Daemon:
    def __init__(self, config_path=CONFIG_PATH, sock_path=SOCK_PATH,
                 progress_path=PROGRESS_PATH, discover_port=DISCOVER_PORT,
                 console_ip=None, url_path=None):
        self.config_path = config_path
        self.sock_path = sock_path
        self.progress_path = progress_path
        self.discover_port = discover_port
        self.console_ip = console_ip if console_ip is not None else detect_console_ip()
        self.url_path = url_path or os.path.join(os.path.dirname(config_path),
                                                 "url.txt")

        self.cfg, self.cfg_errors = sscfg.load_config(config_path)
        self.state = "off"
        self.last_error = None
        # el panel traduce el error por este codigo (last_error queda para el log)
        self.error_code = None
        # the values of the failure (e.g. the busy port): the message has to name
        # the one that failed, not the one there is now
        self.error_args = {}
        self.metrics = {}
        self.client = None
        self.announced = collections.deque(maxlen=10)
        self.encoder_restarts = 0
        self.started_at = None
        # position in BACKOFF of the next restart (see siguiente_espera)
        self._backoff = 0
        # (interface, previous state) if the daemon turned off Wi-Fi power save:
        # only what it turned off itself is restored
        self._ps_previo = None

        # Si el stream debe seguir emitting. Todo el ciclo de vida gira
        # alrededor de esta bandera: sin ella, un cambio de parametro
        # encendia un stream apagado y el backoff del supervisor pisaba un
        # stop del usuario (el panel decia 'apagado' mientras se emitia).
        self._wanted = False

        self._proc = None
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._subscribers = []
        self._last_pushed = None

    # ---------------------------------------------------------------- estado
    def status(self):
        with self._lock:
            m = self.metrics or {}
            return {
                "state": self.state,
                "mode": self.cfg["mode"],
                "target": self.cfg["target"],
                "port": self.cfg["port"],
                "fps": self.cfg["fps"],
                "gop": self.cfg["gop"],
                "preset": self.cfg["preset"],
                "swap_ab": self.cfg["swap_ab"],
                "language": self.cfg["language"],
                "audio": self.cfg["audio"],
                "bitrate_kbps": m.get("bitrate_kbps", 0.0),
                "fps_measured": m.get("fps", 0.0),
                "frame": m.get("frame", 0),
                "dup_frames": m.get("dup_frames", 0),
                "drop_frames": m.get("drop_frames", 0),
                "client": self.client,
                "uptime_s": int(time.time() - self.started_at) if self.started_at else 0,
                "encoder_restarts": self.encoder_restarts,
                "last_error": self.last_error,
                "error_code": self.error_code,
                "error_args": dict(self.error_args),
                "console_ip": self.console_ip,
                "config_errors": list(self.cfg_errors),
            }

    def clients(self):
        with self._lock:
            return [{"ip": ip, "seen": seen} for ip, seen in reversed(self.announced)]

    # -------------------------------------------------------- suscriptores
    def _suscribir(self, conn):
        with self._lock:
            self._subscribers.append(conn)
        self._notificar()

    def _desuscribir(self, conn):
        with self._lock:
            if conn in self._subscribers:
                self._subscribers.remove(conn)

    def _notificar(self):
        """Empuja el estado a los suscriptores si ha cambiado. Un suscriptor
        que se ha ido se quita solo."""
        with self._lock:
            estado = self.status()
            if estado == self._last_pushed:
                return
            self._last_pushed = estado
            suscriptores = list(self._subscribers)
        for conn in suscriptores:
            try:
                conn.sendall(ssproto.format_response(
                    {"event": "status", "data": estado}).encode())
            except OSError:
                self._desuscribir(conn)

    def _escribir_url(self):
        """Deja la URL en un fichero: el usuario puede leerla por SMB sin
        depender de la pantalla."""
        try:
            with open(self.url_path, "w") as fh:
                fh.write(self.vlc_url() + "\n")
        except OSError:
            pass

    def vlc_url(self):
        """La URL que hay que abrir en el reproductor de la TV."""
        mode = self.cfg["mode"]
        port = int(self.cfg["port"])
        if mode == "udp":
            return "udp://@:%d" % port
        if mode == "tcp":
            return "tcp://%s:%d" % (self.console_ip, port)
        if mode == "rtp":
            # the player opens the SDP, which is in the shared folder
            return "smb://%s/share/screenstream/stream.sdp" % self.console_ip
        return "http://%s:%d/stream.ts" % (self.console_ip, port)

    # ------------------------------------------------------------- encoder
    def _fallo(self, code, text, **args):
        """Leaves the daemon in error. Called with the lock held."""
        self.state = "error"
        self.last_error = text
        self.error_code = code
        self.error_args = args
        return {"ok": False, "error": text, "error_code": code, "error_args": args}

    def _limpiar_error(self):
        self.last_error = None
        self.error_code = None
        self.error_args = {}

    def start(self):
        with self._lock:
            if self._stop.is_set():
                return {"ok": False, "error": "el daemon se esta apagando"}
            if self._proc is not None and self._proc.poll() is None:
                self._wanted = True
                return {"ok": True, "already": True}
            self._limpiar_error()

            if self.cfg["mode"] in PUSH_MODES and not self.cfg["target"]:
                return self._fallo("no_target",
                                   "sin destino UDP: announces el cliente o pon una IP")

            # Otro encoder en marcha (otra instancia, el banco, uno manual):
            # dos emisores al mismo destino revientan el demuxer del cliente.
            otros = encoder_pids()
            if otros:
                return self._fallo("encoder_busy",
                                   "ya hay otro encoder en marcha (pid %s)" % ",".join(otros))

            if port_in_use(self.cfg["port"]):
                return self._fallo("port_busy",
                                   "el puerto %d ya esta ocupado" % self.cfg["port"],
                                   port=self.cfg["port"])

            try:
                cmd = build_command(self.cfg, self.progress_path,
                                    sdp_path=os.path.join(os.path.dirname(self.config_path),
                                                          "stream.sdp"))
            except (KeyError, ValueError) as exc:
                return self._fallo("config_invalid", str(exc))

            try:
                nice = int(self.cfg.get("encoder_nice", 0))
                # the priority is applied in the child, before exec'ing ffmpeg: the
                # daemon keeps its own
                preexec = (lambda: os.nice(nice)) if nice else None
                self._proc = subprocess.Popen(cmd, start_new_session=True,
                                              preexec_fn=preexec,
                                              stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL)
            except OSError as exc:
                return self._fallo("ffmpeg_failed", "no se pudo arrancar ffmpeg: %s" % exc)

            self._wanted = True
            self.state = "on"
            self.started_at = time.time()
            threading.Thread(target=self._supervise, daemon=True).start()
        self._quitar_ahorro_wifi()
        self._escribir_url()
        return {"ok": True}

    # ------------------------------------------------------------------ wifi
    def _quitar_ahorro_wifi(self):
        """Wi-Fi without power save while streaming, if the setting asks for it (opt-in)."""
        if not self.cfg.get("wifi_powersave_off", False) or self._ps_previo is not None:
            return
        iface = sswifi.wireless_iface()
        if iface and sswifi.get_power_save(iface) is True:
            if sswifi.set_power_save(iface, False):
                self._ps_previo = (iface, True)

    def _restaurar_ahorro_wifi(self):
        if self._ps_previo is None:
            return
        iface, previo = self._ps_previo
        self._ps_previo = None
        sswifi.set_power_save(iface, previo)

    def stop(self):
        with self._lock:
            self._wanted = False
            self._backoff = 0       # the user's next start begins from scratch
            proc = self._proc
            self._proc = None
            self.state = "off"
            self.started_at = None
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except OSError:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except OSError:
                    proc.kill()
        self._restaurar_ahorro_wifi()
        self._escribir_url()
        return {"ok": True}

    def restart(self):
        self.stop()
        time.sleep(0.5)
        return self.start()

    def _supervise(self):
        """Watches ffmpeg: if it dies, relaunches it with backoff.

        A single supervisor per encoder: when it relaunches, start() creates the
        new one and this one ends (before, both kept watching the same process
        and whichever relaunched it was a race).
        """
        with self._lock:
            proc = self._proc
            inicio = self.started_at or time.time()
        if proc is None:
            return
        code = proc.wait()
        if self._stop.is_set():
            return
        with self._lock:
            if self._proc is not proc:
                return
            self.encoder_restarts += 1
            self._fallo("ffmpeg_exited", "ffmpeg termino con codigo %s" % code)
            self._proc = None
            espera, self._backoff = siguiente_espera(self._backoff, time.time() - inicio)
        # interruptible wait: if the daemon shuts down, we don't wait
        if self._stop.wait(espera):
            return
        if not self._wanted:
            # the user stopped the stream while waiting: it doesn't turn
            # itself back on
            return
        self.start()

    # -------------------------------------------------------------- config
    def set(self, key, value):
        return self.set_many({key: value})

    def set_many(self, values):
        """Cambia varias claves de una vez: todo o nada, y un solo reinicio
        del encoder (el preset de calidad cambia fps y gop juntos)."""
        if not isinstance(values, dict) or not values:
            return {"ok": False, "error": "'values' tiene que ser un objeto con claves"}
        with self._lock:
            for key in values:
                if key not in sscfg.DEFAULT_CONFIG:
                    return {"ok": False, "error": "clave desconocida: %r" % (key,)}
            # si el stream esta apagado, un cambio de parametro NO debe
            # encenderlo: el usuario paró el stream y sigue queriendo eso
            estaba_on = self._wanted and self._proc is not None and self._proc.poll() is None
            candidate = dict(self.cfg)
            candidate.update(values)
            clean, errors = sscfg.validate(candidate)
            if errors:
                return {"ok": False, "error": "; ".join(errors)}
            # solo reinicia si cambia de verdad algo del flujo: elegir el
            # valor que ya habia no corta la TV, y el idioma nunca la corta
            cambia_flujo = any(clean[k] != self.cfg[k] for k in STREAM_KEYS)
            self.cfg = clean
            sscfg.save_config(self.config_path, clean)
            # the user just changed what failed (destination, port...): the old
            # error no longer applies. It's cleared without turning anything on; if there's a
            # retry pending (_wanted), the supervisor will try with the new config.
            if cambia_flujo and self.state == "error" and not estaba_on and not self._wanted:
                self.state = "off"
                self._limpiar_error()
        if cambia_flujo and estaba_on:
            self.restart()
        else:
            self._escribir_url()
        return {"ok": True}

    # ------------------------------------------------------------ metricas
    def _metrics_loop(self):
        while not self._stop.is_set():
            data = ssmetrics.read_progress(self.progress_path)
            if data:
                with self._lock:
                    self.metrics = data
            self._refresh_client()
            self._notificar()
            self._stop.wait(METRICS_INTERVAL)

    def _refresh_client(self):
        mode = self.cfg["mode"]
        port = int(self.cfg["port"])
        if mode in PUSH_MODES:
            # en udp no hay conexion que mirar: el destino es el que se
            # configuro, y la ultima IP que se anuncio.
            with self._lock:
                self.client = self.cfg["target"] or (self.announced[-1] if self.announced else None)
        else:
            peer = ssclients.peer_from_proc(port)
            with self._lock:
                self.client = peer

    # --------------------------------------------------------- descubrimiento
    def _anunciar(self, ip):
        """Un cliente se anuncia: pasa a ser el destino y se reinicia el
        encoder. El reinicio va FUERA del lock: si no, el daemon deja de
        responder durante los segundos que tarda en morir el encoder."""
        with self._lock:
            ahora = time.time()
            self.announced = collections.deque(
                [x for x in self.announced if x[0] != ip] + [(ip, ahora)],
                maxlen=10)
            if self.cfg["target"] == ip:
                return
            self.cfg = dict(self.cfg, target=ip)
            sscfg.save_config(self.config_path, self.cfg)
        self.restart()

    def _discover_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", self.discover_port))
        sock.settimeout(2.0)
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                return
            ip = addr[0]
            self._anunciar(ip)

    # ------------------------------------------------------------- socket
    def serve_forever(self):
        """Sirve el socket de control. Lanza los hilos de metricas y de
        descubrimiento y acepta conexiones hasta que se le para."""
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(self.sock_path)
        os.chmod(self.sock_path, 0o600)
        server.listen(8)
        server.settimeout(2.0)

        threading.Thread(target=self._metrics_loop, daemon=True).start()
        threading.Thread(target=self._discover_loop, daemon=True).start()

        while not self._stop.is_set():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._serve_conn, args=(conn,), daemon=True).start()

    def _serve_conn(self, conn):
        subscribed = False
        try:
            with conn:
                conn.settimeout(30)
                buf = b""
                while not self._stop.is_set():
                    try:
                        chunk = conn.recv(4096)
                    except socket.timeout:
                        if subscribed:
                            continue
                        break
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        try:
                            req = ssproto.parse_request(line.decode("utf-8", "replace"))
                        except ssproto.ProtocolError as exc:
                            conn.sendall(ssproto.format_response(
                                {"ok": False, "error": str(exc)}).encode())
                            continue
                        if req["cmd"] == "subscribe":
                            subscribed = True
                            self._suscribir(conn)
                            continue
                        conn.sendall(ssproto.format_response(
                            self._dispatch(req)).encode())
        except OSError:
            pass
        finally:
            if subscribed:
                self._desuscribir(conn)

    def _dispatch(self, req):
        cmd = req["cmd"]
        if cmd == "status":
            return self.status()
        if cmd == "start":
            return self.start()
        if cmd == "stop":
            return self.stop()
        if cmd == "set":
            if "values" in req:
                return self.set_many(req["values"])
            if "key" not in req:
                return {"ok": False, "error": "falta 'key' o 'values'"}
            return self.set(req["key"], req.get("value"))
        if cmd == "clients":
            return {"clients": self.clients(), "url": self.vlc_url()}
        if cmd == "url":
            return {"url": self.vlc_url()}
        return {"ok": False, "error": "comando desconocido: %r" % (cmd,)}

    def shutdown(self):
        self._wanted = False
        self._stop.set()
        self.stop()
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass


def main():
    if not acquire_lock(LOCK_PATH):
        sys.stderr.write("screenstream: ya hay un daemon en marcha "
                         "(borra %s si crees que no es cierto)\n" % LOCK_PATH)
        sys.exit(1)

    daemon = Daemon()
    if daemon.cfg_errors:
        sys.stderr.write("screenstream: config con avisos: %s\n"
                         % "; ".join(daemon.cfg_errors))

    def on_signal(signum, frame):
        daemon.shutdown()
        release_lock()
        sys.exit(0)

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    try:
        daemon.serve_forever()
    finally:
        release_lock()


if __name__ == "__main__":
    main()
