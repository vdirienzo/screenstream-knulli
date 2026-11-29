"""Tests of the drawing of the interface.

The layout is pure logic: it doesn't import pygame, so it can be tested on the
development PC (which doesn't have pygame). It receives the view that menu.py
builds and returns a list of drawing operations.

The big check: every screen, in every state and in all four languages, fits
in 640x480, without one text on top of another and without cutting any.
French and Portuguese run up to 40% longer than English: that's where a panel
designed only in English breaks.
"""

import pytest

import i18n
import layout
import menu
import vistas

IDIOMAS = list(i18n.SUPPORTED)


def _textos(ops):
    return [o["text"] for o in ops if o.get("kind") == "text"]


def _vista(acciones=(), status=None, tr=None, clients=(), **kw):
    nav = menu.Nav()
    for accion in acciones:
        nav.handle(accion, status or vistas.STATUS, clients)
    return nav.view(status or vistas.STATUS, clients, tr or i18n.translator("en"),
                    system_lang="en", **kw)


# --- what's seen ------------------------------------------------------------


def test_el_inicio_muestra_estado_url_y_opciones():
    status = dict(vistas.STATUS, state="on", bitrate_kbps=3058, fps_measured=30.0)
    textos = _textos(layout.build(_vista(status=status)))
    assert "Streaming" in textos
    assert "udp://@:8008" in textos
    assert "Stop streaming" in textos
    assert "Settings" in textos
    assert any("3058 kbps" in t for t in textos)


def test_el_inicio_muestra_el_idioma_a_la_derecha():
    ops = layout.build(_vista(status=dict(vistas.STATUS, language="fr")))
    textos = _textos(ops)
    assert "Language" in textos
    assert "Français" in textos


def test_las_cinco_opciones_del_inicio_caben_antes_de_los_avisos():
    # the language made it a fifth option: they all have to fit between the
    # URL box and the notices
    ops = layout.build(_vista())
    salida = [o for o in ops if o.get("kind") == "text" and o["text"] == "Exit"][0]
    assert salida["y"] + salida["size"] * 1.15 <= layout.Y_MENSAJE
    arriba = [o for o in ops if o.get("kind") == "text" and o["text"] == "Start streaming"][0]
    assert arriba["y"] >= 240


def test_el_estado_tiene_su_color():
    def color_de(state):
        ops = layout.build(_vista(status=dict(vistas.STATUS, state=state)))
        return [o for o in ops if o.get("kind") == "text" and o["size"] == 36][0]["color"]
    assert color_de("on") == layout.VERDE
    assert color_de("error") == layout.ROJO
    assert color_de("off") == layout.GRIS


def test_la_fila_enfocada_se_resalta():
    ops = layout.build(_vista(("menu", "down")))
    fondos = [o for o in ops if o.get("kind") == "rect" and o["color"] == layout.FOCO]
    assert len(fondos) == 1
    enfocada = [o for o in ops if o.get("kind") == "text" and o["text"] == "Destination"][0]
    assert enfocada["color"] == layout.VERDE
    assert fondos[0]["y"] <= enfocada["y"] <= fondos[0]["y"] + fondos[0]["h"]


def test_cada_fila_muestra_su_valor():
    textos = _textos(layout.build(_vista(("menu",))))
    assert "Send to a device (UDP)" in textos
    assert "192.168.100.215" in textos


def test_el_valor_actual_de_una_lista_se_marca():
    ops = layout.build(_vista(("menu", "accept")))
    marcas = [o for o in ops if o.get("kind") == "text" and o["text"] == "●"]
    assert len(marcas) == 1


def test_una_opcion_desactivada_sale_en_gris():
    http = dict(vistas.STATUS, mode="http")
    ops = layout.build(_vista(("menu",), status=http))
    destino = [o for o in ops if o.get("kind") == "text" and o["text"] == "Destination"][0]
    assert destino["color"] == layout.GRIS


def test_las_pistas_de_botones_se_dibujan():
    textos = _textos(layout.build(_vista(("menu",))))
    for tecla in ("A", "B"):
        assert tecla in textos
    assert "Back" in textos


def test_el_editor_resalta_el_grupo_elegido():
    ops = layout.build(_vista(("menu", "down", "accept", "up", "accept")))
    grandes = [o for o in ops if o.get("kind") == "text" and o["size"] == 48 and o["text"] != "."]
    assert [o["text"] for o in grandes] == ["192", "168", "100", "215"]
    assert [o["color"] for o in grandes].count(layout.VERDE) == 1
    assert grandes[3]["color"] == layout.VERDE


def test_los_ceros_a_la_izquierda_del_puerto_se_atenuan():
    ops = layout.build(_vista(("menu", "up", "accept", "accept")))
    cifras = [o for o in ops if o.get("kind") == "text" and o["size"] == 48]
    assert [o["text"] for o in cifras] == list("08008")
    assert cifras[0]["color"] == layout.GRIS
    assert cifras[1]["color"] == layout.TEXTO


def test_una_lista_larga_sigue_al_foco():
    clients = vistas.CLIENTS
    acciones = ("menu", "down", "accept") + ("down",) * 7
    textos = _textos(layout.build(_vista(acciones, clients=clients)))
    assert "192.168.100.56" in textos          # the focused one is visible
    assert "▲" in textos                        # and it's shown that there's more above


def test_el_error_se_muestra_en_rojo():
    ops = layout.build(_vista(status=dict(vistas.STATUS, state="error",
                                          error_code="port_busy")))
    error = [o for o in ops if o.get("kind") == "text" and "8008" in o["text"]
             and o["color"] == layout.ROJO]
    assert error


