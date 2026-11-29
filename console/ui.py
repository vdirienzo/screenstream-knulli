#!/usr/bin/env python3
"""ScreenStream - interfaz de control en la consola.

App a pantalla completa (640x480) controlada con el mando. Es un cliente del
socket del daemon: le pide el estado, le manda los cambios y dibuja lo que
devuelve. El daemon sigue vivo cuando la app se cierra, asi que el stream
continua emitiendo aunque vuelvas a EmulationStation.

Vive en la consola en: /userdata/screenstream/ui.py
"""

import json
import os
import socket
import subprocess
import sys
import time

os.environ.setdefault("SDL_NOMOUSE", "1")
# The panel never plays a sound (there is no pygame.mixer in the code), but
# pygame.init() opens the audio device anyway (PipeWire on the console) and
# that costs ~5 % of a core for nothing (measured on the console, 2026-11-29:
# 6.7 % of a core with the device open, 1.7 % with the dummy driver). The
# game's sound is captured by the daemon, through PulseAudio, not by the panel.
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame  # noqa: E402  (despues de SDL_NOMOUSE y SDL_AUDIODRIVER)

import i18n  # noqa: E402
import inputmap  # noqa: E402
import layout  # noqa: E402
import menu  # noqa: E402
import uiactions  # noqa: E402
from i18n import N_  # noqa: E402

SOCK_PATH = "/var/run/screenstream.sock"
DAEMON_PATH = "/userdata/screenstream/screencastd.py"
FUENTE_NEGRITA = "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"
FUENTE_NORMAL = "/usr/share/fonts/dejavu/DejaVuSans.ttf"
POLL = 0.4
# where the repaints are counted (empty = don't count them): the bench uses it
REPAINTS = os.environ.get("SCREENSTREAM_REPAINTS", "")


class Cliente:
    """Cliente del socket de control del daemon."""

    def __init__(self, path=SOCK_PATH):
        self.path = path
        self.sock = None
        self.buf = b""

    def connect(self):
        if self.sock is not None:
            return True
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(5)
            s.connect(self.path)
            self.sock = s
            self.buf = b""
            return True
        except OSError:
            self.sock = None
            return False

    def ask(self, cmd):
        """Manda una peticion y devuelve la respuesta (o None)."""
        if not self.connect():
            return None
        try:
            self.sock.sendall((json.dumps(cmd) + "\n").encode())
            buf = b""
            while b"\n" not in buf:
                data = self.sock.recv(4096)
                if not data:
                    break
                buf += data
            if not buf.strip():
                return None
            # solo la primera linea: el daemon puede mandar mas de una
            # respuesta si se encadenan peticiones
            linea = buf.split(b"\n", 1)[0]
            return json.loads(linea.decode("utf-8", "replace").strip())
        except (OSError, ValueError):
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
            return None

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


