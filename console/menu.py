#!/usr/bin/env python3
"""ScreenStream - panel menus.

Pure state machine: (screen, button) -> (new screen, effects). The effects
are executed by ui.py:

    ("toggle",)                turn the stream on / off
    ("quit",)                  exit to EmulationStation (the stream keeps going)
    ("set", {key: value})      save settings (several at once: one restart)
    ("notice", msgid, args)    a notice on screen

Nothing changes until A confirms, and B always backs out without touching
anything. And view() returns what's seen, already translated: layout.py only
draws it.

Doesn't import pygame: it's tested on the development PC.

Lives on the console at: /userdata/screenstream/menu.py
"""

import i18n
import ipedit
import sscfg
from i18n import N_

HOME = "home"
SETTINGS = "settings"
ADVANCED = "advanced"
PICKER = "picker"
EDITOR = "editor"
HELP = "help"
GUIDE = "guide"

# How the TV gets the picture: (value, name, explanation).
MODES = (
    ("udp", N_("Send to a device (UDP)"),
     N_("The lowest delay. The console sends the picture to the TV or PC you "
        "choose in Destination.")),
    ("http", N_("Open from the TV (HTTP)"),
     N_("The TV or PC opens the link shown on screen. It works with any video "
        "player, with a little more delay.")),
    ("tcp", N_("TCP (advanced)"),
     N_("Raw H.264 video over TCP, for video players that need it.")),
    ("rtp", N_("RTP + SDP (advanced)"),
     N_("The lowest delay with mpv or ffplay. Copy stream.sdp from the console's "
        "shared folder and open it, or use tools/watch.sh on the PC.")),
)

# Modes in which the console sends to an IP: they're the ones that need a Destination.
PUSH_MODES = ("udp", "rtp")

# Quality presets. They come from the latency bench: FPS 30/24/20 trades
# smoothness against bitrate and CPU for the game. GOP is the period of the intra
# refresh: half a second in all of them (with Aliens, 15 frames at 30 fps beat 6:
# fewer stalls and no lost frames).
QUALITY = (
    ("smooth", N_("Smooth"), N_("30 frames per second. The smoothest picture."),
     {"fps": 30, "gop": 15}),
    ("balanced", N_("Balanced"),
     N_("24 frames per second. It leaves more power for the game."),
     {"fps": 24, "gop": 12}),
    ("light", N_("Light"),
     N_("20 frames per second. For a slow Wi-Fi or a demanding game."),
     {"fps": 20, "gop": 10}),
)

FPS_CHOICES = (15, 20, 24, 25, 30)
GOP_CHOICES = (4, 6, 10, 12, 15, 30)
RECOMMENDED = {k: sscfg.DEFAULT_CONFIG[k] for k in ("port", "fps", "gop")}

# The main menu. The language is here (and not in Settings) so that changing it
# is one click away: A on it opens the list of languages right away.
HOME_ITEMS = ("toggle", "settings", "language", "help", "exit")
SETTINGS_ROWS = ("mode", "target", "quality", "audio", "advanced")
ADVANCED_ROWS = ("port", "fps", "gop", "reset")

ROW_LABELS = {
    "mode": N_("Connection"),
    "target": N_("Destination"),
    "quality": N_("Quality"),
    "audio": N_("Audio"),
    "language": N_("Language"),
    "advanced": N_("Advanced"),
    "port": N_("Port"),
    "fps": N_("Frames per second"),
    "gop": N_("Keyframes"),
    "reset": N_("Restore recommended settings"),
}

