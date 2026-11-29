"""Tests del ciclo de vida del daemon.

Se comprueba lo que el panel le promete al usuario: que lo que dice
coincide con lo que hace. Un panel que dice 'apagado' mientras se emite es
el peor fallo posible de este programa.

El encoder de ffmpeg se sustituye por un proceso falso: en el PC de
desarrollo no hay ni fbdev ni ffmpeg como conviene.
"""

import os
import subprocess
import threading
import time

import pytest

import screencastd


class FakeProc:
    """Proceso falso que hace de ffmpeg.

    wait() se queda bloqueado como un proceso de verdad: si devolviera
    enseguida, el supervisor creeria que el encoder se ha muerto solo.
    """

    def __init__(self, cmd=None, muere_solo=False, **kwargs):
        self.cmd = cmd
        self.pid = 987654
        self._vivo = not muere_solo
        self._event = threading.Event()
        if muere_solo:
            self._event.set()

    def poll(self):
        return None if self._vivo else 0

    def wait(self, timeout=None):
        self._event.wait(timeout if timeout is not None else 3600)
        return 0

    def terminate(self):
        self._vivo = False
        self._event.set()

    def kill(self):
        self._vivo = False
        self._event.set()


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    monkeypatch.setattr(screencastd, "BACKOFF", (0.2, 0.4))
    d = screencastd.Daemon(
        config_path=str(tmp_path / "config.json"),
        sock_path=str(tmp_path / "s.sock"),
        progress_path=str(tmp_path / "progress.txt"),
        discover_port=0,
        console_ip="192.168.100.212",
    )
    d.arrancados = []
    d.mueren_solo = False

    def fake_popen(cmd, **kwargs):
        proc = FakeProc(cmd, muere_solo=d.mueren_solo)
        proc.kwargs = kwargs
        d.arrancados.append(proc)
        return proc

    monkeypatch.setattr(screencastd.subprocess, "Popen", fake_popen)
    # estas dos comprobaciones no son lo que se prueba aqui
    monkeypatch.setattr(screencastd, "port_in_use", lambda port: False)
    # the tests must never touch the Wi-Fi of the PC that runs them: without an
    # interface by default (the `wifi` fixture fakes one)
    monkeypatch.setattr(screencastd.sswifi, "wireless_iface", lambda *a, **k: None)
    monkeypatch.setattr(screencastd, "encoder_pids", lambda proc_root="/proc": [])
    d.cfg = dict(d.cfg, target="192.168.100.215")
    return d


# --- C1: un cambio de parametro no debe encender un stream apagado ----------
def test_un_set_no_arranca_un_stream_que_estaba_apagado(daemon):
    daemon.set("fps", 24)
    assert daemon.arrancados == [], "un set arranco el encoder con el stream apagado"
    assert daemon.status()["state"] != "on"


def test_un_set_siendo_el_stream_on_lo_reinicia(daemon):
    daemon.start()
    daemon.set("gop", 12)
    assert len(daemon.arrancados) == 2, "cambiar un parametro con el stream on debe reiniciarlo"


# --- C2: el backoff del supervisor no puede pisar un stop del usuario -------
def test_el_supervisor_no_rearranca_despues_de_un_stop(daemon, monkeypatch):
    # el encoder muere solo -> el supervisor entra en el backoff
    daemon.mueren_solo = True
    daemon.start()
    time.sleep(0.1)
    daemon.stop()
    time.sleep(0.8)
    assert len(daemon.arrancados) == 1, "el supervisor arranco el encoder tras un stop"


# --- C3: tras apagar el daemon no puede quedar un encoder huerfano ---------
def test_arrancar_despues_de_apagar_el_daemon_falla(daemon):
    daemon.shutdown()
    r = daemon.start()
    assert r["ok"] is False
    assert daemon.arrancados == []


def test_shutdown_mata_el_encoder(daemon):
    daemon.start()
    proc = daemon.arrancados[0]
    daemon.shutdown()
    assert proc.poll() is not None, "quedo un encoder vivo tras apagar el daemon"