class App:
    def __init__(self):
        self.cliente = Cliente()
        self.status = {"state": "off", "mode": "udp", "port": 8008,
                       "console_ip": "", "target": ""}
        self.clients = []
        self.nav = menu.Nav()
        self.aviso_actual = None        # (msgid, args, kind): translated on draw
        self.aviso_hasta = 0.0
        self.running = True
        self.fuentes = {}
        self.mandos = 0
        self.joysticks = None  # inputmap.Mandos, created in run()
        self.screen = None     # created in run()
        self.daemon_caido = False
        self.ultimo_mando = None
        # the console's language is read once: ES doesn't pass LANG to the panel
        self.system_lang = i18n.system_language()
        self.tr = i18n.translator(i18n.resolve("auto", self.system_lang))
        # with SCREENSTREAM_LOG=<file> every event that arrives is dumped:
        # useful for checking the button map on the console itself
        self.log_eventos = os.environ.get("SCREENSTREAM_LOG", "")

    # ------------------------------------------------------------- daemon
    def refrescar(self):
        datos = self.cliente.ask({"cmd": "status"})
        if datos is None:
            # the whole status isn't overwritten: the rest of the fields would be lost
            self.status = dict(self.status, state="error", error_code="daemon_down",
                               last_error="el daemon no responde")
            self.daemon_caido = True
        else:
            self.status = datos
            self.daemon_caido = False
        # the announced devices only matter inside the menus
        if not self.daemon_caido and self.nav.top["screen"] != menu.HOME:
            r = self.cliente.ask({"cmd": "clients"})
            self.clients = r.get("clients", []) if r else []
        self.ajustar_idioma()

    def ajustar_idioma(self):
        lang = i18n.resolve(self.status.get("language", "auto"), self.system_lang)
        if lang != self.tr.lang:
            self.tr = i18n.translator(lang)
            self.fuentes = {}

    def arrancar_daemon(self):
        """The daemon isn't there: it's launched and retried."""
        try:
            subprocess.Popen([sys.executable, DAEMON_PATH],
                             start_new_session=True,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError as exc:
            self.aviso(N_("Could not start the service: {detail}"), {"detail": exc}, "error")
            return
        self.aviso(N_("Starting the service…"))
        # the wait blocks the loop: it's drawn now so the notice shows
        if self.screen is not None:
            self.dibujar(self.screen, self.vista())
        for _ in range(20):
            time.sleep(0.5)
            if self.cliente.connect():
                self.daemon_caido = False
                self.refrescar()
                self.aviso(N_("Service ready"))
                return
        self.aviso(N_("The service did not start."), kind="error")

    def toggle_stream(self):
        if self.daemon_caido:
            self.arrancar_daemon()
            return
        if self.status.get("state") == "on":
            r = self.cliente.ask({"cmd": "stop"})
            if r:
                self.aviso(N_("Streaming stopped"))
            else:
                self.aviso(N_("Could not stop the stream."), kind="error")
        else:
            r = self.cliente.ask({"cmd": "start"})
            if r and r.get("ok"):
                self.aviso(N_("Streaming started"))
            elif r and r.get("error_code") in menu.ERRORS:
                self.aviso(menu.ERRORS[r["error_code"]],
                           {"port": self.status.get("port", "")}, "error")
            elif r:
                self.aviso(N_("Error: {detail}"), {"detail": r.get("error", "?")}, "error")
            else:
                self.arrancar_daemon()
                return
        self.refrescar()

    def enviar(self, valores):
        """Saves several settings at once: the daemon restarts the encoder once."""
        r = self.cliente.ask({"cmd": "set", "values": valores})
        if r is None:
            self.daemon_caido = True
            self.aviso(menu.ERRORS["daemon_down"], kind="error")
            return
        if r.get("ok"):
            self.aviso(N_("Saved"))
        else:
            self.aviso(N_("Could not save the change: {detail}"),
                       {"detail": r.get("error", "")}, "error")
        self.refrescar()

    def aviso(self, msgid, args=None, kind="info"):
        self.aviso_actual = (msgid, args or {}, kind)
        self.aviso_hasta = time.time() + 2.5

    # ------------------------------------------------------------ drawing
    def fuente(self, bold, size):
        clave = (bold, size)
        if clave not in self.fuentes:
            try:
                self.fuentes[clave] = pygame.font.Font(
                    FUENTE_NEGRITA if bold else FUENTE_NORMAL, size)
            except (OSError, pygame.error):
                self.fuentes[clave] = pygame.font.Font(None, size)
        return self.fuentes[clave]

    def medir(self, text, size, bold=False):
        """The real width of a text: layout uses it to fit the translations."""
        return self.fuente(bold, size).size(text)[0]

    def texto_diag(self):
        e = self.status
        return self.tr("frames {frames} · dup {dup} · drop {drop} · restarts {restarts} · "
                       "uptime {uptime} s · gamepads {pads} · last: {last}").format(
            frames=e.get("frame", 0), dup=e.get("dup_frames", 0),
            drop=e.get("drop_frames", 0), restarts=e.get("encoder_restarts", 0),
            uptime=e.get("uptime_s", 0), pads=self.mandos,
            last=self.ultimo_mando or "-")

    def vista(self):
        aviso = self.aviso_actual if time.time() < self.aviso_hasta else None
        return self.nav.view(self.status, self.clients, self.tr,
                             system_lang=self.system_lang, notice=aviso,
                             diag_text=self.texto_diag() if self.nav.diag else None)

    def dibujar(self, screen, vista):
        if REPAINTS:
            # opt-in: the latency bench counts the repaints with this (the
            # hash of fb0 only sees the visible ones)
            try:
                with open(REPAINTS, "a") as fh:
                    fh.write("%f\n" % time.time())
            except OSError:
                pass
        for op in layout.build(vista, self.medir):
            if op["kind"] == "rect":
                caja = pygame.Rect(op["x"], op["y"], op["w"], op["h"])
                ancho = 0 if op.get("fill") else op.get("width", 2)
                pygame.draw.rect(screen, op["color"], caja, ancho,
                                 border_radius=op.get("radius", 0))
            elif op["kind"] == "text":
                fuente = self.fuente(op.get("bold", False), op.get("size", 18))
                screen.blit(fuente.render(op["text"], True, op["color"]), (op["x"], op["y"]))
        pygame.display.flip()

    # ------------------------------------------------------------- loop
    def volcar_evento(self, event, accion):
        """Writes the event to the diagnostics log (if there is one)."""
        if not self.log_eventos:
            return
        try:
            with open(self.log_eventos, "a") as f:
                f.write("%s type=%d boton=%s valor=%r hat=%s eje=%s accion=%s\n" % (
                    time.strftime("%H:%M:%S"), event.type,
                    getattr(event, "button", "-"), getattr(event, "value", "-"),
                    getattr(event, "hat", "-"), getattr(event, "axis", "-"),
                    accion))
        except OSError:
            pass

    def acciones(self, event):
        # in pygame 2 the button event doesn't carry 'value' and the D-pad one
        # carries it as a tuple (x, y): that's why the missing value is None and not 0
        valor = getattr(event, "value", None)
        boton = getattr(event, "button", 0)
        hat = getattr(event, "hat", 0)
        eje = getattr(event, "axis", 0)
        descripcion = inputmap.describe_event(event.type, boton, valor, hat, eje, self.tr)
        if descripcion:
            self.ultimo_mando = descripcion
        swap = bool(self.status.get("swap_ab"))
        nombre = uiactions.accion_de(inputmap.map_event(event.type, boton, valor, hat, swap))
        self.volcar_evento(event, nombre or "-")
        if nombre is None:
            return
        for efecto in self.nav.handle(nombre, self.status, self.clients):
            self.ejecutar(efecto)

    def ejecutar(self, efecto):
        tipo = efecto[0]
        if tipo == "toggle":
            self.toggle_stream()
        elif tipo == "quit":
            self.running = False
        elif tipo == "set":
            self.enviar(efecto[1])
        elif tipo == "notice":
            self.aviso(efecto[1], efecto[2], efecto[3] if len(efecto) > 3 else "info")

    def run(self):
        pygame.init()
        try:
            screen = pygame.display.set_mode((layout.ANCHO, layout.ALTO))
        except pygame.error as exc:
            sys.stderr.write("screenstream: no se pudo abrir la pantalla: %s\n" % exc)
            return 1
        self.screen = screen
        pygame.joystick.init()
        # the Joysticks have to be kept: if they're destroyed, pygame closes the
        # gamepad and no button arrives (see inputmap.Mandos)
        self.joysticks = inputmap.Mandos(pygame.joystick.Joystick)
        self.mandos = pygame.joystick.get_count()
        for i in range(self.mandos):
            try:
                self.joysticks.abrir(i)
            except pygame.error:
                pass
        if self.log_eventos:
            with open(self.log_eventos, "a") as f:
                f.write("arranque: mandos=%d pygame=%s driver=%s idioma=%s\n" % (
                    self.mandos, pygame.version.ver, pygame.display.get_driver(),
                    self.tr.lang))

        self.refrescar()
        ultimo_poll = 0.0
        ultima_vista = None

        while self.running:
            ahora = time.time()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                    continue
                if event.type == pygame.JOYDEVICEADDED:
                    # the gamepad was enumerated late (or reconnected):
                    # without this the UI goes silent without warning
                    # pygame 2.x uses device_index; some use device_id
                    indice = getattr(event, "device_index", None)
                    if indice is None:
                        indice = getattr(event, "device_id", None)
                    if indice is not None:
                        try:
                            self.joysticks.abrir(indice)
                        except pygame.error:
                            pass
                    self.mandos = pygame.joystick.get_count()
                    self.aviso(N_("Gamepad connected"))
                    continue
                self.acciones(event)

            if ahora - ultimo_poll > POLL:
                ultimo_poll = ahora
                self.refrescar()

            # it only redraws if what's seen changed: the panel maps fb0 and
            # draws with the GPU (it doesn't write() it), so the cost is the
            # redraw itself: 1.2 MB of pixels, ~10 ms of CPU. Measured on the
            # console (2026-11-29): 1.4 repaints per second with the stream
            # on, 0 with it off, and 1.7 % of a core in total.
            vista = self.vista()
            if vista != ultima_vista:
                self.dibujar(screen, vista)
                ultima_vista = vista
            pygame.time.wait(40)

        self.cliente.close()
        pygame.quit()
        return 0


if __name__ == "__main__":
    try:
        sys.exit(App().run())
    except KeyboardInterrupt:
        sys.exit(0)
