"""Tests of the panel app (ui.py) without pygame and without a daemon.

ui.py imports pygame, which isn't on the development PC: a fake module is put
in its place. The daemon is replaced by a client that writes down what it's
asked. What's tested here is the wiring: button -> menu -> request to the daemon.
"""

import importlib
import os
import sys
import types

import pytest

import inputmap


class FakeCliente:
    def __init__(self, status):
        self.status = dict(status)
        self.pedidos = []
        self.vivo = True

    def ask(self, cmd):
        self.pedidos.append(cmd)
        if not self.vivo:
            return None
        if cmd["cmd"] == "status":
            return dict(self.status)
        if cmd["cmd"] == "clients":
            return {"clients": [], "url": ""}
        if cmd["cmd"] == "set":
            self.status.update(cmd["values"])
            return {"ok": True}
        return {"ok": True}

    def connect(self):
        return self.vivo

    def close(self):
        pass


@pytest.fixture
def app(monkeypatch, tmp_path):
    falso = types.ModuleType("pygame")
    falso.error = type("error", (Exception,), {})
    falso.QUIT, falso.JOYDEVICEADDED = 256, inputmap.JOY_DEVICE_ADDED
    monkeypatch.setitem(sys.modules, "pygame", falso)
    monkeypatch.delitem(sys.modules, "ui", raising=False)
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    ui = importlib.import_module("ui")
    monkeypatch.setattr(ui.i18n, "SYSTEM_CONF", (str(tmp_path / "no.conf"),))
    a = ui.App()
    a.cliente = FakeCliente({"state": "off", "mode": "udp", "target": "192.168.100.215",
                             "port": 8008, "fps": 30, "gop": 15, "language": "auto",
                             "console_ip": "192.168.100.212"})
    a.refrescar()
    return a


def _pulsar(app, *botones):
    codigos = {v: k for k, v in inputmap.BUTTONS.items()}
    cruceta = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}
    for boton in botones:
        if boton in cruceta:
            evento = types.SimpleNamespace(type=inputmap.JOY_HAT_MOTION, hat=0,
                                           value=cruceta[boton])
        else:
            # pygame 2: the button event has no 'value'
            evento = types.SimpleNamespace(type=inputmap.JOY_BUTTON_DOWN,
                                           button=codigos[boton])
        app.acciones(evento)


def test_el_panel_no_abre_el_dispositivo_de_audio(monkeypatch):
    # pygame.init() opens the audio device (PipeWire on the console) and the
    # panel never plays a sound: it costed ~5 % of a core (measured on the
    # console, 2026-11-29: 6.7 % with the device, 1.7 % without)
    monkeypatch.setitem(sys.modules, "pygame", types.ModuleType("pygame"))
    monkeypatch.delitem(sys.modules, "ui", raising=False)
    monkeypatch.delenv("SDL_AUDIODRIVER", raising=False)
    importlib.import_module("ui")
    assert os.environ["SDL_AUDIODRIVER"] == "dummy"


def test_a_en_el_inicio_enciende_el_stream(app):
    _pulsar(app, "a")
    assert {"cmd": "start"} in app.cliente.pedidos


def test_b_en_el_inicio_sale(app):
    _pulsar(app, "b")
    assert not app.running


def test_la_calidad_se_guarda_en_un_solo_pedido(app):
    _pulsar(app, "start", "down", "down", "a", "down", "a")
    sets = [p for p in app.cliente.pedidos if p["cmd"] == "set"]
    assert sets == [{"cmd": "set", "values": {"fps": 24, "gop": 12}}]
    assert app.vista()["message"]["text"] == "Saved"


def test_moverse_por_los_menus_no_guarda_nada(app):
    _pulsar(app, "start", "down", "down", "up", "a", "down", "b", "b")
    assert not [p for p in app.cliente.pedidos if p["cmd"] == "set"]


def test_el_idioma_elegido_cambia_el_traductor(app):
    _pulsar(app, "down", "down", "a")    # Language (in the main menu)
    _pulsar(app, "down", "down", "down", "down", "a")    # Français
    assert app.tr.lang == "fr"


def test_si_el_daemon_no_responde_se_avisa(app):
    app.cliente.vivo = False
    app.refrescar()
    assert app.vista()["message"]["text"] == "The ScreenStream service is not responding."


def test_el_diagnostico_muestra_la_ultima_pulsacion(app):
    _pulsar(app, "y", "up")
    vista = app.vista()
    assert "D-pad up" in vista["diag"]


def test_un_error_de_validacion_sale_como_error(app):
    app.status = dict(app.status, port=1)
    app.cliente.status["port"] = 1
    _pulsar(app, "start", "up", "a", "a", "down", "a")   # Advanced > Port: 00001 -> 00000
    assert app.vista()["message"]["kind"] == "error"