ROW_HELP = {
    "mode": N_("How the TV or PC receives the picture."),
    "target": N_("The TV or PC that receives the picture."),
    "quality": N_("The smoothness of the picture and the load on the Wi-Fi."),
    "audio": N_("Also send the game's sound. Experimental: the picture and the sound do "
                "not stay in sync (use UDP)."),
    "language": N_("The language of this panel."),
    "advanced": N_("Port, frames per second and keyframes. Usually there's no "
                   "need to touch them."),
    "port": N_("The network port of the stream. Recommended: {port}. If the PC "
               "has a firewall, it must allow it."),
    "fps": N_("More frames per second: a smoother picture, but more Wi-Fi and CPU."),
    "gop": N_("How often a full picture is sent. More often: it recovers sooner "
              "after a glitch, but uses more Wi-Fi."),
    "reset": N_("Port {port}, {fps} frames per second and a keyframe every {gop} "
                "frames."),
}

# Pressing A on Destination outside UDP: what to do (the description already says why).
TARGET_OFF_ACTION = N_("Change the Connection to UDP to choose a destination.")

TARGET_OFF = N_("Only used with “Send to a device (UDP)” and with RTP. With HTTP or "
                "TCP, the TV or PC connects to the console.")

# The sound: (value, name, explanation). Off by default and experimental: measured
# with Aliens running, every player that syncs picture and sound delayed the
# picture 0.15-0.4 s (ffmpeg), and VLC lost almost every frame (UDP and RTP,
# Opus/AAC/MP2, any caching). Without sound: 0.06 s.
AUDIO = (
    (False, N_("Off"), N_("Picture only: the lowest delay.")),
    (True, N_("On"), N_("Experimental. With a game running, players delayed the picture "
                        "0.15-0.4 s, and VLC couldn't show it.")),
)

AUDIO_TCP = N_("TCP sends the picture only. For sound, choose UDP, HTTP or RTP in "
               "Connection.")

# How to watch: one guide per app, (key, name, explanation). Measured with a game
# running: mpv ~0.15 s, VLC with its caching lowered ~0.2-0.27 s.
HELP_TOPICS = (
    ("mpv", N_("mpv on a PC"), N_("The lowest delay. Free, for Windows, macOS and Linux.")),
    ("vlc", N_("VLC on a PC"), N_("The best-known player. A little more delay than mpv.")),
    ("tv", N_("A TV or phone"), N_("VLC for Android TV, Android or iPhone, or Kodi.")),
    ("trouble", N_("If nothing arrives"), N_("The network, the firewall and the "
                                            "destination.")),
)

# VLC's network caching (ms) by mode, measured with a game: 60 ms is stable over
# UDP/RTP; over HTTP/TCP 60 gave spikes and 100 doesn't.
VLC_CACHING = {"udp": 60, "rtp": 60, "http": 100, "tcp": 100}

# The daemon's errors, by code (its texts are only for its log).
ERRORS = {
    "no_target": N_("There's no destination: choose one in Settings."),
    "encoder_busy": N_("Another video encoder is already running on the console."),
    "port_busy": N_("Port {port} is already in use."),
    "ffmpeg_failed": N_("The video encoder could not start."),
    "ffmpeg_exited": N_("The video encoder stopped. Trying again…"),
    "config_invalid": N_("The settings are not valid."),
    "daemon_down": N_("The ScreenStream service is not responding."),
}


def vlc_url(status):
    """The URL to open in the player on the TV."""
    mode = status.get("mode", "udp")
    port = status.get("port", 8008)
    ip = status.get("console_ip", "")
    if mode == "udp":
        return "udp://@:%d" % port
    if mode == "tcp":
        return "tcp://%s:%d" % (ip, port)
    if mode == "rtp":
        # the player opens the SDP, which is in the folder that KNULLI shares
        return "smb://%s/share/screenstream/stream.sdp" % ip
    return "http://%s:%d/stream.ts" % (ip, port)


