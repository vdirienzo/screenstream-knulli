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


def test_el_indicador_de_estado_cabe_en_la_pantalla():
    # el texto de arriba a la derecha no puede salirse: se mide con la
    # estimacion de ancho que usa el layout
    status = {"state": "on", "mode": "udp", "port": 8008, "console_ip": "1.2.3.4"}
    view = layout.build_view(status, "mode", False)
    for o in view:
        if o.get("kind") == "text" and "STREAMING" in o.get("text", ""):
            ancho = layout.text_width(o["text"], o["size"])
            assert o["x"] + ancho <= 640, o["text"]
            break
    else:
        raise AssertionError("no se encontro el indicador de estado")


def test_el_ancho_estimado_del_texto_es_razonable():
    # medido con pygame en la consola: "STREAMING ON" a 22px ocupa 191 px
    # (0,723 em por caracter). La estimacion debe acercarse a eso.
    ancho = layout.text_width("STREAMING ON", 22)
    assert 165 <= ancho <= 200


def test_los_cinco_campos_aparecen_y_uno_esta_seleccionado():
    status = {"state": "on", "mode": "udp", "target": "1.2.3.4", "port": 8008,
              "console_ip": "192.168.100.212"}
    view = layout.build_view(status, "gop", False)
    campos = [o for o in view if o.get("field")]
    etiquetas = {o["field"] for o in campos}
    assert etiquetas == set(layout.FIELDS)
    seleccionados = [o for o in campos if o.get("selected")]
    assert len(seleccionados) == 1
    assert seleccionados[0]["field"] == "gop"


def test_el_campo_seleccionado_no_se_solapa_con_otro_texto():
    status = {"state": "on", "mode": "udp", "target": "1.2.3.4", "port": 8008,
              "console_ip": "192.168.100.212"}
    view = layout.build_view(status, "port", False)
    campos = [o for o in view if o.get("field")]
    for i, a in enumerate(campos):
        for b in campos[i + 1:]:
            fin_a = a["x"] + layout.text_width(a["text"], a["size"])
            assert fin_a <= b["x"], "los campos de la fila se solapan: %s / %s" % (a, b)


def test_la_fila_de_campos_cabe_en_la_pantalla():
    status = {"state": "on", "mode": "udp", "target": "1.2.3.4", "port": 8008,
              "console_ip": "192.168.100.212"}
    view = layout.build_view(status, "mode", False)
    campos = [o for o in view if o.get("field")]
    assert campos
    ultimo = campos[-1]
    fin = ultimo["x"] + layout.text_width(ultimo["text"], ultimo["size"])
    assert fin <= 640, "la fila de campos se sale de la pantalla (%.0f px)" % fin



# --- el editor de la IP de destino ------------------------------------------
def test_la_vista_del_editor_muestra_la_ip():
    status = {"state": "on", "mode": "udp", "port": 8008, "console_ip": "192.168.100.212"}
    textos = [o["text"] for o in layout.build_editor_view("192.168.100.215", 3, status)
              if o.get("kind") == "text"]
    assert any("192.168.100.215" in t for t in textos)


def test_la_vista_del_editor_marca_el_octeto_elegido():
    status = {"state": "on", "mode": "udp", "port": 8008, "console_ip": "192.168.100.212"}
    view = layout.build_editor_view("192.168.100.215", 3, status)
    destacados = [o for o in view if o.get("selected")]
    assert destacados


# --- nada puede salirse de la pantalla --------------------------------------
def _estados_adversos():
    return [
        {"state": "error", "last_error": "x" * 200, "mode": "udp", "port": 8008,
         "console_ip": "192.168.100.212", "target": "255.255.255.255"},
        {"state": "on", "mode": "http", "port": 65535, "console_ip": "255.255.255.255",
         "target": "255.255.255.255", "bitrate_kbps": 123456.7, "fps_measured": 59.94},
        {"state": "on", "mode": "tcp", "port": 1, "console_ip": "1.1.1.1",
         "target": "1.1.1.1", "client": "1.1.1.1"},
    ]


def test_nada_se_sale_de_la_pantalla_en_cualquier_estado():
    for status in _estados_adversos():
        for seleccion in layout.FIELDS:
            for ayuda in (False, True):
                view = layout.build_view(status, seleccion, ayuda)
                for o in view:
                    if o.get("kind") == "text":
                        ancho = layout.text_width(o["text"], o["size"])
                        assert o["x"] + ancho <= 640, (o, status)
                        assert o["y"] <= 480, (o, status)
                    if o.get("kind") == "rect":
                        assert o["x"] + o["w"] <= 640, (o, status)
                        assert o["y"] + o["h"] <= 480, (o, status)


def test_la_vista_del_editor_tambien_cabe():
    status = {"state": "on", "mode": "udp", "port": 8008, "console_ip": "192.168.100.212"}
    view = layout.build_editor_view("255.255.255.255", 3, status)
    for o in view:
        if o.get("kind") == "text":
            assert o["x"] + layout.text_width(o["text"], o["size"]) <= 640, o
