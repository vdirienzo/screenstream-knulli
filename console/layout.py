#!/usr/bin/env python3
"""ScreenStream - layout de la interfaz.

Logica pura: NO importa pygame, asi que se puede testear en el PC de
desarrollo. Devuelve una lista de operaciones de dibujo que la app pygame
convierte en llamadas.

Vive en la consola en: /userdata/screenstream/layout.py
"""

ANCHO = 640
ALTO = 480
MARGEN = 24

FONDO = (0x12, 0x16, 0x1C)
TEXTO = (0xF2, 0xF4, 0xF7)
TENUE = (0x9A, 0xA4, 0xB2)
VERDE = (0x4A, 0xDE, 0x80)
GRIS = (0x6B, 0x72, 0x80)
ROJO = (0xF8, 0x71, 0x71)
AZUL = (0x60, 0xA5, 0xFA)
PANEL = (0x1E, 0x24, 0x2E)

# Campos configurables desde el mando, en el orden en que aparecen.
FIELDS = ("mode", "target", "port", "fps", "gop")
ETIQUETAS = {
    "mode": "MODO",
    "target": "DESTINO",
    "port": "PUERTO",
    "fps": "FPS",
    "gop": "GOP",
}


def texto(text, x, y, size=18, color=TEXTO, selected=False, field=None):
    op = {"kind": "text", "text": str(text), "x": int(x), "y": int(y),
          "size": int(size), "color": color, "selected": bool(selected)}
    if field is not None:
        op["field"] = field
    return op


# Ancho estimado de un texto. Medido con la fuente negrita de DejaVu a 22px:
# "STREAMING ON" ocupa 191 px (0,723 em por caracter). Se usa 0,75 para no
# quedarsele corto y que el texto se salga de la pantalla.
ANCHO_POR_EM = 0.75


def text_width(text, size):
    return int(len(str(text)) * size * ANCHO_POR_EM)


def wrap_text(text, size, max_width):
    """Parte un texto en lineas que caben en max_width px."""
    palabras = str(text).split()
    if not palabras:
        return []
    lineas = []
    actual = ""
    for palabra in palabras:
        while text_width(palabra, size) > max_width:
            # una palabra suelta mas larga que la caja: se recorta
            corte = max(1, int(max_width / (size * ANCHO_POR_EM)) - 1)
            if actual:
                lineas.append(actual)
                actual = ""
            lineas.append(palabra[:corte] + "…")
            palabra = palabra[corte:]
        if not actual:
            actual = palabra
        elif text_width(actual + " " + palabra, size) <= max_width:
            actual = actual + " " + palabra
        else:
            lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas


def rect(x, y, w, h, color=PANEL, fill=True, width=2):
    return {"kind": "rect", "x": int(x), "y": int(y), "w": int(w), "h": int(h),
            "color": color, "fill": bool(fill), "width": int(width)}


def vlc_url(status):
    """La URL que hay que abrir en el reproductor de la TV."""
    mode = status.get("mode", "udp")
    port = status.get("port", 8008)
    ip = status.get("console_ip", "")
    if mode == "udp":
        return "udp://@:%d" % port
    if mode == "tcp":
        return "tcp://%s:%d" % (ip, port)
    return "http://%s:%d/stream.ts" % (ip, port)


def _estado_texto(status):
    state = status.get("state", "off")
    if state == "on":
        return "STREAMING ON", VERDE
    if state == "error":
        return "STREAMING ERROR", ROJO
    return "STREAMING OFF", GRIS


def _anuncio(ip):
    return "echo x | nc -u -w1 %s 8007" % ip