def mpv_command(status):
    """The mpv line for the console's mode.

    With sound, the video is NOT synced to the audio clock: mpv holds the
    picture until the audio catches up, and that is where the delay with
    sound comes from (measured on the PC with a game, 2026-11-29, same
    stream and same second):

        mpv --no-audio --untimed ............ 0,200 s
        mpv (by default, --video-sync=audio)  1,364 s
        mpv --video-sync=desync ............. 0,210 s

    The console's transport is not the problem: the video packets arrive on
    the PC with "arrival - timestamp = 0 +- 9 ms" and the audio and the video
    inside the MPEG-TS are 10-20 ms apart. --video-sync=desync is what
    Moonlight and Sunshine do: the audio keeps its clock, the picture does
    not wait for it.
    """
    mode = status.get("mode", "udp")
    partes = ["mpv", "--profile=low-latency"]
    if status.get("audio") and mode != "tcp":
        partes.append("--video-sync=desync")
    else:
        partes.append("--untimed")
    if mode == "rtp":
        partes += ["--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]", "stream.sdp"]
    else:
        partes.append(vlc_url(status))
    return " ".join(partes)


def watch_command(status):
    """The same with tools/watch.sh, for a PC with the project."""
    mode = status.get("mode", "udp")
    partes = ["tools/watch.sh", "--mode", mode]
    if mode != "udp":
        partes += ["--host", status.get("console_ip") or "<IP>"]
    if status.get("audio") and mode != "tcp":
        partes.append("--audio")
    return " ".join(partes)


def firewall_ports(status):
    """The UDP ports the PC has to let in: RTP adds the RTCP and, with sound, its pair."""
    port = int(status.get("port", 8008))
    if status.get("mode") != "rtp":
        return str(port)
    return "%d-%d" % (port, port + (3 if status.get("audio") else 1))


def current_quality(status):
    """The preset key that matches fps/gop, or None (custom)."""
    par = {"fps": status.get("fps"), "gop": status.get("gop")}
    for clave, _, _, valores in QUALITY:
        if valores == par:
            return clave
    return None


def _gop_label(tr, gop, fps):
    segundos = tr.number(gop / float(fps), 2, trim=True) if fps else "?"
    return tr("Every {n} frames ({seconds} s)").format(n=gop, seconds=segundos)