# --- el daemon tiene que ser singleton -------------------------------------
def test_el_lock_rechaza_un_segundo_daemon(tmp_path):
    lock = str(tmp_path / "daemon.pid")
    assert screencastd.acquire_lock(lock) is True
    assert screencastd.acquire_lock(lock) is False


# --- I1: el descubrimiento no puede bloquear el daemon ----------------------
def test_el_descubrimiento_no_bloquea_el_daemon(daemon, monkeypatch):
    """Un anuncio no puede dejar el daemon sin responder (el panel se
    desconectaba y decia 'el daemon no responde')."""
    lento = {"n": 0}

    def restart_lento():
        lento["n"] += 1
        time.sleep(1.0)

    monkeypatch.setattr(daemon, "restart", restart_lento)
    daemon.cfg = dict(daemon.cfg, target="")
    daemon._anunciar("192.168.100.99")

    t0 = time.time()
    daemon.status()
    elapsed = time.time() - t0
    assert elapsed < 0.5, "el daemon tardo %.2fs en responder" % elapsed


# --- I3: no puede haber dos encoders ---------------------------------------
def test_detecta_un_encoder_ajeno(tmp_path):
    """Se buscan procesos con ffmpeg leyendo fbdev, no el puerto (en UDP
    el puerto no se abre en local)."""
    raiz = tmp_path / "proc"
    (raiz / "1234").mkdir(parents=True)
    (raiz / "1234" / "cmdline").write_bytes(
        b"/usr/bin/ffmpeg\x00-hide_banner\x00-f\x00fbdev\x00-i\x00/dev/fb0\x00"
        b"-f\x00mpegts\x00udp://10.0.0.5:8008\x00")
    (raiz / "5678").mkdir()
    (raiz / "5678" / "cmdline").write_bytes(b"/usr/bin/bash\x00-c\x00otro\x00")
    pids = screencastd.encoder_pids(str(raiz))
    assert pids == ["1234"], pids


def test_no_detecta_encoders_si_no_hay_ninguno(tmp_path):
    raiz = tmp_path / "proc"
    raiz.mkdir()
    assert screencastd.encoder_pids(str(raiz)) == []


def test_el_daemon_no_arranca_si_hay_otro_encoder(daemon, monkeypatch, tmp_path):
    raiz = tmp_path / "proc2"
    (raiz / "999").mkdir(parents=True)
    (raiz / "999" / "cmdline").write_bytes(
        b"/usr/bin/ffmpeg\x00-f\x00fbdev\x00-framerate\x0030\x00")
    monkeypatch.setattr(screencastd, "encoder_pids", lambda p=None: ["999"])
    r = daemon.start()
    assert r["ok"] is False
    assert "otro encoder" in r["error"], r
    assert daemon.arrancados == []


# --- I9: el daemon escribe la URL para el usuario --------------------------
def test_el_daemon_escribe_la_url(tmp_path, daemon):
    daemon.url_path = str(tmp_path / "url.txt")
    daemon._escribir_url()
    with open(daemon.url_path) as fh:
        contenido = fh.read()
    assert "udp://@:8008" in contenido


def test_la_url_refleja_el_modo_http(daemon):
    daemon.cfg = dict(daemon.cfg, mode="http")
    assert daemon.vlc_url() == "http://192.168.100.212:8008/stream.ts"


# --- I2: subscribe tiene que empujar el estado, no ser un adorno ----------
def test_subscribe_recibe_el_estado_al_cambiar(daemon):
    """Un cliente suscrito recibe el estado cuando este cambia."""
    import socket as _socket
    a, b = _socket.socketpair()
    a.settimeout(3)
    daemon._suscribir(a)
    daemon._notificar()
    buf = b""
    while b"\n" not in buf:
        dato = b.recv(4096)
        if not dato:
            break
        buf += dato
    assert b"\n" in buf, "suscriptor no recibio nada"
    import json
    evento = json.loads(buf.decode().strip())
    assert evento["event"] == "status"
    assert "state" in evento["data"]


