"""Tests del protocolo del socket de control y del comando de ffmpeg."""

import os

import pytest

import screencastd
import ssproto


def test_parse_request_valido():
    assert ssproto.parse_request('{"cmd":"status"}\n') == {"cmd": "status"}


def test_parse_request_invalido():
    with pytest.raises(ssproto.ProtocolError):
        ssproto.parse_request("no json")
    with pytest.raises(ssproto.ProtocolError):
        ssproto.parse_request('{"no":"cmd"}\n')


def test_parse_request_acepta_espacios():
    assert ssproto.parse_request('  {"cmd":"status"}  \n') == {"cmd": "status"}


def test_parse_request_vacia():
    with pytest.raises(ssproto.ProtocolError):
        ssproto.parse_request("\n")


def test_format_response_termina_en_salto():
    assert ssproto.format_response({"ok": True}) == '{"ok": true}\n'


def test_format_response_escapa_las_saltos():
    out = ssproto.format_response({"error": "linea\nlinea"})
    assert "\n" not in out[:-1]
    assert out.endswith("\n")


def _cfg(**kw):
    base = {"mode": "udp", "target": "10.0.0.5", "port": 8008, "fps": 30,
            "gop": 6, "preset": "ultrafast"}
    base.update(kw)
    return base


def test_build_command_udp():
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert cmd[:2] == ["ffmpeg", "-hide_banner"]
    assert "udp://10.0.0.5:8008?pkt_size=1316&flush_packets=1" in cmd
    assert "-g" in cmd and cmd[cmd.index("-g") + 1] == "6"
    assert "/tmp/p.txt" in cmd


def test_build_command_http():
    cmd = screencastd.build_command(_cfg(mode="http"), "/tmp/p.txt")
    assert "http://0.0.0.0:8008/stream.ts" in cmd
    assert "-listen" in cmd


def test_build_command_tcp():
    cmd = screencastd.build_command(_cfg(mode="tcp"), "/tmp/p.txt")
    assert "tcp://0.0.0.0:8008?listen=1" in cmd


def test_build_command_repite_las_cabeceras():
    # sin repeat-headers un cliente UDP que entra tarde no decodifica
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert "-x264opts" in cmd
    assert cmd[cmd.index("-x264opts") + 1] == "repeat-headers"


def test_build_command_no_usa_el_filtro_realtime():
    # medido: quitarlo ahorra ~130 ms de latencia
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    filtro = cmd[cmd.index("-vf") + 1]
    assert "realtime" not in filtro
    assert "fps=30" in filtro


def test_build_command_es_una_lista_de_argumentos():
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert isinstance(cmd, list)
    assert all(isinstance(a, str) for a in cmd)


def test_el_lock_se_adquiere_si_el_fichero_no_existe(tmp_path):
    lock = tmp_path / "daemon.pid"
    assert screencastd.acquire_lock(str(lock)) is True
    assert lock.read_text().strip() == str(os.getpid())


def test_el_lock_se_rechaza_si_otro_proceso_lo_tiene(tmp_path):
    lock = tmp_path / "daemon.pid"
    # el PID 1 (init) siempre esta vivo
    lock.write_text("1")
    assert screencastd.acquire_lock(str(lock)) is False


def test_el_lock_se_adquiere_si_el_pid_guarded_ya_no_existe(tmp_path):
    lock = tmp_path / "daemon.pid"
    lock.write_text("999999")
    assert screencastd.acquire_lock(str(lock)) is True


def test_el_lock_se_rechaza_por_segunda_vez(tmp_path):
    lock = tmp_path / "daemon.pid"
    assert screencastd.acquire_lock(str(lock)) is True
    assert screencastd.acquire_lock(str(lock)) is False

