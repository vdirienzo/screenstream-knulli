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
import sys
import time

os.environ.setdefault("SDL_NOMOUSE", "1")

import pygame  # noqa: E402  (despues de SDL_NOMOUSE)

import inputmap  # noqa: E402
import layout  # noqa: E402

SOCK_PATH = "/var/run/screenstream.sock"
FUENTE_NEGRITA = "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"
FUENTE_NORMAL = "/usr/share/fonts/dejavu/DejaVuSans.ttf"
POLL = 0.4
MARGEN = 24


class Cliente:
    """Cliente del socket de control del daemon."""

    def __init__(self, path=SOCK_PATH):
        self.path = path
        self.sock = None

    def connect(self):
        if self.sock is not None:
            return True
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(5)
            s.connect(self.path)
            self.sock = s
            return True
        except OSError:
            self.sock = None
            return False

    def ask(self, cmd):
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
            return json.loads(buf.decode("utf-8", "replace").strip())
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
        self.mensaje = None
        self.mensaje_hasta = 0.0
        self.ultimo_estado = None
        self.running = True
        self.fuentes = {}

    # ------------------------------------------------------------- daemon
    def refrescar(self):
        datos = self.cliente.ask({"cmd": "status"})
        if datos is None:
            self.status = {"state": "error", "mode": "udp", "port": 8008,
                           "console_ip": self.status.get("console_ip", ""),
                           "last_error": "el daemon no responde"}
        else:
            self.status = datos

    def toggle_stream(self):
        estado = self.status.get("state")
        if estado == "on":
            r = self.cliente.ask({"cmd": "stop"})
            self.aviso("STREAMING OFF" if r else "ERROR AL PARAR")
        else:
            r = self.cliente.ask({"cmd": "start"})
            if r and r.get("ok"):
                self.aviso("STREAMING ON")
            else:
                self.aviso("ERROR: " + (r or {}).get("error", "desconocido"))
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
        """El destino UDP: alterna entre la IP actual y los clientes que se
        han anunciado."""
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
        if r and not r.get("ok"):
            self.aviso("ERROR: " + str(r.get("error", "")))
        self.refrescar()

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
            estado["last_error"] = estado.get("last_error") or (
                "frames %s  dup %s  drop %s  reinicios %s  uptime %ss" % (
                    estado.get("frame", 0), estado.get("dup_frames", 0),
                    estado.get("drop_frames", 0), estado.get("encoder_restarts", 0),
                    estado.get("uptime_s", 0)))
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
                color = op.get("color", layout.TEXTO)
                if op.get("selected"):
                    color = layout.VERDE
                surface = fuente.render(op["text"], True, color)
                screen.blit(surface, (op["x"], op["y"]))
        if self.mensaje and time.time() < self.mensaje_hasta:
            fuente = self.fuente(FUENTE_NEGRITA, 26)
            surface = fuente.render(self.mensaje, True, layout.VERDE)
            screen.blit(surface, (MARGEN, 300))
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
        if accion == "a":
            self.toggle_stream()
        elif accion == "b":
            self.running = False
        elif accion == "start":
            self.ayuda = not self.ayuda
        elif accion == "select":
            self.diagnostico = not self.diagnostico
        elif accion in ("up", "down"):
            self.mover(-1 if accion == "up" else 1)
        elif accion in ("left", "right"):
            self.cambiar(-1 if accion == "left" else 1)
        elif accion in ("l1", "r1"):
            self.cambiar(-1 if accion == "l1" else 1)
        elif accion == "x":
            self.cambiar_destino(1)
        elif accion == "y":
            self.cambiar(1)

    def run(self):
        pygame.init()
        pygame.display.set_mode((layout.ANCHO, layout.ALTO))
        pygame.joystick.init()
        for i in range(pygame.joystick.get_count()):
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
                     self.seleccion, self.ayuda, self.diagnostico, self.mensaje)
            if firma != ultimo_dibujo:
                self.dibujar(pygame.display.get_surface())
                ultimo_dibujo = firma
            pygame.time.wait(40)

        self.cliente.close()
        pygame.quit()


if __name__ == "__main__":
    try:
        App().run()
    except KeyboardInterrupt:
        sys.exit(0)
