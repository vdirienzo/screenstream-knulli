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

import pygame  # noqa: E402  (despues de SDL_NOMOUSE)

import inputmap  # noqa: E402
import ipedit  # noqa: E402
import layout  # noqa: E402
import uiactions  # noqa: E402

SOCK_PATH = "/var/run/screenstream.sock"
DAEMON_PATH = "/userdata/screenstream/screencastd.py"
FUENTE_NEGRITA = "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"
FUENTE_NORMAL = "/usr/share/fonts/dejavu/DejaVuSans.ttf"
POLL = 0.4
MARGEN = 24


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
        self.seleccion = "mode"
        self.ayuda = False
        self.diagnostico = False
        self.editor = None
        self.mensaje = None
        self.mensaje_hasta = 0.0
        self.ultimo_estado = None
        self.running = True
        self.fuentes = {}
        self.mandos = 0
        self.daemon_caido = False

    # ------------------------------------------------------------- daemon
    def refrescar(self):
        datos = self.cliente.ask({"cmd": "status"})
        if datos is None:
            # no se pisa el estado entero: se perderia el resto de campos
            self.status = dict(self.status, state="error",
                               last_error="el daemon no responde")
            self.daemon_caido = True
        else:
            self.status = datos
            self.daemon_caido = False

    def arrancar_daemon(self):
        """El daemon no esta: se lanza y se reintenta."""
        try:
            subprocess.Popen([sys.executable, DAEMON_PATH],
                             start_new_session=True,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError as exc:
            self.aviso("NO SE PUDO ARRANCAR: " + str(exc))
            return
        self.aviso("ARRANCANDO EL DAEMON...")
        for _ in range(20):
            time.sleep(0.5)
            if self.cliente.connect():
                self.daemon_caido = False
                self.refrescar()
                self.aviso("DAEMON LISTO")
                return
        self.aviso("EL DAEMON NO ARRANCA")

    def toggle_stream(self):
        if self.daemon_caido:
            self.arrancar_daemon()
            return
        estado = self.status.get("state")
        if estado == "on":
            r = self.cliente.ask({"cmd": "stop"})
            self.aviso("STREAMING OFF" if r else "ERROR AL PARAR")
        else:
            r = self.cliente.ask({"cmd": "start"})
            if r and r.get("ok"):
                self.aviso("STREAMING ON")
            elif r:
                self.aviso("ERROR: " + str(r.get("error", "desconocido")))
            else:
                self.arrancar_daemon()
                return
        self.refrescar()

    def aviso(self, texto):
        self.mensaje = texto
        self.mensaje_hasta = time.time() + 2.0

    # ---------------------------------------------------------- controles
    def campos(self):
        return list(layout.FIELDS)

    def mover(self, delta):
        campos = self.campos()
        try:
            i = campos.index(self.seleccion)
        except ValueError:
            i = 0
        self.seleccion = campos[(i + delta) % len(campos)]

    def cambiar(self, delta):
        clave = self.seleccion
        if clave == "mode":
            modos = ["udp", "http", "tcp"]
            actual = self.status.get("mode", "udp")
            i = modos.index(actual) if actual in modos else 0
            self.enviar(clave, modos[(i + delta) % len(modos)])
        elif clave == "port":
            self.enviar(clave, max(1, min(65535, int(self.status.get("port", 8008)) + delta)))
        elif clave == "fps":
            self.enviar(clave, max(5, min(60, int(self.status.get("fps", 30)) + delta)))
        elif clave == "gop":
            self.enviar(clave, max(1, min(60, int(self.status.get("gop", 6)) + delta)))
        elif clave == "target":
            self.cambiar_destino(delta)

    def cambiar_destino(self, delta):
        """Alterna entre la IP actual y los clientes que se han anunciado."""
        opciones = []
        actual = self.status.get("target")
        if actual:
            opciones.append(actual)
        r = self.cliente.ask({"cmd": "clients"})
        if r:
            for c in r.get("clients", []):
                ip = c.get("ip")
                if ip and ip not in opciones:
                    opciones.append(ip)
        if not opciones:
            self.aviso("NO HAY CLIENTES ANUNCIADOS")
            return
        try:
            i = opciones.index(actual)
        except ValueError:
            i = 0
        self.enviar("target", opciones[(i + delta) % len(opciones)])

    def enviar(self, clave, valor):
        r = self.cliente.ask({"cmd": "set", "key": clave, "value": valor})
        if r is None:
            self.daemon_caido = True
            self.aviso("EL DAEMON NO RESPONDE")
            return
        if not r.get("ok"):
            self.aviso("ERROR: " + str(r.get("error", "")))
        self.refrescar()

    # ------------------------------------------------------- editor de IP
    def abrir_editor(self):
        ip = self.status.get("target") or "0.0.0.0"
        if ipedit.parse_ip(ip) is None:
            self.aviso("LA IP ACTUAL NO ES VALIDA")
            return
        self.editor = {"ip": ip, "index": 0}

    def editor_mover(self, delta):
        if self.editor is None:
            return
        self.editor["index"] = max(0, min(3, self.editor["index"] + delta))

    def editor_valor(self, delta):
        if self.editor is None:
            return
        self.editor["ip"] = ipedit.bump_octet(self.editor["ip"],
                                              self.editor["index"], delta)

    def editor_confirmar(self):
        if self.editor is None:
            return
        self.enviar("target", self.editor["ip"])
        self.editor = None

    def editor_cancelar(self):
        self.editor = None

    # ------------------------------------------------------------ dibujo
    def fuente(self, path, size):
        clave = (path, size)
        if clave not in self.fuentes:
            try:
                self.fuentes[clave] = pygame.font.Font(path, size)
            except (OSError, pygame.error):
                self.fuentes[clave] = pygame.font.Font(None, size)
        return self.fuentes[clave]

    def dibujar(self, screen):
        screen.fill(layout.FONDO)
        estado = dict(self.status)
        if self.diagnostico:
            extra = ("frames %s  dup %s  drop %s  reinicios %s  uptime %ss  "
                     "mandos %s" % (
                         estado.get("frame", 0), estado.get("dup_frames", 0),
                         estado.get("drop_frames", 0),
                         estado.get("encoder_restarts", 0),
                         estado.get("uptime_s", 0), self.mandos))
            estado["last_error"] = estado.get("last_error") or extra

        if self.editor is not None:
            ops = layout.build_editor_view(self.editor["ip"],
                                           self.editor["index"], estado)
        else:
            ops = layout.build_view(estado, self.seleccion, self.ayuda)

        for op in ops:
            kind = op.get("kind")
            if kind == "rect":
                if op.get("fill"):
                    pygame.draw.rect(screen, op["color"],
                                     pygame.Rect(op["x"], op["y"], op["w"], op["h"]))
                else:
                    pygame.draw.rect(screen, op["color"],
                                     pygame.Rect(op["x"], op["y"], op["w"], op["h"]),
                                     op.get("width", 2))
            elif kind == "text":
                fuente = self.fuente(FUENTE_NEGRITA if op.get("size", 18) >= 20
                                     else FUENTE_NORMAL, op.get("size", 18))
                color = layout.VERDE if op.get("selected") else op.get("color", layout.TEXTO)
                surface = fuente.render(op["text"], True, color)
                screen.blit(surface, (op["x"], op["y"]))

        if self.mensaje and time.time() < self.mensaje_hasta:
            fuente = self.fuente(FUENTE_NEGRITA, 26)
            surface = fuente.render(self.mensaje, True, layout.VERDE)
            screen.blit(surface, (MARGEN, 410))
        pygame.display.flip()

    # ------------------------------------------------------------- bucle
    def acciones(self, event):
        swap = bool(self.status.get("swap_ab"))
        accion = inputmap.map_event(event.type,
                                     getattr(event, "button", 0),
                                     getattr(event, "value", 0),
                                     getattr(event, "hat", 0),
                                     swap)
        if accion is None:
            return
        nombre = uiactions.accion_de(accion)
        if nombre is None:
            return

        if self.editor is not None:
            # en el editor: izquierda/derecha eligen octeto, arriba/abajo valen
            if nombre == "left":
                self.editor_mover(-1)
            elif nombre == "right":
                self.editor_mover(1)
            elif nombre in ("up", "plus"):
                self.editor_valor(1)
            elif nombre in ("down", "minus"):
                self.editor_valor(-1)
            elif nombre == "toggle":
                self.editor_confirmar()
            elif nombre == "quit":
                self.editor_cancelar()
            return

        if nombre == "toggle":
            self.toggle_stream()
        elif nombre == "quit":
            self.running = False
        elif nombre == "help":
            self.ayuda = not self.ayuda
        elif nombre == "diag":
            self.diagnostico = not self.diagnostico
        elif nombre == "edit_target":
            self.abrir_editor()
        elif nombre in ("prev", "next"):
            self.mover(-1 if nombre == "prev" else 1)
        elif nombre == "minus":
            self.cambiar(-1)
        elif nombre == "plus":
            self.cambiar(1)

    def run(self):
        pygame.init()
        try:
            screen = pygame.display.set_mode((layout.ANCHO, layout.ALTO))
        except pygame.error as exc:
            sys.stderr.write("screenstream: no se pudo abrir la pantalla: %s\n" % exc)
            return 1
        pygame.joystick.init()
        self.mandos = pygame.joystick.get_count()
        for i in range(self.mandos):
            pygame.joystick.Joystick(i).init()

        self.refrescar()
        ultimo_poll = 0.0
        ultimo_dibujo = None

        while self.running:
            ahora = time.time()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                    continue
                if event.type == pygame.JOYDEVICEADDED:
                    # el mando se ha enumerado tarde (o se ha reconectado):
                    # sin esto la UI se queda muda sin avisar
                    # pygame 2.x usa device_index; algunos usan device_id
                    indice = getattr(event, "device_index", None)
                    if indice is None:
                        indice = getattr(event, "device_id", None)
                    if indice is not None:
                        try:
                            pygame.joystick.Joystick(indice).init()
                        except pygame.error:
                            pass
                    self.mandos = pygame.joystick.get_count()
                    self.aviso("MANDO CONECTADO")
                    continue
                self.acciones(event)

            if ahora - ultimo_poll > POLL:
                ultimo_poll = ahora
                self.refrescar()

            # solo se redibuja si algo cambio: escribir 1,2 MB por frame en
            # fb0 son 37 MB/s y el encoder ya ocupa un nucleo
            firma = (self.status.get("state"), self.status.get("bitrate_kbps"),
                     self.status.get("fps_measured"), self.status.get("client"),
                     self.status.get("target"), self.status.get("port"),
                     self.status.get("gop"), self.status.get("fps"),
                     self.seleccion, self.ayuda, self.diagnostico, self.mensaje,
                     self.daemon_caido,
                     tuple(sorted(self.editor.items())) if self.editor else None)
            if firma != ultimo_dibujo:
                self.dibujar(screen)
                ultimo_dibujo = firma
            pygame.time.wait(40)

        self.cliente.close()
        pygame.quit()
        return 0


if __name__ == "__main__":
    try:
        sys.exit(App().run())
    except KeyboardInterrupt:
        sys.exit(0)