def build_view(status, selected="mode", show_help=False):
    """Construye la vista completa como lista de operaciones de dibujo."""
    status = status or {}
    ops = [rect(0, 0, ANCHO, ALTO, color=FONDO)]

    if show_help:
        return _build_help(status, selected)

    state_text, state_color = _estado_texto(status)
    ops.append(texto("SCREENSTREAM", 24, 16, 24, TEXTO))
    # el indicador de estado pegado a la derecha, sin salirse
    ops.append(texto(state_text, ANCHO - 24 - text_width(state_text, 22), 20, 22,
                      state_color))

    # panel izquierdo: el estado grande
    ops.append(rect(24, 64, 250, 210, color=PANEL, fill=True))
    ops.append(rect(24, 64, 250, 210, color=state_color, fill=False, width=3))
    ops.append(texto("STREAMING", 44, 110, 30, TENUE))
    if status.get("state") == "on":
        ops.append(texto("ON", 44, 150, 54, VERDE))
    elif status.get("state") == "error":
        ops.append(texto("ERROR", 44, 150, 44, ROJO))
    else:
        ops.append(texto("OFF", 44, 150, 54, GRIS))
    ops.append(texto("A: encender/parar", 44, 224, 16, TENUE))
    ops.append(texto("B: salir (el stream sigue)", 44, 246, 16, TENUE))

    # panel derecho: los datos
    x = 300
    filas = [
        ("MODO", status.get("mode", "-")),
        ("DESTINO", status.get("target") or "-"),
        ("PUERTO", status.get("port", "-")),
        ("BITRATE", "%s kbps" % status.get("bitrate_kbps", 0)),
        ("FPS", status.get("fps_measured", 0)),
        ("CLIENTE", status.get("client") or "-"),
    ]
    y = 70
    for etiqueta, valor in filas:
        ops.append(texto(etiqueta, x, y, 17, TENUE))
        ops.append(texto(valor, x + 96, y, 17, TEXTO))
        y += 26

    # la URL de VLC, destacada, a lo ancho de la pantalla (cabe entera)
    ops.append(rect(MARGEN, 300, ANCHO - 2 * MARGEN, 36, color=PANEL, fill=True))
    ops.append(texto("VLC  " + vlc_url(status), MARGEN + 8, 310, 18, AZUL))

    error = status.get("last_error")
    if error:
        for i, linea in enumerate(wrap_text("! " + str(error), 15, ANCHO - 2 * MARGEN)[:3]):
            ops.append(texto(linea, MARGEN, 348 + i * 18, 15, ROJO))

    # fila de campos navegables: cada uno es una pieza, y el seleccionado se
    # resalta en la propia fila (sin un texto aparte que se solape)
    x = 24
    for campo in FIELDS:
        etiqueta = ETIQUETAS[campo]
        piece = "◄ %s ►" % etiqueta
        elegida = campo == selected
        ops.append(texto(piece, x, 440, 16, VERDE if elegida else TENUE,
                         selected=elegida, field=campo))
        x += text_width(piece, 16) + 10
    return ops


def build_editor_view(ip, index, status):
    """La pantalla del editor de la IP de destino: se ven los cuatro
    octetos y el elegido sale resaltado."""
    status = status or {}
    ops = [rect(0, 0, ANCHO, ALTO, color=FONDO)]
    ops.append(texto("DESTINO", 24, 16, 24, TEXTO))
    ops.append(texto("EDITANDO LA IP", 24, 52, 16, TENUE))

    octetos = str(ip).split(".")
    x = 60
    for i, octeto in enumerate(octetos):
        elegido = i == index
        ops.append(texto(octeto, x, 120, 48, VERDE if elegido else TEXTO,
                         selected=elegido))
        if elegido:
            ops.append(rect(x - 8, 112, text_width(octeto, 48) + 16, 64,
                            color=VERDE, fill=False, width=3))
        x += text_width(octeto, 48) + 18
        if i < len(octetos) - 1:
            ops.append(texto(".", x - 14, 120, 48, TENUE))
            x += 12

    ops.append(texto("IP completa: %s" % ip, 24, 200, 18, TEXTO))
    ops.append(texto("A: confirmar    B: cancelar", 24, 240, 18, TENUE))
    ops.append(texto("← →  octeto      ↑ ↓  valor", 24, 272, 18, TENUE))
    ops.append(texto("El destino actual es %s" % status.get("target", "-"),
                     24, 320, 16, TENUE))
    ops.append(texto("VLC  " + vlc_url(status), 24, 380, 18, AZUL))
    return ops


def _build_help(status, selected):
    """La pantalla de ayuda: como verlo en la TV."""
    ip = status.get("console_ip", "")
    ops = [texto("SCREENSTREAM - COMO VERLO EN LA TV", 24, 16, 22, TEXTO)]
    y = 70
    lineas = [
        ("1. La TV en la MISMA red que la consola", TENUE),
        ("   (si no llega, el router la aisla)", TENUE),
        ("", TEXTO),
        ("2. Abre esta URL en el reproductor:", TEXTO),
        ("   vlc --network-caching=100 " + vlc_url(status), AZUL),
        ("", TEXTO),
        ("3. Para que te llegue por UDP, anuncia el cliente:", TEXTO),
        ("   " + _anuncio(ip), AZUL),
        ("", TEXTO),
        ("START: volver al panel", TENUE),
    ]
    for texto_linea, color in lineas:
        if texto_linea:
            for trozo in wrap_text(texto_linea, 18, ANCHO - 2 * MARGEN):
                ops.append(texto(trozo, 24, y, 18, color))
                y += 24
        y += 4
    return ops