def test_subscribe_manda_el_estado_solo_si_cambia(daemon):
    import socket as _socket
    a, b = _socket.socketpair()
    b.settimeout(1)
    daemon._suscribir(a)
    primero = b.recv(4096)       # el aviso inicial
    assert primero
    daemon._notificar()          # segunda vez, sin cambios
    try:
        b.recv(4096)
        segunda = True
    except OSError:
        segunda = False
    assert not segunda, "se envio el estado sin que cambiara"


def test_unsuscribir_saca_el_cliente(daemon):
    import socket as _socket
    a, b = _socket.socketpair()
    daemon._suscribir(a)
    assert len(daemon._subscribers) == 1
    daemon._desuscribir(a)
    assert len(daemon._subscribers) == 0


# --- varios valores de una vez: un solo reinicio -----------------------------
# El preset de calidad cambia fps y gop juntos. Con dos set seguidos, el
# encoder se reiniciaba dos veces (dos cortes en la TV).


def test_set_de_varios_valores_reinicia_una_sola_vez(daemon):
    daemon.start()
    r = daemon.set_many({"fps": 24, "gop": 10})
    assert r["ok"]
    assert len(daemon.arrancados) == 2, "dos claves cambiadas, un solo reinicio"
    assert daemon.status()["fps"] == 24
    assert daemon.status()["gop"] == 10


def test_set_de_varios_valores_es_todo_o_nada(daemon):
    r = daemon.set_many({"fps": 24, "gop": 999})
    assert not r["ok"]
    assert daemon.status()["fps"] == 30, "un valor invalido no deja la config a medias"


def test_poner_el_mismo_valor_no_reinicia(daemon):
    daemon.start()
    daemon.set("fps", daemon.status()["fps"])
    assert len(daemon.arrancados) == 1, "elegir el valor que ya habia no corta la TV"


def test_cambiar_el_idioma_no_reinicia_el_encoder(daemon):
    daemon.start()
    r = daemon.set("language", "fr")
    assert r["ok"]
    assert len(daemon.arrancados) == 1
    assert daemon.status()["language"] == "fr"


def test_el_socket_acepta_set_con_values(daemon):
    r = daemon._dispatch({"cmd": "set", "values": {"fps": 20, "gop": 10}})
    assert r["ok"]
    assert daemon.status()["fps"] == 20


def test_set_con_values_que_no_es_un_objeto_falla(daemon):
    r = daemon._dispatch({"cmd": "set", "values": [1, 2]})
    assert not r["ok"]


# --- el panel traduce los errores por codigo ---------------------------------


def test_sin_destino_udp_da_un_codigo_de_error(daemon):
    daemon.cfg = dict(daemon.cfg, target="")
    daemon.start()
    assert daemon.status()["error_code"] == "no_target"


def test_puerto_ocupado_da_un_codigo_de_error(daemon, monkeypatch):
    monkeypatch.setattr(screencastd, "port_in_use", lambda port: True)
    daemon.start()
    assert daemon.status()["error_code"] == "port_busy"


def test_al_arrancar_bien_se_borra_el_codigo_de_error(daemon):
    daemon.cfg = dict(daemon.cfg, target="")
    daemon.start()
    daemon.cfg = dict(daemon.cfg, target="192.168.100.215")
    daemon.start()
    assert daemon.status()["error_code"] is None


# --- an error is cleared when the user fixes its cause ---------------------------
# Typical first run: A without a destination -> "there's no destination", the user
# chooses one in Settings... and the panel kept saying "Error, there's no destination".