def test_fit_corta_con_puntos_suspensivos():
    lz = layout.Lienzo()
    corto = lz.fit("a" * 200, 16, 100)
    assert corto.endswith("…")
    assert lz.ancho(corto, 16) <= 100
    assert lz.cortes == ["a" * 200]


def test_wrap_no_pierde_palabras():
    lz = layout.Lienzo()
    texto = "uno dos tres cuatro cinco seis siete ocho nueve diez once doce"
    assert " ".join(lz.wrap(texto, 16, 120)) == texto


# --- everything fits, in every language --------------------------------------


def _cajas(ops, medir, alto=None):
    """The box of every text: (x0, y0, x1, y1, text).

    alto: the real height of the text (ascender + descender). Without it, the
    old estimate (int(size * 1.15)) is used: 2 px short for an 18 px text.
    """
    cajas = []
    for o in ops:
        if o.get("kind") == "text":
            w = medir(o["text"], o["size"], o.get("bold", False))
            h = alto(o["size"], o.get("bold", False)) if alto else int(o["size"] * 1.15)
            cajas.append((o["x"], o["y"], o["x"] + w, o["y"] + h, o["text"]))
    return cajas


def _bandas(ops):
    """The focus bands (the highlighted row): they are drawn on top of the text."""
    return [(o["y"], o["y"] + o["h"]) for o in ops
            if o.get("kind") == "rect" and o.get("color") == layout.FOCO]


@pytest.mark.parametrize("lang", IDIOMAS)
def test_nada_se_sale_de_la_pantalla(lang):
    tr = vistas.traductor(lang)
    for desc, vista in vistas.todas_las_vistas(tr):
        ops = layout.build(vista)
        for o in ops:
            assert o["x"] >= 0 and o["y"] >= 0, (lang, desc, o)
            if o["kind"] == "rect":
                assert o["x"] + o["w"] <= layout.ANCHO and o["y"] + o["h"] <= layout.ALTO, \
                    (lang, desc, o)
        for x0, y0, x1, y1, t in _cajas(ops, layout.estimate):
            assert x1 <= layout.ANCHO - 8, (lang, desc, t)
            assert y1 <= layout.ALTO, (lang, desc, t)


@pytest.mark.parametrize("lang", IDIOMAS)
def test_ningun_texto_pisa_a_otro(lang):
    medir = vistas.medida_real() or layout.estimate
    tr = vistas.traductor(lang)
    for desc, vista in vistas.todas_las_vistas(tr):
        cajas = _cajas(layout.build(vista, medir), medir)
        for i, a in enumerate(cajas):
            for b in cajas[i + 1:]:
                solapan = a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                assert not solapan, "%s %s: %r on top of %r" % (lang, desc, a[4], b[4])


@pytest.mark.parametrize("lang", IDIOMAS)
def test_ningun_texto_se_corta(lang):
    # with the real font (the one on the console): if a translation doesn't fit,
    # it's shortened in the .po, not cut on screen
    medir = vistas.medida_real()
    if medir is None:
        pytest.skip("no PIL or no DejaVu font to measure with")
    tr = vistas.traductor(lang)
    for desc, vista in vistas.todas_las_vistas(tr):
        cortes = []
        layout.build(vista, medir, cortes)
        assert not cortes, "%s %s: doesn't fit %r" % (lang, desc, cortes)


@pytest.mark.parametrize("lang", IDIOMAS)
def test_ningun_texto_queda_a_medias_bajo_una_banda(lang):
    # the focus band is painted on top of the row: a text that is half inside
    # it would have its descenders (g, p, y) cut. The box test only compared
    # text against text, so this could pass.
    medir = vistas.medida_real() or layout.estimate
    alto = vistas.alto_real()
    tr = vistas.traductor(lang)
    for desc, vista in vistas.todas_las_vistas(tr):
        ops = layout.build(vista, medir)
        bandas = _bandas(ops)
        for x0, y0, x1, y1, t in _cajas(ops, medir, alto):
            for yb0, yb1 in bandas:
                dentro = y0 >= yb0 and y1 <= yb1
                fuera = y1 <= yb0 or y0 >= yb1
                assert dentro or fuera, \
                    "%s %s: %r is half under the focus band (%d..%d)" % (lang, desc, t, yb0, yb1)


def test_wrap_respeta_el_espacio_de_no_separacion():
    # in French there's a non-breaking space before ':' and '?': the ':' must
    # never start a line on its own
    lz = layout.Lienzo()
    texto = "Port recommandé\u00a0: 8008, et encore quelques mots pour couper"
    for ancho in range(60, 400, 10):
        lineas = lz.wrap(texto, 16, ancho)
        assert not any(l.startswith(":") for l in lineas), (ancho, lineas)
    assert "recommandé\u00a0:" in " ".join(lz.wrap(texto, 16, 200))


def test_una_url_larga_se_achica_en_vez_de_cortarse():
    # RTP: the URL is the SDP in the shared folder, ~50 characters
    status = dict(vistas.STATUS, mode="rtp", state="on")
    medir = vistas.medida_real() or layout.estimate
    cortes = []
    ops = layout.build(_vista(status=status), medir, cortes)
    url = [o for o in ops if o.get("kind") == "text" and o["text"].startswith("smb://")]
    assert url and url[0]["text"] == "smb://192.168.100.212/share/screenstream/stream.sdp"
    assert url[0]["size"] < 20
    assert not cortes