class Nav:
    """Where the user is: a stack of screens, each with its focus."""

    def __init__(self):
        self.stack = [{"screen": HOME, "focus": 0}]
        self.diag = False

    @property
    def top(self):
        return self.stack[-1]

    # ------------------------------------------------------------ buttons
    def handle(self, action, status, clients=()):
        """Applies a button. Returns the list of effects for ui.py."""
        if action == "diag":
            self.diag = not self.diag
            return []
        manejador = getattr(self, "_handle_" + self.top["screen"])
        return manejador(action, status or {}, list(clients or ()))

    def _mover(self, n, action):
        delta = {"up": -1, "down": 1}.get(action)
        if delta is not None and n:
            self.top["focus"] = (self.top["focus"] + delta) % n
            return True
        return False

    def _pop(self):
        if len(self.stack) > 1:
            self.stack.pop()

    def _a_inicio(self):
        del self.stack[1:]

    def _handle_home(self, action, status, clients):
        if self._mover(len(HOME_ITEMS), action):
            return []
        if action == "accept":
            item = HOME_ITEMS[self.top["focus"]]
            if item == "toggle":
                return [("toggle",)]
            if item == "exit":
                return [("quit",)]
            if item == "language":
                # the list of languages opens right here: no trip through Settings
                self._abrir("language", status, clients)
                return []
            self.stack.append({"screen": SETTINGS if item == "settings" else HELP,
                               "focus": 0})
        elif action == "back":
            return [("quit",)]
        elif action == "menu":
            self.stack.append({"screen": SETTINGS, "focus": 0})
        elif action == "help":
            self.stack.append({"screen": HELP, "focus": 0})
        return []

    def _handle_settings(self, action, status, clients):
        return self._filas(SETTINGS_ROWS, action, status, clients)

    def _handle_advanced(self, action, status, clients):
        return self._filas(ADVANCED_ROWS, action, status, clients)

    def _filas(self, filas, action, status, clients):
        if self._mover(len(filas), action):
            return []
        if action == "accept":
            return self._abrir(filas[self.top["focus"]], status, clients)
        if action == "back":
            self._pop()
        elif action == "menu":
            self._a_inicio()
        elif action == "help":
            self.stack.append({"screen": HELP, "focus": 0})
        return []

    def _lista(self, kind, opciones, actual):
        focus = 0
        for i, opcion in enumerate(opciones):
            if opcion.get("value") == actual and actual is not None:
                focus = i
                break
        self.stack.append({"screen": PICKER, "kind": kind, "focus": focus,
                           "options": opciones})

    def _abrir(self, fila, status, clients):
        if fila == "mode":
            self._lista("mode", [{"value": m, "label": nombre, "desc": desc,
                                  "set": {"mode": m}} for m, nombre, desc in MODES],
                        status.get("mode"))
        elif fila == "target":
            if status.get("mode", "udp") not in PUSH_MODES:
                return [("notice", TARGET_OFF_ACTION, {}, "info")]
            self._lista("target", self._destinos(status, clients), status.get("target"))
        elif fila == "quality":
            self._lista("quality", [{"value": clave, "label": nombre, "desc": desc,
                                     "set": dict(valores)}
                                    for clave, nombre, desc, valores in QUALITY],
                        current_quality(status))
        elif fila == "audio":
            if status.get("mode") == "tcp":
                return [("notice", AUDIO_TCP, {}, "info")]
            self._lista("audio", [{"value": v, "label": nombre, "desc": desc,
                                   "set": {"audio": v}} for v, nombre, desc in AUDIO],
                        bool(status.get("audio")))
        elif fila == "language":
            opciones = [{"value": "auto", "label": N_("Automatic ({name})"),
                         "auto": True, "desc": N_("It follows the language of the console."),
                         "set": {"language": "auto"}}]
            opciones += [{"value": code, "label": i18n.NAMES[code], "literal": True,
                          "set": {"language": code}} for code in i18n.SUPPORTED]
            self._lista("language", opciones, status.get("language", "auto"))
        elif fila == "advanced":
            self.stack.append({"screen": ADVANCED, "focus": 0})
        elif fila == "port":
            self.stack.append({"screen": EDITOR, "kind": "port", "index": 4,
                               "value": "%05d" % int(status.get("port", RECOMMENDED["port"]))})
        elif fila == "fps":
            actual = status.get("fps", RECOMMENDED["fps"])
            self._lista("fps", [{"value": n, "label": str(n), "literal": True,
                                 "set": {"fps": n}}
                                for n in sorted(set(FPS_CHOICES) | {actual})], actual)
        elif fila == "gop":
            actual = status.get("gop", RECOMMENDED["gop"])
            self._lista("gop", [{"value": n, "gop": n, "set": {"gop": n}}
                                for n in sorted(set(GOP_CHOICES) | {actual})], actual)
        elif fila == "reset":
            self._lista("reset", [
                {"value": "reset", "label": N_("Restore"), "set": dict(RECOMMENDED)},
                {"value": "cancel", "label": N_("Cancel"),
                 "desc": N_("Leave everything as it is.")},
            ], "cancel")   # a confirmation opens on the safe option
        return []

    def _destinos(self, status, clients):
        actual = status.get("target") or ""
        ips = [actual] if actual else []
        for c in clients:
            ip = c.get("ip") if isinstance(c, dict) else None
            if ip and ip not in ips:
                ips.append(ip)
        opciones = [{"value": ip, "label": ip, "literal": True, "set": {"target": ip},
                     "desc": (N_("The current destination.") if ip == actual
                              else N_("A device that announced itself on the network."))}
                    for ip in ips]
        opciones.append({"value": None, "label": N_("Enter IP manually…"), "manual": True,
                         "desc": N_("Type the IP of the TV or PC with the D-pad.")})
        return opciones

    def _handle_picker(self, action, status, clients):
        opciones = self.top["options"]
        if self._mover(len(opciones), action):
            return []
        if action == "accept":
            opcion = opciones[self.top["focus"]]
            if opcion.get("manual"):
                self.stack[-1] = self._editor_ip(status)
                return []
            self._pop()
            if opcion.get("set"):
                return [("set", dict(opcion["set"]))]
        elif action == "back":
            self._pop()
        elif action == "menu":
            self._a_inicio()
        return []

    def _editor_ip(self, status):
        ip = status.get("target") or ""
        if ipedit.parse_ip(ip) is None:
            # without a destination: the console's network, only the end is missing
            ip = status.get("console_ip") or ""
            if ipedit.parse_ip(ip) is None:
                ip = "192.168.1.1"
        return {"screen": EDITOR, "kind": "ip", "value": ip, "index": 3}

    def _handle_editor(self, action, status, clients):
        f = self.top
        if action == "back":
            self._pop()
            return []
        if f["kind"] == "ip":
            if action in ("left", "right"):
                f["index"] = max(0, min(3, f["index"] + (1 if action == "right" else -1)))
            elif action in ("up", "down", "page_prev", "page_next"):
                delta = {"up": 1, "down": -1, "page_prev": -10, "page_next": 10}[action]
                f["value"] = ipedit.bump_octet(f["value"], f["index"], delta)
            elif action == "accept":
                self._pop()
                return [("set", {"target": f["value"]})]
            return []
        # port, digit by digit
        lo, hi = sscfg.PORT_RANGE
        if action in ("left", "right"):
            f["index"] = max(0, min(4, f["index"] + (1 if action == "right" else -1)))
        elif action in ("up", "down"):
            cifras = list(f["value"])
            i = f["index"]
            cifras[i] = str((int(cifras[i]) + (1 if action == "up" else -1)) % 10)
            f["value"] = "".join(cifras)
        elif action in ("page_prev", "page_next"):
            n = int(f["value"]) + (10 if action == "page_next" else -10)
            f["value"] = "%05d" % max(lo, min(hi, n))
        elif action == "accept":
            n = int(f["value"])
            if not lo <= n <= hi:
                return [("notice", N_("Use a port between {min} and {max}."),
                         {"min": lo, "max": hi}, "error")]
            self._pop()
            return [("set", {"port": n})]
        return []

    def _handle_help(self, action, status, clients):
        if self._mover(len(HELP_TOPICS), action):
            return []
        if action == "accept":
            self.stack.append({"screen": GUIDE, "topic": HELP_TOPICS[self.top["focus"]][0]})
        elif action in ("back", "help"):
            self._pop()
        elif action == "menu":
            self._a_inicio()
        return []

    def _handle_guide(self, action, status, clients):
        if action in ("back", "accept"):
            self._pop()
        elif action in ("help", "menu"):
            # SELECT/START again: out of the help altogether
            self._pop()
            self._pop()
        return []

    # ---------------------------------------------------------------- view
    def view(self, status, clients, tr, system_lang=i18n.DEFAULT, notice=None,
             diag_text=None):
        """What's seen on screen, already translated (layout.py draws it)."""
        status = status or {}
        pantalla = self.top["screen"]
        if pantalla == HOME:
            vista = self._vista_inicio(status, tr, system_lang, diag_text)
        elif pantalla == HELP:
            vista = self._vista_ayuda(status, tr)
        elif pantalla == GUIDE:
            vista = self._vista_guia(status, tr)
        elif pantalla == EDITOR:
            vista = self._vista_editor(status, tr)
        elif pantalla == PICKER:
            vista = self._vista_lista(status, tr, system_lang)
        else:
            vista = self._vista_filas(status, tr, system_lang)
        vista["message"] = self._mensaje(status, tr, notice)
        return vista

    def _mensaje(self, status, tr, notice):
        if notice:
            msgid, args = notice[0], notice[1]
            kind = notice[2] if len(notice) > 2 else "info"
            return {"text": tr(msgid).format(**args), "kind": kind}
        if status.get("state") == "error":
            code = status.get("error_code")
            if code in ERRORS:
                # the values of the failure (the port that was busy), not the current ones
                args = {"port": status.get("port", "")}
                args.update(status.get("error_args") or {})
                return {"text": tr(ERRORS[code]).format(**args), "kind": "error"}
            if status.get("last_error"):
                return {"text": tr("Error: {detail}").format(detail=status["last_error"]),
                        "kind": "error"}
            return {"text": tr("Something went wrong."), "kind": "error"}
        return None

    def _vista_inicio(self, status, tr, system_lang, diag_text):
        state = status.get("state", "off")
        on = state == "on"
        mode = status.get("mode", "udp")
        lineas = []
        if mode in PUSH_MODES:
            destino = status.get("target")
            if not destino:
                lineas.append(tr("No destination yet: choose one in Settings."))
            elif on:
                lineas.append(tr("Sending to {ip}").format(ip=destino))
            else:
                lineas.append(tr("Destination: {ip}").format(ip=destino))
        elif on:
            cliente = status.get("client")
            # "device", not "player": on a game console that's the person playing
            lineas.append(tr("Device connected: {ip}").format(ip=cliente) if cliente
                          else tr("Waiting for a device to connect…"))
        else:
            lineas.append(tr("The TV or PC opens the link below."))
        if on:
            lineas.append("%d kbps · %d fps" % (round(status.get("bitrate_kbps") or 0),
                                                round(status.get("fps_measured") or 0)))
        # the language shows its value on the right: the user sees which one is
        # in use without opening the list
        opciones = [
            {"label": tr("Stop streaming") if on else tr("Start streaming"), "value": ""},
            {"label": tr("Settings"), "value": ""},
            {"label": tr("Language"),
             "value": self._valor("language", status, tr, system_lang)},
            {"label": tr("How to watch"), "value": ""},
            {"label": tr("Exit"), "value": ""},
        ]
        ip = status.get("console_ip")
        return {
            "screen": "home",
            "title": "ScreenStream",
            "corner": tr("Console {ip}").format(ip=ip) if ip else "",
            "state": state,
            "state_text": {"on": tr("Streaming"), "error": tr("Error")}.get(state, tr("Stopped")),
            "lines": lineas,
            "url_label": tr("Open in mpv or VLC"),
            "url": vlc_url(status),
            "items": [dict(opcion, focused=i == self.top["focus"])
                      for i, opcion in enumerate(opciones)],
            "diag": diag_text if self.diag else None,
            "hints": [("A", tr("Select")), ("B", tr("Exit")), ("START", tr("Settings"))],
        }

    def _valor(self, fila, status, tr, system_lang):
        if fila == "mode":
            for m, nombre, _ in MODES:
                if m == status.get("mode"):
                    return tr(nombre)
            return str(status.get("mode", ""))
        if fila == "target":
            if status.get("mode", "udp") not in PUSH_MODES:
                return tr("Not needed")
            return status.get("target") or tr("Not set")
        if fila == "quality":
            clave = current_quality(status)
            for k, nombre, _, _ in QUALITY:
                if k == clave:
                    return tr(nombre)
            return tr("Custom ({fps} fps)").format(fps=status.get("fps", "?"))
        if fila == "audio":
            if status.get("mode") == "tcp":
                return tr("Picture only")
            return tr("On") if status.get("audio") else tr("Off")
        if fila == "language":
            setting = status.get("language", "auto")
            if setting in i18n.NAMES:
                return i18n.NAMES[setting]
            return tr("Automatic ({name})").format(
                name=i18n.SHORT_NAMES.get(system_lang, i18n.SHORT_NAMES[i18n.DEFAULT]))
        if fila == "port":
            return str(status.get("port", ""))
        if fila == "fps":
            return str(status.get("fps", ""))
        if fila == "gop":
            return _gop_label(tr, status.get("gop", RECOMMENDED["gop"]),
                              status.get("fps", RECOMMENDED["fps"]))
        return ""

    def _vista_filas(self, status, tr, system_lang):
        pantalla = self.top["screen"]
        filas = SETTINGS_ROWS if pantalla == SETTINGS else ADVANCED_ROWS
        focus = self.top["focus"]
        udp = status.get("mode", "udp") in PUSH_MODES   # does it need a destination?
        tcp = status.get("mode") == "tcp"                # no sound
        vista_filas = []
        for i, fila in enumerate(filas):
            vista_filas.append({
                "label": tr(ROW_LABELS[fila]),
                "value": self._valor(fila, status, tr, system_lang),
                "enabled": not ((fila == "target" and not udp) or (fila == "audio" and tcp)),
                "focused": i == focus,
                "current": False,
                "more": True,
            })
        enfocada = filas[focus]
        if enfocada == "target" and not udp:
            descripcion = tr(TARGET_OFF)
        elif enfocada == "audio" and tcp:
            descripcion = tr(AUDIO_TCP)
        else:
            descripcion = tr(ROW_HELP[enfocada]).format(**RECOMMENDED)
        return {
            "screen": "list",
            "title": tr("Settings") if pantalla == SETTINGS else tr("Advanced"),
            "rows": vista_filas,
            "description": descripcion,
            "hints": [("A", tr("Select")), ("B", tr("Back"))],
        }

    def _actual(self, kind, status):
        if kind == "quality":
            return current_quality(status)
        if kind == "language":
            return status.get("language", "auto")
        if kind == "audio":
            return bool(status.get("audio"))
        if kind == "reset":
            return None
        return status.get({"mode": "mode", "target": "target", "fps": "fps",
                           "gop": "gop"}[kind])

    def _vista_lista(self, status, tr, system_lang):
        f = self.top
        kind = f["kind"]
        actual = self._actual(kind, status)
        filas = []
        for i, opcion in enumerate(f["options"]):
            if opcion.get("literal"):
                etiqueta = opcion["label"]
            elif opcion.get("auto"):
                etiqueta = tr(opcion["label"]).format(
                    name=i18n.SHORT_NAMES.get(system_lang, i18n.SHORT_NAMES[i18n.DEFAULT]))
            elif "gop" in opcion:
                etiqueta = _gop_label(tr, opcion["gop"], status.get("fps", RECOMMENDED["fps"]))
            else:
                etiqueta = tr(opcion["label"])
            filas.append({"label": etiqueta, "value": "", "enabled": True,
                          "focused": i == f["focus"],
                          "current": actual is not None and opcion.get("value") == actual,
                          "more": False})
        enfocada = f["options"][f["focus"]]
        desc = enfocada.get("desc") or ROW_HELP[kind]
        titulo = (tr("Restore recommended settings?") if kind == "reset"
                  else tr(ROW_LABELS[kind]))
        return {
            "screen": "list",
            "title": titulo,
            "rows": filas,
            "description": tr(desc).format(**RECOMMENDED),
            "hints": [("A", tr("Choose")), ("B", tr("Cancel"))],
        }

    def _vista_editor(self, status, tr):
        f = self.top
        if f["kind"] == "ip":
            destino = status.get("target") or tr("Not set")
            return {
                "screen": "editor",
                "title": tr("Destination"),
                "subtitle": tr("Enter the IP of the TV or PC."),
                "groups": f["value"].split("."),
                "separator": ".",
                "index": f["index"],
                "note": tr("Current destination: {ip}").format(ip=destino),
                "hints": [("←→", tr("Move")), ("↑↓", tr("Change")),
                          ("A", tr("Save")), ("B", tr("Cancel"))],
            }
        lo, hi = sscfg.PORT_RANGE
        return {
            "screen": "editor",
            "title": tr("Port"),
            "subtitle": tr("Enter the port, from {min} to {max}.").format(min=lo, max=hi),
            "groups": list(f["value"]),
            "separator": "",
            "index": f["index"],
            "note": tr("Recommended: {port}").format(port=RECOMMENDED["port"]),
            "hints": [("←→", tr("Move")), ("↑↓", tr("Change")),
                      ("A", tr("Save")), ("B", tr("Cancel"))],
        }

    def _vista_ayuda(self, status, tr):
        """How to watch: the list of apps, one guide each."""
        focus = self.top["focus"]
        return {
            "screen": "list",
            "title": tr("How to watch"),
            "rows": [{"label": tr(nombre), "value": "", "enabled": True,
                      "focused": i == focus, "current": False, "more": True}
                     for i, (_, nombre, _) in enumerate(HELP_TOPICS)],
            "description": tr(HELP_TOPICS[focus][2]),
            "hints": [("A", tr("Select")), ("B", tr("Back"))],
        }

    def _vista_guia(self, status, tr):
        """The steps for one app, for the console's mode (and its sound)."""
        topic = self.top["topic"]
        mode = status.get("mode", "udp")
        url = vlc_url(status)
        cache = VLC_CACHING.get(mode, 100)
        pasos = []           # ("text" | "code", text); the texts are numbered

        if topic == "mpv":
            if mode == "rtp":
                pasos.append(("text", tr("Copy stream.sdp from the console's shared folder to "
                                         "the PC.")))
            pasos.append(("text", tr("Open a terminal and run:")))
            pasos.append(("code", mpv_command(status)))
            pasos.append(("text", tr("With this project on the PC, the same in one step:")))
            pasos.append(("code", watch_command(status)))
        elif topic == "vlc":
            if mode == "rtp":
                # TRANSLATORS: VLC's menus as VLC names them in your language
                pasos.append(("text", tr("Copy stream.sdp from the console's shared folder and "
                                         "open it with Media → Open File.")))
            else:
                # TRANSLATORS: VLC's menu as VLC names it in your language
                pasos.append(("text", tr("Media → Open Network Stream, and type:")))
                pasos.append(("code", url))
            # TRANSLATORS: the Open Network Stream dialog of VLC, as VLC names it
            pasos.append(("text", tr("Show more options → Caching: {ms} ms.").format(ms=cache)))
            # TRANSLATORS: VLC's preferences ("Show settings: All"), as VLC names them
            pasos.append(("text", tr("Less delay: in Tools → Preferences → All, set Clock "
                                     "jitter to 0 and the FFmpeg Threads to 1.")))
        elif topic == "tv":
            pasos.append(("text", tr("Install VLC on the TV or phone, and open a network "
                                     "stream with this link:")))
            pasos.append(("code", url))
            pasos.append(("text", tr("In VLC's settings → Advanced, set the network caching "
                                     "to {ms} ms.").format(ms=cache)))
            if mode in PUSH_MODES:
                pasos.append(("text", tr("The Destination must be the TV's IP.")))
            pasos.append(("text", tr("Kodi and other players: open the same link.")))
        else:
            pasos.append(("text", tr("Connect the TV or PC to the same Wi-Fi network as the "
                                     "console.")))
            if mode in PUSH_MODES:
                pasos.append(("text", tr("If the PC has a firewall, it must let in UDP port "
                                         "{ports}.").format(ports=firewall_ports(status))
                              if mode != "rtp" else
                              tr("If the PC has a firewall, it must let in UDP ports "
                                 "{ports}.").format(ports=firewall_ports(status))))
                pasos.append(("text", tr("Check the Destination in Settings, or announce the "
                                         "device by running this on it:")))
                pasos.append(("code", "echo x | nc -u -w1 %s 8007"
                              % (status.get("console_ip") or "<IP>")))
            else:
                pasos.append(("text", tr("Only one device can watch at a time.")))
            pasos.append(("text", tr("A lot of delay? It's the player's buffer: use mpv, or "
                                     "lower VLC's caching.")))

        steps, n = [], 0
        for estilo, texto in pasos:
            if estilo == "text":
                n += 1
                texto = "%d. %s" % (n, texto)
            steps.append({"text": texto, "style": estilo})
        nombre = [t[1] for t in HELP_TOPICS if t[0] == topic][0]
        return {
            "screen": "help",
            "title": tr(nombre),
            "steps": steps,
            "hints": [("B", tr("Back"))],
        }