def test_elegir_destino_borra_el_error_sin_destino(daemon):
    daemon.cfg = dict(daemon.cfg, target="")
    daemon.start()
    assert daemon.status()["error_code"] == "no_target"
    daemon.set("target", "10.0.0.9")
    st = daemon.status()
    assert st["state"] == "off"
    assert st["error_code"] is None and st["last_error"] is None
    assert daemon.arrancados == [], "fixing the cause doesn't turn on a stream the user didn't start"


def test_cambiar_el_puerto_borra_el_error_de_puerto_ocupado(daemon, monkeypatch):
    monkeypatch.setattr(screencastd, "port_in_use", lambda port: True)
    daemon.start()
    daemon.set("port", 8010)
    assert daemon.status()["error_code"] is None


def test_un_cambio_que_no_toca_el_flujo_no_borra_el_error(daemon):
    daemon.cfg = dict(daemon.cfg, target="")
    daemon.start()
    daemon.set("language", "fr")
    assert daemon.status()["error_code"] == "no_target"


def test_el_error_de_puerto_dice_el_puerto_que_fallo(daemon, monkeypatch):
    monkeypatch.setattr(screencastd, "port_in_use", lambda port: True)
    daemon.start()
    assert daemon.status()["error_args"] == {"port": 8008}


# --- RTP mode ------------------------------------------------------------------


def test_rtp_sin_destino_da_no_target(daemon):
    daemon.cfg = dict(daemon.cfg, mode="rtp", target="")
    daemon.start()
    assert daemon.status()["error_code"] == "no_target"


def test_rtp_escribe_el_sdp_junto_a_la_config(daemon, tmp_path):
    daemon.cfg = dict(daemon.cfg, mode="rtp")
    daemon.start()
    cmd = daemon.arrancados[-1].cmd
    assert cmd[cmd.index("-sdp_file") + 1] == str(tmp_path / "stream.sdp")


def test_la_url_rtp_es_el_sdp_de_la_carpeta_compartida(daemon):
    daemon.cfg = dict(daemon.cfg, mode="rtp")
    assert daemon.vlc_url() == "smb://192.168.100.212/share/screenstream/stream.sdp"


# --- Wi-Fi without power save while streaming -----------------------------------------


@pytest.fixture
def wifi(monkeypatch):
    estado = {"iface": "wlan0", "ps": True, "llamadas": []}
    monkeypatch.setattr(screencastd.sswifi, "wireless_iface", lambda *a, **k: estado["iface"])
    monkeypatch.setattr(screencastd.sswifi, "get_power_save",
                        lambda iface, *a, **k: estado["ps"])

    def set_ps(iface, on, *a, **k):
        estado["llamadas"].append((iface, on))
        estado["ps"] = on
        return True
    monkeypatch.setattr(screencastd.sswifi, "set_power_save", set_ps)
    return estado


@pytest.fixture
def daemon_ps(daemon, wifi):
    """Daemon with the option enabled (by default it's off: see test_sscfg)."""
    daemon.cfg = dict(daemon.cfg, wifi_powersave_off=True)
    return daemon


def test_al_emitir_se_quita_el_ahorro_y_al_parar_se_restaura(daemon_ps, wifi):
    daemon = daemon_ps
    daemon.start()
    assert wifi["ps"] is False
    daemon.stop()
    assert wifi["ps"] is True
    assert wifi["llamadas"] == [("wlan0", False), ("wlan0", True)]


def test_si_ya_estaba_quitado_no_se_toca(daemon_ps, wifi):
    daemon = daemon_ps
    wifi["ps"] = False
    daemon.start()
    daemon.stop()
    assert wifi["llamadas"] == []


def test_sin_wifi_el_stream_arranca_igual(daemon_ps, wifi):
    daemon = daemon_ps
    wifi["iface"] = None
    assert daemon.start()["ok"]
    assert wifi["llamadas"] == []


def test_al_apagar_el_daemon_se_restaura(daemon_ps, wifi):
    daemon = daemon_ps
    daemon.start()
    daemon.shutdown()
    assert wifi["ps"] is True


