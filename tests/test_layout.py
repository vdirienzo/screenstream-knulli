"""Tests del layout de la interfaz.

El layout es logica pura: no importa pygame, asi que se puede testear en el
PC de desarrollo (que no tiene pygame). Devuelve una lista de operaciones de
dibujo que la app pygame convierte en llamadas.
"""

import layout

FONDO = (0x12, 0x16, 0x1C)


def _textos(view):
    return [o["text"] for o in view if o.get("kind") == "text"]


def test_la_url_de_vlc_se_muestra():
    status = {"state": "on", "mode": "udp", "target": "192.168.100.215", "port": 8008,
              "bitrate_kbps": 3058, "fps_measured": 30.0, "client": "192.168.100.215",
              "console_ip": "192.168.100.212"}
    textos = _textos(layout.build_view(status, "mode", False))
    assert any("udp://" in t for t in textos)
    assert any("192.168.100.215" in t for t in textos)
    assert any("3058" in t for t in textos)


def test_estado_off_se_distingue_de_on():
    off = _textos(layout.build_view({"state": "off"}, "mode", False))
    on = _textos(layout.build_view({"state": "on"}, "mode", False))
    assert any("OFF" in t for t in off)
    assert any("ON" in t for t in on)
    assert off != on


def test_el_error_se_muestra():
    textos = _textos(layout.build_view({"state": "error", "last_error": "puerto ocupado"},
                                       "mode", False))
    assert any("puerto ocupado" in t for t in textos)


def test_el_campo_seleccionado_se_resalta():
    status = {"state": "on", "mode": "udp", "target": "1.2.3.4", "port": 8008,
              "console_ip": "192.168.100.212"}
    view = layout.build_view(status, "port", False)
    destacados = [o for o in view if o.get("selected")]
    assert destacados
    assert any("PUERTO" in o.get("text", "") for o in destacados)


def test_la_url_http_usa_la_ip_de_la_consola():
    status = {"state": "on", "mode": "http", "target": "", "port": 8008,
              "console_ip": "192.168.100.212"}
    textos = _textos(layout.build_view(status, "mode", False))
    assert any("http://192.168.100.212:8008/stream.ts" in t for t in textos)


def test_la_ayuda_muestra_el_anuncio_del_cliente():
    status = {"state": "on", "mode": "udp", "target": "1.2.3.4", "port": 8008,
              "console_ip": "192.168.100.212"}
    textos = _textos(layout.build_view(status, "mode", True))
    assert any("nc -u -w1" in t for t in textos)
    assert any("8007" in t for t in textos)


def test_la_vista_tiene_fondo_y_textos():
    view = layout.build_view({"state": "on", "mode": "udp", "port": 8008,
                              "console_ip": "192.168.100.212"}, "mode", False)
    assert any(o.get("kind") == "rect" for o in view)
    assert len(_textos(view)) > 5


def test_todo_cabe_en_640x480():
    view = layout.build_view({"state": "on", "mode": "udp", "target": "1.2.3.4",
                              "port": 8008, "bitrate_kbps": 3058,
                              "console_ip": "192.168.100.212"}, "mode", False)
    for o in view:
        if "x" in o and "w" in o:
            assert 0 <= o["x"] and o["x"] + o["w"] <= 640
            assert 0 <= o["y"] and o["y"] + o["h"] <= 480
        if o.get("kind") == "text":
            assert 0 <= o["x"] <= 640
            assert 0 <= o["y"] <= 480