def test_reiniciar_deja_el_ahorro_quitado(daemon_ps, wifi):
    daemon = daemon_ps
    daemon.start()
    daemon.set("fps", 24)
    assert wifi["ps"] is False
    daemon.stop()
    assert wifi["ps"] is True


def test_se_puede_dejar_el_ahorro_como_esta(daemon, wifi):
    daemon.cfg = dict(daemon.cfg, wifi_powersave_off=False)
    daemon.start()
    assert wifi["llamadas"] == []


# --- encoder priority -----------------------------------------------------------


def test_el_encoder_arranca_con_la_prioridad_pedida(daemon, monkeypatch):
    aplicados = []
    monkeypatch.setattr(screencastd.os, "nice", lambda n: aplicados.append(n))
    daemon.cfg = dict(daemon.cfg, encoder_nice=-5)
    daemon.start()
    preexec = daemon.arrancados[-1].kwargs.get("preexec_fn")
    assert preexec is not None
    preexec()                      # what the child runs before exec'ing ffmpeg
    assert aplicados == [-5]
    assert daemon.arrancados[-1].kwargs.get("start_new_session") is True


def test_con_prioridad_normal_no_se_toca(daemon):
    daemon.cfg = dict(daemon.cfg, encoder_nice=0)
    daemon.start()
    assert daemon.arrancados[-1].kwargs.get("preexec_fn") is None


def test_por_defecto_no_se_toca_el_wifi(daemon, wifi):
    daemon.start()
    daemon.stop()
    assert wifi["llamadas"] == []


# --- the supervisor's backoff ----------------------------------------------------
# In HTTP/TCP ffmpeg exits every time a player disconnects. With
# `delay = BACKOFF[min(delay, ...)]` (it mixed position and value) the waits came
# out 1, 4, 30, 30, 30 s and never went back down: reopening VLC meant waiting 30 s.


def test_la_espera_crece_por_posicion():
    esperas, i = [], 0
    for _ in range(6):
        espera, i = screencastd.siguiente_espera(i, duracion=0.5)
        esperas.append(espera)
    assert esperas == [1, 2, 4, 8, 30, 30]


def test_tras_una_tanda_que_fue_bien_la_espera_vuelve_al_principio():
    # a player watched it for minutes and left: the next one shouldn't wait 30 s
    espera, i = screencastd.siguiente_espera(4, duracion=120)
    assert espera == 1 and i == 1


def test_leer_la_pantalla_sin_emitir_no_es_un_encoder(tmp_path):
    # a capture of the screen to a pipe or a file (a screenshot, the meter's
    # reference) doesn't compete for the destination: it used to block the daemon's relaunches
    raiz = tmp_path / "proc"
    for pid, cmd in (("100", b"ffmpeg\x00-f\x00fbdev\x00-i\x00/dev/fb0\x00-f\x00rawvideo\x00pipe:1\x00"),
                     ("200", b"ffmpeg\x00-f\x00fbdev\x00-i\x00/dev/fb0\x00-frames:v\x001\x00/tmp/x.png\x00"),
                     ("300", b"ffmpeg\x00-f\x00fbdev\x00-i\x00/dev/fb0\x00-listen\x001\x00"
                             b"-f\x00mpegts\x00http://0.0.0.0:8008/stream.ts\x00"),
                     ("400", b"ffmpeg\x00-f\x00fbdev\x00-i\x00/dev/fb0\x00-f\x00rtp\x00rtp://10.0.0.5:8008\x00")):
        (raiz / pid).mkdir(parents=True)
        (raiz / pid / "cmdline").write_bytes(cmd)
    assert screencastd.encoder_pids(str(raiz)) == ["300", "400"]


def test_el_estado_dice_si_va_el_audio(daemon):
    # the panel needs it to show the Audio row (and the help, the right mpv line)
    assert daemon.status()["audio"] is False
    assert daemon.set_many({"audio": True})["ok"]
    assert daemon.status()["audio"] is True
